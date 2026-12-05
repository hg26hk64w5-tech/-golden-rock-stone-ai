"""Real, executable tests for gres_approval_store.py, run directly against the real
draftsman_core.approvals.verify_approval()/payload_digest() contract (not a re-implementation
of it) and, in the end-to-end tests, against the real guarded_draftsman.generate() pipeline.

Run with:  python -m unittest test_gres_approval_store -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
_ENGINE_DIR = _HERE / "gres_engine"
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

try:
    import ezdxf  # noqa: F401
    _EZDXF_REAL = True
except ImportError:
    _EZDXF_REAL = False
    _stub = types.ModuleType('ezdxf')

    def _unavailable(*_a, **_k):
        raise RuntimeError('EZDXF_STUB_REACHED: the real DXF-write step was reached successfully; '
                            'ezdxf itself is just not installed in this environment')

    _stub.new = _unavailable
    _stub.readfile = _unavailable
    sys.modules['ezdxf'] = _stub

from gres_approval_store import ApprovalStore, ApprovalError
from draftsman_core.approvals import verify_approval, payload_digest  # the real contract
from test_merge_guard import fixture  # the vendor's own known-good 4-elevation payload
from guarded_draftsman import generate


FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
PAST = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


class ApprovalStoreUnitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ApprovalStore(Path(self._tmp.name) / "approvals.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_create_then_verify_succeeds_against_the_real_contract(self):
        raw = fixture()
        record = self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        self.assertTrue(record["approval_id"])
        self.assertEqual(raw["approval_id"], record["approval_id"])
        actor = verify_approval(raw, self.store.lookup)
        self.assertEqual(actor, "Jane Reviewer, PE")

    def test_digest_is_computed_server_side_not_trusted_from_caller(self):
        # create_approval takes no 'digest' argument at all -- there is nothing a caller
        # could pass to influence it. Confirm the stored digest matches the real function.
        raw = fixture()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        approval_id = raw["approval_id"]
        stored = self.store.lookup(approval_id)
        self.assertEqual(stored["digest"], payload_digest(raw))

    def test_tampering_the_payload_after_approval_is_rejected(self):
        raw = fixture()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        raw["walls"][0]["width"] = 4300  # changed after approval was recorded
        with self.assertRaises(ValueError):
            verify_approval(raw, self.store.lookup)

    def test_revoked_approval_is_rejected(self):
        raw = fixture()
        record = self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        self.assertTrue(self.store.revoke_approval(record["approval_id"], revoked_by="Site Manager"))
        with self.assertRaises(ValueError):
            verify_approval(raw, self.store.lookup)

    def test_revoking_unknown_id_returns_false(self):
        self.assertFalse(self.store.revoke_approval("does-not-exist", revoked_by="Someone"))

    def test_expired_approval_is_rejected(self):
        # create_approval refuses to create an already-expired approval (tested separately
        # below); this simulates real time passing on a previously-valid one, exercising
        # verify_approval's own expiry check against data that really round-tripped through
        # the JSON file on disk.
        raw = fixture()
        record = self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        with self.store.path.open("r", encoding="utf-8") as f:
            records = json.load(f)
        records[record["approval_id"]]["expires_at"] = PAST
        with self.store.path.open("w", encoding="utf-8") as f:
            json.dump(records, f)
        with self.assertRaises(ValueError):
            verify_approval(raw, self.store.lookup)

    def test_wrong_scope_on_disk_is_rejected(self):
        raw = fixture()
        record = self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        with self.store.path.open("r", encoding="utf-8") as f:
            records = json.load(f)
        records[record["approval_id"]]["scope"] = "cosmetic"
        with self.store.path.open("w", encoding="utf-8") as f:
            json.dump(records, f)
        with self.assertRaises(ValueError):
            verify_approval(raw, self.store.lookup)

    def test_unknown_approval_id_is_rejected(self):
        raw = fixture()
        raw["approval_id"] = "never-created"
        with self.assertRaises(ValueError):
            verify_approval(raw, self.store.lookup)

    def test_missing_approval_id_is_rejected(self):
        raw = fixture()
        del raw["approval_id"]
        with self.assertRaises(ValueError):
            verify_approval(raw, self.store.lookup)

    def test_create_rejects_empty_actor(self):
        with self.assertRaises(ApprovalError):
            self.store.create_approval(fixture(), actor="   ", expires_at=FUTURE)

    def test_create_rejects_past_expiry(self):
        with self.assertRaises(ApprovalError):
            self.store.create_approval(fixture(), actor="Jane Reviewer, PE", expires_at=PAST)

    def test_create_rejects_timezone_naive_expiry(self):
        naive = (datetime.now() + timedelta(days=30)).isoformat()
        with self.assertRaises(ApprovalError):
            self.store.create_approval(fixture(), actor="Jane Reviewer, PE", expires_at=naive)

    def test_create_rejects_non_geometry_scope(self):
        with self.assertRaises(ApprovalError):
            self.store.create_approval(fixture(), actor="Jane Reviewer, PE", expires_at=FUTURE, scope="cosmetic")

    def test_two_approvals_do_not_interfere(self):
        raw_a = fixture(); raw_a["id"] = "PROJECT-A"
        raw_b = fixture(); raw_b["id"] = "PROJECT-B"
        rec_a = self.store.create_and_attach(raw_a, actor="Reviewer A", expires_at=FUTURE)
        self.store.create_and_attach(raw_b, actor="Reviewer B", expires_at=FUTURE)
        self.store.revoke_approval(rec_a["approval_id"], revoked_by="QA")
        with self.assertRaises(ValueError):
            verify_approval(raw_a, self.store.lookup)
        self.assertEqual(verify_approval(raw_b, self.store.lookup), "Reviewer B")

    def test_store_persists_across_new_instances_pointed_at_the_same_file(self):
        raw = fixture()
        record = self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        reopened = ApprovalStore(self.store.path)
        self.assertEqual(verify_approval(raw, reopened.lookup), "Jane Reviewer, PE")
        self.assertEqual(reopened.get_approval(record["approval_id"])["actor"], "Jane Reviewer, PE")

    def test_get_and_list_never_leak_the_raw_snapshot(self):
        raw = fixture()
        record = self.store.create_approval(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        self.assertNotIn("raw_snapshot", record)
        self.assertNotIn("raw_snapshot", self.store.get_approval(record["approval_id"]))
        self.assertNotIn("raw_snapshot", self.store.list_approvals()[record["approval_id"]])
        # but the real lookup() used by verify_approval still gets the full record it needs
        self.assertEqual(self.store.lookup(record["approval_id"])["digest"], payload_digest(raw))


class EndToEndWithRealGenerationTests(unittest.TestCase):
    """The store wired to the real guarded_draftsman.generate() pipeline -- no synthetic
    test-only lookup anywhere in this class."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ApprovalStore(Path(self._tmp.name) / "approvals.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_real_approval_reaches_or_completes_real_generation(self):
        raw = fixture()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        with tempfile.TemporaryDirectory() as out:
            if _EZDXF_REAL:
                r = generate(raw, self.store.lookup, out)
                self.assertEqual(r["status"], "CAD_GENERATED")
            else:
                try:
                    r = generate(raw, self.store.lookup, out)
                except RuntimeError as exc:
                    self.assertIn("EZDXF_STUB_REACHED", str(exc))
                else:
                    self.fail(f"expected either a real result or the ezdxf-stub boundary, got: {r}")

    def test_generation_without_any_approval_is_refused(self):
        raw = fixture()  # never approved
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):
                generate(raw, self.store.lookup, out)

    def test_generation_with_revoked_approval_is_refused(self):
        raw = fixture()
        record = self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        self.store.revoke_approval(record["approval_id"], revoked_by="Site Manager")
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):
                generate(raw, self.store.lookup, out)

    def test_generation_with_tampered_payload_after_approval_is_refused(self):
        raw = fixture()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        raw["walls"][0]["stone_thickness_mm"] = 30  # changed after approval was recorded
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):
                generate(raw, self.store.lookup, out)

    def test_approval_for_one_revision_does_not_cover_a_later_revision(self):
        raw = fixture()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        raw["revision"] = "T2"  # a real revision bump changes the payload -> changes the digest
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):
                generate(raw, self.store.lookup, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
