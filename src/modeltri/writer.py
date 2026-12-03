"""Write OPC packages, standard base materials or Orca project face painting."""
import json
from pathlib import Path
import tempfile
from uuid import uuid4
from xml.sax.saxutils import quoteattr
from zipfile import ZipFile, ZIP_DEFLATED
from .spectrum import legacy_paint_code

CORE="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
BAMBU="http://schemas.bambulab.com/package/2021"
PROD="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
SUBMODEL="/3D/Objects/Modeltri_1.model"
IDENTITY="1 0 0 0 1 0 0 0 1 0 0 0"
REL="http://schemas.openxmlformats.org/package/2006/relationships"
MODELREL="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
HEAD='<?xml version="1.0" encoding="UTF-8"?>'
RELS=f'{HEAD}<Relationships xmlns="{REL}"><Relationship Id="rel-1" Type="{MODELREL}" Target="/3D/3dmodel.model"/></Relationships>'
TYPES=f'{HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>'
ORCA_MAX_COLORS=32

def paint_code(state):
    if not 1<=state<=ORCA_MAX_COLORS: raise ValueError("Invalid Orca filament index")
    if state<=2: return str(4*state)
    if state<=17: return f'{state-3:X}C'
    return f'{state-18:X}FC'

def _emit_model(fh,v,faces,labels,palette,name,orca,full_spectrum=False):
    def write(s): fh.write(s.encode('utf-8'))
    xmlns=f' xmlns:BambuStudio="{BAMBU}"' if orca else ''
    if full_spectrum: xmlns+=f' xmlns:p="{PROD}" requiredextensions="p"'
    write(f'{HEAD}<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}"{xmlns}>')
    if orca:
        app="BambuStudio-01.10.01.50" if full_spectrum else "OrcaSlicer"
        write(f'<metadata name="Application">{app}</metadata><metadata name="BambuStudio:3mfVersion">1</metadata>')
    write('<resources>')
    if not orca:
        write('<basematerials id="1">')
        for idx,c in enumerate(palette,1):
            write(f'<base name="Color {idx}" displaycolor="{c}FF"/>')
        write('</basematerials>')
    attr='' if orca else ' pid="1" pindex="0"'
    oid=1 if full_spectrum else 2
    if full_spectrum: attr+=f' p:UUID="{uuid4()}"'
    write(f'<object id="{oid}" name={quoteattr(name)} type="model"{attr}><mesh><vertices>')
    for start in range(0,len(v),8192):
        write(''.join(f'<vertex x="{x:.9f}" y="{y:.9f}" z="{z:.9f}"/>' for x,y,z in v[start:start+8192].tolist()))
    write('</vertices><triangles>')
    encode=legacy_paint_code if full_spectrum else paint_code
    props=([f' paint_color="{encode(i)}"' for i in range(1,len(palette)+1)] if orca
           else [f' pid="1" p1="{i}"' for i in range(len(palette))])
    for start in range(0,len(faces),8192):
        write(''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"{props[i]}/>'
                      for (a,b,c),i in zip(faces[start:start+8192].tolist(),labels[start:start+8192].tolist())))
    write('</triangles></mesh></object></resources>')
    if not full_spectrum: write('<build><item objectid="2"/></build>')
    write('</model>')

def _full_spectrum_project(name):
    # The build item supplies its instance. Legacy CLI 0.9.6 dereferences GUI
    # state when inspecting a serialized plate, so let it create the plate.
    placement="1 0 0 0 1 0 0 0 1 100 100 0"
    main=f'''{HEAD}<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}" xmlns:BambuStudio="{BAMBU}" xmlns:p="{PROD}" requiredextensions="p">
<metadata name="Application">BambuStudio-01.10.01.50</metadata>
<metadata name="BambuStudio:3mfVersion">1</metadata>
<resources><object id="2" type="model" p:UUID="{uuid4()}"><components><component objectid="1" p:path="{SUBMODEL}" p:UUID="{uuid4()}" transform="{IDENTITY}"/></components></object></resources>
<build p:UUID="{uuid4()}"><item objectid="2" p:UUID="{uuid4()}" printable="1" transform="{placement}"/></build></model>'''
    display=quoteattr(name)
    config=f'''{HEAD}<config><object id="2"><metadata key="name" value={display}/><metadata key="extruder" value="1"/>
<part id="1" subtype="normal_part"><metadata key="name" value={display}/><metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/></part></object>
<assemble/></config>'''
    return main,config

def write_3mf(path,v,faces,labels,palette,name,fmt,*,fs_settings=None):
    path=Path(path); fs=fmt=='full-spectrum'; orca=fmt in ('orca','full-spectrum')
    with tempfile.NamedTemporaryFile(dir=path.parent,suffix='.3mf',delete=False) as t:
        temp=Path(t.name)
    try:
        with ZipFile(temp,'w',compression=ZIP_DEFLATED,compresslevel=5) as z:
            extra=('<Default Extension="config" ContentType="application/octet-stream"/>' if orca else '')
            z.writestr('[Content_Types].xml',TYPES.replace('</Types>',extra+'</Types>'))
            z.writestr('_rels/.rels',RELS)
            model='3D/3dmodel.model'
            if fs:
                root,config=_full_spectrum_project(name)
                z.writestr(model,root)
                z.writestr('3D/_rels/3dmodel.model.rels',RELS.replace('/3D/3dmodel.model',SUBMODEL))
                model=SUBMODEL.lstrip('/')
            with z.open(model,'w',force_zip64=False) as fh:
                _emit_model(fh,v,faces,labels,palette,name,orca,fs)
            if orca:
                # Deliberately omit a machine or material preset. Keep only the palette/paint map.
                z.writestr('Metadata/project_settings.config',json.dumps(fs_settings if fs else {'filament_colour':palette},separators=(',',':')))
                z.writestr('Metadata/model_settings.config',config if fs else
                    f'<config><object id="2"><metadata key="name" value={quoteattr(name)}/>'
                    '<metadata key="extruder" value="1"/>'
                    f'<part id="2" subtype="normal_part"><metadata key="name" value={quoteattr(name)}/></part>'
                    '</object></config>')
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
