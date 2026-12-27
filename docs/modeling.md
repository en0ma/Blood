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
  and `removed_faces`, never hidden. No quadric error metric yet, and
  cost is quadratic-or-worse in face count — modeling-scale meshes, not
  streaming LOD.
- `Mesh.repair_orientation()` — breadth-first winding unification per
  connected component (smallest face id keeps its orientation).
  Rejects non-manifold edges and non-orientable components.
- `Mesh.repair_mesh(epsilon)` — drop degenerate (area measure at or
  below `epsilon`) and exact-duplicate faces, then unify winding.
  Removal can open holes; pair with `fill_all_holes` for a closed
  result.

Scene wrappers: `Scene.fill_holes`, `Scene.collapse_edge`,
`Scene.simplify_mesh`, `Scene.repair_mesh` (all
`expected_revision`-guarded; `repair_mesh` returns false with no state
change on an already-clean mesh).

Protocol operations: `modeling.fill_holes`, `modeling.collapse_edge`,
`modeling.simplify`, `modeling.repair`, returning object id, face and
vertex counts, and the new scene revision. They compose with
`transaction.batch` atomicity.

## Limitations / remaining M02 gaps

- No quadric-error or attribute-aware simplification; UV/material seams
  do not constrain collapse choice.
- Hole fill has no Steiner points or fairing; strongly non-planar or
  self-overlapping projections reject instead of approximating.
- No remeshing (isotropic/adaptive), loop cut, knife, or multi-edge
  bevel; region extrude/inset exist as `region_offset` without remap
  results or selection propagation.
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
