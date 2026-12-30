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
