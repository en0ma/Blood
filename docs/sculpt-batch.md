# Batched sculpting + remesh measurement (`blood-sculpt-batch/1`, #534)

General granular tools for high-density sculpting. An agent authors a
whole masked ridge as a batch of strokes; the engine finds affected
vertices through a spatial hash grid instead of scanning the mesh, and
replies with a bounded summary. Dense arrays stay inside the engine.

## `deform.sculpt` with `strokes`

`strokes` (1..1024) replaces the single-brush fields. Each stroke:
`{brush, center, direction?, radius, strength?, pressure? (0..4),
falloff? (smooth|linear|sharp), symmetry? {origin, normal}}`.
Brushes are the existing kinds: grab, inflate, smooth, flatten, pinch,
crease, asymmetry. Optional batch guards:

- `mask`: per-vertex weights in [0,1] at the evaluated vertex count.
- `protected`: evaluated vertex IDs (current level) that receive
  exactly zero displacement.
- `vertex_sets` + `allowed_set`: face-set sculpting by vertex set;
  vertices outside the allowed set receive exactly zero.
- `level`: multiresolution level 0..2, as with single strokes.

The batch is atomic: any invalid stroke, mask, guard or set rejects
with the scene unchanged. Strokes compose additively from the original
evaluated positions in declared order (symmetry takes the stronger
contribution per vertex, so seam vertices are never double-displaced),
and land as one non-destructive sculpt layer — local undo is removing
or negating that layer, and replaying the same batch reproduces the
same `digest`.

Reply: `entry`, `strokes`, `touched`, `candidates_checked` (vertices
the grid actually distance-tested), `brute_force_checks` (what a full
scan would have tested), `max_displacement`, `digest`, `entries`.

Native equivalents: `sculpt_batch_compute`, `sculpt_batch_undo`,
`sculpt_batch_digest`, `Scene.sculpt_batch`. A 316×316 grid
(99,856 vertices) with one local stroke touches a small fraction of
vertices and distance-tests under a tenth of the brute-force count
(native test). The 100k/1M-polygon benchmark with hardware p50/p95,
preview/undo costs and before/after crops is not yet recorded; no
checkbox is closed by this slice.

## Remesh measurement

- `remesh_deviation(before, after, threshold)`: nearest-vertex surface
  deviation mean/p95/max, plus thin-feature loss (before vertices whose
  nearest after vertex is past the declared threshold). Bounded brute
  force (≤16M pairs); larger inputs reject instead of silently sampling.
- `remesh_region_remap(before, before_sets, after)`: each after vertex
  inherits the face set of its nearest before vertex.
- `voxel_remesh_positions(positions, cell)`: one centroid per occupied
  voxel cell, deterministic order; deviation is measured, not asserted.
- `adaptive_remesh_plan(edge_lengths, target)`: split/collapse/keep
  counts against a declared target edge length — a plan, not a silent
  topology change.

## Limits

Deviation is nearest-vertex, not nearest-surface. Voxel remesh works
on point sets, not manifold extraction. Stale-handle rejection is the
existing revision guard plus level-bound layer invalidation. L6 visual
review and dedicated-hardware timing remain open.
