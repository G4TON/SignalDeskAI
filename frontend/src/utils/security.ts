/**
 * Frontend security helpers.
 * Note: The backend owns security enforcement, SSRF checks, and prompt-injection isolation.
 * These helpers prevent unsafe browser rendering (XSS/javascript: URLs) and untrusted text injection.
 */

const SAFE_PROTOCOLS = new Set(["http:", "https:"]);

/**
 * Validate an external URL for safe rendering in <a href>.
 * Returns normalized URL string or null if invalid or unsafe protocol.
 */
export function sanitizeSafeUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl) return null;
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (!SAFE_PROTOCOLS.has(parsed.protocol)) {
      return null;
    }
    if (parsed.username || parsed.password) {
      return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}

/**
 * Strip ASCII control characters (except newlines/tabs) from untrusted backend/user text
 * before rendering inside React text nodes. React already escapes HTML entities.
 */
export function sanitizeDisplayText(raw: string | null | undefined): string {
  if (!raw) return "";
  return raw.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "");
}
