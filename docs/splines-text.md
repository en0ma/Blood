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

The built-in font is an original deterministic **vector stroke font**
authored in-repo as polylines on a grid (baseline, cap height,
x-height, descenders). It is not TrueType/OpenType, no proprietary font
is bundled, and user font-file loading is not implemented yet.
Coverage: printable ASCII (letters, digits, punctuation, space).
Missing glyphs reject the whole operation; nothing is substituted.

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
- Scene: `Scene.add_text`, `Scene.add_text_glyphs`,
  `Scene.add_text_on_spline`. Protocol: `text.measure`, `text.create`,
  `text.on_spline`.

## Limitations

- Stroke font only: no font-file loading, no filled-outline glyphs,
  no ligatures/complex shaping, ASCII only, kerning table is small.
- Text volume double-counts stroke-joint overlaps (no Boolean union).
- Sweep profile is a single closed polygon; no profile holes, no
  rail curves, scale is linear between the two end scales.
- Wrap uses interpolated transported frames; very tight curvature can
  self-intersect, which is not detected.
- Arc-length tables are sampled approximations; accuracy follows the
  segment count.
