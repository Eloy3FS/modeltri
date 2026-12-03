# Using Modeltri in an automated pipeline

Use Modeltri for static GLB 2.0 with embedded assets when the desired output is a colored 3MF, not sliced G-code. Install with `python -m pip install modeltri`; pin a published version (for example `modeltri==0.2.2`) for reproducibility. See README.md for alternatives.

- CLI: `python -m modeltri INPUT.glb OUTPUT.3mf --format orca --size-mm 80 --colors 8`. Outputs JSON on stdout and errors on stderr. A supplied palette can use `--palette-file colors.json` (JSON array of RGB triples or hex strings).
- Python: `from modeltri import convert`; `convert(source, output, format="orca", size_mm=80, palette=["#FF0000", "#0000FF"])` returns a Report dataclass. Use dataclasses.asdict if needed, converting Path values to strings before JSON serialization.
- Ask for the slicer, desired size and actual filament palette when those affect the output. Use `orca` for regular OrcaSlicer. Use `full-spectrum` only with 2–4 physical filament colors in slot order and a compatible FullSpectrum release (0.9.6 is the reference). Do not promise the standard 3MF fallback preserves colors in every slicer.
- Report `used_colors`, `triangles_out`, and warnings; check boundary and non-manifold edges. Do not equate conversion with successful slicing or printing. Baked shadows may change color assignments.
- Use an explicit output path separate from the input. Default limit is 750,000 faces. Raise it deliberately for a larger input and avoid automatic unlimited retries.
