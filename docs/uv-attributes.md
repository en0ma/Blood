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
- Attributes are not yet stored on scene objects or serialized;
  `AttributeSet` is the in-memory contract that propagation uses, and
  scene integration currently covers UV unwrap/report. Persisting
  named attributes through the scene lifecycle and interchange (M13)
  remains open.
- `Scene.unwrap_uv` requires an unsubdivided object whose evaluated
  faces are its mesh faces, so island topology is the authored
  topology; generated/subdivided geometry must be baked first.
