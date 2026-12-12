import tempfile
import unittest
from guarded_draftsman import generate
from draftsman_core.approvals import payload_digest
from architectural_massing_v290 import _panelize


def fixture():
    return dict(id='SYNTHETIC',name='Synthetic merge test',revision='T1',approval_id='demo',
        levels=[dict(name='FFL',value_m=0,y_mm=0,verified=True,source='synthetic fixture')],
        walls=[dict(id='W'+e,elevation=e,width=4200,height=3200,material_code='TRAV',
        stone_thickness_mm=20,fixing_system='U_CHANNEL',substrate='TEST ONLY',preferred_panel_width_mm=1050,
        kerf_mm=0,edge_trim_mm=0,
        openings=[dict(id=e+'O1',kind='WINDOW',x=1200,y=800,width=1800,height=1400)]) for e in 'ABCD'])

def lookup(raw):
    digest=payload_digest(raw)
    return lambda _: dict(actor='SYNTHETIC TEST - NOT HUMAN APPROVAL',scope='geometry',
        digest=digest,expires_at='2099-01-01T00:00:00+00:00')

class MergeTests(unittest.TestCase):
    def test_real_engine_export(self):
        raw=fixture()
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out)
            self.assertEqual(r['status'],'CAD_GENERATED')
            self.assertFalse(r['release_ready'])
            for i in range(1,6):self.assertGreater(r['layouts'][f'SD-0{i}'],20)

    def test_reject_missing_elevation(self):
        raw=fixture();raw['walls'].pop()
        with self.assertRaises(ValueError):generate(raw,lookup(raw),'unused')

    def test_reject_tampered_approval(self):
        raw=fixture();trusted=lookup(raw);raw['walls'][0]['width']=4300
        with self.assertRaises(ValueError):generate(raw,trusted,'unused')

    def test_step_area_closure(self):
        f=dict(id='A',outline=[(0,0),(4000,0),(4000,3000),(2000,3000),(2000,2000),(0,2000)],openings=[],features=[])
        panels=_panelize(f,1300,700)['panels']
        self.assertAlmostEqual(sum(p['net_area_mm2'] for p in panels),10000000,places=1)
        for p in panels:
            x0,y0,x1,y1=p['bbox_mm']
            self.assertFalse(x0<2000 and y1>2000)

    def test_reject_nonfinite_level(self):
        raw=fixture();raw['levels'][0]['y_mm']=float('inf')
        with self.assertRaises(ValueError):generate(raw,lookup(raw),'unused')

    def test_slope_requires_clipping(self):
        with self.assertRaises(ValueError):
            _panelize(dict(id='A',outline=[(0,0),(4000,0),(4000,3000),(0,2000)],openings=[],features=[]),1300,700)

if __name__=='__main__':unittest.main()
