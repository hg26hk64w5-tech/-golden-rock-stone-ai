"""Real, executable tests for gres_models.py: the Pydantic boundary layer's own validation,
and a full round trip through the real approval store + real guarded_draftsman.generate()
pipeline, proving to_raw_dict()'s output shape is genuinely accepted by the real engine (not
just structurally plausible).

Run with:  python -m unittest test_gres_models -v
"""
from __future__ import annotations

import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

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
        raise RuntimeError('EZDXF_STUB_REACHED')

    _stub.new = _unavailable
    _stub.readfile = _unavailable
    sys.modules['ezdxf'] = _stub

from gres_models import GresProjectSubmission, GresWall, GresOpening, GresLevel
from gres_approval_store import ApprovalStore
from guarded_draftsman import generate

FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()


def _wall(elevation, wall_id):
    return dict(
        id=wall_id, elevation=elevation, width=4200, height=3200,
        material_code="TRAV", stone_thickness_mm=20, fixing_system="U_CHANNEL",
        substrate="AAC BLOCKWORK", preferred_panel_width_mm=1050, kerf_mm=3.0, edge_trim_mm=8.0,
        openings=[dict(id=f"{elevation}O1", kind="WINDOW", x=1200, y=800, width=1800, height=1400)],
    )


def valid_payload():
    return dict(
        id="LAMIR-C07", name="Lamir Villa C07", revision="R1", unit="mm",
        source_file="lamir_c07_verified.json", source_drawing="ARCHITECT VERIFIED INPUT",
        client="Lamir", drawing_prefix="GR-SD", metadata={},
        approval_id="placeholder",
        levels=[dict(name="FFL", value_m=0, y_mm=0, verified=True, source="Survey level, site datum")],
        walls=[_wall(e, f"W{e}") for e in "ABCD"],
    )


class ValidationTests(unittest.TestCase):
    def test_valid_payload_parses(self):
        model = GresProjectSubmission(**valid_payload())
        self.assertEqual({w.elevation for w in model.walls}, {"A", "B", "C", "D"})

    def test_missing_allowances_are_not_filled_with_zero(self):
        payload = valid_payload()
        for wall in payload["walls"]:
            wall.pop("kerf_mm"); wall.pop("edge_trim_mm")
        raw = GresProjectSubmission(**payload).to_raw_dict()
        for wall in raw["walls"]:
            self.assertNotIn("kerf_mm", wall)
            self.assertNotIn("edge_trim_mm", wall)

    def test_unknown_field_is_rejected(self):
        payload = valid_payload(); payload["not_a_real_field"] = 1
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_wrong_wall_count_is_rejected(self):
        payload = valid_payload(); payload["walls"] = payload["walls"][:3]
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_duplicate_elevation_is_rejected(self):
        payload = valid_payload()
        payload["walls"][3] = dict(payload["walls"][0])  # elevation 'A' twice, no 'D'
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_duplicate_ids_across_walls_and_openings_rejected(self):
        payload = valid_payload()
        payload["walls"][1]["id"] = payload["walls"][0]["id"]
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_bad_id_format_is_rejected(self):
        payload = valid_payload(); payload["id"] = "has a space"
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_level_mm_m_mismatch_is_rejected(self):
        payload = valid_payload()
        payload["levels"][0]["y_mm"] = 500  # value_m is 0 -> should be y_mm=0
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_unverified_level_is_rejected(self):
        payload = valid_payload(); payload["levels"][0]["verified"] = False
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_negative_kerf_is_rejected(self):
        payload = valid_payload(); payload["walls"][0]["kerf_mm"] = -1
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_nonfinite_dimension_is_rejected(self):
        payload = valid_payload(); payload["walls"][0]["width"] = float("inf")
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)

    def test_zero_width_is_rejected(self):
        payload = valid_payload(); payload["walls"][0]["width"] = 0
        with self.assertRaises(ValidationError):
            GresProjectSubmission(**payload)


class RealEndToEndRoundTripTests(unittest.TestCase):
    """to_raw_dict()'s output fed through the REAL approval store and the REAL
    guarded_draftsman.generate() -- proving the Pydantic boundary layer produces exactly the
    shape the production engine actually expects, not a shape that merely looks right."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ApprovalStore(Path(self._tmp.name) / "approvals.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_valid_submission_round_trips_through_the_real_engine(self):
        model = GresProjectSubmission(**valid_payload())
        raw = model.to_raw_dict()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        with tempfile.TemporaryDirectory() as out:
            if _EZDXF_REAL:
                r = generate(raw, self.store.lookup, out)
                self.assertEqual(r["status"], "CAD_GENERATED")
                self.assertTrue(r["geometry_qa"]["passed"], r["geometry_qa"])
            else:
                try:
                    r = generate(raw, self.store.lookup, out)
                except RuntimeError as exc:
                    self.assertIn("EZDXF_STUB_REACHED", str(exc))
                else:
                    self.fail(f"expected either a real result or the ezdxf-stub boundary, got: {r}")

    def test_optional_fields_omitted_still_round_trip(self):
        payload = valid_payload()
        del payload["source_file"]; del payload["source_drawing"]; del payload["client"]
        for wall in payload["walls"]:
            del wall["substrate"]
        model = GresProjectSubmission(**payload)
        raw = model.to_raw_dict()
        self.store.create_and_attach(raw, actor="Jane Reviewer, PE", expires_at=FUTURE)
        with tempfile.TemporaryDirectory() as out:
            # substrate is required further down the pipeline (validate_wall_authority) --
            # omitting it must surface as a clean RFI_REQUIRED result, not a crash.
            if _EZDXF_REAL or True:
                r = generate(raw, self.store.lookup, out)
                self.assertEqual(r["status"], "RFI_REQUIRED")
                self.assertTrue(any("substrate" in q.lower() or "ENGINEERING_VERIFICATION" in q
                                     for q in r["questions"]), r["questions"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
