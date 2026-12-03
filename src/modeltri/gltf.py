"""Read the static, embedded triangle subset of glTF 2.0."""
from dataclasses import dataclass
from io import BytesIO
import base64
import binascii
import json
import struct
import numpy as np
from PIL import Image

@dataclass
class Material:
    factor: np.ndarray
    pixels: np.ndarray | None = None
    wrap: tuple = (10497,10497)
    uv_set: int = 0
    offset: tuple = (0.,0.)
    scale: tuple = (1.,1.)
    angle: float = 0.

def _glb(path):
    with open(path,'rb') as f:
        header=f.read(12)
        if len(header)!=12: raise ValueError("Truncated GLB header")
        magic,version,length=struct.unpack('<4sII',header)
        if magic!=b'glTF' or version!=2: raise ValueError("Expected a GLB 2.0 file")
        if f.seek(0,2)!=length: raise ValueError("Invalid GLB length")
        f.seek(12)
        chunks={}
        while f.tell()<length:
            header=f.read(8)
            if len(header)!=8: raise ValueError("Truncated GLB chunk")
            size,kind=struct.unpack('<II',header)
            if size%4 or size>length-f.tell() or kind in chunks:
                raise ValueError("Invalid GLB chunk size or duplicate chunk")
            chunks[kind]=f.read(size)
        if 0x4e4f534a not in chunks: raise ValueError("Missing GLB JSON")
    return json.loads(chunks[0x4e4f534a]),chunks.get(0x004e4942,b'')

def _transform(n):
    if 'matrix' in n: return np.asarray(n['matrix'],float).reshape(4,4).T
    q=np.asarray(n.get('rotation',[0,0,0,1]),float)
    norm=np.linalg.norm(q)
    if not norm or not np.isfinite(norm): raise ValueError("Invalid node rotation")
    x,y,z,w=q/norm
    m=np.eye(4)
    m[:3,:3]=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
        [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
        [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])*n.get('scale',[1,1,1])
    m[:3,3]=n.get('translation',[0,0,0])
    return m

def load(path):
    doc,buf=_glb(path)
    unsupported=set(doc.get('extensionsRequired',[]))-{'KHR_texture_transform','KHR_materials_unlit','KHR_mesh_quantization'}
    if unsupported: raise ValueError("Unsupported required GLB extensions: "+', '.join(sorted(unsupported)))
    if any('uri' in b for b in doc.get('buffers',[])): raise ValueError("Only embedded GLB buffers are supported")
    if len(doc.get('buffers',[]))>1: raise ValueError("GLB has multiple buffers")
    blen=doc.get('buffers',[{'byteLength':len(buf)}])[0]['byteLength'] if doc.get('buffers') else len(buf)
    if not 0<=blen<=len(buf): raise ValueError("Truncated GLB buffer")
    def view(i):
        d=doc['bufferViews'][i]
        start=d.get('byteOffset',0); end=start+d['byteLength']
        if d.get('buffer',0)!=0 or not 0<=start<=end<=blen:
            raise ValueError("Invalid GLB buffer view")
        if 'EXT_meshopt_compression' in d.get('extensions',{}) and not d['byteLength']:
            raise ValueError("Meshopt-compressed views need a fallback buffer")
        return d,memoryview(buf)[start:end]
    types={5120:'i1',5121:'u1',5122:'<i2',5123:'<u2',5125:'<u4',5126:'<f4'}
    def read(vi,off,n,k,dt,stride=None):
        d,b=view(vi)
        step=stride if stride is not None else d.get('byteStride',k*dt.itemsize)
        if n<0 or off<0 or step<k*dt.itemsize or off+max(0,n-1)*step+(k*dt.itemsize if n else 0)>len(b):
            raise ValueError("Accessor extends outside its buffer view")
        return np.ndarray((n,k),dtype=dt,buffer=b,offset=off,strides=(step,dt.itemsize))
    def accessor(i):
        a=doc['accessors'][i]; dt=np.dtype(types[a['componentType']])
        k={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
        n=a['count']
        if n<0 or n>20_000_000: raise ValueError("Accessor vertex/index count out of range")
        result=read(a['bufferView'],a.get('byteOffset',0),n,k,dt) if 'bufferView' in a else np.zeros((n,k),dtype=dt)
        if 'sparse' in a:
            sp=a['sparse']; idx=sp['indices']; val=sp['values']
            st=np.dtype(types[idx['componentType']])
            if st.kind!='u' or not 0<=sp['count']<=n: raise ValueError("Invalid sparse accessor")
            indices=read(idx['bufferView'],idx.get('byteOffset',0),sp['count'],1,st,st.itemsize)[:,0]
            if np.any(indices>=n) or np.any(indices[1:]<=indices[:-1]): raise ValueError("Invalid sparse indices")
            result=result.copy()
            result[indices]=read(val['bufferView'],val.get('byteOffset',0),sp['count'],k,dt,dt.itemsize*k)
        if a.get('normalized') and dt.kind in 'iu':
            result=np.maximum(-1,result.astype(np.float32)/np.iinfo(dt).max)
        return result
    mats=[]
    images={}
    warnings=[]
    for d in [*doc.get('materials',[]),{}]:
        p=d.get('pbrMetallicRoughness',{})
        m=Material(np.array(p.get('baseColorFactor',[1,1,1,1])[:3],np.float32))
        if d.get('alphaMode','OPAQUE')!='OPAQUE': warnings.append("Se ha ignorado la transparencia de las texturas.")
        if t:=p.get('baseColorTexture'):
            tex=doc['textures'][t['index']]
            src=tex.get('source')
            if src is None: raise ValueError("Texture needs an embedded PNG/JPEG/WebP fallback")
            if src not in images:
                im=doc['images'][src]
                if 'bufferView' in im:
                    raw=view(im['bufferView'])[1]
                else:
                    header,sep,encoded=im.get('uri','').partition(',')
                    if not sep or header not in ('data:image/png;base64','data:image/jpeg;base64','data:image/webp;base64'):
                        raise ValueError("Only embedded GLB images are supported")
                    try: raw=base64.b64decode(encoded,validate=True)
                    except binascii.Error as exc: raise ValueError("Invalid embedded image data") from exc
                try:
                    with Image.open(BytesIO(raw)) as pic:
                        if pic.width*pic.height>32_000_000: raise ValueError("Texture exceeds 32 megapixels")
                        images[src]=np.asarray(pic.convert('RGB'))
                except Image.DecompressionBombError as exc:
                    raise ValueError("Texture exceeds the supported size") from exc
            m.pixels=images[src]
            sampler=doc['samplers'][tex['sampler']] if 'sampler' in tex else {}
            m.wrap=tuple(sampler.get('wrap'+a,10497) for a in ('S','T'))
            x=t.get('extensions',{}).get('KHR_texture_transform',{})
            m.uv_set=x.get('texCoord',t.get('texCoord',0));m.offset=x.get('offset',(0,0))
            m.scale=tuple(x.get('scale',(1,1)));m.offset=tuple(m.offset);m.angle=x.get('rotation',0)
        mats.append(m)
    vertices=[];faces=[];uvs=[];colors=[];materials=[]
    nodes=doc.get('nodes',[])
    if doc.get('scenes'):
        roots=doc['scenes'][doc.get('scene',0)].get('nodes',[])
    else:
        children={c for nd in nodes for c in nd.get('children',[])}
        roots=[i for i in range(len(nodes)) if i not in children]
    offset=0
    stack=[(i,np.eye(4),frozenset()) for i in reversed(roots)]
    while stack:
        i,parent,anc=stack.pop()
        if i in anc or len(anc)>128: raise ValueError("Cyclic or excessively deep node tree")
        n=nodes[i]; m=parent@_transform(n)
        if not np.isfinite(m).all(): raise ValueError("Non-finite node transform")
        stack.extend((j,m,anc|{i}) for j in reversed(n.get('children',[])))
        if 'mesh' not in n: continue
        if 'skin' in n: raise ValueError("Skinned GLB is not supported; bake to a static mesh first")
        for p in doc['meshes'][n['mesh']]['primitives']:
            if p.get('mode',4)!=4:
                warnings.append("Se han omitido primitivas que no eran triángulos.");continue
            if 'targets' in p: warnings.append("Se ha usado la malla base sin aplicar morph targets.")
            attrs=p['attributes']
            if 'POSITION' not in attrs: raise ValueError("Primitive has no readable POSITION accessor")
            v=accessor(attrs['POSITION']).astype(float)
            if v.shape[1]!=3 or not np.isfinite(v).all(): raise ValueError("Invalid POSITION data")
            idx=accessor(p['indices']) if 'indices' in p else np.arange(len(v))[:,None]
            if idx.shape[1]!=1 or idx.dtype.kind!='u' and 'indices' in p or len(idx)%3 or np.any(idx>=len(v)):
                raise ValueError("Invalid triangle indices")
            fi=idx.astype(np.int64).reshape(-1,3)
            if not len(fi): continue
            if np.linalg.det(m[:3,:3])<0: fi=fi[:,[0,2,1]]
            v=v@m[:3,:3].T+m[:3,3]
            mid=p.get('material',len(mats)-1); mat=mats[mid]
            uv_name=f'TEXCOORD_{mat.uv_set}'
            if mat.pixels is not None and uv_name not in attrs: raise ValueError(f"Textured primitive is missing {uv_name}")
            uv=accessor(attrs[uv_name]).astype(np.float32) if uv_name in attrs else np.zeros((len(v),2),np.float32)
            rgba=accessor(attrs['COLOR_0']).astype(np.float32)[:,:3] if 'COLOR_0' in attrs else np.ones((len(v),3),np.float32)
            if uv.shape!=(len(v),2) or rgba.shape!=(len(v),3) or not np.isfinite(uv).all() or not np.isfinite(rgba).all():
                raise ValueError("Invalid UV or vertex color data")
            used,reverse=np.unique(fi,return_inverse=True)
            fi_local=reverse.reshape(-1,3)
            vertices.append(v[used]);faces.append(fi_local+offset)
            uvs.append(uv[fi]);colors.append(rgba[fi]);materials.append(np.full(len(fi),mid,np.int32))
            offset+=len(used)
            if offset>10_000_000: raise ValueError("Expanded scene exceeds ten million vertices")
    if not faces: raise ValueError("The GLB scene has no supported triangles")
    v=np.concatenate(vertices); fi=np.concatenate(faces)
    if not np.isfinite(v).all(): raise ValueError("Invalid transformed coordinates")
    # Weld exact coincident coordinates, retaining per-corner UVs and colors at seams.
    v,inv=np.unique(v,axis=0,return_inverse=True); fi=inv.reshape(-1)[fi]
    xyz=v[fi]
    area2=np.linalg.norm(np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0]),axis=1)
    keep=(area2>0)&np.isfinite(area2)
    if not keep.any(): raise ValueError("No non-degenerate triangles")
    if not keep.all(): warnings.append(f"Se han omitido {(~keep).sum()} triángulos degenerados.")
    vused,rev=np.unique(fi[keep],return_inverse=True)
    return v[vused],rev.reshape(-1,3),np.concatenate(uvs)[keep],np.concatenate(colors)[keep],np.concatenate(materials)[keep],mats,list(dict.fromkeys(warnings))
