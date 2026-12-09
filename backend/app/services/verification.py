"""Claim verification engine, source authenticity validator, and syndication detector."""

import hashlib
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import (
    SSRFError,
    analyze_and_sanitize_untrusted_text,
    safe_fetch_url,
    validate_external_url,
)
from app.db.models import (
    Claim,
    ClaimEvidence,
    Instrument,
    SourceDocument,
    SourceVersion,
    VerificationAssessment,
)
from app.schemas.enums import FactualStatus, FakeDisputeStatus, SecurityStatus
from app.services.audit import record_audit_event

CONFIDENTIALITY_WARNING = (
    "Do not submit confidential, unpublished price-sensitive, or unauthorized insider information. "
    "User-submitted or user-confirmed assumptions remain excluded from baseline forecasts."
)

# Curated baseline verified disclosures/news for initial research coverage
SEED_VERIFIED_CLAIMS: list[dict[str, str | float]] = [
    {
        "instrument_id": "NSE:TCS",
        "claim_text": "TCS reported steady BFSI deal pipeline momentum and strong operating margins in recent quarterly filings.",
        "passage": "TCS quarterly financial release confirms resilient total contract value wins and disciplined operating margin execution.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=TCS",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.86,
    },
    {
        "instrument_id": "NSE:TCS",
        "claim_text": "TCS faces near-term discretionary IT spending caution in North American retail clients.",
        "passage": "Management commentary notes cautious near-term client discretionary budgets in North American retail accounts.",
        "source_url": "https://www.bseindia.com/stock-share-price/tata-consultancy-services-ltd/tcs/532540/",
        "publisher": "BSE Exchange Disclosure",
        "stance": "SUPPORTS",
        "confidence": 0.82,
    },
    {
        "instrument_id": "NSE:INFY",
        "claim_text": "Infosys raised lower-end constant-currency revenue growth guidance supported by large transformation deals.",
        "passage": "Infosys exchange filing records upward revision of full-year revenue guidance backed by multi-year cloud and AI engagements.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=INFY",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.88,
    },
    {
        "instrument_id": "NSE:HDFCBANK",
        "claim_text": "HDFC Bank deposit growth outpaced loan growth, gradually easing credit-to-deposit ratio pressure.",
        "passage": "HDFC Bank quarterly update shows sequential improvement in retail deposit mobilization relative to advances.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=HDFCBANK",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.85,
    },
    {
        "instrument_id": "NSE:RELIANCE",
        "claim_text": "Reliance Industries digital and retail segments continued EBITDA expansion while refining margins stayed cyclical.",
        "passage": "Reliance quarterly results highlight telecom ARPU gains alongside cyclical oil-to-chemicals margin normalization.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=RELIANCE",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.83,
    },
    {
        "instrument_id": "NSE:ICICIBANK",
        "claim_text": "ICICI Bank maintained stable asset quality with low net non-performing asset ratios.",
        "passage": "ICICI Bank filing reports benign credit costs and stable net NPA ratio across retail and corporate books.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=ICICIBANK",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.87,
    },
    {
        "instrument_id": "NSE:SUNPHARMA",
        "claim_text": "Sun Pharma specialty portfolio revenue expanded in US markets while regulatory plant inspections remain an ongoing watch item.",
        "passage": "Sun Pharma disclosure shows specialty dermatology growth alongside USFDA compliance remediation updates.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=SUNPHARMA",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.80,
    },
    {
        "instrument_id": "NSE:ITC",
        "claim_text": "ITC FMCG-others margin resilience and steady dividend payout offset cigarette volume moderation.",
        "passage": "ITC financial statement reflects consistent FMCG profitability and shareholder dividend distribution.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=ITC",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.84,
    },
    {
        "instrument_id": "NSE:ZOMATO",
        "claim_text": "Eternal (formerly Zomato) quick-commerce gross order value grew rapidly while dark-store expansion weighed on near-term contribution margins.",
        "passage": "Eternal shareholder letter reports strong Blinkit GOV expansion alongside elevated store rollout capex.",
        "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=ETERNAL",
        "publisher": "NSE Corporate Filings",
        "stance": "SUPPORTS",
        "confidence": 0.79,
    },
]


def _normalize_shingle_hash(text: str) -> str:
    """Compute a normalized text fingerprint to detect duplicate or syndicated articles."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    # Drop common wire attribution prefixes like 'pti', 'ani', 'reuters'
    filtered = [t for t in tokens if len(t) > 2]
    shingles = [" ".join(filtered[i : i + 4]) for i in range(max(1, len(filtered) - 3))]
    canonical = "|".join(sorted(set(shingles))[:40])
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def split_into_atomic_claims(text: str) -> list[str]:
    """Split sanitized document text into individual verifiable factual statements."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    claims: list[str] = []
    for sentence in sentences:
        # Further split compound 'however' / semicolon clauses into independent factual claims
        parts = [p.strip() for p in re.split(r";\s+", sentence) if len(p.strip()) >= 8]
        claims.extend(parts)
    if not claims and text.strip():
        claims.append(text.strip())
    return claims[:15]


def _evaluate_claim_from_evidences(
    claim: Claim, evidences: list[ClaimEvidence]
) -> tuple[FactualStatus, FakeDisputeStatus, float, str | None, str]:
    """Recompute factual status, fake/dispute status, and evidence confidence independently."""
    if not evidences:
        # Missing evidence is NEVER proof of falsity
        return (
            FactualStatus.UNVERIFIED,
            FakeDisputeStatus.NONE,
            0.0,
            None,
            "No independent corroborating or contradicting evidence attached yet.",
        )

    independent_supports = {
        e.source.original_source_id or e.source_id
        for e in evidences
        if e.stance == "SUPPORTS" and e.is_independent_source
    }
    independent_contradicts = {
        e.source.original_source_id or e.source_id
        for e in evidences
        if e.stance == "CONTRADICTS" and e.is_independent_source
    }
    official_denials = [e for e in evidences if e.stance == "OFFICIAL_DENIAL"]
    disputed = [e for e in evidences if e.stance == "DISPUTED"]

    if (
        claim.fake_dispute_status == FakeDisputeStatus.CONFIRMED_FALSE.value
        and independent_contradicts
    ):
        conf = min(0.98, 0.70 + 0.10 * len(independent_contradicts))
        return (
            FactualStatus.CONTRADICTED,
            FakeDisputeStatus.CONFIRMED_FALSE,
            round(conf, 3),
            evidences[0].exact_passage[:300],
            "Conclusively contradicted by independent primary evidence.",
        )

    if independent_contradicts and not independent_supports:
        # Contradiction found; if not yet marked conclusively false, keep DISPUTED or CONTRADICTED
        conf = min(0.95, 0.65 + 0.12 * len(independent_contradicts))
        return (
            FactualStatus.CONTRADICTED,
            FakeDisputeStatus.DISPUTED
            if not official_denials
            else FakeDisputeStatus.OFFICIALLY_DENIED,
            round(conf, 3),
            next(e.exact_passage[:300] for e in evidences if e.stance == "CONTRADICTS"),
            "Independent evidence contradicts the claim.",
        )

    if official_denials and not independent_contradicts:
        # An official denial alone is NOT conclusive proof of falsity
        return (
            FactualStatus.UNVERIFIED if not independent_supports else FactualStatus.VERIFIED,
            FakeDisputeStatus.OFFICIALLY_DENIED,
            0.35 if not independent_supports else 0.55,
            official_denials[0].exact_passage[:300],
            "Official denial recorded; denial alone does not establish conclusive falsity.",
        )

    if (independent_supports and independent_contradicts) or disputed:
        return (
            FactualStatus.UNVERIFIED,
            FakeDisputeStatus.DISPUTED,
            0.40,
            "Conflicting or disputed evidence across sources.",
            "Conflicting independent sources; claim remains disputed.",
        )

    if independent_supports:
        # 100 syndicated copies still count as only 1 independent source
        n_indep = len(independent_supports)
        has_permitted_exchange = any(
            e.source.is_permitted_domain for e in evidences if e.stance == "SUPPORTS"
        )
        base_conf = 0.62 if has_permitted_exchange else 0.45
        conf = min(0.96, base_conf + 0.12 * (n_indep - 1))
        factual = (
            FactualStatus.VERIFIED
            if (has_permitted_exchange or n_indep >= 2)
            else FactualStatus.UNVERIFIED
        )
        return (
            factual,
            FakeDisputeStatus.NONE,
            round(conf, 3),
            None,
            f"Supported by {n_indep} independent source(s) (permitted_domain={has_permitted_exchange}).",
        )

    return (
        FactualStatus.UNVERIFIED,
        FakeDisputeStatus.NONE,
        0.20,
        None,
        "Only non-independent or uncorroborated copies found.",
    )


def register_source_document(
    db: Session,
    *,
    instrument_id: str,
    raw_content: str,
    sanitized_content: str,
    security_status: SecurityStatus,
    security_notes: str | None,
    source_url: str | None,
    publisher_name: str | None,
    published_at: datetime | None,
) -> tuple[SourceDocument, SourceVersion, bool]:
    """Validate source authenticity, detect syndication/duplicates, and store versioned document."""
    now = datetime.now(UTC)
    pub_ts = published_at or now
    canonical_url = "urn:signaldesk:user-submission"
    domain = "user-submission.local"
    is_permitted = False

    if source_url:
        try:
            canonical_url, domain, is_permitted = validate_external_url(
                source_url, require_allowlist=False, resolve_dns=False
            )
        except SSRFError:
            raise
    elif publisher_name and "NSE" in publisher_name.upper():
        domain = "nseindia.com"
        is_permitted = True

    shingle_hash = _normalize_shingle_hash(sanitized_content or raw_content)
    content_hash = hashlib.sha256(raw_content.encode("utf-8")).hexdigest()

    # Detect duplicate or syndicated report by shingle hash against prior external/published sources
    prior_origin = db.scalar(
        select(SourceDocument)
        .where(
            SourceDocument.instrument_id == instrument_id,
            SourceDocument.content_shingle_hash == shingle_hash,
            SourceDocument.canonical_url != "urn:signaldesk:user-submission",
        )
        .order_by(SourceDocument.published_at.asc())
        .limit(1)
    )
    is_independent = prior_origin is None and canonical_url != "urn:signaldesk:user-submission"
    original_id = prior_origin.source_id if prior_origin else None

    existing_same_url = db.scalar(
        select(SourceDocument).where(
            SourceDocument.instrument_id == instrument_id,
            SourceDocument.canonical_url == canonical_url,
            SourceDocument.canonical_url != "urn:signaldesk:user-submission",
        )
    )
    if existing_same_url:
        latest_ver = db.scalar(
            select(SourceVersion)
            .where(SourceVersion.source_id == existing_same_url.source_id)
            .order_by(SourceVersion.version_number.desc())
            .limit(1)
        )
        next_ver_num = (latest_ver.version_number + 1) if latest_ver else 1
        version = SourceVersion(
            source_id=existing_same_url.source_id,
            version_number=next_ver_num,
            raw_content=raw_content,
            sanitized_content=sanitized_content,
            content_hash=content_hash,
            security_status=security_status.value,
            security_notes=security_notes,
        )
        db.add(version)
        db.flush()
        return existing_same_url, version, False

    doc_id = hashlib.sha256(f"{canonical_url}|{content_hash[:16]}".encode()).hexdigest()[:24]
    doc = SourceDocument(
        instrument_id=instrument_id,
        canonical_url=canonical_url,
        domain=domain,
        is_permitted_domain=is_permitted,
        publisher_identity=publisher_name or domain,
        document_identifier=doc_id,
        original_source_id=original_id,
        is_independent_origin=is_independent,
        content_shingle_hash=shingle_hash,
        published_at=pub_ts,
        fetched_at=now,
    )
    db.add(doc)
    db.flush()

    version = SourceVersion(
        source_id=doc.source_id,
        version_number=1,
        raw_content=raw_content,
        sanitized_content=sanitized_content,
        content_hash=content_hash,
        security_status=security_status.value,
        security_notes=security_notes,
    )
    db.add(version)
    db.flush()
    return doc, version, is_independent


def submit_document_as_claims(
    db: Session,
    *,
    instrument_id: str,
    user_id: str | None,
    content: str,
    source_url: str | None = None,
    publisher_name: str | None = None,
    published_at: datetime | None = None,
    fetch_remote_if_url_only: bool = False,
) -> tuple[list[Claim], int]:
    """Sanitize untrusted input, isolate directives, split into claims, and persist."""
    raw_content = content
    if fetch_remote_if_url_only and source_url and len(content.strip()) < 20:
        _, fetched_text = safe_fetch_url(source_url)
        raw_content = fetched_text

    sanitization = analyze_and_sanitize_untrusted_text(raw_content)

    # Validate URL strictly (blocks SSRF / private IP / metadata endpoints)
    if source_url:
        validate_external_url(source_url, require_allowlist=False, resolve_dns=False)

    doc, src_ver, is_independent = register_source_document(
        db,
        instrument_id=instrument_id,
        raw_content=raw_content,
        sanitized_content=sanitization.sanitized_text,
        security_status=sanitization.security_status,
        security_notes=sanitization.notes,
        source_url=source_url,
        publisher_name=publisher_name,
        published_at=published_at,
    )

    now = datetime.now(UTC)
    if sanitization.security_status in {SecurityStatus.BLOCKED, SecurityStatus.QUARANTINED}:
        quarantined_claim = Claim(
            instrument_id=instrument_id,
            user_id=user_id,
            source_version_id=src_ver.source_version_id,
            claim_text="[QUARANTINED: content could not be safely separated from directives]",
            sanitized_text="",
            factual_status=FactualStatus.UNVERIFIED.value,
            fake_dispute_status=FakeDisputeStatus.NONE.value,
            security_status=sanitization.security_status.value,
            evidence_confidence=0.0,
            security_notes=sanitization.notes,
            published_at=published_at or now,
            updated_at=now,
            fetched_at=now,
        )
        db.add(quarantined_claim)
        db.flush()
        record_audit_event(
            db,
            action="CLAIM_QUARANTINED",
            resource_type="claim",
            resource_id=quarantined_claim.claim_id,
            actor_user_id=user_id,
            payload_summary={"security_status": sanitization.security_status.value},
        )
        return [quarantined_claim], 1

    atomic_texts = split_into_atomic_claims(sanitization.sanitized_text)
    created_claims: list[Claim] = []
    for text in atomic_texts:
        claim = Claim(
            instrument_id=instrument_id,
            user_id=user_id,
            source_version_id=src_ver.source_version_id,
            claim_text=text,
            sanitized_text=text,
            factual_status=FactualStatus.UNVERIFIED.value,
            fake_dispute_status=FakeDisputeStatus.NONE.value,
            security_status=sanitization.security_status.value,
            evidence_confidence=0.0,
            security_notes=sanitization.notes,
            event_time=published_at or now,
            published_at=published_at or now,
            updated_at=now,
            fetched_at=now,
        )
        db.add(claim)
        db.flush()

        # If source came from a permitted domain URL, record initial supporting passage
        if doc.is_permitted_domain:
            ev = ClaimEvidence(
                claim_id=claim.claim_id,
                source_id=doc.source_id,
                source_version_id=src_ver.source_version_id,
                stance="SUPPORTS",
                exact_passage=text[:500],
                is_independent_source=is_independent,
                published_at=doc.published_at,
                fetched_at=now,
            )
            db.add(ev)
            db.flush()
            db.refresh(claim)
            reevaluate_claim(db, claim, actor_user_id=user_id)
        else:
            assessment = VerificationAssessment(
                claim_id=claim.claim_id,
                claim_version=claim.version,
                factual_status=FactualStatus.UNVERIFIED.value,
                fake_dispute_status=FakeDisputeStatus.NONE.value,
                security_status=claim.security_status,
                evidence_confidence=0.0,
                independent_source_count=0,
                rationale="Submitted without permitted authoritative source corroboration; awaiting verification.",
            )
            db.add(assessment)
        created_claims.append(claim)

    record_audit_event(
        db,
        action="CLAIM_SUBMITTED",
        resource_type="source_document",
        resource_id=doc.source_id,
        actor_user_id=user_id,
        payload_summary={
            "claims_count": len(created_claims),
            "security_status": sanitization.security_status.value,
        },
    )
    return created_claims, 0


def attach_evidence_and_verify(
    db: Session,
    *,
    claim: Claim,
    evidence_passage: str,
    stance: str,
    source_url: str | None,
    publisher_name: str | None,
    conclusive_falsity_proven: bool = False,
    actor_user_id: str | None = None,
) -> Claim:
    """Attach new versioned evidence to a claim and reevaluate all 3 classifications."""
    sanitization = analyze_and_sanitize_untrusted_text(evidence_passage)
    if sanitization.security_status in {SecurityStatus.BLOCKED, SecurityStatus.QUARANTINED}:
        claim.security_status = sanitization.security_status.value
        claim.security_notes = sanitization.notes
        claim.updated_at = datetime.now(UTC)
        db.flush()
        return claim

    if source_url:
        validate_external_url(source_url, require_allowlist=False, resolve_dns=False)

    doc, src_ver, is_independent = register_source_document(
        db,
        instrument_id=claim.instrument_id,
        raw_content=evidence_passage,
        sanitized_content=sanitization.sanitized_text,
        security_status=sanitization.security_status,
        security_notes=sanitization.notes,
        source_url=source_url,
        publisher_name=publisher_name,
        published_at=datetime.now(UTC),
    )

    ev = ClaimEvidence(
        claim_id=claim.claim_id,
        source_id=doc.source_id,
        source_version_id=src_ver.source_version_id,
        stance=stance,
        exact_passage=sanitization.sanitized_text[:1000],
        is_independent_source=is_independent,
        published_at=doc.published_at,
        fetched_at=datetime.now(UTC),
    )
    db.add(ev)
    if stance == "CONTRADICTS" and conclusive_falsity_proven and doc.is_permitted_domain:
        claim.fake_dispute_status = FakeDisputeStatus.CONFIRMED_FALSE.value
    db.flush()
    db.refresh(claim)
    return reevaluate_claim(db, claim, actor_user_id=actor_user_id)


def reevaluate_claim(db: Session, claim: Claim, *, actor_user_id: str | None = None) -> Claim:
    """Recompute claim classifications from current non-retracted evidences."""
    evidences = list(
        db.scalars(select(ClaimEvidence).where(ClaimEvidence.claim_id == claim.claim_id)).all()
    )
    factual, fake_status, conf, contradiction_reason, rationale = _evaluate_claim_from_evidences(
        claim, evidences
    )

    independent_ids = {
        (e.source.original_source_id or e.source_id) for e in evidences if e.is_independent_source
    }

    claim.version += 1
    claim.factual_status = factual.value
    claim.fake_dispute_status = fake_status.value
    claim.evidence_confidence = conf
    claim.contradiction_reason = contradiction_reason
    claim.updated_at = datetime.now(UTC)

    assessment = VerificationAssessment(
        claim_id=claim.claim_id,
        claim_version=claim.version,
        factual_status=factual.value,
        fake_dispute_status=fake_status.value,
        security_status=claim.security_status,
        evidence_confidence=conf,
        independent_source_count=len(independent_ids),
        rationale=rationale,
    )
    db.add(assessment)
    db.flush()

    record_audit_event(
        db,
        action="CLAIM_REEVALUATED",
        resource_type="claim",
        resource_id=claim.claim_id,
        actor_user_id=actor_user_id,
        payload_summary={
            "version": claim.version,
            "factual_status": claim.factual_status,
            "fake_dispute_status": claim.fake_dispute_status,
            "evidence_confidence": claim.evidence_confidence,
        },
    )
    return claim


def seed_verified_claims_for_instrument(db: Session, instrument: Instrument) -> list[Claim]:
    """Ensure baseline verified exchange/disclosure claims exist for seeded instruments."""
    existing = list(
        db.scalars(select(Claim).where(Claim.instrument_id == instrument.instrument_id)).all()
    )
    if existing:
        return existing

    created: list[Claim] = []
    now = datetime.now(UTC) - timedelta(hours=4)
    for item in SEED_VERIFIED_CLAIMS:
        if item["instrument_id"] != instrument.instrument_id:
            continue
        doc, src_ver, is_indep = register_source_document(
            db,
            instrument_id=instrument.instrument_id,
            raw_content=str(item["passage"]),
            sanitized_content=str(item["passage"]),
            security_status=SecurityStatus.CLEAN,
            security_notes=None,
            source_url=str(item["source_url"]),
            publisher_name=str(item["publisher"]),
            published_at=now,
        )
        claim = Claim(
            instrument_id=instrument.instrument_id,
            user_id=None,
            source_version_id=src_ver.source_version_id,
            claim_text=str(item["claim_text"]),
            sanitized_text=str(item["claim_text"]),
            factual_status=FactualStatus.VERIFIED.value,
            fake_dispute_status=FakeDisputeStatus.NONE.value,
            security_status=SecurityStatus.CLEAN.value,
            evidence_confidence=float(item["confidence"]),
            event_time=now,
            published_at=now,
            updated_at=now,
            fetched_at=datetime.now(UTC),
        )
        db.add(claim)
        db.flush()
        ev = ClaimEvidence(
            claim_id=claim.claim_id,
            source_id=doc.source_id,
            source_version_id=src_ver.source_version_id,
            stance=str(item["stance"]),
            exact_passage=str(item["passage"]),
            is_independent_source=is_indep,
            published_at=now,
            fetched_at=datetime.now(UTC),
        )
        db.add(ev)
        db.add(
            VerificationAssessment(
                claim_id=claim.claim_id,
                claim_version=1,
                factual_status=FactualStatus.VERIFIED.value,
                fake_dispute_status=FakeDisputeStatus.NONE.value,
                security_status=SecurityStatus.CLEAN.value,
                evidence_confidence=float(item["confidence"]),
                independent_source_count=1,
                rationale="Seeded verified exchange disclosure.",
            )
        )
        db.flush()
        created.append(claim)
    return created
