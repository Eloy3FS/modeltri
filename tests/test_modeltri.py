import base64
from collections import Counter
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as E
from zipfile import ZipFile
import numpy as np
from PIL import Image
from modeltri import convert
from modeltri.colors import choose
from modeltri.refine import PATTERNS
from modeltri.writer import paint_code

NS={'m':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}

def fixture(path, *, gradient=False, data_uri=False, mirrored=False, color_blocks=0):
    """Closed textured tetrahedron, or separate 32-color tetrahedra."""
    b=bytearray(); views=[]; acs=[]
    def add(data):
        b.extend(b'\0'*(-len(b)%4)); o=len(b); b.extend(data)
        views.append({'buffer':0,'byteOffset':o,'byteLength':len(data)})
        return len(views)-1
    def ac(data, kind, n, dtype):
        acs.append({'bufferView':add(data),'componentType':dtype,'count':n,'type':kind})
        return len(acs)-1
    pos=ac(struct.pack('<12f',0,0,0, .04,0,0, 0,.03,0, 0,0,.02),'VEC3',4,5126)
    uv=ac(struct.pack('<8f',.02,.02, .98,.02, .5,.98, .5,.45),'VEC2',4,5126)
    faces=ac(struct.pack('<12H',0,2,1, 0,1,3, 0,3,2, 1,2,3),'SCALAR',12,5123)
    png=io.BytesIO()
    if gradient:
        y,x=np.indices((64,64))
        pixels=np.stack((x*4,y*4,(x+y)*2),axis=-1).astype(np.uint8)
    else:
        pixels=np.zeros((8,8,3),np.uint8);pixels[:,:4]=(255,0,0);pixels[:,4:]=(0,0,255)
    Image.fromarray(pixels).save(png,format='PNG')
    image=({'uri':'data:image/png;base64,'+base64.b64encode(png.getvalue()).decode()} if data_uri else
           {'bufferView':add(png.getvalue()),'mimeType':'image/png'})
    nodes=[{'mesh':0, 'scale':[-1,1,1] if mirrored else [1,1,1]}]
    mats=[{'pbrMetallicRoughness':{'baseColorTexture':{'index':0}}}]
    meshes=[{'primitives':[{'attributes':{'POSITION':pos,'TEXCOORD_0':uv},'indices':faces,'material':0}]}]
    if color_blocks:
        for i in range(color_blocks):
            mats.append({'pbrMetallicRoughness':{'baseColorFactor':[i/(color_blocks-1),0,1-i/(color_blocks-1),1]}})
            meshes.append({'primitives':[{'attributes':{'POSITION':pos},'indices':faces,'material':i+1}]})
        nodes=[{'mesh':i+1,'translation':[(i%8)*.055,(i//8)*.04,0]} for i in range(color_blocks)]
    d={'asset':{'version':'2.0'},'buffers':[{'byteLength':len(b)}],'bufferViews':views,'accessors':acs,
       'images':[image],'textures':[{'source':0}],'materials':mats,'meshes':meshes,'nodes':nodes,
       'scenes':[{'nodes':list(range(len(nodes)))}],'scene':0}
    j=json.dumps(d).encode();j+=b' '*(-len(j)%4);b.extend(b'\0'*(-len(b)%4))
    path.write_bytes(struct.pack('<4sIIII',b'glTF',2,28+len(j)+len(b),len(j),0x4e4f534a)+j+
                     struct.pack('<II',len(b),0x004e4942)+b)

def read_3mf(p):
    with ZipFile(p) as z:
        assert z.testzip() is None
        return E.fromstring(z.read('3D/3dmodel.model'))

class ConvertTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.src=self.root/'test.glb'
        self.out=self.root/'test.3mf'

    def test_texture_palette_and_closed_refinement(self):
        fixture(self.src,data_uri=True,mirrored=True)
        r=convert(self.src,self.out,palette=['#F00000','#0000F0'],size_mm=80)
        self.assertEqual(set(r.used_colors),{'#F00000','#0000F0'})
        self.assertEqual(r.triangles_in,4)
        self.assertGreater(r.triangles_out,4)
        self.assertTrue(np.allclose(r.size_mm,(80.,40.,60.)))
        self.assertEqual(r.boundary_edges,0)
        doc=read_3mf(self.out)
        self.assertEqual(doc.attrib['unit'],'millimeter')
        verts=np.array([[float(a.attrib[k]) for k in ('x','y','z')] for a in doc.findall('.//m:vertex',NS)])
        self.assertEqual(verts[:,2].min(),0)
        tris=doc.findall('.//m:triangle',NS)
        self.assertEqual(set(a.attrib['paint_color'] for a in tris),{'4','8'})
        f=np.array([[int(a.attrib[k]) for k in ('v1','v2','v3')] for a in tris])
        edges=np.stack((f,np.roll(f,-1,axis=1)),axis=2).reshape(-1,2)
        self.assertEqual(set(Counter(map(tuple,np.sort(edges,axis=1))).values()),{2})
        u=verts[f]
        signed=np.sum(np.einsum('ij,ij->i',u[:,0],np.cross(u[:,1],u[:,2])))/6
        self.assertAlmostEqual(signed,80*40*60/6,places=5)

    def test_many_standard_colors_and_material_mapping(self):
        fixture(self.src,gradient=True)
        r=convert(self.src,self.out,colors=512,format='standard',size_mm=80,max_depth=5)
        self.assertEqual(len(r.colors),512)
        self.assertGreater(len(r.used_colors),256)
        doc=read_3mf(self.out)
        bases=doc.findall('.//m:base',NS)
        self.assertEqual(len(bases),512)
        self.assertTrue(all(len(x.attrib['displaycolor'])==9 for x in bases))
        self.assertTrue(all(t.attrib['pid']=='1' and 0<=int(t.attrib['p1'])<512 for t in doc.findall('.//m:triangle',NS)))
        self.assertFalse(any('paint_color' in t.attrib for t in doc.findall('.//m:triangle',NS)))

    def test_palette_cap_restricts_user_colors(self):
        fixture(self.src)
        r=convert(self.src,self.out,colors=2,palette=['#FFFFFF','#FF0000','#0000FF'])
        self.assertEqual(set(r.colors),{'#FF0000','#0000FF'})
        for args in ({'colors':33},{'palette':['#abcd']},{'max_depth':-1},{'size_mm':0},{'max_faces':3}):
            with self.assertRaises(ValueError): convert(self.src,self.out,**args)

    def test_orca_32_colors(self):
        fixture(self.src,color_blocks=32)
        r=convert(self.src,self.out,colors=32,max_depth=0)
        self.assertEqual(len(r.used_colors),32)
        attrs={t.attrib['paint_color'] for t in read_3mf(self.out).findall('.//m:triangle',NS)}
        self.assertEqual(attrs,{paint_code(i) for i in range(1,33)})
        self.assertEqual([paint_code(n) for n in (1,2,3,17,18,32)],['4','8','0C','EC','0FC','EFC'])

    def test_triangle_budget(self):
        fixture(self.src)
        r=convert(self.src,self.out,colors=2,max_faces=4)
        self.assertEqual(r.triangles_out,4)
        self.assertTrue(any("límite" in w for w in r.warnings))

    def test_cli_and_invalid_glb(self):
        fixture(self.src)
        r=subprocess.run([sys.executable,'-m','modeltri',str(self.src),str(self.out),'--size-mm','50','--colors','2'],
                         capture_output=True,text=True,check=True)
        self.assertAlmostEqual(max(json.loads(r.stdout)['size_mm']),50)
        self.src.write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'GLB'):
            convert(self.src,self.out)

    def test_cli_palette_json(self):
        fixture(self.src)
        pal=self.root/'palette.json'
        pal.write_text(json.dumps(['#FF0000',[0,0,255]]),encoding='utf8')
        r=subprocess.run([sys.executable,'-m','modeltri',str(self.src),str(self.out),'--palette-file',str(pal)],
                         capture_output=True,text=True,check=True)
        self.assertEqual(set(json.loads(r.stdout)['used_colors']),{'#FF0000','#0000FF'})

    def test_partition_patterns_preserve_winding_and_area(self):
        v=np.array([[0,0],[1,0],[0,1],[.5,0],[.5,.5],[0,.5]])
        for i,pat in enumerate(PATTERNS):
            tri=v[np.asarray(pat)]
            a,b=tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]
            det=a[:,0]*b[:,1]-a[:,1]*b[:,0]
            self.assertTrue((det>0).all(),i); self.assertAlmostEqual(det.sum(),1.)

if __name__=='__main__': unittest.main()
