"""Conforming selective midpoint refinement. UV seams remain per-corner."""
import numpy as np
from .colors import sample

# Interior barycentric probes avoid ambiguous UV samples exactly on boundaries.
PROBES=np.array([[1/3]*3,[.78,.11,.11],[.11,.78,.11],[.11,.11,.78],
                 [.46,.46,.08],[.08,.46,.46],[.46,.08,.46],
                 [.62,.27,.11],[.11,.62,.27],[.27,.11,.62]],np.float32)
# Secondary interior grid for large faces where the fast probes all agree.
_GRID = np.array([[(i+1/3)/8, (j+1/3)/8, (8-i-j-2/3)/8]
                  for i in range(8) for j in range(8-i)], np.float32)

# Local point order: vertex A, B, C, midpoint AB, BC, CA.
PATTERNS=(
    ((0,1,2),),
    ((0,3,2),(3,1,2)),
    ((1,4,0),(4,2,0)),
    ((3,1,4),(0,3,4),(0,4,2)),
    ((2,5,1),(5,0,1)),
    ((5,0,3),(2,5,3),(2,3,1)),
    ((4,2,5),(1,4,5),(1,5,0)),
    ((0,3,5),(3,1,4),(5,4,2),(3,4,5)),
)

def _interpolate(probes, corners):
    # Three terms in A/B/C order, like the original contraction, without
    # executing a generic reduction for each tiny dot product.
    w=probes[...,None]
    return (w[:,0]*corners[:,0,None]+w[:,1]*corners[:,1,None]) + w[:,2]*corners[:,2,None]

def labels(uv, rgb, mid, mats, matcher, probes=PROBES):
    out=np.empty((len(mid),len(probes)),np.int32)
    for k in range(0,len(mid),16384):
        sl=slice(k,k+16384)
        uu=_interpolate(probes,uv[sl]); cc=_interpolate(probes,rgb[sl])
        out[sl]=matcher(sample(uu,cc,mid[sl],mats))
    return out

def swatches(v,f,uv,rgb,mid,mats):
    xyz=v[f]
    w=np.linalg.norm(np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0]),axis=1)
    rng=np.random.default_rng(413)
    i=rng.choice(len(f),size=min(180_000,max(4096,len(f)*12)),p=w/w.sum())
    r=rng.random((len(i),2),dtype=np.float32)
    r=np.where((r.sum(1)>1)[:,None],1-r,r); b=np.column_stack((r,1-r.sum(1)))
    return sample(np.einsum('nc,ncd->nd',b,uv[i]),np.einsum('nc,ncd->nd',b,rgb[i]),mid[i],mats)

def split(v,f,uv,rgb,mid,mats,matcher,edge_mm,depth,max_faces):
    if len(f)>max_faces: raise ValueError(f"Input has {len(f):,} triangles; increase max_faces")
    limited=False
    if len(matcher.palette)==1:
        return v,f,np.zeros(len(f),np.int32),False
    if depth:
        known_uniform=np.zeros(len(f),bool)
        for level in range(depth):
            # Skip already-small faces before looking up any color.
            unknown=np.flatnonzero(~known_uniform)
            corners=v[f[unknown]]
            sq=np.sum((corners-np.roll(corners,-1,axis=1))**2,axis=2)
            large_enough=np.any(sq>edge_mm**2,axis=1)
            active=unknown[large_enough]
            sq=sq[large_enough]
            if not len(active): break
            paint=labels(uv[active],rgb[active],mid[active],mats,matcher)
            mixed=np.any(paint!=paint[:,:1],axis=1)
            if level == 0:
                large=np.flatnonzero(~mixed & (sq.max(axis=1)>(4*edge_mm)**2))
                if len(large):
                    ids=active[large]
                    extra=labels(uv[ids],rgb[ids],mid[ids],mats,matcher,_GRID)
                    mixed[large]=np.any(extra!=paint[large,:1],axis=1)
            known_uniform[active[~mixed]]=True
            refine=active[mixed]
            if not len(refine): break
            # Only long sides of mixed faces are requested. The same midpoint
            # is applied to every incident face, even across a UV seam.
            radix=len(v)
            ep=np.roll(f,-1,axis=1)
            keys=np.minimum(f,ep)*radix+np.maximum(f,ep)
            refine_sq=sq[mixed]
            long=refine_sq>edge_mm**2
            chosen,inverse=np.unique(keys[refine][long],return_inverse=True)
            nidx=np.searchsorted(chosen,keys)
            hit=chosen[np.minimum(nidx,len(chosen)-1)]==keys
            if len(f)+np.count_nonzero(hit)>max_faces:
                limited=True
                # Every incidence adds exactly one new triangle. Spend the
                # remaining budget on the longest eligible shared edges.
                incidence=np.bincount(nidx[hit],minlength=len(chosen))
                lengths=np.zeros(len(chosen),sq.dtype)
                np.maximum.at(lengths,inverse,refine_sq[long])
                rank=np.argsort(-lengths,kind='stable')
                keep=np.zeros(len(chosen)+1,bool)
                keep[rank[np.cumsum(incidence[rank])<=max_faces-len(f)]]=True
                hit &= keep[nidx]
                if not hit.any(): break
                chosen=chosen[keep[:-1]]
                nidx=np.searchsorted(chosen,keys)
            mask=hit@np.array([1,2,4])
            v=np.concatenate((v,(v[chosen//radix]+v[chosen%radix])*.5))
            mapped=np.concatenate((f,nidx+radix),axis=1)
            new_f=[];new_u=[];new_c=[];new_m=[]
            for j, pat in enumerate(PATTERNS):
                ids=np.flatnonzero(mask==j)
                if not len(ids): continue
                loc=np.asarray(pat)
                new_f.append(mapped[ids][:,loc].reshape(-1,3))
                for attr,target in ((uv,new_u),(rgb,new_c)):
                    original=attr[ids]
                    if j:
                        original=np.concatenate((original,(original+np.roll(original,-1,axis=1))*.5),axis=1)
                    target.append(original[:,loc].reshape(-1,3,attr.shape[-1]))
                new_m.append(np.repeat(mid[ids],len(pat)))
            unchanged=known_uniform[mask==0]
            f=np.concatenate(new_f);uv=np.concatenate(new_u);rgb=np.concatenate(new_c);mid=np.concatenate(new_m)
            # Pattern zero is emitted first; every other pattern creates new
            # triangles whose samples must be evaluated afresh.
            known_uniform=np.zeros(len(f),bool)
            known_uniform[:len(unchanged)]=unchanged
    paint=labels(uv,rgb,mid,mats,matcher,PROBES[:1])[:,0]
    return v,f,paint,limited
