# Rigging, skinning and character depth (M07 + M24)

Joint hierarchies, bind poses, skin weights, FK/IK and skinning for
character work, driven through the same typed, revision-guarded
operations as the rest of the engine. Implementation: `rig.blood` (M07) and `character.blood` (M24, #167);
tests: `rig_tests.blood`, `character_depth_tests.blood`, `character2_tests.blood`.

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
  blend collapses it (candy-wrapper). Scale and shear (M24 slice 3):
  each skin matrix's polar stretch is weight-blended and applied in
  bind space before the rigid blend — exact for a single influence
  for any invertible skin matrix (see slice 3 below).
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

## Character depth slice 2 (M24, #167)

- **Rig-pose animation channels**: channel `30 + joint*6 + component`
  (0..2 pose rotation Euler XYZ radians, 3..5 pose translation),
  target = rig ID; protocol `animate.bind` with `channel:
  "rig.rotation.x"` etc. plus `joint`. Evaluating an animation
  re-solves each touched rig's constraint stack and re-skins inside
  the same atomic evaluation, so `render.sequence` animates
  characters per frame with no agent posing (the character-short
  gap). Drivers may also write rig channels.
- **BVH/mocap import**: bounded parser (`bvh_parse`, 16 MiB / 100k
  frames), ROOT/JOINT/End Site, any channel subset/order, rotations
  in degrees composed in listed order, root position absolute,
  non-root position additive, unit `scale`. `rig.bvh_import` turns a
  clip into Euler-unwrapped linear rig-channel keys on a new
  animation asset (`joint_map`, skip = rig joint count for end
  sites). `rig.contacts` detects planted intervals (height + speed
  thresholds, gap merge, min length) from clip joint tracks.
- **Muscles + skin sliding**: bind-space segment deformer driven by
  insertion-joint contraction; radial belly bulge
  (`sin(pi*t)` profile) plus slide along the segment, smooth
  falloff, applied before skinning. Kinematic approximation, not
  volume-preserving simulation.
- **Pose-space deformer volumes**: normalized Gaussian RBF over
  driver-joint pose samples (exact at samples), masked by a
  bind-space sphere with smooth falloff.
- **Templates**: humanoid (24 joints), quadruped (20), biped (17),
  scaled by height, with joint names and mirror pairs
  (`rig.template` creates a weighted rig in one op).
- **Weight strokes**: Jacobi smoothing over mesh adjacency and
  mirror-copy across `x = plane_x` through joint pairs, both atomic
  (`rig.smooth_weights`, `rig.mirror_weights`).
- **Scene-object constraint targets**: `target_object` on
  parent/point/orient/aim constraints resolves from the object's
  world transform at every solve (parent maintain-offset captures
  the object-relative offset); the rig output object itself rejects
  as a target. Muscles, pose volumes and object targets persist in
  `blood-project/1`, emitted only when present.

## Character depth slice 3 (M24, #167)

- **Facial landmark solver** (`rig.facial_solve`): least-squares
  blend-shape weights matching authored landmark targets in bind
  space (`landmarks: [[vertex, x, y, z, weight?], ...]`, up to 4096
  landmarks / 128 shapes). Ridge regularization (`ridge`, default
  1e-6) keeps unobservable shapes (driver factor 0 at the current
  pose) at weight 0; the authored [-4, 4] weight bounds are enforced
  by an active-set loop. Weights install as one atomic
  revision-guarded edit; the result reports `weights`,
  `residual_rms` and `max_residual` in bind-space meters. Muscle /
  pose-volume deltas and skinning apply after shaping and are not
  part of the landmark fit.
- **BVH key reduction**: `rig.bvh_import` with
  `rotation_tolerance` / `translation_tolerance` reduces each
  component series with Douglas-Peucker (endpoints kept, measured
  interpolation error at original frames never exceeds the
  tolerance) and reports `keys_before`, `keys_after`,
  `max_rotation_error` and `max_translation_error`. Without
  tolerances the import is unchanged (one key per frame).
- **Iterative conflicting-lock solving** (`rig.solve_constraints`):
  the first pass is exactly the slice-1 stack solve, so
  non-conflicting stacks (including intentional partial-weight
  residuals) are unchanged. When enabled constraints conflict
  (same or ancestor-related joints, or one targeting a joint the
  other constrains) and the true final residual exceeds
  `tolerance`, further passes alternate direction with relaxed
  weights (0.5 while the residual improves, then diminishing
  harmonically once it plateaus), converging to a compromise — two
  point locks on one joint settle at their midpoint instead of
  last-wins. Reports true final `residual`, `passes` and
  `converged`. Every rig commit path (pose/IK edits, constraint
  add/apply, animation evaluation) solves iteratively, so locks
  hold as compromises through animation. `rig_constraint_residual`
  measures a constraint's true final residual (meters / radians).
- **Shear-exact dual-quaternion skinning**: each skin matrix is
  split by polar decomposition `M = R * S` (scaled Schulz
  iteration); the rigid dual-quaternion blend uses `R` and the
  weight-blended symmetric stretch `S` (non-uniform scale and
  shear) applies in bind space first. Single-influence DQS now
  equals linear blend exactly for any invertible skin matrix.
  Singular or reflection bases fall back to diagonal basis-length
  scale.

## Rigging acceptance depth (M07, #110)

- **Continuous-skin validation** (`rig_skin_continuity`,
  `Scene.rig_validate`, protocol `rig.validate`, read-only):
  sweeps one joint from its current pose through a bounded
  rotation in equal steps, re-skinning with the full corrective
  stack (blend shapes, muscles, pose volumes) at every sample,
  and reports measured continuity instead of asserting it:
  largest per-step vertex movement and per-radian rate, edge
  stretch/compression ratios against bind, worst face-normal
  deviation against bind and locally flipped-face count
  (normal reversing between consecutive samples), signed-volume ratio range,
  the corrective stack's own displacement and its per-step
  change (a corrective that snaps on reads as a step that does
  not shrink with sampling), the static weight gradient across
  mesh edges (a hard weight boundary reads L1 = 2), weight-sum
  error and rest-pose identity error. Deterministic and
  read-only: authored pose, revision and output are untouched.
- **Weight propagation through modelling edits**:
  `skin_weights_remap` carries weights through a `MeshRemap`
  (compact/delete/weld): welded targets average their sources,
  deleted sources drop, and new vertices with no source are
  returned by ID in `unresolved` with a placeholder influence —
  named, never silently invented. `blend_shape_remap` does the
  same for corrective deltas. `skin_weights_edge_insert` /
  `blend_shape_edge_insert` grow weights and deltas for a vertex
  inserted on an edge (`Mesh.split_edge`) by endpoint
  interpolation, so a topology edit mid-rig keeps the skin
  continuous without a full rebind.
- **Reload evidence**: the humanoid template rig animated
  through rig channels saves/reopens at sampled frames with
  joint IDs/worlds, weights, bind vertices, skin vertices and
  vertex normals identical, and one control change leaves
  unaffected branches untouched (`rigging2_tests.blood`).

## Automated rig stress suite (#537)

- **Stress report** (`rig_stress`, `Scene.rig_stress`, protocol
  `rig.stress`, read-only, `blood-rig-stress/1`): deterministic
  single-joint sweeps (5 fractions per joint, 3 above 64 joints)
  plus seeded combined poses up to the declared pose count
  (default 128, 16..1024; singles may exceed it and the report
  says so). Joints with an authored twist limit sweep that limit
  about its axis; joints without one sweep the declared
  `sweep_angle` fallback (default 0.6 rad) about a deterministic
  x/y/z axis cycle, so coverage is documented per joint
  (`limit_joints`, `fallback_joints`, `joints_covered`) instead of
  silently skipping unlimited joints. Combined poses include each
  joint with seeded probability at cycling amplitude scales,
  always inside the same per-joint range, evaluated from rest
  through the full corrective stack.
- **Metrics and thresholds**: worst pose (first maximum stretch),
  edge stretch/compression, signed-volume ratio range, flipped
  faces on single-joint sweeps, degenerate faces, adjacent weight
  gradient and weight anomalies, bind topology defects (winding
  conflicts, non-manifold edges, duplicate faces; boundary edges
  reported separately because open shells are deliberate), and
  temporal jump between adjacent fractions inside a sweep.
  Violation counts gate on caller-declared thresholds and are
  never relaxed; `clean` requires zero violations, zero topology
  defects and zero skipped poses. Poses past the declared
  `max_vertex_poses` work budget are counted in `skipped_poses`,
  and the replay `digest` (exact string over protocol) is stable
  for identical inputs and changes with the seed.
- **Defect injection**: `rig_stress_inject_weight_defect` pins one
  vertex to a joint (misweighted elbow), `rig_stress_inject_topology_defect`
  reverses one face winding, and `rig_stress_inject_joint_defect`
  offsets one joint pivot. Each is pure, is detected against a
  clean control in `rig_stress_tests.blood`, and repairs with
  existing tools (`skin_weights_smooth`, reversing the face again,
  restoring the skeleton).
- **Remaining gaps**: no penetration/contact or seam-gap checks,
  no corrective-shape-specific isolation beyond the shared stack,
  no replayable crops, and no independent visual review; eyelid,
  jaw, shoulder and non-human coverage depends on the rig under
  test declaring those joints/limits. Partial delivery, Refs #537.

## Limitations

- Bind vertices are captured at `add_rig`; topology edits need an
  explicit `rig.rebind` (blend shapes are never silently resized).
  Weight/delta propagation helpers (`skin_weights_remap`,
  edge-insert interpolation) prepare the replacement weights for
  that rebind; unresolved vertices from a remap must be painted
  or auto-weighted by the caller. Continuity validation sweeps
  one joint at a time — multi-joint pose-space coverage and
  independent visual review remain open.
- The output object does not follow source transform changes until
  `evaluate_rig` refreshes it.
- Muscle bulge/slide and pose volumes are kinematic bind-space
  approximations: no volume preservation, no collision between
  muscles, RBF interpolation is normalized (Shepard), not a solved
  linear system, and samples are authored per-vertex deltas.
- No pole-vector scene objects. Conflicting locks converge to a
  compromise iteratively, but the solver is relaxed Gauss-Seidel,
  not a global optimum: deep chains may need many passes, and the
  compromise is approached asymptotically (residual reports the
  true final error).
- BVH import is one clip per animation asset with linear keys (key
  reduction bounds component error at original frames; no
  FBX/mocap streaming); contact detection is threshold-based on one
  joint track. The facial solver fits bind-space landmarks only —
  no posed-space or image-space landmark tracking. Template
  proportions are starting points, not anatomical data.
- Dual-quaternion stretch blending is exact for a single influence;
  multi-influence shear blends the stretch matrices linearly, which
  is smooth but not volume-preserving.
