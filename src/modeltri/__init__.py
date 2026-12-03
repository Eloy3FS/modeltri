"""Modeltri: turn textured GLB geometry into printable colored 3MF models."""
from dataclasses import dataclass
from pathlib import Path
import math
import numpy as np
from .gltf import load
from .colors import choose, Matcher, parse_palette
from .refine import split, swatches
from .writer import write_3mf, ORCA_MAX_COLORS
from . import spectrum

__version__="0.2.2"

@dataclass(frozen=True)
class Report:
    output: Path
    format: str
    triangles_in: int
    triangles_out: int
    size_mm: tuple[float,float,float]
    colors: tuple[str,...]
    used_colors: tuple[str,...]
    boundary_edges: int
    nonmanifold_edges: int
    inconsistent_edges: int
    warnings: tuple[str,...]
    physical_colors: tuple[str,...] = ()
    mixes: tuple[spectrum.MixReport,...] = ()

def _topology(f):
    # Vertex indices are below 2**32 (the GLB loader caps them at 10M).
    # Pack undirected edge endpoints into scalar keys instead of sorting rows.
    first=f.reshape(-1)
    second=f[:,[1,2,0]].reshape(-1)
    order=first<second
    keys=(np.minimum(first,second).astype(np.uint64)<<32) | np.maximum(first,second).astype(np.uint64)
    _,inv,counts=np.unique(keys,return_inverse=True,return_counts=True)
    orientation=np.bincount(inv.reshape(-1),weights=order,minlength=len(counts))
    return (int((counts==1).sum()),int((counts>2).sum()),int(((counts==2)&(orientation!=1)).sum()))

def convert(source, output, *, colors=None, palette=None, size_mm=None,
            format="orca", edge_mm=.7, max_depth=4, max_faces=750_000,
            mix_ratios=spectrum.PAIR_RATIOS, triple_mixes=False):
    """Convert one static, embedded GLB 2.0 scene. See README for format limits.

    colors is an upper bound; palette, if provided, restricts all output colors.
    size_mm sets the longest axis; otherwise glTF meters are converted to mm.
    """
    if format not in ('orca','standard','full-spectrum'):
        raise ValueError("format must be 'orca', 'standard', or 'full-spectrum'")
    is_fs=format=='full-spectrum'
    cap={'orca':ORCA_MAX_COLORS,'standard':4096,'full-spectrum':spectrum.MAX_PAINT_STATES}[format]
    if colors is not None and (isinstance(colors,bool) or not isinstance(colors,int) or not 1<=colors<=cap):
        raise ValueError(f"{format} supports 1–{cap} colors; use standard for a larger palette")
    if not isinstance(max_depth,int) or not 0<=max_depth<=10:
        raise ValueError("max_depth must be between 0 and 10")
    if not isinstance(max_faces,int) or not 1<=max_faces<=3_000_000:
        raise ValueError("max_faces must be between 1 and 3000000")
    if not math.isfinite(edge_mm) or edge_mm<=0: raise ValueError("edge_mm must be positive")
    if size_mm is not None and (not math.isfinite(size_mm) or size_mm<=0):
        raise ValueError("size_mm must be positive")
    source,output=Path(source),Path(output)
    if source.resolve()==output.resolve() or output.suffix.lower()!='.3mf':
        raise ValueError("Use a separate .3mf output path")
    if is_fs:
        physical,recipes=spectrum.candidates(palette,mix_ratios,triple_mixes)
        if colors is not None and colors<len(physical):
            raise ValueError("colors cannot be below the number of physical filaments in FullSpectrum mode")
    elif palette is not None:
        palette=parse_palette(palette)
        if colors is None and len(palette)>cap:
            raise ValueError(f"{format} supports at most {cap} palette colors; use standard or set colors")
    try:
        v,f,uv,rgb,mid,mats,warnings=load(source)
    except (IndexError,KeyError,TypeError,OverflowError) as e:
        raise ValueError(f"Malformed or unsupported GLB: {e}") from e
    count=len(f)
    if count>max_faces: raise ValueError(f"Input has {count:,} triangles; increase max_faces")
    # Positive-handed rotation from glTF Y-up to print Z-up.
    v=v[:,[0,2,1]]*np.array([1,-1,1])
    v-=v.min(axis=0)
    longest=float(np.ptp(v,axis=0).max())
    multiplier=1000. if size_mm is None else size_mm/longest
    v*=multiplier
    spans=np.ptp(v,axis=0)
    if not np.isfinite(v).all() or spans.max()>1e8 or spans.max()<1e-6:
        raise ValueError("Print dimensions are outside the supported numeric range")
    v[:,:2]-=spans[:2]/2
    topology=_topology(f)
    if any(topology):
        warnings.append(f"La malla de entrada tiene {topology[0]} bordes abiertos, {topology[1]} no-manifold y {topology[2]} con orientación incoherente; Modeltri no repara la geometría.")
    if size_mm is None and spans.max()>300:
        warnings.append("Dimensión mayor que 300 mm; pasa size_mm si el GLB no usa metros físicos.")
    if is_fs:
        budget=(colors if colors is not None else spectrum.MAX_PAINT_STATES)-len(physical)
        if len(recipes)>budget:
            recipes=spectrum.select(physical,recipes,swatches(v,f,uv,rgb,mid,mats) if budget else None,colors)
        p=spectrum.full_palette(physical,recipes)
    elif palette is not None and (colors is None or colors>=len(palette)):
        p=palette
    else:
        p=choose(swatches(v,f,uv,rgb,mid,mats),colors,palette)
    v,f,labels,limited=split(v,f,uv,rgb,mid,mats,Matcher(p),edge_mm,max_depth,max_faces)
    if limited: warnings.append("Se alcanzó el límite de triángulos; pueden faltar detalles de color.")
    fs_settings=None; mix_report=(); physical_colors=()
    if is_fs:
        recipes,labels,mix_report=spectrum.compact(physical,recipes,labels)
        p=spectrum.full_palette(physical,recipes)
        physical_colors=tuple(map(spectrum.hex_color,physical))
        fs_settings={'filament_colour':list(physical_colors),
                     'filament_diameter':['1.75']*len(physical_colors),
                     'filament_is_support':['0']*len(physical_colors),
                     'filament_type':['PLA']*len(physical_colors),
                     'filament_settings_id':['']*len(physical_colors),
                     'printer_settings_id':'','print_settings_id':'','printer_technology':'FFF',
                     'printable_area':['0x0','200x0','200x200','0x200'],'printable_height':'200',
                     'mixed_filament_definitions':spectrum.definitions(len(physical_colors),recipes)}
    hexes=tuple(map(spectrum.hex_color,p))
    used=tuple(hexes[i] for i in np.unique(labels))
    write_3mf(output,v,f,labels,list(hexes),source.stem,format,fs_settings=fs_settings)
    return Report(output,format,count,len(f),tuple(map(float,spans)),hexes,used,*topology,tuple(warnings),physical_colors,mix_report)

__all__=['Report','convert']
