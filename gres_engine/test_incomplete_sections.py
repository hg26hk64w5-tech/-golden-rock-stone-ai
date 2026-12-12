import unittest

from coordination import REQUIREMENTS, add_section_rfis, build_register
from project_details import FIXING_FIELDS, GEOMETRY_FIELDS, compile_package


class IncompleteSectionTests(unittest.TestCase):
    def test_section_rfis_are_linked_to_their_opening_and_clear_after_correction(self):
        def datum(value):
            return dict(value=value, unit="mm", verified=True, source="Synthetic fixture")

        shared = {
            field: datum(10 if field.endswith("_mm") else "Project specification")
            for field in REQUIREMENTS["WINDOW"]
        }
        raw = dict(id="P1", walls=[
            dict(
                id=wall_id, elevation=elevation, width=4000, fixing_system="U_CHANNEL",
                openings=[dict(id="O1", kind="WINDOW", x=1000, y=0,
                               width=800, height=1200, termination=shared)],
            )
            for wall_id, elevation in (("WA", "A"), ("WB", "B"))
        ])
        pending = dict(
            id="D-LEFT", wall_id="WA", opening_id="O1", side="JAMB_LEFT",
            status="RFI_REQUIRED", missing=["termination.return_depth_mm"],
        )
        ready = dict(pending, id="D-OTHER", wall_id="WB",
                     status="COORDINATION_DRAFT", missing=[])
        register = build_register(raw)
        add_section_rfis(register, {"details": [pending, ready]})
        rows = {row["wall_id"]: row for row in register["records"]}
        self.assertEqual(register["open_count"], 0)
        self.assertEqual(register["section_rfi_count"], 1)
        self.assertEqual(rows["WA"]["section_rfis"], [
            dict(detail_id="D-LEFT", side="JAMB_LEFT",
                 missing=["termination.return_depth_mm"]),
        ])
        self.assertEqual(rows["WB"]["section_rfis"], [])

        corrected = dict(pending, status="COORDINATION_DRAFT", missing=[])
        ids = [row["id"] for row in register["records"]]
        add_section_rfis(register, {"details": [corrected, ready]})
        self.assertEqual(register["section_rfi_count"], 0)
        self.assertEqual(rows["WA"]["section_rfis"], [])
        self.assertEqual(ids, [row["id"] for row in register["records"]])

    def test_missing_or_unverified_return_depth_withholds_bottom_sections(self):
        def datum(value):
            return dict(value=value, unit="mm", verified=True, source="Synthetic fixture")

        for kind, bottom in (("WINDOW", "SILL"), ("DOOR", "THRESHOLD")):
            for override in (False, True):
                with self.subTest(kind=kind, override=override):
                    termination = {
                        field: datum(value)
                        for field, value in zip(GEOMETRY_FIELDS, (10, 110, 40, 45, 180))
                    }
                    termination.update(
                        sill_fall_mm=datum(3), threshold_level_mm=datum(0),
                        sealant=datum("Sealant specification"),
                        waterproofing=datum("Waterproofing specification"),
                    )
                    if override:
                        termination["sections"] = {
                            bottom: {"return_depth_mm": dict(datum(180), verified=False)}
                        }
                    else:
                        del termination["return_depth_mm"]
                    wall = dict(
                        id="WA", elevation="A", width=4000, stone_thickness_mm=25,
                        kerf_mm=0, edge_trim_mm=0,
                        fixing_system="U_CHANNEL",
                        installation={
                            field: datum(value)
                            for field, value in zip(FIXING_FIELDS, (110, 41, 41, 2.5, 35))
                        },
                        openings=[dict(
                            id="O1", kind=kind, x=1000, y=0, width=800, height=1200,
                            termination=termination,
                        )],
                    )
                    models = dict(facade_models=[
                        dict(facade=dict(id="A"), panelization=dict(panels=[]))
                    ])
                    raw = dict(id="P1", walls=[wall])
                    result = compile_package(raw, models)
                    detail = result["details"][-1]
                    self.assertEqual(detail["side"], bottom)
                    self.assertEqual(detail["status"], "RFI_REQUIRED")
                    self.assertIn("termination.return_depth_mm", detail["missing"])
                    self.assertEqual(result["ready_detail_count"], 3 if override else 0)
                    self.assertFalse(result["fabrication_ready"])
                    register = build_register(raw)
                    add_section_rfis(register, result)
                    self.assertEqual(register["section_rfi_count"], 1 if override else 4)
                    self.assertIn(detail["id"], {
                        rfi["detail_id"] for rfi in register["records"][0]["section_rfis"]
                    })
