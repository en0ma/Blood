# UV and geometry attributes (M03)

Implementation: `attributes.blood`, tests: `attributes_tests.blood`.
Scene entry points: `Scene.unwrap_uv` / `Scene.uv_report`
(revision-guarded, atomic). Protocol: `uv.unwrap` (mutating) and
`uv.report` (read-only) in the operation registry.

## Attribute domains

`AttributeSet` holds named scalar (`f64`) and color (`Vec3`)
attributes in three domains:

| Domain | Elements | Notes |
| --- | --- | --- |
| 0 vertex | one per vertex | smooth fields, vertex colors |
| 1 corner | one per face corner (`face * 3 + corner`) | seams / hard edges carry distinct values at a shared vertex |
| 2 face | one per face | tags, per-face material-like data |

Values are `Option` per element: `.None` means unauthored and is
preserved through conversion and propagation rather than filled with
zero. `AttributeSet.valid(vertices, faces)` checks unique names,
domains, exact counts and finiteness.

Domain conversion (`convert_scalar` / `convert_color`) replicates
vertex/face values to corners and averages authored values in the
other directions; elements with no authored source stay `.None`.
`attribute_sample_scalar` / `attribute_sample_color` evaluate a face
at barycentric coordinates (all three corners must be authored for
vertex/corner domains). `attribute_transfer_scalar` /
`attribute_transfer_color` copy vertex values between meshes by
nearest vertex (lowest source index wins ties; an unauthored nearest
source transfers as `.None`).

## Propagation through topology changes

- `AttributeSet.propagate_modeling` consumes a `ModelingResult`
  (collapse, hole fill, simplify, repair): surviving elements keep
  values, created elements are `.None`, removed elements drop out.
  Several old vertices mapping to one survivor (edge collapse) average
  their authored values. Corner values follow their vertex through
  the remap, so flipped surviving faces keep values on their vertices.
- `AttributeSet.propagate_boolean` consumes per-face `FaceOrigin`s:
  face values copy from the origin face, corner values are
  barycentrically interpolated inside the origin face so split faces
  keep a continuous field across the cut, and vertex values transfer
  only at exactly coincident positions (split vertices are new points;
  use the corner domain for continuous fields). Faces from other
  objects get `.None`.

## UV unwrap

`Mesh.unwrap_uv(method, center, axis, scale)` returns per-face corner
UVs plus the island partition and seam edges implied by them:

| Method | Mapping |
| --- | --- |
| 0 planar | project onto the plane through `center` perpendicular to `axis` |
| 1 box | dominant face-normal axis, orientation-preserving per-side mapping |
| 2 cylindrical | around `axis` through `center`; u in turns, v axial distance |
| 3 spherical | around `center`, `axis` is the pole; u in turns, v pole-to-pole fraction |

Faces crossing the cylindrical/spherical u seam are shifted by one
turn so each face stays contiguous; the seam then appears in `seams`
and splits islands. `uv_seam_edges` and `uv_islands` recompute seams
and islands for any layout. Rejections: empty mesh, unknown method,
non-positive scale, zero axis, non-finite input, vertices on the
cylinder axis or at the sphere center.

## Island packing

`pack_uv_islands` shelf-packs islands into the unit square
(deterministic order: descending height, then smallest face id;
uniform scale preserves relative texel density) and verifies the
result with `uv_packing_certified` before returning: all UVs inside
the unit square and island bounding boxes pairwise separated by the
requested padding. Failure to certify returns `.None`, never an
overlapping layout. `uv_packing_certified` is public so layouts from
any source can be checked before texturing. Occupancy is the summed
island bounding-box area after scaling (a 2×2×2 box unwrap packs at
≈0.66 occupancy with 0.01 padding).

## Measurement and tangents

`uv_distortion` reports assigned/mirrored/degenerate face counts,
UV-area/surface-area ratio extremes and mean, worst anisotropy
(Jacobian singular-value ratio; 1.0 is conformal), and exact pairwise
UV overlap area between faces that do not share a mesh edge.
`face_tangent_frame` derives an orthonormal tangent/bitangent/normal
frame from geometry + UV gradient with handedness −1 for mirrored
UVs; `Mesh.vertex_tangents` averages face tangents per vertex and
orthogonalizes against the vertex normal.

## Limitations

- Unwrap methods are projection-based. There is no conformal /
  angle-based (LSCM/ABF) flattening, no seam cutting by angle or
  user-marked seams, and no distortion-driven island splitting yet;
  box/cylindrical/spherical seams follow the projection, not the
  asset's feature edges.
- Packing is shelf layout over island bounding boxes, not
  rectangle-optimal or shape-aware nesting; occupancy is bounded by
  bounding-box waste.
- Overlap measurement is O(F²) pairwise; very large meshes should
  sample or partition by island first.
- Vertex tangents smooth across UV seams by vertex; use
  `face_tangent_frame` where seam-exact frames matter.
- `Scene.unwrap_uv` requires an unsubdivided object whose evaluated
  faces are its mesh faces, so island topology is the authored
  topology; generated/subdivided geometry must be baked first.

## Conformal unwrap, seam cutting, scene attributes (foundation depth)

`Mesh.unwrap_uv_conformal(seams)` is a least-squares conformal
(LSCM) flattening: islands are face components across non-seam
edges, each island is solved with barycentric-gradient conformal
residuals weighted by sqrt(area), two farthest chart vertices pinned,
Jacobi-preconditioned conjugate gradients on the normal equations
(matrix-free), reporting islands, seams used, flipped faces, worst
residual and iterations. Closed islands (no boundary edge) get
automatic seam cuts from a dual spanning tree: tree adjacencies stay
glued, every other shared edge becomes a seam, so the chart unfolds
like a net with bounded anisotropy. Seam cutting is explicit:
`Mesh.seam_edges_by_angle(threshold)` returns feature edges whose
dihedral angle exceeds the threshold, `Mesh.seam_path(a, b)` returns
a deterministic shortest edge path, and marked seams are validated
against the mesh edge set. Scene/protocol surface:
`Scene.unwrap_uv_conformal` and `uv.unwrap_conformal` (marked seams
and/or `angle_threshold`, optional island packing, revision-guarded
atomic).

Named attributes now live on scene objects. `attribute.set_scalar` /
`attribute.set_color` / `attribute.remove` / `attribute.inspect`
manage scalar/color sets over vertex/corner/face domains with
authored-vs-not-authored (null) values preserved. Attributes persist
in `blood-project/1` authored documents (record omitted when empty,
so attribute-free documents stay byte-identical; staged open
validates names, domains, counts, masks and finiteness), propagate
through modeling edits and Boolean results (merged from both
operands through face origins), and copy on object duplicate.
Subdivided/generated geometry rejects attribute authoring until
baked. Interchange export of named attributes is covered below.

Large-mesh hot paths are near-linear: seam edges via one sorted
edge-face record pass, distortion overlap via a UV-space uniform
grid with exact triangle-area decisions (identical results to the
former pairwise scan), duplicate-face detection via sorted vertex
triples, island/shell ordering via merge sort, and no per-edge mesh
clones in seam/island loops. Fixtures at 32,768 faces run inside the
per-test timeout; benchmarks are in `foundation_benchmarks.blood`
(shared-VM numbers, not dedicated-hardware p95).

Measured on the shared VM (Blood v0.0.22, `-O3`, bench medians, not
dedicated-hardware p95): 32,768-face grid seam edges ~6.9 ms,
distortion overlap ~77.9 ms, duplicate faces ~1.4 ms, shell census
~8.4 ms; 2,048-face conformal unwrap ~73.6 ms.

## Channels through generated geometry and interchange (acceptance depth)

Authored channels stay on the cage mesh and are never baked into
generated geometry. `Scene.evaluated_attributes` (protocol
`attribute.evaluated`, read-only) derives the channel set for the
evaluated mesh on demand, one Loop pass at a time in
`loop_subdivide_creased` vertex/face order: vertex channels keep
original values and average edge endpoints (unauthored unless both
endpoints are authored), corner channels average each face's own
corners so seam discontinuities survive, and face channels copy to
all four children. Cage channels remain editable while subdivided
(counts always match the cage), lowering the level restores the
exact cage set, and `attribute_set_digest` pins a set for
round-trip comparison.

Interchange preserves named channels without destructive baking:

- USDA primvars keep the original domain (vertex / faceVarying /
  uniform) plus authored masks, now including subdivided objects
  whose primvars carry the evaluated channels.
- glTF exports every channel as a per-corner custom attribute
  `_NAME` (SCALAR/VEC3, unauthored corners zero) on each primitive,
  with mesh extras `blood_attributes` records carrying the exact
  name, kind, source domain and per-corner authored mask. Import
  reconstructs corner-domain channels with values and masks
  preserved per corner (glTF primitives are corner-expanded, so
  vertex/face domains normalize to corner); external `_NAME`
  attributes and `COLOR_0` import as authored corner channels.
  Malformed extras or a channel missing from a primitive reject
  the import atomically.
- Scene JSON (`blood-scene/1`) carries exact domains, values and
  masks in an `attributes` record, omitted when empty so
  attribute-free documents stay byte-identical.

Remaining gaps: OBJ/PLY/STL still drop named channels (declared in
`io.losses`); modifier/cloner-generated topology beyond
subdivision does not yet derive channels; independent visual
review and dedicated-hardware timing remain open.

