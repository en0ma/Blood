# Polygon modeling operations (M02)

Mesh-level operations live in `modeling.blood`; revision-guarded scene
wrappers are in `scene.blood`; agent access is through the protocol
registry (`modeling.*` in `protocol.blood`). Existing single-face/edge
operations (extrude, inset, bevel, bridge, weld, split, region offset,
loop subdivision) remain in `mesh.blood`.

## Result and remap contract

Every topology-changing operation in `modeling.blood` returns a
`ModelingResult`:

- `remap` maps each pre-operation vertex/face id to its post-operation
  id, or `.None` when removed. A collapsed vertex maps to the survivor.
- `created_faces` / `created_vertices` list new element ids explicitly.
- `removed_faces` / `flipped_faces` count removals and winding flips.

Operations are atomic: they build and validate a candidate mesh and
commit only on success, so a rejected edit leaves the mesh bit-identical.
Scene wrappers additionally require the expected scene revision, reject
subdivided/generated geometry, bump scene/geometry/mesh/topology
revisions once, and propagate state through the remap:

- Selections stamped with the pre-operation topology revision are
  rewritten element by element (removed elements drop out, duplicates
  collapse, edge selections re-validate against the new mesh) and
  re-stamped. Created faces are not auto-selected. Stale selections are
  left untouched and remain invalid, matching prior behavior.
- Per-face materials and packet origins follow surviving faces; created
  faces get no material and a self origin. Attribute arrays whose length
  does not match the pre-operation face count are cleared rather than
  left misaligned. Base UVs are cleared, as with other topology edits.

## Operations

- `Mesh.boundary_loops()` — oriented boundary rings (directed edges used
  by exactly one face, chained in face winding order), deterministic by
  smallest vertex id. `.None` when the boundary branches
  (non-manifold boundary); empty means closed.
- `Mesh.fill_boundary_loop(ring, epsilon)` / `Mesh.fill_all_holes(epsilon)`
  — hole fill. The ring is projected along its Newell normal's dominant
  axis and triangulated by the certified constrained planar
  triangulator; fill faces orient against the ring so each ring edge is
  shared by exactly two oppositely wound faces, verified before commit.
  Non-planar rims fill as a projected triangulation (no Steiner points,
  no minimal-surface fairing). Self-intersecting or degenerate
  projections reject.
- `Mesh.collapse_edge(a, b, fraction)` — simplification primitive.
  Keeps `a` at `lerp(a, b, fraction)`, removes edge faces, rewrites
  faces referencing `b`, compacts face ids. Rejects link-condition
  violations, duplicate/degenerate/normal-flipping results, non-manifold
  edges, and interior edges that would pull a boundary vertex inside.
- `Mesh.simplify(target_faces)` — greedy shortest-edge collapse at
  midpoints, deterministic `(length, a, b)` tie-breaking, full validity
  checks per step, composed remap. Stops when no edge collapses
  legally; partial progress is reported via the resulting face count
  and `removed_faces`, never hidden. Cost is quadratic-or-worse in
  face count — modeling-scale meshes, not streaming LOD.
- `Mesh.simplify_quadric(target_faces)` — Garland-Heckbert quadric
  error simplification: area-weighted plane quadrics per vertex,
  edges collapse in quadric-cost order at the lowest-cost of five
  positions along the edge, same validity checks and remap as
  `simplify`. Flat regions collapse first; creases and silhouettes
  survive longest. Protocol: `modeling.simplify` with
  `method: "quadric"` (default `"shortest"`).
- `Mesh.remesh_isotropic(target_faces, iterations)` — Loop-refine
  while below target (max 3 levels), quadric-simplify to target,
  then tangential relaxation rounds projected back onto the
  original surface (boundary vertices fixed), evening edge lengths
  without shrinking the shape. Returns before/after
  `EdgeLengthStats` (mean, coefficient of variation, min, max) so
  isotropy is measured. Protocol `modeling.remesh`; scene wrapper
  rejects modifier/sculpt stacks (bake first) and clears UVs, face
  materials and attributes rather than misaligning them.
- `Mesh.repair_orientation()` — breadth-first winding unification per
  connected component (smallest face id keeps its orientation).
  Rejects non-manifold edges and non-orientable components.
- `Mesh.repair_mesh(epsilon)` — drop degenerate (area measure at or
  below `epsilon`) and exact-duplicate faces, then unify winding.
  Removal can open holes; pair with `fill_all_holes` for a closed
  result.

- `Mesh.bevel_manifold_edge(a, b, fraction)` — general bevel of a
  manifold edge in an open or closed mesh (the older
  `Mesh.bevel_edge` remains the isolated two-triangle patch chamfer).
  The four outer edges are split at `fraction` toward the opposite
  vertices, neighbouring faces subdivide along the splits (no
  T-junctions), and the edge faces are replaced by endpoint corner
  caps plus a triangulated chamfer quad. A closed manifold stays
  closed; the two edge faces remap to their surviving corner faces
  so selections/materials survive. When an opposite face exists at
  an endpoint (tetrahedron), that endpoint truncates and may become
  isolated. `fraction` measures along outer edges, not perpendicular
  width, and the chamfer quad may be non-planar.
- `Mesh.bridge_edges_result(a, b, c, d)` — bridge two oriented
  boundary edges, returning the identity-remap result.
- `Mesh.bridge_loops(ring_a, ring_b)` — bridge two equal-length
  boundary loops with a quad strip; correspondence is the
  minimum-total-squared-distance rotation of the reversed second
  loop, deterministic on ties. Unequal loops reject.

Scene wrappers: `Scene.fill_holes`, `Scene.collapse_edge`,
`Scene.simplify_mesh`, `Scene.simplify_mesh_quadric`,
`Scene.remesh_mesh`, `Scene.repair_mesh`, `Scene.bevel_edge`
(general manifold bevel), `Scene.bridge_edges` and
`Scene.bridge_loops` (all `expected_revision`-guarded and
selection/material/attribute propagating; `repair_mesh` returns
false with no state change on an already-clean mesh). Validated on
a reopened housing in `modeling2_tests.blood`: bevel and bridge
after `blood-project/1` save/open preserve face/vertex/edge
selections (the beveled edge itself drops out), face materials and
unrelated object ids.

Protocol operations: `modeling.fill_holes`, `modeling.collapse_edge`,
`modeling.simplify`, `modeling.remesh`, `modeling.repair`,
`modeling.bevel`,
`modeling.bridge`, `modeling.bridge_loops`, returning object id,
face and vertex counts, and the new scene revision. They compose
with `transaction.batch` atomicity.

## Limitations / remaining M02 gaps

- Simplification is not attribute-aware; UV/material seams do not
  constrain collapse choice. Quadric cost samples five positions
  along the edge rather than solving the optimal point.
- Hole fill has no Steiner points or fairing; strongly non-planar or
  self-overlapping projections reject instead of approximating.
- No adaptive (curvature-sized) remeshing, loop cut, knife, or multi-edge
  bevel (single manifold edge only, fraction along outer edges
  rather than perpendicular width, no bevel profile segments);
  region extrude/inset exist as `region_offset` without remap
  results or selection propagation. Loop bridging requires
  equal-length loops.
- Modeling operations do not yet return created-element selections to
  protocol callers; remaps are available at the mesh API level only.
- Performance evidence is functional only; no large-mesh modeling
  benchmarks yet.

## Shell census (foundation depth)

`Mesh.shells()` / `Mesh.pinched_vertices()` / protocol
`modeling.shells` report the shell decomposition described in
`docs/solid-booleans.md` (pinched multi-shell contract). Named
attributes propagate through modeling edits (`fill_holes`,
`collapse_edge`, `simplify_mesh`, `repair_mesh`) via the attribute
remap; if propagation cannot align values with the new topology the
attribute set is cleared rather than left misaligned.

`modeling.shells` also returns a degeneracy census
(`Mesh.degeneracy_report`): classification 0 clean, 1
pinched-but-valid, 2 edge-pinch/non-manifold edge (reject, edges
named), 3 near-degenerate features at the given epsilon (short
edges, tiny faces), 4 invalid/open — plus pinch vertices,
boundary-edge count and minimum edge length / face area, so an
agent can check placement before attempting a Boolean (#104).
