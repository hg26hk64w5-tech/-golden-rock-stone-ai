"""Real, executable tests for the kerf / edge-trim joint-allowance feature added to the
panelization engine (architectural_massing_v290._panelize / build_architectural_release),
its independent QA cross-check (panel_quality.audit_panels), and the guarded_draftsman.py /
draftsman_core wiring that carries kerf_mm / edge_trim_mm from a raw submission through to
controlling geometry.

Runs fully in an environment without ezdxf installed (falls back to a stub whose functions
raise a clearly-labelled RuntimeError, so a test can assert the real DXF-write step was
actually reached -- proving every validation/panelization/QA step before it ran for real) and
exercises the complete pipeline, including real DXF write + ezdxf's own audit, wherever ezdxf
is actually installed (e.g. this project's normal Windows venv). Run with:

    python -m unittest test_joint_allowances -v
"""
import os
import sys
import types
import tempfile
import unittest

try:
    import ezdxf  # noqa: F401  (only checking availability)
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

from architectural_massing_v290 import _panelize, _panel_inset, build_architectural_release
from panel_quality import audit_panels
from test_merge_guard import fixture, lookup
from guarded_draftsman import generate


class PanelInsetUnitTests(unittest.TestCase):
    def test_zero_allowance_is_a_no_op(self):
        a = (0.0, 0.0, 1050.0, 700.0)
        self.assertEqual(_panel_inset(a, 0.0, 0.0, 4200.0, 3200.0, 0.0, 0.0), a)

    def test_boundary_cell_gets_edge_trim(self):
        a = (0.0, 0.0, 1050.0, 700.0)
        got = _panel_inset(a, 0.0, 0.0, 4200.0, 3200.0, kerf_mm=4.0, edge_trim_mm=10.0)
        self.assertEqual(got, (10.0, 10.0, 1048.0, 698.0))

    def test_interior_cell_gets_half_kerf_all_round(self):
        a = (1050.0, 700.0, 2100.0, 1400.0)
        got = _panel_inset(a, 0.0, 0.0, 4200.0, 3200.0, kerf_mm=4.0, edge_trim_mm=10.0)
        self.assertEqual(got, (1052.0, 702.0, 2098.0, 1398.0))

    def test_neighbours_end_up_exactly_kerf_apart(self):
        f = dict(id='A', outline=[(0, 0), (4200, 0), (4200, 3200), (0, 3200)], openings=[], features=[])
        model = _panelize(f, 1050, 700, kerf_mm=4.0, edge_trim_mm=10.0)
        row0 = sorted([p for p in model['panels'] if abs(p['bbox_mm'][1] - 10.0) < 1e-6],
                      key=lambda p: p['bbox_mm'][0])
        self.assertGreaterEqual(len(row0), 2)
        for left, right in zip(row0, row0[1:]):
            self.assertAlmostEqual(right['bbox_mm'][0] - left['bbox_mm'][2], 4.0, places=6)

    def test_negative_or_nonfinite_allowance_rejected(self):
        f = dict(id='A', outline=[(0, 0), (4200, 0), (4200, 3200), (0, 3200)], openings=[], features=[])
        for bad_kerf, bad_trim in [(-1.0, 0.0), (0.0, -1.0), (float('nan'), 0.0), (0.0, float('inf'))]:
            with self.assertRaises(ValueError):
                _panelize(f, 1050, 700, kerf_mm=bad_kerf, edge_trim_mm=bad_trim)

    def test_allowance_too_large_for_cell_raises_rather_than_fabricating(self):
        f = dict(id='A', outline=[(0, 0), (400, 0), (400, 300), (0, 300)], openings=[], features=[])
        with self.assertRaises(ValueError):
            _panelize(f, 1050, 700, kerf_mm=0.0, edge_trim_mm=500.0)


class BackwardCompatibilityTests(unittest.TestCase):
    """The new optional parameters must not alter any existing (zero-allowance) caller's
    output -- same fixture/assertions the vendor's own test_merge_guard.py already uses."""

    def test_existing_step_area_closure_fixture_unchanged(self):
        f = dict(id='A', outline=[(0, 0), (4000, 0), (4000, 3000), (2000, 3000), (2000, 2000), (0, 2000)],
                  openings=[], features=[])
        panels = _panelize(f, 1300, 700)['panels']
        self.assertAlmostEqual(sum(p['net_area_mm2'] for p in panels), 10000000, places=1)
        for p in panels:
            x0, y0, x1, y1 = p['bbox_mm']
            self.assertFalse(x0 < 2000 and y1 > 2000)

    def test_existing_slope_rejection_unchanged(self):
        with self.assertRaises(ValueError):
            _panelize(dict(id='A', outline=[(0, 0), (4000, 0), (4000, 3000), (0, 2000)],
                            openings=[], features=[]), 1300, 700)

    def test_default_call_signature_still_works_without_new_kwargs(self):
        f = dict(id='A', outline=[(0, 0), (4200, 0), (4200, 3200), (0, 3200)], openings=[], features=[])
        result = _panelize(f, 1050, 700)
        self.assertTrue(result['panels'])


class IndependentQATests(unittest.TestCase):
    def _walls_and_pkg(self, kerf_mm, edge_trim_mm):
        raw = fixture()
        for wall in raw['walls']:
            wall['kerf_mm'] = kerf_mm
            wall['edge_trim_mm'] = edge_trim_mm
        from draftsman_core.project_io import project_from_approved_dict
        from draftsman_core.validation import validate_project
        from draftsman_core.policy import validate_wall_authority
        project = project_from_approved_dict(raw, lookup(raw))
        self.assertFalse(validate_project(project))
        for wall in project.walls:
            self.assertFalse(validate_wall_authority(wall))
        walls = sorted(project.walls, key=lambda w: w.elevation)
        facades = [dict(id=w.elevation, name=w.id, verified=True,
                         outline=[(0, 0), (w.width.value, 0), (w.width.value, w.height.value), (0, w.height.value)],
                         openings=[dict(id=o.id, x=o.x.value, y=o.y.value, width=o.width.value, height=o.height.value,
                                        verified=True) for o in w.openings],
                         features=[]) for w in walls]
        w = walls[0]
        legacy = dict(project_name=project.name, zone_id=project.id, drawing_ref=project.drawing_prefix,
                       revision=project.revision, wall_width_mm=w.width.value, wall_height_mm=w.height.value,
                       geometry_verified=True, plan_verified=True, elevation_verified=True, section_verified=True,
                       material=dict(name=w.material_code, thickness_mm=w.stone_thickness_mm.value),
                       levels=raw['levels'], facades=facades, openings=facades[0]['openings'], interfaces=[],
                       available_slab_width_mm=w.preferred_panel_width_mm, panel_max_height_mm=w.max_panel_height_mm,
                       kerf_mm=w.kerf_mm, edge_trim_mm=w.edge_trim_mm)
        pkg = build_architectural_release(legacy, w.fixing_system)
        self.assertFalse(pkg['blockers'], pkg['blockers'])
        return walls, pkg

    def test_real_geometry_kerf_and_trim_passes_independent_audit(self):
        walls, pkg = self._walls_and_pkg(kerf_mm=3.0, edge_trim_mm=8.0)
        qa = audit_panels(pkg, walls)
        self.assertTrue(qa['passed'], qa['errors'])
        for facade in qa['facades']:
            self.assertEqual(facade['kerf_mm'], 3.0)
            self.assertEqual(facade['edge_trim_mm'], 8.0)

    def test_zero_allowance_still_passes_independent_audit(self):
        walls, pkg = self._walls_and_pkg(kerf_mm=0.0, edge_trim_mm=0.0)
        qa = audit_panels(pkg, walls)
        self.assertTrue(qa['passed'], qa['errors'])

    def test_independent_audit_catches_tampered_joint_geometry(self):
        walls, pkg = self._walls_and_pkg(kerf_mm=3.0, edge_trim_mm=8.0)
        model = pkg['facade_models'][0]
        panel = model['panelization']['panels'][0]
        x0, y0, x1, y1 = panel['bbox_mm']
        panel['bbox_mm'] = (x0, y0, x1 + 50, y1)
        panel['net_area_mm2'] = (x1 + 50 - x0) * (y1 - y0)
        qa = audit_panels(pkg, walls)
        self.assertFalse(qa['passed'])
        self.assertTrue(any('JOINT_ALLOWANCE_MISMATCH' in e or 'PANEL_OVERLAP' in e for e in qa['errors']), qa['errors'])

    def test_independent_audit_catches_missing_panel_with_allowance_active(self):
        walls, pkg = self._walls_and_pkg(kerf_mm=3.0, edge_trim_mm=8.0)
        model = pkg['facade_models'][0]
        model['panelization']['panels'].pop()
        qa = audit_panels(pkg, walls)
        self.assertFalse(qa['passed'])
        self.assertTrue(any('MISSING_PANEL_FOR_CELL' in e for e in qa['errors']), qa['errors'])


class CommonValueContractTests(unittest.TestCase):
    """guarded_draftsman.generate() must require one common kerf/trim across all 4 elevations,
    exactly as it already requires for system/material/panel limits."""

    def test_mismatched_kerf_across_walls_is_rejected(self):
        raw = fixture()
        raw['walls'][0]['kerf_mm'] = 3.0
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):
                generate(raw, lookup(raw), out)

    def test_matched_allowance_reaches_or_completes_real_generation(self):
        raw = fixture()
        for wall in raw['walls']:
            wall['kerf_mm'] = 3.0
            wall['edge_trim_mm'] = 8.0
        with tempfile.TemporaryDirectory() as out:
            if _EZDXF_REAL:
                r = generate(raw, lookup(raw), out)
                self.assertEqual(r['status'], 'CAD_GENERATED')
                self.assertTrue(r['geometry_qa']['passed'], r['geometry_qa'])
            else:
                try:
                    r = generate(raw, lookup(raw), out)
                except RuntimeError as exc:
                    self.assertIn('EZDXF_STUB_REACHED', str(exc))
                else:
                    self.fail(f'expected either a real result or the ezdxf-stub boundary, got: {r}')

    def test_missing_allowance_is_rfi_and_nothing_is_drawn(self):
        # Kerf and edge trim are never assumed to be 0: leaving either out stops generation
        # with an RFI that names the field, and no DXF is written.
        for field in ('kerf_mm', 'edge_trim_mm'):
            raw = fixture()
            for wall in raw['walls']:
                wall.pop(field)
            with tempfile.TemporaryDirectory() as out:
                r = generate(raw, lookup(raw), out)
                self.assertEqual(r['status'], 'RFI_REQUIRED')
                self.assertTrue(any(field in q for q in r['questions']), r['questions'])
                self.assertEqual(os.listdir(out), [])

    def test_explicit_zero_allowance_still_generates_as_before(self):
        raw = fixture()  # kerf_mm=0 / edge_trim_mm=0 stated explicitly: same output as the old default
        with tempfile.TemporaryDirectory() as out:
            if _EZDXF_REAL:
                r = generate(raw, lookup(raw), out)
                self.assertEqual(r['status'], 'CAD_GENERATED')
            else:
                try:
                    r = generate(raw, lookup(raw), out)
                except RuntimeError as exc:
                    self.assertIn('EZDXF_STUB_REACHED', str(exc))
                else:
                    self.fail(f'expected either a real result or the ezdxf-stub boundary, got: {r}')


class MissingAllowanceValidationTests(unittest.TestCase):
    def test_project_io_keeps_missing_allowances_missing(self):
        from draftsman_core.project_io import project_from_approved_dict
        from draftsman_core.validation import validate_project
        raw = fixture()
        for wall in raw['walls']:
            wall.pop('kerf_mm'); wall.pop('edge_trim_mm')
        project = project_from_approved_dict(raw, lookup(raw))
        self.assertTrue(all(w.kerf_mm is None and w.edge_trim_mm is None for w in project.walls))
        rfis = validate_project(project)
        self.assertEqual({r.category for r in rfis}, {'MISSING_INPUT'})
        self.assertEqual(len(rfis), 8)  # kerf + edge trim for each of the 4 walls


if __name__ == '__main__':
    unittest.main(verbosity=2)
