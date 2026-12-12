import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import ezdxf
from fastapi.testclient import TestClient

import gres_routes
import testing_support
from gres_approval_store import ApprovalStore
from main import app


class GresIntegrationTests(unittest.TestCase):
    def test_authorized_generation_and_dxf_audit(self):
        submission = {
            "id": "SYNTHETIC", "name": "Synthetic approval test", "revision": "T1",
            "approval_id": "placeholder",
            "levels": [{"name": "FFL", "value_m": 0, "y_mm": 0,
                        "verified": True, "source": "Synthetic fixture"}],
            "walls": [{
                "id": f"W{elevation}", "elevation": elevation,
                "width": 4200, "height": 3200, "material_code": "TRAV",
                "stone_thickness_mm": 25, "fixing_system": "U_CHANNEL",
                "substrate": "TEST ONLY", "preferred_panel_width_mm": 1050,
                "kerf_mm": 0, "edge_trim_mm": 0,
                "openings": [{"id": f"{elevation}O1", "kind": "WINDOW",
                              "x": 1200, "y": 800, "width": 1800, "height": 1400,
                              "termination": {}}],
                "installation": {},
            } for elevation in "ABCD"],
        }
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            with (patch.object(gres_routes, "_store", ApprovalStore(base / "approvals.json")),
                  patch.object(gres_routes, "OUTPUT_DIR", base / "drawings"),
                  TestClient(app) as anonymous):
                # Since 1.7.0: a signed-in reviewer approves, a signed-in engineer generates
                # (AUTH_SPEC.md) -- replacing the old shared X-GRES-Approval-Key.
                env = testing_support.AuthEnv().__enter__()
                self.addCleanup(env.__exit__, None, None, None)
                gres_routes._store, gres_routes.OUTPUT_DIR = ApprovalStore(base / "approvals.json"), base / "drawings"
                reviewer = testing_support.logged_in_client(env, "reviewer")
                client = testing_support.logged_in_client(env, "engineer")
                headers = {}
                self.assertEqual(anonymous.get("/health").status_code, 200)
                self.assertEqual(anonymous.post("/api/gres/shop-drawing", json=submission).status_code, 401)
                approved = reviewer.post("/api/gres/approvals", headers=headers, json={
                    "submission": submission, "actor": "Synthetic reviewer",
                    "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                })
                self.assertEqual(approved.status_code, 200, approved.text)
                submission["approval_id"] = approved.json()["approval_id"]
                response = client.post("/api/gres/shop-drawing", headers=headers, json=submission)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["status"], "CAD_GENERATED")
                self.assertEqual(result["coordination"]["section_rfi_count"], 16)
                self.assertIn("SECTION_DETAILS_PENDING", result["blockers"])
                self.assertFalse(result["release_ready"])
                url = result["download_url"]
                self.assertEqual(anonymous.get(url).status_code, 401)
                download = client.get(url, headers=headers)
                self.assertEqual(download.status_code, 200)
                audit = ezdxf.read(io.StringIO(download.content.decode("utf-8"))).audit()
                self.assertFalse(audit.errors)
                self.assertFalse(audit.fixes)
