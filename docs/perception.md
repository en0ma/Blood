# Perception and spatial queries (M11)

`queries.blood` gives an external agent the spatial answers it needs while
building and repairing a scene, addressed by stable object/face IDs.

## Query index

`Scene.query_index()` builds a BVH over the evaluated world-space triangles
of the **visible** objects at one scene revision (`index.current(scene)`
checks freshness; `index.revision` records it). Building fails (`.None`)
if a visible object fails evaluation, so queries never run over partial
geometry. Each indexed face carries its resolved material ID, geometric
normal and assigned face UVs.

- `raycast_all(ray, near, far)` — every surface along the ray, nearest
  first; direction is normalized so distances are world meters. Hits carry
  object, face, material, distance, point, normal, barycentric
  coordinates, interpolated UV (when assigned) and front/back facing.
  A ray exactly through a shared quad diagonal reports both triangles;
  offset probes avoid that ambiguity. Bounded by `query_max_hits()`
  (4096) with a `truncated` flag.
- `raycast_nearest(ray, near, far)` — branch-and-bound nearest hit;
  subtrees whose bounds entry exceeds the incumbent are pruned.
- `overlap_sphere(center, radius)` / `overlap_box(bounds)` — faces whose
  triangles actually intersect the region (exact triangle distance /
  separating-axis test, not bounds overlap), ordered by (object, face).
- `closest_point(probe, max_distance)` — closest surface point with
  witness face/material/normal/UV, BVH branch-and-bound.

Ray and closest reports include `QueryStats` (nodes visited, triangle
tests, faces indexed) as performance evidence: on a spread 8×8 grid of
boxes (768 faces) the nearest-ray test performs over 8× fewer triangle
tests than brute force, asserted in `queries_tests.blood`. BVH
`raycast_all`/`raycast_nearest` results are asserted equal to a
brute-force scan over a seeded random scene (40 boxes, 24 rays).

Ordering is deterministic: hits sort by (distance, object, face),
overlaps by (object, face), closest ties resolve to the lowest
(object, face).

## Scene-level queries

- `Scene.point_in_object(object, probe)` — ray-parity point-in-solid.
  Returns `.None` for unknown/hidden objects and for open surfaces
  (boundary edges make inside undefined; the engine says so instead of
  guessing). Surface points count as inside. Degenerate parity rays
  (through edges/vertices) retry with nudged directions.
- `Scene.object_distance(a, b)` — minimum surface distance with witness
  points and faces; intersecting surfaces report 0 with
  `intersecting: true`; containment without contact reports the surface
  gap. Bounds pruning skips far face pairs.

## Defect inspection

`Scene.inspect_defects(epsilon)` checks **every** object, visible or
hidden (repair targets authored geometry), and returns structured
defects addressed by stable IDs:

| Kind | Meaning |
|---|---|
| `degenerate_face` | twice-area at/below `epsilon` (value = area) |
| `boundary_edge` | edge used by one face (open surface) |
| `nonmanifold_edge` | edge used by 3+ faces (value = use count) |
| `winding_edge` | two faces traverse the edge the same direction |
| `flipped_face` | face wound against its neighbours, or a globally inverted closed solid (value = signed volume) |
| `self_intersection` | intersecting face pair within one object, no shared vertex |
| `disconnected_component` | face component separate from the largest body (value = face count) |
| `isolated_vertex` | vertex referenced by no face |
| `singular_transform` / `mirrored_transform` / `extreme_scale` | world-pose anomalies (value = determinant / scale ratio) |
| `empty_object` | object with no evaluated faces |

A clean closed scene reports `clean: true` with zero defects. Reports are
bounded by `query_max_defects()` (8192) with `truncated` set on overflow;
`objects_checked`/`faces_checked` always cover the whole scene.
`DefectReport.count_kind(kind)` supports repair loops.

## Protocol operations

Read-only, revision-guarded, bounded `limit` parameters:
`query.raycast_all`, `query.overlap_sphere`, `query.overlap_box`,
`query.closest_point`, `query.contains` (`inside: null` when undefined),
`query.distance`, `inspect.defects` (kind names as above). The existing
`query.raycast` nearest-hit operation is unchanged.

## Observation identity (M11 P0)

`perception_identity.blood` binds every observation to the state that
produced it. `observe.buffers` returns an `observation` identity:
scene revision, optional frame and rational time, camera asset ID,
full camera pose/intrinsics, resolution, samples, seed, units
(meters), pixel convention (row-major, top-left, pixel centers) and
per-pass descriptions. Buffers now include `face_ids` (evaluated face
index synchronized with `object_ids`/`material_ids` from the center
ray) and `visibility` (0 background, 1 center hit, 2 center miss with
positive sample coverage — a silhouette pixel that must not be read
as empty). `inspect.defects` returns the same-shaped identity
(revision + epsilon) alongside measured defect values.

Object/material IDs are authored IDs: they survive transform,
material and visibility edits, authored project save/open and branch
repair of unrelated objects (asserted in
`perception_identity_tests.blood`). Face IDs are evaluated-face
indices at the observed revision; topology edits may renumber the
edited object's faces, which is exactly what the revision binding
detects. Any scene mutation accepts an optional `observation` guard:
when its revision no longer matches the scene the repair is rejected
as stale (`-32001`, retryable) without mutation, so an agent never
repairs IDs from an old observation. Query hits, overlaps and closest
points also carry `source` provenance (linked-instance source object,
null for authored geometry).

Visibility is explicit, never inferred: `Scene.object_visibility`
classifies an object as visible, hidden, deleted, or not-observed
(occluded / out of frame / sub-pixel — unknown, not absent).
`RenderCamera.project_point`/`unproject_pixel` round-trip off-axis
landmarks through axial depth for perspective and orthographic
cameras. Motion correspondence comes in two forms:
`motion_between` for camera motion over a static scene and
`motion_between_scenes` when objects moved (surface points carried by
each object's world-transform delta); both invalidate vectors whose
landing pixel no longer shows the same object+face, so disocclusion
and topology change are marked, not guessed.

The query index supports incremental refit: `index.refit(scene)`
updates triangles/materials/UVs in place and refits BVH bounds
bottom-up when the visible (object, face) identity set is unchanged
(placement/material edits), returning updated-face/node counts. When
topology or visibility changed the identity set it returns `.None`
and leaves the index untouched at its old revision; rebuild with
`query_index()`.

## Limitations

- The protocol rebuilds the query index per call; `refit` is an
  engine-level API for session-held indexes.
- Self-intersection is checked within each object only, not across
  objects; use `query.distance`/`overlap_*` for cross-object contact.
- Defect edge/component analysis is O(faces²) per object in the worst
  case; very large meshes should be inspected per object after repair
  splits. Self-intersection pairs are bounds-pruned.
- Point-in-solid requires a closed, consistently wound surface; flipped
  or non-manifold objects may return parity results that reflect the
  authored winding — run `inspect.defects` first.
- Motion vectors are rigid-delta correspondence; deforming surfaces
  invalidate where the landing face differs rather than tracking
  material points through deformation. Per-object coverage fractions
  are center-ray based (sample coverage is not attributed per object).
