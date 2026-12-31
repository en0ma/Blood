# Fields and detail by field (`blood-field-detail/1`)

General granular primitives, no presets. Detail in production
is a field: wear where curvature is high, dirt where cavities
collect, panel grooves on a declared grid, scatter density
falling off from a point. The agent authors small nodes and
declared weights; Blood evaluates exactly and reports
statistics/spacing so results can be checked, not eyeballed.

## Operations (all read-only)

- `field.evaluate` — node chain at points. Sources replace
  the running value: `constant`, `linear` (direction/center,
  amount = slope), `radial` (amount = radius, smooth falloff),
  `noise` (amount = cells/metre, deterministic seeded value
  noise). Shaping transforms it: `scale`, `offset`, `clamp01`,
  `invert`, `power`, `smoothstep` (amount = edge width).
  Returns values, min/max/mean, coverage above 0.5.
- `field.scatter` — deterministic seeded rejection scatter in
  a box; acceptance odds follow the field value, minimum
  spacing enforced and measured (`min_spacing`). Shortfall is
  reported (`points` vs `requested`), never faked.
- `detail.mask` — per-sample `curvature/cavity/slope/height`
  plus declared `wear`/`dirt` weights and height range →
  wear (edges), dirt (cavity + low + upward-facing), combined
  union mask, with means.
- `detail.panel` — distance to a declared axis grid →
  groove mask fading over `line_width`, `depth = mask *
  groove_depth`, mean mask and line fraction.

Same primitives dress a product, street, game level or film
set; the difference is the agent's declared nodes/weights.
Limits: masks are per-sample values (applying them to
materials/geometry is the caller's composition), scatter is
box-bounded rejection (not blue-noise), noise is value noise.

## Mask shading (P2)

Masks now shade, not just report. Author them on a material's
`detail` record (`material.create`/`material.update`):
`wear_amount`, `dirt_amount`, `panel_amount` (0..1, 0 = off
exactly), `panel_spacing`/`panel_width` in metres, and
`height_lo`/`height_hi` declaring the dirt height range.
At each shading point Blood measures curvature (corner-normal
spread), cavity proxy (interpolated-vs-geometric normal
divergence), slope and anchor height, evaluates
`detail_mask_at`/`detail_panel_at` (scalar forms of the batch
ops, same math), and applies `pbr_mask_shade`: wear lightens
toward pale substrate and polishes, dirt darkens toward brown
and roughens, panel grooves darken, roughen and tilt the
shading normal as recesses. This runs in every render path
(still, GI, preview, compare, shade-graph materials).
Architecture, vegetation bark and the visible assembly author
modest mask amounts by default. Limits: curvature/cavity are
geometric proxies, not baked AO/curvature maps; flat-shaded
hard edges report no corner spread, so wear needs smooth
shading or curvature in the mesh.
