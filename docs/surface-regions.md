# Persistent surface regions (#400, B08/B11)

A surface region is durable authored state on one object — separate
from ephemeral observation handles. It stores a named anchor
(evaluated face + barycentric `u,v` + local point), a geodesic
radius over the evaluated surface, per-vertex distances and falloff
weights kept inside the engine, the implied faces and boundary
loop, authored-face provenance, and the topology revision it was
computed against. Regions persist in `blood-project/1` (the
`regions` key is omitted when empty, so region-free documents stay
byte-identical), survive duplicate, and are validated on open
(duplicate names/vertices, weight/distance ranges, count caps).

## Operations

- `region.create` — `{object, name, face, u?, v?, radius, mode?,
  protected?}`. Modes: `geodesic` (edge-length Dijkstra),
  `normal` (growth blocked across faces more than 60° from the
  anchor normal, so it stops at sharp creases), `curvature`
  (edge cost scaled by angle defect), `thickness` (edge cost
  scaled where an inward ray finds a thin wall; open surfaces cost
  unscaled). Weights are `(1-(d/r)^2)^2`.
- `region.inspect` — counts, area, boundary length, max geodesic
  distance, mean/max angle-defect curvature, normal spread
  (`normal_min_dot`), thickness (`thickness_bounded: false` on
  open surfaces — never invented), stale flag, provenance.
  Vertex sets stay in-engine; responses are compact.
- `region.rebind` — after remesh/subdivision/mirror. Explicit
  `face,u,v`, or `nearest: true` closest-point rebinding that
  rejects ambiguous duplicated/mirrored surfaces unchanged instead
  of guessing. Name/radius/mode/protected survive; provenance
  becomes `1` (rebound). Under subdivision, authored parents are
  exact (`face / 4^level`).
- `region.sculpt` — `{object, region, protected_region?,
  direction, strength}`. Displacement is
  `direction * strength * weight`, exactly zero on guard-region
  vertices, stored as a removable sculpt stack layer
  (`deform.remove` undoes it; save/open/replay see the same
  layer). Returns affected count, max displacement and clearance
  (smallest Euclidean gap between displaced and protected
  vertices). Sculpting a protected or stale region rejects.

## Staleness

Any topology change (modeling op, subdivision level change) bumps
the object's topology revision; the region then reports
`stale: true`, `Scene.region` returns none, and sculpting through
it rejects until rebound. Regions are not silently propagated
through remeshing — rebinding is explicit and recorded.

## Limits

- Sculpt requires subdivision level 0 (same bound as brush sculpt);
  regions themselves can be created/rebound at refined levels.
- Geodesic Dijkstra is O(V²) selection bounded at 262,144
  evaluated vertices / 524,288 faces; no spatial index yet.
- Thickness is a single inward ray per vertex (first hit), not a
  medial-axis measure.
- No independent visual review or dedicated-hardware timing yet;
  no #400 acceptance checkbox is closed by this slice.


