# Animation curves, layers, bindings and in-place key editing (M06/M25)

Implementation: `animation.blood` (curves/layers/clips/bake + scene
assets + M25 key editing), protocol access via `animate.*` operations
in `protocol.blood`, tests in `animation_tests.blood` and
`animation_depth_tests.blood`. Issues: #109, #168.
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
length; direction preserved, value must be > 0), object
`rotation.x/y/z` (absolute Euler radians, R = Rz·Ry·Rx on scaled
columns: writing one angle reconstructs the basis at the current
column lengths, so scale is preserved, shear is dropped, repeated
evaluation is idempotent, and near gimbal lock rotation.x reads 0
with the freedom folded into rotation.z), material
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
- `animate.inspect` — binding list with per-layer keys, stored time,
  evaluation count.
- `animate.edit_keys` — atomic in-place key edit on one binding layer
  (M25, below).
- `animate.rebind` — move a binding to a new channel/target/mode in
  place, preserving its stack and binding index.
- `animate.layer` — add/remove/set-weight-mode a layer on an existing
  binding (NLA-style stack editing without rebinding).
- `text.set_content` / `text.inspect` — authored wording edit/inspect
  (below).

Mutations require `expected_revision` and are checkpoint-wrapped like
every other registry operation; session undo/redo therefore covers
key edits, rebinds and wording edits as single steps.

## In-place key editing (M25, #168)

`Curve.apply_key_edit(KeyEdit)` stages the full key set and validates
before committing, so a rejected edit leaves the curve byte-identical:
selection times must be unique and name existing keys, results must
stay finite and strictly increasing (a moved/scaled key landing on an
unselected key time is a collision and rejects), and time factors
must be positive. Operations: `move` selected keys by (dt, dv);
`scale` selected keys about a (time, value) pivot (tangents scale by
value_factor/time_factor, since they are slopes); `set` flagged
fields (value/in/out tangent/interp) of one key; `retime` every key
(`time' = offset + time * factor`, tangents divided by factor, so
sampled shape is preserved at mapped times); `delete` selected keys;
`insert` a key (replacing any key at that time). Scene wrappers
(`Scene.edit_animation_keys`, `rebind_animation`,
`add/remove/set_animation_layer`) are revision-guarded and preserve
animation/binding/layer identity — retiming a title after authored
project reload no longer needs a new animation asset (the Gate B
fixture gap). Edited keys round-trip through `blood-project/1`.

Authored text (`text.create` / `text.on_spline`) now records a
`TextAsset` (wording, style, spline placement) on the scene and in
the authored project document. `text.set_content` rebuilds the mesh
from that record in place: object ID, pose, parent, material and
visibility are preserved; face materials/UVs/selections from the old
glyph topology are cleared. Per-glyph objects from
`text.create_glyphs` each carry an authored glyph record
(single-glyph wording, layout index, centre; serialized in
`blood-project/1`, whole-text records byte-identical to earlier
writers), so `text.set_content` on a glyph replaces just that
glyph centred at its existing pose origin — neighbours do not
reflow and animation bindings survive.

## M25 slice 2: clips, drivers, constraints, takes, bake

Evaluation pipeline inside `Scene.evaluate_animation` (one atomic,
revision-guarded step): active take time map, then bindings with
their clip maps, then drivers in dependency order, then constraints
in dependency order. Everything except spring state is a pure
function of time, so random-access scrubbing matches sequential
playback (pinned over the 480-frame layered fixture in
`animation_depth2_tests.blood`: overlapping looping/fading clips, an
additive layer, a driver, point + orient constraints and a moving
camera; follower pose through a rotation channel is bounded at
1e-12 rather than bit-exact because rotation writes preserve basis
column lengths to within ulps).

- **Clip time maps/masks** (`ClipMap`, `animate.clip`): each binding
  may carry a timeline window `[start, end]` mapped to a local range
  with cycle mode clamp (inactive outside, resting at base), loop
  (exact period boundary wraps to phase 0) or pingpong, an easing
  (linear/smoothstep/ease-in/ease-out), a constant local offset
  (reverse playback via `local_end < local_start`), fade in/out
  envelopes per period, and a mask weight. The sampled value blends
  toward the captured base by the mask: `base + (sample-base)*mask`.
- **Drivers/expressions** (`AnimExpr`, `animate.driver`): a bounded
  typed expression tree (256 nodes, depth 16) over whitelisted ops
  only — const, time, channel read, add/sub/mul/div, neg, min/max,
  clamp, sin/cos, abs, sqrt, pow, lerp. Dependencies are declared by
  the read nodes; evaluation is topological, cycles (including
  self-reads) reject at authoring time, and domain errors
  (division by zero, sqrt of negative, non-finite intermediates)
  reject the whole evaluation atomically. Override drivers replace
  the slot; additive drivers add to the captured base, idempotently.
  A slot is written by at most one binding or driver.
- **Constraints** (`animate.constraint`): parent, point, orient,
  aim (cardinal local axes only, up hint breaks roll) and spring.
  Capture happens at authoring time from current world poses;
  weight blends toward the constrained pose; the residual after
  application is stored and reported in `animate.inspect`.
  Constraints whose target is itself constrained run after it
  (kind priority parent < point < orient < aim < spring breaks
  ties); dependency cycles reject at authoring and on project open.
  Springs integrate at fixed 1/240 substeps from a stored
  checkpoint; evaluating backwards or jumping more than 2 s resets
  the checkpoint to the object's current origin with zero velocity
  (the one stateful, non-scrub-exact piece, by design).
- **Markers and takes** (`animate.marker`, `animate.take`): sorted
  timeline markers with next-marker lookup; takes map evaluation
  time through `[start, end]` at a positive speed with an offset
  (clamped into the window, monotone; reverse via clip maps). The
  active take applies to evaluation and `animation_binding_value`.
- **Camera channels** 18-29 (`camera.eye.*`, `camera.target.*`,
  `camera.focal_mm`, `camera.aperture_fstop`,
  `camera.focus_distance_m`, `camera.iso`, `camera.shift_x_mm`,
  `camera.shift_y_mm`) bind and drive authored camera takes by ID;
  writes revalidate the camera and reject atomically when invalid.
- **Retargeting** (`animate.retarget`): copies selected bindings
  into a new animation asset with an affine value transform
  (`value*scale + offset`, baked in as multiply/additive constant
  layers), clip maps and markers copied, destination bases captured
  fresh, source never mutated. Rest-relative use:
  `scale = dest_range/source_range`,
  `offset = dest_rest - source_rest*scale`. Drivers, constraints
  and takes do not copy; re-author them against the destination.
- **Adaptive bake** (`animate.bake`, `AdaptiveBake`): recursive
  subdivision until linear interpolation deviates from the source
  by at most the tolerance at quarter-point probes, or the sample
  budget is exhausted. The result reports the measured maximum
  probe deviation and whether the bound was met — unmet bounds are
  reported, never silently widened. Rotation-channel tolerance is
  in radians.

All depth data (clips, drivers, constraints incl. spring
checkpoints, markers, takes, active take) round-trips through
`blood-project/1` with staged validation (slot ranges, duplicate
slots, driver/constraint acyclicity); animations without depth
data serialize byte-identically to earlier writers.

## Limitations / remaining M06 gaps

- Scalar parameter animation only: Euler rotation channels exist
  (above) but no quaternion tracks in bindings (pose `Motion`
  still covers TRS keyframes separately). Constraints, drivers,
  clip time maps/masks, markers/takes, retargeting and adaptive
  bake landed in M25 slice 2 (above); remaining M25 gaps include a
  shared motion-clip library across assets, quaternion-track
  blending with hemisphere correction, and independent review of
  the 480-frame fixture.
- Animation/text authored records serialize in `blood-project/1`;
  interchange formats (glTF skins/animation) remain M27.
- Cloner effector parameters are not bindable channels yet; animate
  clone instances or re-evaluate cloners at times instead.
- Bake results (uniform or adaptive) are returned to the caller,
  not stored on the scene asset as a cache.
- No measured large-scene evaluation benchmark yet; the test matrix
  covers 200 bindings evaluated deterministically, and curve sampling
  is O(log keys).
