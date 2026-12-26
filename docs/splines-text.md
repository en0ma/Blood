# Splines, text and typography (M18)

`typography.blood` adds spline depth and text geometry on top of the
existing spline kinds (0 linear, 1 quadratic, 2 cubic bezier,
3 Catmull-Rom, 4 uniform B-spline) and generator sweep/loft/extrude.

## Splines

- Analytic `Spline.derivative`, `Spline.second_derivative` and
  `Spline.curvature_at` for every kind (Catmull-Rom via its bezier form).
- `Spline.arc_length_table` / `ArcLengthTable.parameter_at` /
  `point_at`, `Spline.arc_length`, `Spline.point_at_distance` and
  arc-length-uniform `Spline.resample_uniform`.
- Parallel-transport frames with total twist:
  `Spline.frames_twisted`, `Spline.frame_at_distance`.
- `Spline.sweep_profile`: closed XY profile swept with caps, twist and
  start/end scales. `Spline.wrap_mesh`: spline-wrap deformer mapping
  vertex x to arc-length distance, y/z to normal/binormal offsets;
  vertices outside the spline length reject the whole wrap.
- Bezier editing: `Spline.bezier_handles` and `spline_from_anchors`
  (open or closed anchor/handle construction).
- Primitives: `spline_arc`, `spline_helix`.
- `Spline.closest_parameter`: coarse scan plus ternary refinement.

Scene integration: `Scene.add_spline_sweep` sweeps a scene spline asset
into a new object. Protocol: `spline.create`, `spline.inspect`,
`spline.sample`, `spline.sweep`.

## Text

Two explicit modes: the built-in stroke font and user-supplied
filled-outline fonts (`font.blood`, M18 #161). No font is bundled.

### Outline fonts (user-supplied)

`font.import` (base64, max 4 MiB decoded) or `Scene.add_font` parses
a TrueType/OpenType **glyf** font into an authored asset with a
content digest; invalid bytes reject atomically. Supported: sfnt
1.0/`true`, cmap format 4 and 12, `hmtx` advances, `kern` format 0
pairs, simple and composite glyphs (xy offsets, uniform/xy/2x2
scales, bounded recursion, cycle rejection). Every directory entry,
table, offset and count is bounds-checked.

Geometry: quadratic contours flatten within a chord tolerance of
0.05% of em size, rings classify by nesting depth (exterior vs
counter hole), caps triangulate with the certified planar
triangulator, side walls plus miter-offset bevel rings close the
solid. Each exterior ring is one watertight solid, so unbeveled
signed volume equals filled area × depth exactly and per-glyph
objects report zero `inspect_defects` defects. Bevels that would
self-intersect reject. `size` is the em size; layout supports
Unicode codepoints through cmap, kern pairs, tracking, leading,
word wrap and alignment. Text ops take an optional `font` ID
(`text.measure`/`text.create`/`text.on_spline`/`text.create_glyphs`).
`text.create_glyphs` creates one centred object per glyph (mesh
centred on its bounding box, pose origin at layout origin +
centre, so rotation spins in place) with an authored glyph record
per object for in-place wording edits and project round-trip;
spaces produce no object. The stroke font supports the same op. Font assets and the text→font
reference persist in `blood-project/1` (digest verified on open;
font-free documents stay byte-identical), and wording edits after
reopen rebuild from the stored font/style/spline placement.

Not supported: CFF/CFF2 (`OTTO`), TrueType Collections, GPOS
kerning, ligatures/complex shaping, hinting (ignored),
colour/variable fonts, point-matching composites. Missing glyphs
reject the whole operation; nothing is substituted.

### Built-in stroke font

The built-in font is an original deterministic **vector stroke font**
authored in-repo as polylines on a grid (baseline, cap height,
x-height, descenders). Coverage: printable ASCII (letters, digits,
punctuation, space). Missing glyphs reject.

- `glyph_supported`, `glyph_advance`, `glyph_strokes`, `glyph_kern`
  (classic display kerning pairs).
- `text_layout` / `text_measure`: tracking, leading, word wrap at
  `max_width`, explicit newlines, left/center/right alignment.
  Glyph origins are baselines; height includes descender space.
- `text_mesh`: each stroke extruded as a prism; `bevel` adds inset
  end layers. Strokes overlap at joints rather than being unioned, so
  signed volume double-counts joint overlaps — bounds, face counts and
  layout measurements are exact, volume is an upper bound.
- `text_glyph_meshes`: one mesh per glyph for per-glyph animation.
- `text_on_spline` / `text_glyphs_on_spline`: title text wrapped along
  a spline path; text longer than the spline rejects.
- Scene: `Scene.add_text`, `Scene.add_text_glyphs` (centred,
  authored glyph records), `Scene.add_text_on_spline`. Protocol:
  `text.measure`, `text.create`, `text.create_glyphs`,
  `text.on_spline`, `text.set_content`, `text.inspect`.

## Limitations

- Outline fonts: glyf only (no CFF/collections/GPOS/shaping);
  stroke font remains ASCII-only with a small kerning table.
- Text volume double-counts stroke-joint overlaps (no Boolean union).
- Sweep profile is a single closed polygon; no profile holes, no
  rail curves, scale is linear between the two end scales.
- Wrap uses interpolated transported frames; very tight curvature can
  self-intersect, which is not detected.
- Arc-length tables are sampled approximations; accuracy follows the
  segment count.
