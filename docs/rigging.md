# Rigging and skinning (M07)

Joint hierarchies, bind poses, skin weights, FK/IK and skinning for
character work, driven through the same typed, revision-guarded
operations as the rest of the engine. Implementation: `rig.blood`;
tests: `rig_tests.blood`.

## Model

- A `Skeleton` is authored data: joints in append-only order (parents
  always precede children, so hierarchy cycles are unrepresentable),
  each with a rest-local transform, a pose delta (rotation about the
  joint origin plus a translation offset) and an optional twist limit.
- Rest world transforms are the bind pose; inverse bind matrices and
  per-joint skin matrices (`pose_world * inverse_bind`) are derived, and
  are identity at rest.
- `SkinWeights` holds per-vertex influences: 1..=8 per vertex, finite
  non-negative weights summing to 1. `skin_normalize_influences` merges
  duplicates, prunes to the largest influences and normalizes
  deterministically (weight descending, joint ID tie-break).
- `skin_weights_auto` assigns inverse-distance weights to joint origins
  in rest pose. Segment distance was rejected: a leaf joint's parent
  segment ends at the leaf origin, so end vertices tie between parent
  and leaf.
- Skinning modes: linear blend (0) and dual quaternion (1). Dual
  quaternion preserves cross-section radius under twist where linear
  blend collapses it (candy-wrapper); scale in skin matrices is stripped
  by basis normalization in dual-quaternion mode.
- Poses capture/apply/blend (`Pose`, `pose_blend` with slerp) and
  roundtrip exactly. Joint limits clamp the twist component about a
  joint-local axis while preserving swing.

## IK

- `Skeleton.solve_two_bone`: analytic law-of-cosines for
  root -> mid -> end chains with a pole position selecting the bend
  plane. Unreachable targets stretch the chain toward the target.
- `Skeleton.solve_fabrik`: FABRIK position passes over any
  root-to-descendant chain, segment lengths preserved, then swing
  rotations applied root-first.
- Both return the final end-effector distance to target. Joint limits
  may leave residual error; it is reported, never hidden.

## Scene integration

`Scene.add_rig` binds a skeleton and weights to a source object,
capturing bind vertices from its authored mesh, and materializes the
deformed mesh into a new output object at the source's world transform.
Pose/IK/evaluate operations rewrite only the output object's vertices,
so face IDs, materials and UVs survive pose changes. All operations are
atomic and revision-guarded; checkpoint rollback removes rigs created
after the checkpoint.

Protocol operations: `rig.create` (joints with parent/origin/Euler
rotation/limit, `"auto"` or explicit per-vertex weights, skin mode),
`rig.pose`, `rig.ik` (reports `error` and `reached`), `rig.inspect`.

## Limitations

- Bind vertices are captured at `add_rig`; later source topology edits
  do not rebind. Re-create the rig after topology changes.
- The output object does not follow source transform changes until
  `evaluate_rig` refreshes it.
- No corrective blend shapes, pose-space deformation, muscle/skin
  sliding, or weight painting UI semantics yet (M24 character depth).
- No IK/FK blending, pole-vector constraints as scene objects, or
  constraint stack yet; solvers act directly on pose deltas.
- Dual-quaternion mode assumes rigid skin matrices (uniform scale is
  normalized away); non-uniform joint scale needs linear blend.
- Auto weights are a starting point, not production weight painting:
  no geodesic distance, no volume preservation, no smoothing pass.
