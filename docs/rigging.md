# Rigging, skinning and character depth (M07 + M24)

Joint hierarchies, bind poses, skin weights, FK/IK and skinning for
character work, driven through the same typed, revision-guarded
operations as the rest of the engine. Implementation: `rig.blood` (M07) and `character.blood` (M24, #167);
tests: `rig_tests.blood`, `character_depth_tests.blood`.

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
- `skin_weights_geodesic` (M24) measures distance along the mesh
  surface (Dijkstra over face edges seeded nearest each joint), so
  influence does not bleed through empty space between limbs.
  Disconnected components fall back to Euclidean distance per joint.
- Skinning modes: linear blend (0) and dual quaternion (1). Dual
  quaternion preserves cross-section radius under twist where linear
  blend collapses it (candy-wrapper). Non-uniform scale (M24): a
  weight-blended per-axis scale from skin-matrix basis lengths is
  applied in bind space before the rigid blend — exact for a single
  influence with orthogonal skin-matrix columns (the usual TRS case),
  a smooth approximation under shear.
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
rotation/limit, `"auto"`/`"geodesic"` or explicit per-vertex weights,
skin mode), `rig.pose`, `rig.ik` (reports `error` and `reached`),
`rig.inspect`, and the M24 operations listed below.

## Character depth (M24, #167)

- **Blend shapes**: per-bind-vertex deltas applied before skinning
  (`bind + sum(weight * driver_factor * delta)`, then skin). A driver
  joint makes a shape pose-space corrective: the factor ramps 0..1 as
  the driver pose rotation goes 0..`driver_angle`. Weights in [-4, 4].
  Facial shapes are undriven shapes with authored weights.
- **IK/FK blending**: `solve_ik_fk_blend` slerps every joint between
  the current FK pose and the IK solution; blend 0 is FK exactly,
  blend 1 is full IK, switching is continuous.
- **Constraints**: parent (follow target joint, optional maintained
  offset), point (joint origin to a world target — foot/hand contact
  lock), orient (world orientation to a target rotation or joint),
  aim (local axis toward a target). Stack solves in order after every
  pose/IK commit; residual (meters or radians) is reported.
- **Rebind**: after source topology edits, `rebind_rig` recaptures
  bind vertices, rebuilds output topology under stable IDs and
  installs new weights. Blend shapes must match the new vertex count
  or the rebind rejects atomically. `set_rig_weights` replaces weights
  as one atomic edit (weight-painting stroke semantics).
- **Retargeting**: rest-relative world-space rotation transfer
  (`dest_world = source_world * source_rest^-1 * dest_rest`), root
  translation scaled by mapped rest bone-length proportion (or an
  explicit scale). Destination limits clamp on apply. Planted-foot
  drift after retarget is bounded by adding a point constraint, which
  then holds through subsequent pose edits.
- **Authored persistence**: rig assets (skeleton rest/pose/limits,
  weights, bind vertices, blend shapes + drivers + weights,
  constraint stack) round-trip through `blood-project/1`; deformed
  output vertices are derived and rebuilt on open. Rig-free documents
  stay byte-identical to earlier writers.
- Protocol: `rig.blend_shape`, `rig.blend_weight`, `rig.constraint`,
  `rig.ik_fk`, `rig.rebind`, `rig.retarget`, plus `"geodesic"` weights
  in `rig.create` and shape/constraint counts in `rig.inspect`.

## Limitations

- Bind vertices are captured at `add_rig`; topology edits need an
  explicit `rig.rebind` (blend shapes are never silently resized).
- The output object does not follow source transform changes until
  `evaluate_rig` refreshes it.
- No muscle/skin sliding, pose-space deformer volumes beyond
  driver-ramped blend shapes, or weight smoothing/volume preservation.
- Constraints target joints/positions in rig space, not scene objects;
  no pole-vector scene objects. Constraint order is stack order; no
  iterative multi-pass solving for conflicting locks (residual shows it).
- Retargeting maps joint roles explicitly; no BVH/mocap import yet,
  no contact-interval detection (locks are authored), no facial
  landmark solver. Character templates are data the agent authors,
  not a bundled library.
- Dual-quaternion scale handling is approximate under shear (see above).
