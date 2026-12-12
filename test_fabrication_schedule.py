import copy
import io
import unittest
from datetime import datetime, timedelta, timezone

from openpyxl import load_workbook

import testing_support
from cladding import PlanRequest, plan
from fabrication_schedule import (BANNER, PLANNER_EDGE, RFI, SHEETS, FixingSpecs, assign_marks, compact_ids, expand_ids,
                                  schedule_from_gres, schedule_from_plan, workbook_bytes)
from cut_tickets import FINISH_RFI, NO_DETAIL  # gres_engine/ (put on sys.path by fabrication_schedule)
from profile_cutting import ProfileCuttingRequest

# A complete U-channel wall (same as test_cladding.BASE): 3200 x 2100 on a 2500 x 1400 slab.
BASE = {'system': 'U', 'u_channel_count': 3, 'width_mm': 3200, 'height_mm': 2100, 'dimensions_verified': True,
        'material': {'name': 'Travertine', 'slabs': [{'width_mm': 2500, 'height_mm': 1400}], 'thickness_mm': 20,
                     'kerf_mm': 3, 'edge_trim_mm': 10},
        'connection': {'support_face_from_wall_mm': 110},
        'survey': {'datum': 'Grid A, positive outward', 'wall_offsets_mm': [-10, 0, 8],
                   'cavity_reference': 'waterproofing_face', 'bracket_projection_mm': 100,
                   'projection_approved': True, 'adjustment_capacity_mm': 18}}


def rows(ws, first=4):
    return [r for r in ws.iter_rows(min_row=first, values_only=True) if any(v is not None for v in r)]


def table(ws):
    return {r[0]: r[1] for r in rows(ws)}


def workbook(schedule):
    return load_workbook(io.BytesIO(workbook_bytes(schedule)))


class PlanScheduleTests(unittest.TestCase):
    def setUp(self):
        self.request = PlanRequest(**copy.deepcopy(BASE))
        self.result = plan(self.request)
        self.panels = self.result['cutting_list']['items']
        self.assertTrue(self.panels)
        self.wb = workbook(schedule_from_plan(self.request, self.result))

    def test_sheets_and_not_for_ordering_banner(self):
        self.assertEqual(self.wb.sheetnames, list(SHEETS) + ['CT ST-01'])
        for name in self.wb.sheetnames:
            self.assertIn(BANNER, self.wb[name]['A1'].value, name)
            self.assertIn('NOT FOR ORDERING', self.wb[name]['A1'].value)
        self.assertIn('NOT FOR CUTTING', self.wb['CT ST-01']['A1'].value)

    def test_stones_by_mark_match_cutting_list(self):
        marks = rows(self.wb['Stones by mark'])
        total = marks[-1]
        self.assertEqual(total[0], 'TOTAL')
        self.assertEqual(total[6], len(self.panels))
        self.assertAlmostEqual(total[7], self.result['quantity_takeoff']['stone_net_m2'], places=3)
        mark = marks[0]  # equalized grid: one size, one mark
        p = self.panels[0]
        self.assertEqual(mark[:5], ('ST-01', 'Travertine', p['thickness_mm'], round(p['width_mm'], 1),
                                    round(p['height_mm'], 1)))
        self.assertEqual(mark[5], RFI)  # edge work is not produced by the planner: never assumed
        self.assertEqual(expand_ids(mark[8]), [x['id'] for x in self.panels])
        listed = rows(self.wb['Stone list'])
        self.assertEqual([r[0] for r in listed], [x['id'] for x in self.panels])
        self.assertTrue(all(r[2] == 'ST-01' for r in listed))

    def test_slabs_to_order_from_slab_plan(self):
        t = table(self.wb['Slabs to order'])
        sp = self.result['slab_plan']
        self.assertEqual(t['Slabs required'], sp['slabs_required'])
        self.assertEqual(t['Slab area to order m2'], sp['stone_order_m2'])
        self.assertEqual(t['Waste m2'], sp['waste_m2'])
        self.assertEqual(t['Saw kerf mm'], 3)
        self.assertEqual(t['Edge trim mm'], 10)
        self.assertEqual(table(self.wb['Summary'])['Slabs to order'], sp['slabs_required'])

    def test_fixings_use_inputs_and_never_a_fixed_channel_length(self):
        f = {r[0]: r for r in rows(self.wb['Fixings'])}
        self.assertEqual(f['U-Channel pieces'][1], 3)
        self.assertEqual(f['Large brackets 100x100'][1], 12)
        self.assertEqual(f['Small reverse brackets 50x100'][1], 12)
        self.assertEqual(f['Fischer anchors + epoxy injection'][1], 96)
        # The planner multiplies by a fixed 2.8 m piece; the ordering sheet must not.
        self.assertEqual(self.result['quantity_takeoff']['bracket_count']['u_channel_length_m'], 8.4)
        self.assertEqual(f['U-Channel length to order'][1], RFI)
        self.assertIn('u_channel_length', [r[1] for r in rows(self.wb['RFIs'])])
        self.assertEqual(f['Stone fixings'][1], RFI)

    def test_stone_fixings_counted_when_given(self):
        request = PlanRequest(**{**copy.deepcopy(BASE), 'stone_fixings_per_piece': 4, 'stone_fixing_type': 'U_channel'})
        result = plan(request)
        f = {r[0]: r for r in rows(workbook(schedule_from_plan(request, result))['Fixings'])}
        self.assertEqual(f['Stone fixing: U_channel'][1], 4 * len(result['cutting_list']['items']))

    def test_planner_rfis_are_carried(self):
        listed = rows(self.wb['RFIs'])
        planner = [r for r in listed if r[3] == 'wall planner']
        self.assertEqual([r[0] for r in planner], [r['id'] for r in self.result['rfis']])

    def test_empty_plan_gives_rfis_not_values(self):
        request = PlanRequest()
        wb = workbook(schedule_from_plan(request, plan(request)))
        self.assertEqual(rows(wb['Stones by mark']), [])
        self.assertEqual(rows(wb['Stone list']), [])
        self.assertEqual(table(wb['Slabs to order'])['Slabs required'], RFI)
        self.assertEqual(table(wb['Summary'])['Slabs to order'], RFI)
        fields = [r[1] for r in rows(wb['RFIs'])]
        self.assertIn('slab_plan', fields)
        self.assertIn('material', fields)


class MarkTests(unittest.TestCase):
    def stone(self, pid, w, h, edges=(), t=20, mat='TRAV'):
        return dict(panel_id=pid, material=mat, thickness_mm=t, width_mm=w, height_mm=h,
                    area_m2=w * h / 1e6, edge_work=list(edges))

    def test_most_frequent_first_and_float_noise_kept_together(self):
        stones = [self.stone('A', 600, 700), self.stone('B', 900, 700), self.stone('C', 900.04, 700),
                  self.stone('D', 900, 700, ['HEAD'])]
        marks = assign_marks(stones)
        self.assertEqual([(m['mark'], m['quantity']) for m in marks], [('ST-01', 2), ('ST-02', 1), ('ST-03', 1)])
        self.assertEqual(marks[0]['panel_ids'], ['B', 'C'])
        self.assertEqual({s['panel_id']: s['mark'] for s in stones}, {'B': 'ST-01', 'C': 'ST-01', 'D': 'ST-02', 'A': 'ST-03'})  # ties: larger face first


def gres_package():
    """Shape of project_details.compile_package output (two panels, one window head detail)."""
    head = dict(id='D-HEAD1', wall_id='WA', opening_id='AO1', side='HEAD', opening_kind='WINDOW',
                missing=['termination.sealant'],
                status='RFI_REQUIRED', panel_ids=['A-P1'])
    panels = [dict(panel_id='A-P1', wall_id='WA', material='TRAV', width_mm=1050, height_mm=600, thickness_mm=25,
                   quantity=1, area_m2=0.63, detail_ids=['D-HEAD1'], edge_work=['HEAD'], mark='ST-02'),
              dict(panel_id='A-P2', wall_id='WA', material='TRAV', width_mm=1050, height_mm=700, thickness_mm=25,
                   quantity=1, area_m2=0.735, detail_ids=[], edge_work=[], mark='ST-01')]
    types = [dict(mark='ST-01', material='TRAV', thickness_mm=25, width_mm=1050, height_mm=700, edge_work=[],
                  quantity=1, area_m2=0.735, panel_ids=['A-P2']),
             dict(mark='ST-02', material='TRAV', thickness_mm=25, width_mm=1050, height_mm=600, edge_work=['HEAD'],
                  quantity=1, area_m2=0.63, panel_ids=['A-P1'])]
    return dict(details=[head], panels=panels, stone_types=types, panel_count=2)


class GresScheduleTests(unittest.TestCase):
    def test_engine_marks_and_open_items(self):
        wb = workbook(schedule_from_gres(gres_package(), project='Villa', revision='R1'))
        marks = rows(wb['Stones by mark'])
        self.assertEqual([(m[0], m[5], m[6]) for m in marks[:-1]], [('ST-01', 'FACE ONLY', 1), ('ST-02', 'HEAD', 1)])
        self.assertEqual({r[0]: r[2] for r in rows(wb['Stone list'])}, {'A-P1': 'ST-02', 'A-P2': 'ST-01'})
        self.assertEqual(table(wb['Slabs to order'])['Slabs required'], RFI)
        self.assertEqual(rows(wb['Fixings'])[0][1], RFI)
        rfis = rows(wb['RFIs'])
        self.assertIn(('D-HEAD1', 'termination.sealant'), [(r[0], r[1]) for r in rfis])
        self.assertEqual(table(wb['Summary'])['Revision'], 'R1')

    def test_cut_ticket_puts_the_head_on_the_bottom_edge(self):
        wb = workbook(schedule_from_gres(gres_package(), project='Villa', revision='R1'))
        ws = wb['CT ST-02']
        info = table(ws)
        self.assertEqual((info['Surface finish'], info['Width mm'], info['Height mm'], info['Quantity']),
                         (FINISH_RFI, 1050, 600, 1))
        edges = [r for r in rows(ws) if r[0] == '1 / x1'][0]
        top, bottom, left, right = edges[1:5]
        self.assertEqual(bottom, 'WINDOW HEAD (RFI)')
        self.assertEqual((top, left, right), (NO_DETAIL, NO_DETAIL, NO_DETAIL))
        self.assertIn('Surface finish is not in the input.', [r[1] for r in rows(ws)])


class PanelIdRangeTests(unittest.TestCase):
    """Stones by mark lists panel IDs as ranges (A-P021~A-P024), as HS Toolbox's stone list does,
    instead of a wall of single IDs. Every ID stays recoverable: expand_ids gives them all back."""

    def test_consecutive_runs_become_one_range(self):
        ids = ['A-P021', 'A-P022', 'A-P025', 'A-P026', 'A-P027', 'A-P028', 'A-P031', 'B-P001', 'B-P002', 'B-P003']
        self.assertEqual(compact_ids(ids), 'A-P021~A-P022, A-P025~A-P028, A-P031, B-P001~B-P003')
        self.assertEqual(expand_ids(compact_ids(ids)), ids)

    def test_order_is_natural_and_odd_ids_are_kept_whole(self):
        ids = ['P10', 'P9', 'P8', 'WALL-X', 'P1-2', 'P1-1', 'P1-3']
        self.assertEqual(compact_ids(ids), 'P1-1~P1-3, P8~P10, WALL-X')
        self.assertEqual(sorted(expand_ids(compact_ids(ids))), sorted(ids))

    def test_zero_padding_must_match_to_join_a_range(self):
        self.assertEqual(compact_ids(['A9', 'A10', 'A11']), 'A9~A11')
        self.assertEqual(compact_ids(['A-P009', 'A-P010', 'A-P011']), 'A-P009~A-P011')
        self.assertEqual(compact_ids(['A-P9', 'A-P010', 'A-P011']), 'A-P9, A-P010~A-P011')
        self.assertEqual(compact_ids([]), '')

    def test_villa_mark_cell_is_short(self):
        ids = [f'{w}-P{n:03d}' for w in 'ABCD' for n in (21, 22, 25, 26, 27, 28, 31, 32)]
        cell = compact_ids(ids)
        self.assertEqual(cell.count(', ') + 1, 12)  # 32 IDs in 12 entries
        self.assertEqual(sorted(expand_ids(cell)), sorted(ids))


class EdgeWorkSheetTests(unittest.TestCase):
    """Linear metres of each kind of edge work, as HS Toolbox totals processing in metres.
    Lengths come from the stone's own face size; an edge with no confirmed finish is listed as RFI."""

    def sheet(self, schedule):
        return {r[0]: r for r in rows(workbook(schedule)['Edge work'])}

    def test_gres_edges_measured_per_kind_with_rfi_kept(self):
        t = self.sheet(schedule_from_gres(gres_package(), project='Villa', revision='R1'))
        # ST-01 1050 x 700 has no details (4 edges); ST-02 1050 x 600 has a window head on its bottom edge.
        self.assertEqual(t[NO_DETAIL][1:4], (7, 5.75, RFI))
        self.assertEqual(t['WINDOW HEAD (RFI)'][1:4], (1, 1.05, RFI))
        self.assertEqual(t['WINDOW HEAD (RFI)'][4], 'ST-02')
        self.assertEqual(t['TOTAL'][1:3], (8, 6.8))

    def test_confirmed_detail_is_not_flagged(self):
        package = gres_package()
        package['details'][0]['missing'] = []
        t = self.sheet(schedule_from_gres(package, project='Villa', revision='R1'))
        self.assertEqual(t['WINDOW HEAD'][1:4], (1, 1.05, 'From details'))

    def test_planner_edges_are_all_rfi(self):
        request = PlanRequest(**copy.deepcopy(BASE))
        result = plan(request)
        t = self.sheet(schedule_from_plan(request, result))
        perimeter = sum(2 * (p['width_mm'] + p['height_mm']) for p in result['cutting_list']['items']) / 1000
        self.assertEqual(t[PLANNER_EDGE][1], 4 * len(result['cutting_list']['items']))
        self.assertAlmostEqual(t[PLANNER_EDGE][2], perimeter, places=3)
        self.assertEqual(t[PLANNER_EDGE][3], RFI)

    def test_no_stones_no_rows(self):
        request = PlanRequest()
        self.assertEqual(rows(workbook(schedule_from_plan(request, plan(request)))['Edge work']), [])


class FixingSpecTests(unittest.TestCase):
    """Each fixing row carries its size / spec, as faCADes lists bracket, anchor and screw sizes.
    A spec the input does not give is RFI, never a typical size."""

    def setUp(self):
        self.request = PlanRequest(**{**copy.deepcopy(BASE), 'stone_fixings_per_piece': 4, 'stone_fixing_type': 'U_channel'})
        self.result = plan(self.request)

    def fixings(self, specs=None):
        wb = workbook(schedule_from_plan(self.request, self.result, fixing_specs=specs))
        self.assertEqual(rows(wb['Fixings'], first=3)[0][3], 'Size / spec')
        return {r[0]: r for r in rows(wb['Fixings'])}, rows(wb['RFIs'])

    def test_missing_specs_are_rfi(self):
        f, rfis = self.fixings()
        for item in ('Stone fixing: U_channel', 'U-Channel pieces', 'Large brackets 100x100',
                     'Small reverse brackets 50x100', 'Fischer anchors + epoxy injection'):
            self.assertEqual(f[item][3], RFI, item)
        self.assertEqual(f['U-Channel pieces'][1], 3)  # quantities stay in column 2
        msg = [r for r in rfis if r[1] == 'fixing_specs'][0][2]
        self.assertIn('anchors', msg)

    def test_given_specs_are_written(self):
        specs = FixingSpecs(anchor='Fischer FIS V M10 x 130', u_channel='Al U 40x40x3',
                            large_bracket='SS 100x100x5', small_bracket='SS 50x100x4', stone_fixing='M6 SS bolt')
        f, rfis = self.fixings(specs)
        self.assertEqual(f['Fischer anchors + epoxy injection'][3], 'Fischer FIS V M10 x 130')
        self.assertEqual(f['U-Channel pieces'][3], 'Al U 40x40x3')
        self.assertEqual(f['Stone fixing: U_channel'][3], 'M6 SS bolt')
        self.assertNotIn('fixing_specs', [r[1] for r in rfis])

    def test_partial_specs_name_only_what_is_missing(self):
        f, rfis = self.fixings(FixingSpecs(anchor='Fischer FIS V M10 x 130'))
        msg = [r for r in rfis if r[1] == 'fixing_specs'][0][2]
        self.assertNotIn('anchors', msg)
        self.assertIn('large brackets', msg)

    def test_gres_fixings_spec_is_rfi(self):
        wb = workbook(schedule_from_gres(gres_package(), project='Villa', revision='R1'))
        self.assertEqual(rows(wb['Fixings'])[0][3], RFI)

    def test_spec_is_not_free_text_without_limits(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            FixingSpecs(anchor='x' * 81)
        with self.assertRaises(ValidationError):
            FixingSpecs(rivet='M4')


CUTS = {'pieces': [{'id': f'CH-{i}', 'profile': 'U-channel', 'length_mm': L}
                   for i, L in enumerate([2350, 2350, 1600, 1100, 640], 1)],
        'stock': [{'profile': 'U-channel', 'lengths_mm': [3000, 6000]}], 'kerf_mm': 3}


class ProfileCutsSheetTests(unittest.TestCase):
    def setUp(self):
        self.request = PlanRequest(**copy.deepcopy(BASE))
        self.result = plan(self.request)

    def test_cut_list_given_gives_bars_and_fixings_rows(self):
        cuts = ProfileCuttingRequest(**CUTS)
        wb = workbook(schedule_from_plan(self.request, self.result, profile_cuts=cuts))
        ws = wb['Profile cuts']
        self.assertIn(BANNER, ws['A1'].value)
        bars = [r for r in rows(ws) if r[0] == 'U-channel' and isinstance(r[1], int) and isinstance(r[3], str)]
        cut_ids = sorted(i for r in bars for i in r[3].split(', '))
        self.assertEqual(cut_ids, [f'CH-{i}' for i in range(1, 6)])
        bought = {r[0]: r for r in rows(wb['Fixings'])}
        bar_rows = [k for k in bought if k.startswith('U-channel bars')]
        self.assertTrue(bar_rows)
        self.assertEqual(sum(bought[k][1] for k in bar_rows), len(bars))
        # The planner's fixed 2.8 m rule is still not used for ordering.
        self.assertEqual(bought['U-Channel length to order'][1], RFI)

    def test_missing_stock_length_carries_an_rfi(self):
        cuts = ProfileCuttingRequest(**{**CUTS, 'stock': []})
        wb = workbook(schedule_from_plan(self.request, self.result, profile_cuts=cuts))
        rfi_rows = [r for r in rows(wb['RFIs']) if r[3] == 'profile cutting']
        self.assertEqual([r[1] for r in rfi_rows], ['stock_length:U-channel'])
        self.assertIn(RFI, [r[1] for r in rows(wb['Profile cuts'])])

    def test_no_cut_list_says_so(self):
        wb = workbook(schedule_from_plan(self.request, self.result))
        self.assertIn('No profile cut list', ' '.join(str(v) for r in rows(wb['Profile cuts']) for v in r if v))


class PlanTicketTests(unittest.TestCase):
    def test_planner_tickets_never_invent_edge_work(self):
        request = PlanRequest(**copy.deepcopy(BASE))
        schedule = schedule_from_plan(request, plan(request), finish='HONED')
        (t,) = schedule['tickets']
        self.assertEqual(t['finish'], 'HONED')
        self.assertEqual(t['quantity'], len(plan(request)['cutting_list']['items']))
        self.assertEqual(set(x for w in t['variants'][0]['edges'].values() for x in w), {PLANNER_EDGE})
        self.assertNotIn('surface_finish', [r['field'] for r in schedule['rfis']])
        self.assertIn('surface_finish', [r['field'] for r in schedule_from_plan(request, plan(request))['rfis']])


class ExportRouteTests(unittest.TestCase):
    def setUp(self):
        self.env = testing_support.AuthEnv().__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)

    def test_plan_export_requires_login_and_returns_workbook(self):
        from fastapi.testclient import TestClient
        self.assertEqual(TestClient(self.env.main.app).post('/api/cladding/export-xlsx', json={'plan': BASE}).status_code, 401)
        client = testing_support.logged_in_client(self.env)
        r = client.post('/api/cladding/export-xlsx', json={'plan': BASE})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.headers['content-type'].startswith('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))
        self.assertIn('PRELIMINARY', r.headers['content-disposition'])
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames[:len(SHEETS)], list(SHEETS))
        self.assertEqual(table(wb['CT ST-01'])['Surface finish'], FINISH_RFI)
        self.assertEqual(client.post('/api/cladding/export-xlsx', json={'plan': BASE, 'extra': 1}).status_code, 422)
        honed = client.post('/api/cladding/export-xlsx', json={'plan': BASE, 'surface_finish': 'HONED'})
        self.assertEqual(table(load_workbook(io.BytesIO(honed.content))['CT ST-01'])['Surface finish'], 'HONED')
        cut = client.post('/api/cladding/export-xlsx', json={'plan': BASE, 'profile_cutting': CUTS})
        self.assertEqual(cut.status_code, 200, cut.text)
        self.assertTrue(any(str(k).startswith('U-channel bars')
                            for k in table(load_workbook(io.BytesIO(cut.content))['Fixings'])))
        bad = client.post('/api/cladding/export-xlsx', json={'plan': BASE, 'profile_cutting': {**CUTS, 'kerf_mm': -1}})
        self.assertEqual(bad.status_code, 422)
        spec = client.post('/api/cladding/export-xlsx', json={'plan': BASE, 'fixing_specs': {'anchor': 'M10 x 130'}})
        self.assertEqual(spec.status_code, 200, spec.text)
        f = {r[0]: r for r in rows(load_workbook(io.BytesIO(spec.content))['Fixings'])}
        self.assertEqual(f['Fischer anchors + epoxy injection'][3], 'M10 x 130')

    def test_gres_generation_writes_schedules_next_to_dxf(self):
        reviewer = testing_support.logged_in_client(self.env, 'reviewer')
        client = testing_support.logged_in_client(self.env, 'engineer')
        submission = testing_support.gres_submission('XLSX-TEST', 'R1')
        approved = reviewer.post('/api/gres/approvals', json={
            'submission': submission, 'actor': 'Synthetic reviewer',
            'expires_at': (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()})
        self.assertEqual(approved.status_code, 200, approved.text)
        submission['approval_id'] = approved.json()['approval_id']
        result = client.post('/api/gres/shop-drawing', json=submission).json()
        self.assertEqual(result['status'], 'CAD_GENERATED')
        url = result['schedule_download_url']
        self.assertEqual(url, '/api/gres/shop-drawing/XLSX-TEST/R1/xlsx')
        r = client.get(url)
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        package = result['detail_package']
        self.assertEqual(len(rows(wb['Stone list'])), package['panel_count'])
        self.assertEqual([m[0] for m in rows(wb['Stones by mark'])[:-1]], [t['mark'] for t in package['stone_types']])
        self.assertEqual([n for n in wb.sheetnames if n.startswith('CT ')],
                         ['CT ' + t['mark'] for t in package['stone_types']])
        self.assertEqual(client.get('/api/gres/shop-drawing/NOPE/R1/xlsx').status_code, 404)


if __name__ == '__main__':
    unittest.main()
