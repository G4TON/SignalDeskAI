"""Tamper-evident hash-chained audit logging and verification."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog

GENESIS_HASH = "0" * 64


def _compute_entry_hash(
    sequence_no: int,
    actor_user_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str,
    run_scope: str,
    payload_summary: dict[str, Any],
    prev_hash: str,
    created_at_iso: str,
) -> str:
    canonical = json.dumps(
        {
            "sequence_no": sequence_no,
            "actor_user_id": actor_user_id,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "run_scope": run_scope,
            "payload_summary": payload_summary,
            "prev_hash": prev_hash,
            "created_at": created_at_iso,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def record_audit_event(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str,
    actor_user_id: str | None = None,
    run_scope: str = "BASELINE",
    payload_summary: dict[str, Any] | None = None,
) -> AuditLog:
    """Append a tamper-evident entry to the hash-chained audit ledger."""
    last_entry = db.scalar(select(AuditLog).order_by(AuditLog.sequence_no.desc()).limit(1))
    seq = (last_entry.sequence_no + 1) if last_entry else 1
    prev_hash = last_entry.entry_hash if last_entry else GENESIS_HASH
    created_at = datetime.now(UTC).replace(microsecond=0)
    summary = payload_summary or {}
    entry_hash = _compute_entry_hash(
        sequence_no=seq,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        run_scope=run_scope,
        payload_summary=summary,
        prev_hash=prev_hash,
        created_at_iso=created_at.isoformat(),
    )
    entry = AuditLog(
        sequence_no=seq,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        run_scope=run_scope,
        payload_summary=summary,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=created_at,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_chain(db: Session) -> tuple[bool, int]:
    """Verify the cryptographic integrity of the full audit log chain."""
    entries = db.scalars(select(AuditLog).order_by(AuditLog.sequence_no.asc())).all()
    expected_prev = GENESIS_HASH
    for idx, entry in enumerate(entries, start=1):
        if entry.sequence_no != idx:
            return False, len(entries)
        if entry.prev_hash != expected_prev:
            return False, len(entries)
        created_utc = entry.created_at
        if created_utc.tzinfo is None:
            created_utc = created_utc.replace(tzinfo=UTC)
        recomputed = _compute_entry_hash(
            sequence_no=entry.sequence_no,
            actor_user_id=entry.actor_user_id,
            action=entry.action,
            resource_type=entry.resource_type,
            resource_id=entry.resource_id,
            run_scope=entry.run_scope,
            payload_summary=entry.payload_summary or {},
            prev_hash=entry.prev_hash,
            created_at_iso=created_utc.replace(microsecond=0).isoformat(),
        )
        if recomputed != entry.entry_hash:
            return False, len(entries)
        expected_prev = entry.entry_hash
    return True, len(entries)
