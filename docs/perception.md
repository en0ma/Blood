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

## Limitations

- The index is rebuilt per call (protocol) or per `query_index()`; there is
  no incremental refit for query indexes yet (the render BVH has one).
- Self-intersection is checked within each object only, not across
  objects; use `query.distance`/`overlap_*` for cross-object contact.
- Defect edge/component analysis is O(faces²) per object in the worst
  case; very large meshes should be inspected per object after repair
  splits. Self-intersection pairs are bounds-pruned.
- Point-in-solid requires a closed, consistently wound surface; flipped
  or non-manifold objects may return parity results that reflect the
  authored winding — run `inspect.defects` first.
- Motion/visibility observation buffers (RGB/depth/normal/ID) belong to
  the rendering path (M10/M16), not this module.
