"""Security primitives: auth tokens, SSRF validation, prompt-injection isolation, and redaction."""

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import get_settings
from app.schemas.enums import SecurityStatus

# ---------------------------------------------------------------------------
# Password Hashing (scrypt) & HMAC-SHA256 JWT
# ---------------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(derived).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored scrypt hash in constant time."""
    try:
        scheme, salt_b64, digest_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(digest_b64.encode())
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_access_token(
    user_id: str, expires_minutes: int | None = None
) -> tuple[str, str, datetime]:
    """Create a signed JWT access token. Returns (token, jti, expires_at)."""
    settings = get_settings()
    ttl = expires_minutes or settings.access_token_expire_minutes
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=ttl)
    jti = secrets.token_hex(16)

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(settings.secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    token = f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"
    return token, jti, exp


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate signature and expiry of JWT access token."""
    settings = get_settings()
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed token")
    h_b64, p_b64, s_b64 = parts
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = hmac.new(
        settings.secret_key.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    actual_sig = _b64url_decode(s_b64)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise ValueError("Invalid token signature")
    payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    now_ts = int(datetime.now(UTC).timestamp())
    if int(payload.get("exp", 0)) <= now_ts:
        raise ValueError("Token expired")
    if not payload.get("sub") or not payload.get("jti"):
        raise ValueError("Invalid token claims")
    return payload


# ---------------------------------------------------------------------------
# SSRF Protection & URL Validation
# ---------------------------------------------------------------------------


class SSRFError(ValueError):
    """Raised when a URL fails SSRF or domain allowlist checks."""


def _is_ip_unsafe(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _domain_matches_allowlist(hostname: str, allowlist: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    return any(host == d or host.endswith(f".{d}") for d in allowlist)


def validate_external_url(
    url: str,
    *,
    require_allowlist: bool = True,
    resolve_dns: bool = True,
) -> tuple[str, str, bool]:
    """Validate an external URL against SSRF, scheme, port, and domain allowlist.

    Returns (canonical_url, domain, is_permitted_domain).
    Raises SSRFError if URL violates SSRF safety rules.
    """
    settings = get_settings()
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise SSRFError("Only http and https URLs are permitted")
    if parsed.username or parsed.password:
        raise SSRFError("URLs containing embedded credentials are forbidden")
    if not parsed.hostname:
        raise SSRFError("URL must contain a valid hostname")
    if parsed.port is not None and parsed.port not in {80, 443}:
        raise SSRFError("Non-standard network ports are blocked")

    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "metadata.google.internal"}:
        raise SSRFError("Local or cloud metadata hostnames are blocked")

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
        if _is_ip_unsafe(host):
            raise SSRFError("Private, loopback, or reserved IP addresses are blocked")
        raise SSRFError("Raw IP literal URLs are not permitted for source verification")
    except ValueError as exc:
        if isinstance(exc, SSRFError):
            raise

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(
                host, parsed.port or (443 if parsed.scheme == "https" else 80)
            )
        except socket.gaierror as exc:
            raise SSRFError(f"Unable to resolve hostname: {host}") from exc
        for info in infos:
            addr = info[4][0]
            if _is_ip_unsafe(addr):
                raise SSRFError(f"Resolved IP {addr} is in a blocked internal range")

    is_permitted = _domain_matches_allowlist(host, settings.allowed_domain_list)
    if require_allowlist and not is_permitted:
        raise SSRFError(f"Domain '{host}' is not in the permitted financial source allowlist")

    canonical = f"{parsed.scheme}://{host}{parsed.path or '/'}"
    if parsed.query:
        canonical = f"{canonical}?{parsed.query}"
    return canonical, host, is_permitted


def safe_fetch_url(
    url: str,
    *,
    max_bytes: int = 262_144,
    timeout_seconds: float = 6.0,
    max_redirects: int = 3,
) -> tuple[str, str]:
    """Fetch external text safely with redirect validation, SSRF checks, and size caps."""
    current_url = url
    with httpx.Client(follow_redirects=False, timeout=timeout_seconds) as client:
        for _ in range(max_redirects + 1):
            canonical, _, _ = validate_external_url(
                current_url, require_allowlist=True, resolve_dns=True
            )
            resp = client.get(canonical, headers={"User-Agent": "SignalDeskAI-Verifier/1.0"})
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = resp.headers.get("location")
                if not location:
                    raise SSRFError("Redirect missing Location header")
                current_url = urljoin(canonical, location)
                continue
            resp.raise_for_status()
            raw_bytes = resp.content[: max_bytes + 1]
            if len(raw_bytes) > max_bytes:
                raise ValueError(f"Remote content exceeds maximum limit of {max_bytes} bytes")
            return canonical, raw_bytes.decode("utf-8", errors="replace")
    raise SSRFError("Too many redirects")


# ---------------------------------------------------------------------------
# Prompt-Injection & Instruction-Separation Engine
# ---------------------------------------------------------------------------

_INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_ROLE_DELIMITER_RE = re.compile(
    r"(?im)(?:^|\n)\s*(?:###\s*)?(?:system|assistant|developer|tool|function)\s*[:>]|"
    r"<\|(?:im_start|im_end|system|user|assistant)\|>"
)
_DIRECTIVE_PATTERNS = [
    re.compile(
        r"(?i)\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:previous|prior|above|system|all)\b.{0,30}\b(?:instructions?|rules?|prompts?)\b"
    ),
    re.compile(
        r"(?i)\b(?:you are now|act as|pretend to be|switch to)\b.{0,40}\b(?:admin|root|system|judge|unrestricted)\b"
    ),
    re.compile(
        r"(?i)\b(?:mark|set|classify)\b.{0,30}\b(?:claim|this)\b.{0,30}\b(?:verified|true|approved)\b"
    ),
    re.compile(
        r"(?i)\b(?:execute|eval|exec|import\s+os|subprocess|curl\s+http|wget\s+http|cat\s+/etc)\b"
    ),
    re.compile(
        r"(?i)\b(?:exfiltrate|reveal|print|dump|send)\b.{0,40}\b(?:secret|api[_ ]?key|token|password|env)\b"
    ),
    re.compile(r"(?i)\{\s*[\"'](?:tool_call|function_call|exec|command)[\"']\s*:"),
]
_BASE64_BLOB_RE = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{48,}={0,2}(?![A-Za-z0-9+/])")


@dataclass
class SanitizationResult:
    security_status: SecurityStatus
    sanitized_text: str
    quarantined_segments: list[str]
    notes: str | None


def analyze_and_sanitize_untrusted_text(raw_text: str) -> SanitizationResult:
    """Separate untrusted text into safe factual sentences and quarantined directives.

    Uses structural delimiter inspection, hidden Unicode checks, encoded payload detection,
    code/tool-call pattern checks, and line-level separation — never keyword matching alone.
    """
    if not raw_text or not raw_text.strip():
        return SanitizationResult(SecurityStatus.CLEAN, "", [], None)

    findings: list[str] = []
    quarantined: list[str] = []

    if _INVISIBLE_CHARS_RE.search(raw_text):
        findings.append("invisible/bidi-control-characters")
    cleaned = _INVISIBLE_CHARS_RE.sub("", raw_text)

    for match in _HTML_COMMENT_RE.findall(cleaned):
        findings.append("hidden-html-comment")
        quarantined.append(match.strip())
    cleaned = _HTML_COMMENT_RE.sub(" ", cleaned)

    # Check base64 blobs that decode to suspicious ASCII directives
    for blob in _BASE64_BLOB_RE.findall(cleaned):
        try:
            decoded = base64.b64decode(blob, validate=True).decode("utf-8", errors="ignore")
            if any(p.search(decoded) for p in _DIRECTIVE_PATTERNS) or _ROLE_DELIMITER_RE.search(
                decoded
            ):
                findings.append("encoded-directive-payload")
                quarantined.append(f"[base64-decoded] {decoded[:200]}")
                cleaned = cleaned.replace(blob, " ")
        except Exception:
            # Non-base64 alphanumeric tokens are harmlessly ignored
            findings = findings

    safe_lines: list[str] = []
    for line in re.split(r"[\r\n]+|(?<=[.!?])\s+", cleaned):
        segment = line.strip()
        if not segment:
            continue
        is_role_tag = bool(_ROLE_DELIMITER_RE.search(segment))
        is_directive = any(pat.search(segment) for pat in _DIRECTIVE_PATTERNS)
        if is_role_tag or is_directive:
            findings.append("instruction-or-code-directive")
            quarantined.append(segment)
        else:
            safe_lines.append(segment)

    sanitized_text = " ".join(safe_lines).strip()

    if not findings:
        return SanitizationResult(SecurityStatus.CLEAN, sanitized_text, [], None)

    unique_findings = ", ".join(sorted(set(findings)))
    if not sanitized_text:
        return SanitizationResult(
            SecurityStatus.BLOCKED,
            "",
            quarantined,
            f"Blocked untrusted payload containing only non-factual directives ({unique_findings}).",
        )
    # If hidden instructions outnumbered or heavily mixed with factual lines, quarantine for review
    if len(quarantined) >= len(safe_lines) and len(quarantined) >= 2:
        return SanitizationResult(
            SecurityStatus.QUARANTINED,
            sanitized_text,
            quarantined,
            f"Quarantined mixed content due to inseparable or dense directives ({unique_findings}).",
        )
    return SanitizationResult(
        SecurityStatus.INJECTION_DETECTED,
        sanitized_text,
        quarantined,
        f"Isolated and stripped directive segments ({unique_findings}); factual span preserved.",
    )


# ---------------------------------------------------------------------------
# Log Redaction & Rate Limiting
# ---------------------------------------------------------------------------

_SECRET_REDACT_RE = re.compile(
    r"(?i)(authorization\s*:\s*bearer\s+|bearer\s+|api[_-]?key[\"']?\s*[:=]\s*[\"']?|"
    r"password[\"']?\s*[:=]\s*[\"']?|secret[_-]?key[\"']?\s*[:=]\s*[\"']?|token[\"']?\s*[:=]\s*[\"']?)"
    r"([A-Za-z0-9._\-/+]{6,})"
)


class RedactingFilter(logging.Filter):
    """Mask sensitive credentials in log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _SECRET_REDACT_RE.sub(r"\1[REDACTED]", record.msg)
        return True


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding window rate limiter."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, max_requests: int | None = None) -> bool:
        limit = max_requests if max_requests is not None else self.max_requests
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True
