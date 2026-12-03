import json
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as E
from zipfile import ZipFile
from modeltri import convert
from modeltri.spectrum import candidates, definitions, legacy_paint_code, predicted_rgb
from test_modeltri import fixture, read_3mf, NS

class FullSpectrumTest(unittest.TestCase):
    def test_exact_mix_reference_anchor(self):
        self.assertEqual(predicted_rgb((0,33,133),(252,211,0),.5),(47,141,56))
        self.assertEqual(predicted_rgb((4,5,6),(252,211,0),0),(4,5,6))

    def test_legacy_paint_boundaries(self):
        values={1:'4',2:'8',3:'0C',17:'EC',18:'0FC',32:'EFC',33:'0FFC',255:'C'+'F'*16+'C'}
        self.assertEqual({i:legacy_paint_code(i) for i in values},values)
        self.assertEqual(len({legacy_paint_code(i) for i in range(1,256)}),255)
        with self.assertRaises(ValueError): legacy_paint_code(256)

    def test_custom_rows_keep_physical_slots_and_disable_auto(self):
        p,recipes=candidates(['#FF0000','#00FF00','#FFFFFF'],[25],True)
        rows=definitions(len(p),recipes).split(';')
        self.assertTrue(rows[0].startswith('1,2,1,1,25,0,g,w,m2,'))
        self.assertTrue(any('g123,w33/33/34,m0' in r for r in rows))
        self.assertEqual(len(rows),len(recipes)+3)
        self.assertTrue(all(',0,0,50,0,' in r and ',d1,o1,' in r for r in rows[len(recipes):]))

    def test_binary_export_compacts_used_virtual_recipes(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'foo.glb'; out=Path(d)/'foo.3mf';fixture(src,gradient=True)
            palette=['#000010','#FF0033','#24FF01','#FFFFFF']
            report=convert(src,out,format='full-spectrum',palette=palette,colors=8,
                           size_mm=35,triple_mixes=True)
            self.assertEqual(list(report.physical_colors),palette)
            self.assertGreater(len(report.mixes),0)
            self.assertLessEqual(len(report.colors),8)
            with ZipFile(out) as z:
                c=json.loads(z.read('Metadata/project_settings.config'))
                self.assertEqual(c['filament_colour'],palette)
                self.assertEqual(len(c['filament_diameter']),4)
                obj=E.fromstring(z.read('3D/Objects/Modeltri_1.model'))
            states=[t.attrib['paint_color'] for t in obj.findall('.//m:triangle',NS)]
            for i,m in enumerate(report.mixes,5):
                self.assertEqual(i,m.paint_id)
                self.assertEqual(100,sum(m.weights))
                self.assertEqual(states.count(legacy_paint_code(m.paint_id)),m.triangles)
            with self.assertRaises(ValueError):
                convert(src,out,format='full-spectrum',palette=palette,colors=3)
            with self.assertRaises(ValueError):
                convert(src,out,format='full-spectrum',palette=palette+['#111111'])

if __name__=='__main__':unittest.main()
