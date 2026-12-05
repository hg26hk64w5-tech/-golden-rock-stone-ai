import tempfile
import unittest
from pathlib import Path
import ezdxf
from test_merge_guard import fixture,lookup
from guarded_draftsman import generate
from project_details import FIXING_FIELDS, GEOMETRY_FIELDS


def detailed_fixture():
    raw=fixture();raw['revision']='T293'
    def datum(v):return dict(value=v,unit='mm',verified=True,source='SYNTHETIC SECTION TEST ONLY')
    for i,w in enumerate(raw['walls']):
        w['stone_thickness_mm']=25
        w['installation']={k:datum(v) for k,v in zip(FIXING_FIELDS,[110,41,41,2.5,35])}
        w['installation']['secondary_frame']=False
        op=w['openings'][0]
        op['kind']='DOOR' if i==0 else 'WINDOW'
        if i==0:op['y']=0;op['height']=2200
        op['termination']={k:datum(v) for k,v in zip(GEOMETRY_FIELDS,[10,110,40,45,180])}
        op['termination'].update(sill_fall_mm=datum(3),threshold_level_mm=datum(0),
            sealant=datum('PROJECT SPEC REQUIRED'),waterproofing=datum('PROJECT SPEC REQUIRED'))
    return raw

class DetailTests(unittest.TestCase):
    def test_ready_sections_and_panel_links(self):
        raw=detailed_fixture()
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out);p=r['detail_package'];doc=ezdxf.readfile(r['dxf'])
            self.assertEqual(p['ready_detail_count'],16)
            for d in p['details']:
                self.assertIn(d['id'],doc.blocks)
                self.assertGreater(len(doc.blocks[d['id']].query('DIMENSION')),3)
                self.assertTrue(d['sources'])
                if d['side']!='THRESHOLD':self.assertTrue(d['panel_ids'])
            ids={e.dxf.text for e in doc.modelspace().query('TEXT[layer=="GR-PANEL-ID"]')}
            self.assertEqual(ids,{p['panel_id'] for p in p['panels']})
            self.assertEqual(p['panel_count'],len(ids))
            expected=sum(w['width']*w['height']-sum(o['width']*o['height'] for o in w['openings']) for w in raw['walls'])/1e6
            self.assertAlmostEqual(p['face_area_m2'],expected)
            self.assertFalse(p['fabrication_ready']);self.assertFalse(r['release_ready'])
            self.assertEqual(r['coordination']['section_rfi_count'], 0)
            self.assertNotIn('SECTION_DETAILS_PENDING', r['blockers'])
            self.assertEqual(len(doc.audit().errors),0)

    def test_missing_dimensions_never_generate_section(self):
        raw=detailed_fixture();del raw['walls'][0]['installation']['channel_gauge_mm']
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out);doc=ezdxf.readfile(r['dxf'])
            self.assertEqual(r['detail_package']['ready_detail_count'],12)
            for d in r['detail_package']['details'][:4]:
                self.assertIn('installation.channel_gauge_mm',d['missing']);self.assertNotIn(d['id'],doc.blocks)

    def test_channel_and_frame_conflicts_hold_geometry(self):
        for field,value in [('channel_gauge_mm',30),('channel_depth_mm',100),('channel_width_mm',0)]:
            raw=detailed_fixture();raw['walls'][0]['installation'][field]['value']=value
            with tempfile.TemporaryDirectory() as out:
                r=generate(raw,lookup(raw),out)
                self.assertEqual(r['detail_package']['ready_detail_count'],12)
        raw=detailed_fixture();raw['walls'][0]['openings'][0]['termination']['frame_offset_mm']['value']=170
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out)
            self.assertEqual(r['detail_package']['ready_detail_count'],12)

    def test_secondary_frame_rejected(self):
        raw=detailed_fixture();raw['walls'][0]['installation']['secondary_frame']=True
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):generate(raw,lookup(raw),out)
            self.assertFalse(list(Path(out).iterdir()))

    def test_other_system_never_drawn_as_u_channel(self):
        raw=detailed_fixture()
        for w in raw['walls']:w['fixing_system']='OMEGA'
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out)
            self.assertEqual(r['detail_package']['ready_detail_count'],0)

    def test_unverified_section_change_requires_new_approval(self):
        raw=detailed_fixture();approval=lookup(raw)
        raw['walls'][0]['installation']['channel_width_mm']['value']=50
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):generate(raw,approval,out)

    def test_side_specific_values_and_sources(self):
        raw=detailed_fixture();op=raw['walls'][0]['openings'][0]
        op['termination']['sections']={'JAMB_RIGHT':{'joint_mm':dict(value=15,unit='mm',verified=True,source='RIGHT JAMB TEST')}}
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out);a,b=r['detail_package']['details'][:2]
            self.assertEqual(a['values']['joint_mm'],10)
            self.assertEqual(b['values']['joint_mm'],15)
            self.assertEqual(b['sources']['termination.sections.JAMB_RIGHT.joint_mm'],'RIGHT JAMB TEST')

    def test_unverified_override_never_falls_back(self):
        raw=detailed_fixture();raw['walls'][0]['openings'][0]['termination']['sections']={'HEAD':{'joint_mm':{'value':8,'verified':False}}}
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out)
            self.assertEqual(r['detail_package']['ready_detail_count'],15)
            self.assertIn('termination.joint_mm',r['detail_package']['details'][2]['missing'])

    def test_sill_clashes_with_frame(self):
        raw=detailed_fixture();raw['walls'][0]['openings'][0]['termination']['sill_fall_mm']['value']=100
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out)
            self.assertIn('FRAME_SILL_CLEARANCE_CONFLICT',r['detail_package']['details'][3]['missing'])

    def test_malformed_section_maps_rejected(self):
        for bad in ([],{'JAMB':{}},{'HEAD':None}):
            raw=detailed_fixture();raw['walls'][0]['openings'][0]['termination']['sections']=bad
            with tempfile.TemporaryDirectory() as out:
                with self.assertRaises(ValueError):generate(raw,lookup(raw),out)
