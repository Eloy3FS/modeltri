"""Surface sampling, palette selection and perceptual nearest-colour mapping."""
import math
import re
import numpy as np
from PIL import Image

def _linear(x):
    return np.where(x<=.04045, x/12.92, ((x+.055)/1.055)**2.4)

_SRGB_LUT=_linear(np.arange(256,dtype=np.float32)/255)
# OKLab matrices by Björn Ottosson, D65/sRGB.
_M1=np.array([[.4122214708,.5363325363,.0514459929],
              [.2119034982,.6806995451,.1073969566],
              [.0883024619,.2817188376,.6299787005]],np.float32)
_M2=np.array([[.2104542553,.7936177850,-.0040720468],
              [1.9779984951,-2.4285922050,.4505937099],
              [.0259040371,.7827717662,-.8086757660]],np.float32)

def _lab(rgb):
    return np.cbrt(_SRGB_LUT[rgb]@_M1.T)@_M2.T

def _wrap(x, mode):
    if mode==10497: return np.mod(x,1)
    if mode==33648: return 1-np.abs(np.mod(x,2)-1)
    return np.clip(x,0,1)

def sample(uv, rgba, mid, mats):
    """Sample arrays of face-corner-interpolated UV/linear vertex color."""
    out=np.empty(rgba.shape,np.uint8)
    for k in np.unique(mid):
        idx=np.flatnonzero(mid==k); m=mats[k]
        tint=rgba[idx]*m.factor
        if m.pixels is not None:
            pos=uv[idx]
            if m.scale!=(1.,1.) or m.angle or m.offset!=(0.,0.):
                x,y=np.moveaxis(pos*np.array(m.scale),-1,0)
                c,s=math.cos(m.angle),math.sin(m.angle)
                pos=np.stack((c*x-s*y+m.offset[0],s*x+c*y+m.offset[1]),axis=-1)
            h,w=m.pixels.shape[:2]
            x=np.minimum((_wrap(pos[...,0],m.wrap[0])*w).astype(np.int32),w-1)
            y=np.minimum((_wrap(pos[...,1],m.wrap[1])*h).astype(np.int32),h-1)
            tint*=_SRGB_LUT[m.pixels[y,x]]
        tint=np.clip(tint,0,1)
        rgb=np.where(tint<=.0031308,12.92*tint,1.055*tint**(1/2.4)-.055)
        out[idx]=np.rint(rgb*255).astype(np.uint8)
    return out

def parse_palette(values):
    if isinstance(values,(str,bytes)):
        raise ValueError("Provide a sequence of hex or RGB colors, not one string")
    out=[]
    seen=set()
    for v in values:
        if isinstance(v,str):
            if not re.fullmatch(r'#?[\da-fA-F]{6}',v,flags=re.ASCII):
                raise ValueError(f"Invalid palette color: {v!r}; use #RRGGBB")
            v=bytes.fromhex(v.lstrip('#'))
        try: v=tuple(v)
        except TypeError as exc: raise ValueError("Invalid palette color; use #RRGGBB or [R,G,B]") from exc
        if len(v)!=3 or any(not isinstance(c,(int,np.integer)) or not 0<=c<=255 for c in v):
            raise ValueError("RGB colors require three integers in [0,255]")
        if v not in seen:
            out.append(v)
            seen.add(v)
        if len(out)>4096: raise ValueError("The palette exceeds 4096 unique colors")
    if not out: raise ValueError("The palette is empty")
    return np.asarray(out,dtype=np.uint8)

class Matcher:
    def __init__(self,palette):
        self.palette=palette
        self.lab=_lab(palette)
        self.norms=np.einsum('ij,ij->i',self.lab,self.lab)
        # Reuse color assignments across refinement passes without a 64 MB dense LUT.
        self.cache={}
    def __call__(self,rgb):
        shape=rgb.shape[:-1]
        r=rgb.reshape(-1,3)
        codes=r[:,0].astype(np.uint32)*65536+r[:,1].astype(np.uint32)*256+r[:,2]
        values,reverse=np.unique(codes,return_inverse=True)
        results=np.array([self.cache.get(int(c),-1) for c in values],np.int32)
        fresh=np.flatnonzero(results<0)
        step=min(4096,max(1,1_000_000//len(self.palette)))
        for start in range(0,len(fresh),step):
            inds=fresh[start:start+step]; n=values[inds]
            points=_lab(np.column_stack((n>>16,(n>>8)&255,n&255)).astype(np.uint8))
            nearest=np.argmin(self.norms-2*np.einsum('ik,jk->ij',points,self.lab),axis=1)
            results[inds]=nearest
            if len(self.cache)<300_000: self.cache.update(zip(map(int,n),map(int,nearest)))
        return results[reverse].reshape(shape)

def choose(samples, number, fixed):
    if fixed is not None:
        p=parse_palette(fixed)
        if number is not None and number<len(p):
            assigned=Matcher(p)(samples)
            coverage=np.bincount(assigned,minlength=len(p))
            p=p[np.sort(np.argsort(-coverage,kind='stable')[:number])]
        return p
    if number is None: number=8
    unique=np.unique(samples,axis=0)
    if len(unique)<=number: return unique
    # Pillow's median cut is native, deterministic, and the histogram is bounded.
    image=Image.fromarray(samples.reshape(1,-1,3))
    if number<=256:
        q=image.quantize(colors=number,method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE)
        counts=np.asarray(q).ravel()
        return np.asarray(q.getpalette(),np.uint8).reshape(-1,3)[np.unique(counts)]
    # For larger palettes use weighted variance partitioning of observed colors.
    import heapq
    rgb,weights=np.unique(samples,axis=0,return_counts=True)
    lab=_lab(rgb)
    def box(ids):
        w=weights[ids]; pts=lab[ids]; mu=np.average(pts,weights=w,axis=0)
        var=np.sum(w[:,None]*(pts-mu)**2,axis=0)
        return float(var.sum()),int(var.argmax())
    heap=[]; serial=0
    def push(ids):
        nonlocal serial
        score,axis=box(ids)
        heapq.heappush(heap,(-score,serial,axis,ids));serial+=1
    push(np.arange(len(rgb)))
    while len(heap)<number and heap[0][0]<0:
        _,_,axis,ids=heapq.heappop(heap)
        ids=ids[np.argsort(lab[ids,axis],kind='stable')]
        sums=np.cumsum(weights[ids])
        cut=int(np.clip(np.searchsorted(sums,sums[-1]/2)+1,1,len(ids)-1))
        push(ids[:cut]);push(ids[cut:])
    colors=[]
    for _,_,_,ids in sorted(heap,key=lambda item:item[1]):
        means=np.average(lab[ids],axis=0,weights=weights[ids])
        colors.append(rgb[ids[np.argmin(np.sum((lab[ids]-means)**2,axis=1))]])
    return np.asarray(colors,np.uint8)
