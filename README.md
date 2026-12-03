# Modeltri

Modeltri converts static GLB 2.0 models with embedded textures, vertex colors, or material colors to multicolor 3MF for 3D printing. It runs locally on Python 3.10+ with NumPy and Pillow. No Blender, Docker, credentials, or remote API.

## Install

Install from [PyPI](https://pypi.org/project/modeltri/):

```sh
python -m pip install modeltri
```

Alternatively, install the pinned GitHub version (requires Git):

```sh
python -m pip install "modeltri @ git+https://github.com/Eloy3FS/modeltri.git@v0.2.2"
```

You can also download the wheel from [GitHub Releases](https://github.com/Eloy3FS/modeltri/releases) and install it with `python -m pip install modeltri-0.2.2-py3-none-any.whl`.

## Command line

```sh
modeltri input.glb output.3mf --size-mm 80 --colors 8
modeltri input.glb orca.3mf --size-mm 80 --palette "#FF0000,#0000FF,#FFFFFF"
modeltri input.glb spectrum.3mf --format full-spectrum --size-mm 80 --palette "#FF0000,#0000FF,#FFFFFF" --mix-ratios 25,50,75
```

Try the included [two-color tetrahedron](examples/two-color.glb) as `input.glb`. Use `python -m modeltri` if the command is not on your PATH. Open the output **as a project** in the matching Orca slicer, select your printer and filaments, and check the sliced preview.

| Output | Use |
| --- | --- |
| `orca` (default) | OrcaSlicer triangle painting, up to 32 logical colors. Your printer may have fewer physical slots. |
| `full-spectrum` | OrcaSlicer FullSpectrum 0.9.6 projects with virtual mixes from 2–4 specified physical filaments. Includes optional three-filament recipes with `--triple-mixes`. Other versions are not assumed compatible. |
| `standard` | 3MF base materials, up to 4,096 colors. Some slicers import the mesh but ignore the colors. |

## Python API

```python
from modeltri import convert

result = convert(
    "input.glb",
    "output.3mf",
    format="orca",
    palette=["#FF0000", "#0000FF", "#FFFFFF"],
    size_mm=80,
)
print(result.used_colors, result.triangles_out, result.warnings)
```

`size_mm` sets the longest axis; otherwise glTF meters are converted to millimeters. `colors` is a maximum, not a guarantee every color is used. `palette` restricts the available colors; in FullSpectrum mode it specifies the physical filaments in slot order. Use `--palette-file colors.json` for a JSON palette. The CLI writes a JSON report to stdout. See [AGENTS.md](AGENTS.md) for automation.

## Behavior and limits

- Assigns colors to triangles, with selective subdivision of long edges where sampled colors differ. Shared edges stay conforming. Default target edge length is 0.7 mm; the default limit is 750,000 faces and can be changed with `--max-faces`.
- Texture shading is treated as color: baked shadows can become separate filament colors. It does not repair non-watertight meshes, remove shadows, slice to G-code, or provide printer profiles. Review the report and preview.
- FullSpectrum mixes are estimated colors, not measurements of your filament. See [the format notes](FULL-SPECTRUM.md).

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

**En español:** biblioteca local para convertir GLB a 3MF multicolor, con paleta propia o automática, para OrcaSlicer y FullSpectrum. No necesita Blender ni API. Abre el resultado como proyecto y revisa la vista laminada antes de imprimir.

MIT for Modeltri. The bundled FilamentMixer coefficients retain [their original MIT notice](src/modeltri/data/FILAMENTMIXER-LICENSE.txt).
