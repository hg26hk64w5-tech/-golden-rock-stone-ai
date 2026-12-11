import copy
import tempfile
import unittest
import ezdxf
from coordination import build_register, REQUIREMENTS
from guarded_draftsman import generate
from test_merge_guard import fixture, lookup

class CoordinationTests(unittest.TestCase):
    def test_stable_ids_across_revision_and_reorder(self):
        a=fixture(); before=build_register(a)
        a['revision']='T2';a['walls'].reverse()
        self.assertEqual(before,build_register(a))

    def test_resolve_and_reopen_without_renumbering(self):
        raw=fixture();op=raw['walls'][0]['openings'][0]
        original=build_register(raw)
        op['termination']={f:dict(value=10 if f.endswith('_mm') else 'Project specification',unit='mm',verified=True,source='SD-10 Rev A') for f in REQUIREMENTS['WINDOW']}
        resolved=build_register(raw)
        self.assertEqual(resolved['open_count'],3)
        self.assertEqual([r['id'] for r in original['records']],[r['id'] for r in resolved['records']])
        op['termination']['joint_mm']['verified']=False
        self.assertEqual(build_register(raw)['open_count'],4)

    def test_invalid_values_do_not_resolve(self):
        for value in (True,float('nan'),float('inf'),-1,'10',None):
            raw=fixture();raw['walls'][0]['openings'][0]['termination']={'joint_mm':dict(value=value,unit='mm',verified=True,source='SD-10')}
            r=next(r for r in build_register(raw)['records'] if r['wall_id']=='WA')
            self.assertIn('joint_mm',r['missing'])

    def test_doors_glass_unknown_and_duplicates(self):
        raw=fixture()
        for w,k in zip(raw['walls'],['DOOR','GLASS','MATERIAL_TRANSITION','UNKNOWN']): w['openings'][0]['kind']=k
        register=build_register(raw)
        self.assertEqual(register['open_count'],4)
        self.assertTrue(any('threshold_level_mm' in r['missing'] for r in register['records']))
        raw['walls'][0]['openings']*=2
        with self.assertRaises(ValueError):build_register(raw)

    def test_all_systems_export_located_magenta_markers(self):
        for system in ('L_BRACKET','Z_BRACKET','OMEGA','U_CHANNEL'):
            raw=fixture()
            for w in raw['walls']:w['fixing_system']=system
            with tempfile.TemporaryDirectory() as out:
                r=generate(raw,lookup(raw),out)
                self.assertEqual(r['status'],'CAD_GENERATED')
                doc=ezdxf.readfile(r['dxf'])
                circles=list(doc.modelspace().query('CIRCLE[layer=="GR-RFI-MISSING"]'))
                self.assertEqual(len(circles),4)
                self.assertEqual(doc.layers.get('GR-RFI-MISSING').color,6)
                self.assertEqual(sorted(c.dxf.center.x for c in circles),[2100,8300,14500,20700])
                self.assertIn('RFI-01',doc.layouts)
                self.assertFalse(r['release_ready'])

    def test_opening_annotation_disappears_but_section_holds_are_reported(self):
        raw=fixture()
        for wall in raw['walls']:
            wall['openings'][0]['termination']={f:dict(value=10 if f.endswith('_mm') else 'Approved spec',unit='mm',verified=True,source='SD-10') for f in REQUIREMENTS['WINDOW']}
        with tempfile.TemporaryDirectory() as out:
            r=generate(raw,lookup(raw),out)
            doc=ezdxf.readfile(r['dxf'])
            self.assertEqual(len(doc.modelspace().query('CIRCLE[layer=="GR-RFI-MISSING"]')),0)
            self.assertNotIn('INTERFACE_DATA_MISSING',r['blockers'])
            self.assertIn('SECTION_DETAILS_PENDING',r['blockers'])
            self.assertEqual(r['coordination']['section_rfi_count'],16)
            self.assertTrue(all(len(row['section_rfis']) == 4
                                for row in r['coordination']['records']))
            self.assertFalse(r['release_ready'])

    def test_new_data_requires_matching_approval(self):
        raw=fixture();approval=lookup(raw)
        raw['walls'][0]['openings'][0]['termination']={'joint_mm':{'value':10}}
        with self.assertRaises(ValueError):generate(raw,approval,'unused')

    def test_invalid_kind_returns_rejection_instead_of_crash(self):
        from operator_messages import run_for_operator
        for value in (None, True, 42, [], {}, 'BAD\\P', 'X'*161):
            raw=fixture();raw['walls'][0]['openings'][0]['kind']=value
            with tempfile.TemporaryDirectory() as out:
                result=run_for_operator(raw,lookup(raw),out)
                self.assertEqual(result['status'],'INPUT_REJECTED')
                from pathlib import Path
                self.assertFalse(list(Path(out).iterdir()))

    def test_schedule_paginates_without_losing_records(self):
        from coordination import annotate
        raw=fixture();register=build_register(raw)
        register['records']=[dict(register['records'][0],id=f'RFI-{i:012d}',wall_id='W'*160,opening_id='O'*160) for i in range(25)]
        doc=ezdxf.new();annotate(doc,register)
        # 11 records (2 MTEXT each) per A3 page, leaving the bottom-right title block clear
        counts=[len(doc.layouts.get(f'RFI-{i:02d}').query('MTEXT')) for i in range(1,4)]
        self.assertEqual(counts,[22,22,6])
        self.assertEqual(sum(counts)//2,25)  # no record lost
        self.assertEqual(len(doc.modelspace().query('CIRCLE')),25)
        for i in range(1,4):
            self.assertTrue(all(e.dxf.width==380 for e in doc.layouts.get(f'RFI-{i:02d}').query('MTEXT')))

    def test_source_and_unit_required_for_resolution(self):
        for update in ({'source':''},{'source':None},{'unit':'cm'},{'verified':False}):
            raw=fixture();datum=dict(value=10,unit='mm',source='SD-10',verified=True);datum.update(update)
            raw['walls'][0]['openings'][0]['termination']={'joint_mm':datum}
            row=next(r for r in build_register(raw)['records'] if r['wall_id']=='WA')
            self.assertIn('joint_mm',row['missing'])
