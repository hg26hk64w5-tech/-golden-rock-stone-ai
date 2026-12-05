"""Approval lookup must be injected by the authenticated host, never the request."""
import hashlib
import json
from datetime import datetime, timezone


def payload_digest(raw):
    content = {k: v for k, v in raw.items() if k not in {"approval_id", "approved_by"}}
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def verify_approval(raw, lookup):
    if lookup is None:
        raise ValueError("Authenticated approval store is not connected; generation disabled")
    record = lookup(raw.get("approval_id"))
    if not record or record.get("revoked") or record.get("scope") != "geometry":
        raise ValueError("Missing, revoked or wrong-scope approval")
    if not record.get("actor") or record.get("digest") != payload_digest(raw):
        raise ValueError("Approval does not match this exact project revision and input")
    expiry = datetime.fromisoformat(record["expires_at"])
    if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
        raise ValueError("Expired or timezone-less approval")
    return record["actor"]
