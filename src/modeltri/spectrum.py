"""Orca FullSpectrum 0.9.6 physical and virtual filament assignments."""
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from itertools import combinations
import numpy as np
from .colors import Matcher, parse_palette

MAX_PAINT_STATES = 255
PAIR_RATIOS = (25, 50, 75)

@dataclass(frozen=True)
class Recipe:
    components: tuple[int,...]
    weights: tuple[int,...]
    rgb: tuple[int,int,int]

@dataclass(frozen=True)
class MixReport:
    paint_id: int
    components: tuple[int,...]
    weights: tuple[int,...]
    color: str
    triangles: int

def hex_color(rgb):
    return '#'+bytes(rgb).hex().upper()

@lru_cache(maxsize=1)
def _coefficients():
    # MIT FilamentMixer coefficients used in the installed FullSpectrum checkout.
    # See data/FILAMENTMIXER-LICENSE.txt and FULL-SPECTRUM.md.
    p=files('modeltri').joinpath('data','mixer096.npz')
    with p.open('rb') as binary, np.load(binary,allow_pickle=False) as d:
        return d['powers'],d['coeff'],d['intercept']

def predicted_rgb(a,b,fraction_b):
    """Match the integer sRGB swatch used by the legacy slicer; not a print measurement."""
    if fraction_b<=0: return tuple(a)
    if fraction_b>=1: return tuple(b)
    pw,c,i=_coefficients()
    x=np.asarray((*a,*b,np.float32(fraction_b)),dtype=np.float64)
    xy=np.prod(x**pw,axis=1)@c+i
    return tuple(map(int,np.clip(np.trunc(xy),0,255)))

def _predict_multi(physical,ids,weights):
    color=tuple(physical[ids[0]-1]); cumulative=weights[0]
    for fid,w in zip(ids[1:],weights[1:]):
        cumulative+=w
        color=predicted_rgb(color,physical[fid-1],w/cumulative)
    return color

def candidates(palette,ratios,triples):
    if palette is None or isinstance(palette,(str,bytes)):
        raise ValueError("FullSpectrum requires a palette of 2–4 physical filament colors in slot order")
    colors=list(palette); p=parse_palette(colors)
    if len(p)!=len(colors) or not 2<=len(p)<=4:
        raise ValueError("FullSpectrum 0.9.6 mode requires 2–4 distinct physical colors in slot order")
    ratios=tuple(ratios)
    if not ratios or any(not isinstance(n,int) or isinstance(n,bool) or not 1<=n<=99 for n in ratios):
        raise ValueError("Mix ratios must be integer percentages between 1 and 99")
    ratios=sorted(set(ratios))
    ids=range(1,len(p)+1)
    specs=[(pair,(100-t,t)) for pair in combinations(ids,2) for t in ratios]
    if triples:
        specs.extend((trip,ratio) for trip in combinations(ids,3)
                     for ratio in ((33,33,34),(50,25,25),(25,50,25),(25,25,50)))
    available=[]
    seen={tuple(map(int,c)) for c in p}
    for components,weights in specs:
        rgb=_predict_multi(p,components,weights)
        if rgb not in seen:
            available.append(Recipe(components,weights,rgb))
            seen.add(rgb)
    return p,available

def select(p,available,samples,total):
    budget=(MAX_PAINT_STATES if total is None else total)-len(p)
    if budget<0:
        raise ValueError("colors cannot be below the number of physical filaments in FullSpectrum mode")
    if len(available)<=budget:return available
    if budget==0:return []
    combo=np.concatenate((p,np.asarray([x.rgb for x in available],np.uint8)))
    assign=Matcher(combo)(samples)
    hits=np.bincount(assign,minlength=len(combo))[len(p):]
    keep=np.argsort(-hits,kind='stable')[:budget]
    return [available[i] for i in sorted(keep)]

def full_palette(p, recipes):
    return np.concatenate((p,np.asarray([m.rgb for m in recipes],np.uint8))) if recipes else p

def compact(p,recipes,labels):
    """Drop unused virtual slots and remap faces to the resulting active order."""
    counts=np.bincount(labels,minlength=len(p)+len(recipes))
    keep=np.flatnonzero(counts[len(p):])
    lookup=np.arange(len(counts),dtype=np.int32)
    lookup[len(p)+keep]=len(p)+np.arange(len(keep))
    mix_report=tuple(MixReport(len(p)+slot+1,recipes[i].components,recipes[i].weights,
                               hex_color(recipes[i].rgb),int(counts[len(p)+i]))
                     for slot,i in enumerate(keep))
    return [recipes[i] for i in keep],lookup[labels],mix_report

def legacy_paint_code(state):
    if not 1<=state<=MAX_PAINT_STATES: raise ValueError("Invalid FullSpectrum paint index")
    if state<=2:return str(state*4)
    q,r=divmod(state-3,15)
    return f'{r:X}'+('F'*q)+'C'

def definitions(physical_count,recipes):
    """Enabled custom rows first; suppress default automatic rows if the app creates them."""
    rows=[]
    for i,m in enumerate(recipes,1):
        a,b=m.components[:2]
        if len(m.components)==2:
            meta=f'{m.weights[1]},0,g,w,m2'
        else:
            group=''.join(map(str,m.components)); weights='/'.join(map(str,m.weights))
            meta=f'50,0,g{group},w{weights},m0'
        rows.append(f'{a},{b},1,1,{meta},z0,xa0,xb0,d0,o0,u{10000+i}')
    for i,(a,b) in enumerate(combinations(range(1,physical_count+1),2),1):
        rows.append(f'{a},{b},0,0,50,0,g,w,m2,z0,xa0,xb0,d1,o1,u{20000+i}')
    return ';'.join(rows)
