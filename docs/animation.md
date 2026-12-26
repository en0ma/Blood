# Animation curves, layers and bindings (M06)

Implementation: `animation.blood` (curves/layers/clips/bake + scene
assets), protocol access via `animate.*` operations in
`protocol.blood`, tests in `animation_tests.blood`. Issue: #109.
The original linear/step `Track` and pose `Motion` APIs remain.

## Model

A `Curve` is authored keyframe data: sorted `CurveKey`s (insert at any
time, replace by time, remove by time) plus independent pre/post
extrapolation modes. Sampling is a pure function of (curve, time) with
binary-search segment lookup, so random-access frame evaluation is
deterministic and order-independent. `Curve.derivative` is the analytic
derivative, not a finite difference.

Interpolation is per key, governing the segment to the next key:

| Kind | Semantics |
| --- | --- |
| `linear` | straight interpolation |
| `step` | hold the key value until the next key |
| `bezier` | cubic Hermite with explicit in/out tangent slopes (value/second) |
| `auto` | cubic Hermite with Catmull-Rom slopes from neighbouring keys (one-sided at the ends); derivative is continuous at keys |

Extrapolation, independently before the first and after the last key:

| Mode | Semantics |
| --- | --- |
| `clamp` | hold the end value (derivative 0) |
| `linear` | extend the end slope |
| `loop` | repeat the key range |
| `pingpong` | repeat mirrored; derivative negates on mirrored cycles |
| `cycle_offset` | loop plus the end-to-end value delta per cycle |

A `LayerStack` blends weighted `AnimLayer`s over a base value in order:
`override` (weighted mix), `additive`, `multiply`. An `AnimClip`
places a curve on a timeline (`local = (t - start) * speed + offset`,
negative speed plays in reverse) with an optional remap curve over
local time; `Curve.sample_remapped` exposes the same composition
directly. `bake_stack` produces a uniform `BakedCurve` cache;
sampling it linearly interpolates baked points (an approximation whose
error shrinks with sample rate) and clamps outside the baked range.

Limits: 100,000 keys per curve, 64 layers per stack, 4,096 bindings
per animation, 1,000,000 bake samples.

## Scene bindings

An `AnimationAsset` stored on the scene holds parameter bindings,
evaluated together by `Scene.evaluate_animation(expected, id, time)`:
atomic (staged; an out-of-range sampled value rejects the whole
evaluation with the scene unchanged), revision-guarded, one revision
bump per evaluation, and part of checkpoint/rollback. Binding a
channel captures the slot's current value as its base; `override`
replaces the slot with the sampled stack value, `additive` adds to the
captured base. One binding per (channel, target) per animation.

Channels: object `position.x/y/z`, object `scale.x/y/z` (basis column
length; direction preserved, value must be > 0), material
`roughness`/`metallic`/`base.r/g/b` (must stay in [0, 1]),
`emission.r/g/b` (>= 0), and `light.intensity` (>= 0). Hierarchy is
respected: animating a parent moves children through the existing
world-transform composition. `Scene.animation_binding_value` samples a
binding purely, without mutating the scene.

## Protocol

- `animate.create` — new empty animation asset.
- `animate.bind` — channel name, target ID, mode, stack base and
  layers `[{weight, mode, pre, post, keys: [{time, value, interp,
  in_tangent, out_tangent}]}]`.
- `animate.evaluate` — apply all bindings at a time (mutating).
- `animate.sample` — sampled binding values at a time (read-only).
- `animate.inspect` — binding list, stored time, evaluation count.

Mutations require `expected_revision` and are checkpoint-wrapped like
every other registry operation.

## Limitations / remaining M06 gaps

- Scalar parameter animation only: no quaternion/rotation-channel
  tracks in bindings (pose `Motion` still covers TRS keyframes
  separately), no constraints (aim/parent/spring), no NLA clip
  blending beyond layer stacks, no motion-clip library or retargeting
  (M25), no curve editor operations (key move/scale/retime as a batch,
  tangent breaking is authored data only).
- No serialization of curves/animations yet (M13 interchange); assets
  live in scene state and checkpoint/rollback only.
- Cloner effector parameters are not bindable channels yet; animate
  clone instances or re-evaluate cloners at times instead.
- Bake cache is uniform-rate only and not stored on the scene asset.
- No measured large-scene evaluation benchmark yet; the test matrix
  covers 200 bindings evaluated deterministically, and curve sampling
  is O(log keys).
