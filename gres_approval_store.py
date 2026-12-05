"""A real, persisted approval store for the GRES guarded generation path.

This is the "trusted approval service" item 5 asked for: a place where a human reviewer
records that they checked one exact project payload and approves it for CAD generation,
*before* generation is attempted -- as opposed to the synthetic test fixture's lookup
(see gres_engine/test_merge_guard.py's `lookup()`), which computes its own digest from the
very payload it is "approving" and exists only to make the bundled tests deterministic. That
pattern must never be wired into a real endpoint; this module is what replaces it.

Trust boundary, stated plainly: this store faithfully implements *binding* (an approval is
cryptographically tied to one exact payload, via draftsman_core.approvals.payload_digest, and
cannot be reused for a changed project, a different revision, after revocation, or past its
expiry -- see test_gres_approval_store.py for real, executed proof of each of those). It does
NOT implement *authentication* -- it has no concept of who a reviewer is beyond the free-text
`actor` string it is given. Who is allowed to call create_approval()/revoke_approval() is an
access-control question for the host (see gres_routes.py's interim shared-secret gate, which
is explicitly documented there as a minimum viable control, not real operator authentication).
Wiring this to real operator login/SSO before any real client project is approved through it
remains an open item -- see the delivery report.

Storage: a single JSON file, read-modify-write under a process-local lock, atomic replace on
write. That is enough for one uvicorn worker and is honest about not being enough for more:
a multi-worker/multi-process deployment needs a real database (e.g. Postgres) behind the same
lookup(approval_id) -> record contract, not this file. Swap the storage, keep the contract.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

_ENGINE_DIR = Path(__file__).resolve().parent / "gres_engine"
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

from draftsman_core.approvals import payload_digest  # noqa: E402  (see sys.path bootstrap above)

DEFAULT_STORE_PATH = Path(__file__).resolve().parent / "data" / "gres_approvals.json"

REQUIRED_SCOPE = "geometry"


class ApprovalError(ValueError):
    """Raised for problems with the approval record itself (not the generation payload)."""


class ApprovalStore:
    """File-backed approval store. One instance per process; the lock only protects against
    concurrent requests within that process (see module docstring on multi-worker limits)."""

    def __init__(self, path: os.PathLike | str = DEFAULT_STORE_PATH):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write_all({})

    # -- persistence -----------------------------------------------------
    def _read_all(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {}
        with self.path.open("r", encoding="utf-8") as f:
            content = f.read().strip()
        return json.loads(content) if content else {}

    def _write_all(self, records: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), prefix=".gres_approvals_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(records, f, indent=2, sort_keys=True)
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    # -- writes ------------------------------------------------------------
    def create_approval(self, raw: Dict[str, Any], actor: str, expires_at: str,
                         scope: str = REQUIRED_SCOPE, notes: Optional[str] = None) -> Dict[str, Any]:
        """Record a real approval for the exact payload `raw` as it stands right now. The
        digest is computed here, server-side, from the payload itself -- never accepted as a
        caller-supplied value -- so nothing downstream can be spoofed by an altered digest.

        `raw` must be the *complete* generation payload (same shape guarded_draftsman.generate
        expects), because payload_digest() covers everything in it except approval_id/
        approved_by. Any later change to the project -- a single dimension, an opening, a
        material code -- produces a different digest and this approval will no longer match it
        (verify_approval() will reject it); a fresh approval is required instead of silently
        reusing this one. That is the whole point of binding by digest rather than by id alone.

        IMPORTANT -- this does NOT modify raw['approval_id']. The approval_id is minted here
        and returned; it is deliberately excluded from payload_digest()'s own hash (so the id
        itself is just a lookup key, never part of "what was approved"). The caller is
        responsible for setting raw['approval_id'] to the returned id before calling
        guarded_draftsman.generate(raw, ...) -- generate() looks it up via
        raw.get('approval_id'), and a payload still carrying an old/placeholder id (or none)
        will correctly be treated as unapproved. create_and_attach() below does both steps at
        once and is the recommended entry point for that reason.
        """
        if not isinstance(actor, str) or not actor.strip():
            raise ApprovalError("actor is required and must identify the real reviewer")
        if scope != REQUIRED_SCOPE:
            raise ApprovalError(f"only scope={REQUIRED_SCOPE!r} approvals are issued by this store")
        try:
            expiry = datetime.fromisoformat(expires_at)
        except (TypeError, ValueError) as exc:
            raise ApprovalError("expires_at must be an ISO-8601 timestamp") from exc
        if expiry.tzinfo is None:
            raise ApprovalError("expires_at must be timezone-aware (e.g. end with 'Z' or '+00:00')")
        if expiry <= datetime.now(timezone.utc):
            raise ApprovalError("expires_at must be in the future")
        digest = payload_digest(raw)
        approval_id = uuid.uuid4().hex
        record = {
            "approval_id": approval_id,
            "actor": actor.strip(),
            "scope": scope,
            "digest": digest,
            "expires_at": expires_at,
            "revoked": False,
            "revoked_by": None,
            "revoked_at": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "project_id": raw.get("id"),
            "project_revision": raw.get("revision"),
            "notes": notes,
            # Exact payload the digest was computed over -- the audit trail of "what was
            # actually approved". Never read back into verify_approval(); the digest alone
            # governs matching, this is for humans reviewing the approval later.
            "raw_snapshot": raw,
        }
        with self._lock:
            records = self._read_all()
            records[approval_id] = record
            self._write_all(records)
        return {k: v for k, v in record.items() if k != "raw_snapshot"}

    def create_and_attach(self, raw: Dict[str, Any], actor: str, expires_at: str,
                           scope: str = REQUIRED_SCOPE, notes: Optional[str] = None) -> Dict[str, Any]:
        """Convenience wrapper: create_approval() then set raw['approval_id'] to the minted
        id in place, so `raw` is immediately ready to pass to guarded_draftsman.generate().
        Mutates and returns `raw`'s own approval_id field; returns the approval record."""
        record = self.create_approval(raw, actor, expires_at, scope, notes)
        raw["approval_id"] = record["approval_id"]
        return record

    def revoke_approval(self, approval_id: str, revoked_by: str) -> bool:
        with self._lock:
            records = self._read_all()
            record = records.get(approval_id)
            if record is None:
                return False
            record["revoked"] = True
            record["revoked_by"] = revoked_by
            record["revoked_at"] = datetime.now(timezone.utc).isoformat()
            self._write_all(records)
        return True

    # -- reads ---------------------------------------------------------
    def get_approval(self, approval_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            records = self._read_all()
        record = records.get(approval_id)
        if record is None:
            return None
        return {k: v for k, v in record.items() if k != "raw_snapshot"}

    def lookup(self, approval_id: Optional[str]) -> Optional[Dict[str, Any]]:
        """The exact `approval_lookup(approval_id) -> record | None` callable shape required
        by draftsman_core.approvals.verify_approval(). Returns the full stored record
        (verify_approval reads actor/scope/digest/expires_at/revoked from it)."""
        if not approval_id:
            return None
        with self._lock:
            records = self._read_all()
        return records.get(approval_id)

    def list_approvals(self) -> Dict[str, Any]:
        with self._lock:
            records = self._read_all()
        return {aid: {k: v for k, v in rec.items() if k != "raw_snapshot"} for aid, rec in records.items()}
