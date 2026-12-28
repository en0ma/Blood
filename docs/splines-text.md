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
a TrueType/OpenType font into an authored asset with a content
digest; invalid bytes reject atomically. Supported: sfnt 1.0/`true`
and `OTTO`, cmap format 4 and 12, `hmtx` advances, `kern` format 0
pairs, simple and composite glyf glyphs (xy offsets, uniform/xy/2x2
scales, bounded recursion, cycle rejection). Every directory entry,
table, offset and count is bounds-checked.

Slice 2 (`font2.blood`) adds:

- **CFF and CFF2 outlines**: INDEX/DICT parsing (including real-number
  operands), local/global subroutines with bias, FDArray/FDSelect,
  and a bounded Type2 charstring interpreter (moveto/lineto/curveto
  families, flex, stems, hintmask/cntrmask skipping, arithmetic and
  transient-array ops, `vsindex`/`blend` evaluated at the face's
  variation coordinates through the CFF2 VarStore). Cubic contours
  flatten adaptively and feed the same nesting/triangulation path as
  glyf, so filled area, watertight meshes and defect checks behave
  identically.
- **Collections**: TTC/OTC face selection (`face_index` on
  `font.import`, `Scene.add_font_face`); the whole file stays the
  authored asset and the selected face persists in `blood-project/1`.
- **GPOS kerning**: `kern` feature PairPos format 1 and class-based
  format 2 (expanded to pairs, capped) plus SinglePos advance
  adjustments. GPOS supersedes the legacy `kern` table when present.
- **Ligatures/shaping basics**: GSUB `liga` LigatureSubst
  longest-match shaping in layout, measure and `font.shape`;
  ZWJ/ZWNJ are consumed. Complex shaping is slice 3 below.
- **Variable fonts**: `fvar` axes/instances, `avar` segment maps,
  normalized coordinates, `gvar` tuple variations with packed point
  numbers/deltas and IUP interpolation for untouched points, `HVAR`
  advance deltas (with DeltaSetIndexMap), CFF2 `blend`. Coordinates
  set via `font.set_variation` / `Scene.set_font_variation` with
  arity and range validation; non-default coordinates persist in
  `blood-project/1` (default documents stay byte-identical).
- **Colour fonts**: COLR v0 base/layer records with CPAL palette
  colours; `color_layers` / `color_glyph_meshes` build one mesh per
  layer with its RGBA colour. COLR v1 is slice 3 below; CBDT/CBLC
  bitmap strikes are reported by presence/version only.
- **Identity and hinting**: `name` table family/full/PostScript
  names; hinting bytecode (`fpgm`/`prep`/`cvt`/`gasp`) is measured
  and reported via `hinting()` / `font.inspect`. Execution is
  opt-in slice 3 below; authored geometry stays exact/unhinted.

Slice 3 (`font3.blood`) adds complex shaping, bidi, COLR v1 and
hinting execution:

- **Complex shaping**: canonical decomposition (Latin-1, Latin
  Extended-A, Greek tonos, Hangul algorithmic) with stable
  canonical mark ordering, GSUB `ccmp` single/multiple
  substitution, GPOS `mark` MarkBasePos/MarkLigPos and `mkmk`
  MarkMarkPos anchor positioning (ligature anchors flatten to the
  first component), centred fallback placement when a font has no
  anchors, zero-advance marks in layout/measure/geometry, and
  `shape_complex` / `font.shape` with `size` returning visual-order
  glyphs with cluster, bidi level and mark offsets. Malformed
  mark/ccmp tables reject at import.
- **Bidirectional layout**: UAX #9 levels and visual order
  (`bidi_levels`, `bidi_visual_order`, `layout_directional`,
  `font.layout` with `direction` auto/ltr/rtl): explicit
  embeddings/isolates with overflow handling, weak W1-W7, neutral
  N1/N2, implicit I1/I2, reorder L2, trailing-whitespace L1.
  Bracket-pair rule N0 and glyph mirroring are not implemented;
  brackets resolve as ordinary neutrals. Layout returns glyphs in
  visual order with run-edge spacing; pure LTR layout is unchanged.
  Script itemisation and Indic/Arabic joining shaping beyond
  ccmp/mark/mkmk remain open.
- **COLR v1 paint graphs**: all paint formats 1-32 (layers, solid,
  linear/radial/sweep gradients, glyph/colr-glyph, transform /
  translate / scale / rotate / skew families and their Var forms
  through the COLR VarIndexMap/ItemVariationStore, composite
  modes), clip lists, flattened backdrop-first by `paint_layers` /
  `font.paint` with affine transforms in font units and gradient
  stops; `paint_meshes` (and `color_glyph_meshes` fallback) build
  transformed layer meshes, gradient colour sampled at the stop
  ramp midpoint (stops remain available in the API). Malformed
  paint graphs reject at import.
- **Hinting execution basics**: `hint_info` / `font.hint` report
  fpgm/prep instruction counts, cvt values and gasp ranges
  (`gasp_behavior`); `hinted_points` runs fpgm/prep/glyph bytecode
  in a bounded interpreter (100k steps, 8192 stack) covering
  vectors, reference/zone points, rounding modes incl. super
  rounding, MDAP/MIAP/MDRP/MIRP/MSIRP/ALIGNRP/IP/IUP, shifts,
  deltas, FLIP, storage/cvt, FDEF/IDEF/CALL/LOOPCALL, control
  flow and arithmetic, returning fitted points in pixels, fitted
  advance and a storage snapshot. Simple glyf glyphs only;
  composite/CFF glyph instructions are reported, not executed.
  Hinting is opt-in measurement — it never alters authored
  geometry.

`tools/production_typeface.py` is the production-typeface fixture
path: point it at a user-supplied typeface file (never bundled) and
it imports, shapes, measures, builds a per-glyph title, renders and
observes it, saves/reopens in a fresh process with stable IDs, and
proves hidden-glyph defect detection plus branch repair.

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

Not supported: Indic reordering and joining shaping beyond
isol/init/medi/fina single substitution (no contextual GSUB),
bitmap colour strikes as geometry, CFF hinting execution,
`gvar` composite-component deltas and phantom-point advance
variation. Missing glyphs reject the whole operation; nothing
is substituted.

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

- Outline fonts: glyf/CFF/CFF2 with collections, GPOS kerning,
  complex shaping/bidi with bracket pairs and mirroring,
  joining shaping, script itemisation, COLR v0+v1 and variable
  axes; Indic reordering, bitmap strikes and CFF hinting
  remain open.
  Stroke font remains
  ASCII-only with a small kerning table. Independent/human visual
  review of a production typeface title remains open for #161
  acceptance.
- Text volume double-counts stroke-joint overlaps (no Boolean union).
- Sweep profile is a single closed polygon; no profile holes, no
  rail curves, scale is linear between the two end scales.
- Wrap uses interpolated transported frames; very tight curvature can
  self-intersect, which is not detected.
- Arc-length tables are sampled approximations; accuracy follows the
  segment count.



