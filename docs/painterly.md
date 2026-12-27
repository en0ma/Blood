# Painterly rendering, value design and art-directed compositing (M34, #201)

A reusable, versioned **style asset** is applied to the synchronized
observation buffers (linear RGB, depth, normals, object/material/face
IDs, coverage). The agent chooses the artistic intent; the engine
imposes no preferred palette and `value.report` only measures.

## Operations

- `style.inspect` — validate and report a style asset: palette with
  roles (shadow/midtone/highlight/accent/line/atmosphere), diffuse and
  specular tone-ramp samples, shadow hue, rim mask, painted-normal
  steps, line rules, hatch/brush space, per-object/material overrides,
  ordered compositing layers, and the isolated display transform.
- `style.apply` — render and apply the style, returning separate
  linear passes (`color`, `line`, `value`, `atmosphere`, `alpha`,
  `display`, selectable via `passes`) with per-pass digests. Object
  IDs are unchanged (reported as `object_ids_digest`), alpha is
  premultiplied coverage, and the display transform never contaminates
  the linear pass.
- `value.report` — measured value design on the raw or styled frame:
  grayscale thumbnail, 16-bin luminance histogram, quantiles, palette
  coverage (nearest declared palette colour), local subject contrast,
  and clipping fractions per depth layer (near/mid/far/background).

## Style asset

```json
{
  "name": "warm-illustration", "version": 1, "encoding": "linear",
  "light_group": "key",
  "palette": [{"name": "clay", "color": [0.55, 0.32, 0.2], "role": "midtone"}],
  "diffuse_ramp": [{"at": 0, "color": [0.22, 0.14, 0.16]},
                   {"at": 1, "color": [0.95, 0.82, 0.6]}],
  "specular_ramp": [{"at": 0, "color": [0, 0, 0]},
                    {"at": 1, "color": [0.2, 0.14, 0.05]}],
  "ramp_strength": 0.85, "value_bands": 5,
  "shadow_color": [0.2, 0.12, 0.24], "shadow_strength": 0.35,
  "rim_color": [1, 0.75, 0.45], "rim_strength": 0.25, "rim_power": 2.5,
  "normal_steps": 6,
  "breakup": {"amount": 0.12, "scale": 10, "seed": 7},
  "line": {"width": 2, "color": [0.12, 0.07, 0.1], "silhouette": 0.9,
           "crease": 0.7, "material_boundary": 0.6,
           "depth_threshold": 0.2, "normal_threshold": 0.3, "taper": 0.3},
  "hatch": {"space": "object", "density": 18, "angle": 0.7,
            "strength": 0.4, "seed": 3, "threshold": 0.4},
  "overrides": [{"object": 1, "tint": [1.2, 0.9, 0.7],
                 "ramp_shift": 0.08, "line_color": [0.3, 0.1, 0.08]}],
  "layers": [{"name": "air", "kind": "atmosphere",
              "color": [0.75, 0.62, 0.45], "amount": 0.04},
             {"name": "grade", "kind": "grade", "depends_on": ["air"],
              "amount": 0.1}],
  "display": {"exposure": 1.1, "contrast": 0.9, "saturation": 1.05}
}
```

- **Ramps and value bands** remap luminance through the diffuse ramp
  (optionally quantized into bands); the specular ramp adds highlight
  colour; `shadow_color` tints dark values; the rim mask is derived
  from painted (quantized) normals; texture breakup perturbs ramp
  position with a stable-seed hash anchored to object identity.
- **Lines** are extracted from object/material ID, depth and normal
  discontinuities with per-kind strengths, width 1–3 (dilated only
  within covered geometry), and distance taper. A line pixel must be
  covered geometry, so transparent edges never halo into neighbouring
  IDs; line strength is premultiplied by coverage.
- **Hatching** anchors in `object` space (stable object/face identity,
  moves with the surface), `world` space (depth-scaled coordinates,
  stable under small camera moves), or `screen` space — the deliberate
  screen-space treatment, kept separate by declaration.
- **Overrides** select by stable object or material ID with tint,
  ramp shift and line colour, so lighting/colour can be art-directed
  per selection without touching materials.
- **Compositing layers** are a typed, ordered graph
  (`atmosphere`, `gradient`, `bloom`, `grade`, `vignette`) with
  optional `depends_on` (earlier layers only — cycles and forward
  references reject), per-layer object masks, and mask revision
  guards. All compositing happens in linear colour.

## Failure handling

Cyclic/forward compositing graphs, stale mask revisions, missing
mask/override objects, duplicate palette/layer names, non-ascending
ramp stops, and non-`linear` encodings reject with the scene
unchanged. `style.apply` accepts a `history` declaration
(`previous_style_digest`, `cut`, `disocclusion`): cuts, disocclusion
and style changes report `history_valid: false` instead of smearing
strokes across them.

## Limitations

- Painterly shading is a buffer-space treatment over the existing
  render, not a replacement BRDF: specular response is approximated
  from luminance, and rim uses the default view direction.
- Object-space hatching is anchored per face (stable identity), not
  continuous UV brush strokes; world anchoring is depth-scaled frame
  coordinates, not true world position.
- Bloom is a 3×3 threshold glow, not a multi-scale pyramid.
- No acceptance checkbox closes on this slice: the warm/nocturne
  briefs still need independent visual review, stroke tracking across
  camera motion needs popping/swimming inspection, and
  dedicated-hardware p95 remains open.



