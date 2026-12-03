import argparse
from dataclasses import asdict
import json
from . import convert

def main(argv=None):
    p=argparse.ArgumentParser(description="Convert a static, textured GLB to a colored 3MF.")
    p.add_argument('source')
    p.add_argument('output')
    p.add_argument('-n','--colors',type=int,help='Maximum number of colors (automatic default: 8)')
    pal=p.add_mutually_exclusive_group()
    pal.add_argument('--palette',help='Comma-separated allowed #RRGGBB colors')
    pal.add_argument('--palette-file',help='UTF-8 JSON file with a list of hex or RGB colors')
    p.add_argument('--size-mm',type=float,help='Resize longest axis (default: glTF meters → mm)')
    p.add_argument('--format',choices=('orca','standard','full-spectrum'),default='orca')
    p.add_argument('--mix-ratios',help='FullSpectrum: percentage B for each pair (default: 25,50,75)')
    p.add_argument('--triple-mixes',action='store_true',help='FullSpectrum: also offer 3-filament blends')
    p.add_argument('--edge-mm',type=float,default=.7,help='Target max edge on mixed-color faces')
    p.add_argument('--max-depth',type=int,default=4,help='Limit refinement rounds; 0 disables it')
    p.add_argument('--max-faces',type=int,default=750000,help='Maximum triangles in output')
    a=p.parse_args(argv)
    try:
        palette=None
        if a.palette_file:
            with open(a.palette_file,encoding='utf-8-sig') as f:
                palette=json.load(f)
            if not isinstance(palette,list): raise ValueError('Palette JSON must contain a list of colors')
        elif a.palette is not None:
            palette=[c.strip() for c in a.palette.split(',')]
        mix={}
        if a.mix_ratios is not None: mix['mix_ratios']=[int(n) for n in a.mix_ratios.split(',')]
        if a.format!='full-spectrum' and (mix or a.triple_mixes):
            raise ValueError("Mix options require --format full-spectrum")
        r=convert(a.source,a.output,colors=a.colors,palette=palette,triple_mixes=a.triple_mixes,**mix,
                  size_mm=a.size_mm,format=a.format,edge_mm=a.edge_mm,max_depth=a.max_depth,max_faces=a.max_faces)
    except (OSError,ValueError) as exc:
        p.exit(2,f'modeltri: {exc}\n')
    print(json.dumps(asdict(r),default=str,ensure_ascii=False,indent=2))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
