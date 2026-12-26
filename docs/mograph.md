# MoGraph cloners, effectors and fields (M04 + M20 depth)

Implementation: `mograph.blood` (pure evaluation + scene assets),
protocol access via `mograph.*` operations in `protocol.blood`, tests in
`mograph_tests.blood` and `mograph_depth_tests.blood`. Issues: #107, #163.

## Model

A `ClonerSpec` is authored data: a source object ID, a
`ClonerDistribution`, an ordered effector stack and a deterministic seed.
Evaluation is a pure function of (spec, anchors, time) — the same inputs
always produce identical clone transforms, stable clone IDs and per-clone
attributes (`weight`, `color`, optional material override).

The scene layer stores cloner assets (`Scene.add_cloner`,
`Scene.set_cloner`, `Scene.evaluate_cloner`, `Scene.add_cloner_effector`)
and materializes evaluated clones as **linked instances** of the source
object: geometry is shared through the existing instance mechanism, never
copied per clone. Re-evaluation reuses instance objects by clone index, so
object IDs are stable across count and parameter changes; surplus
instances are hidden, not deleted. All scene operations are atomic
(staged) and revision-guarded, and cloner assets participate in scene
checkpoint/rollback.

## Distributions

| Kind | Semantics | Stable clone ID |
| --- | --- | --- |
| `linear` | `center + step * i` | index |
| `grid` | centered grid, x fastest | packed (x, y, z) coordinates |
| `radial` | `count` clones on a circle of `radius` around `axis`, spanning `angle` radians, oriented by rotation about the axis | index |
| `object_vertices` | one clone per evaluated vertex of the anchor object, oriented to the accumulated vertex normal | vertex ID |
| `object_surface` | `count` deterministic area-weighted samples on the anchor object's evaluated triangles, oriented to the face normal | sample index |
| `spline` | `count` clones arc-length spaced along a spline asset, parallel-transport frames (x normal, y binormal, z tangent), start offset fraction wraps around the length | index |
| `honeycomb` | offset-row packing, row pitch `step.y*sqrt(3)/2`, alternate rows/layers offset half x spacing, centered | packed (x, y, z) |

Clone count is capped at 10,000 (`mograph_max_clones`); effector stacks
at 64 (`mograph_max_effectors`). Object distributions read the anchor
object's evaluated geometry (subdivision/modifiers included) in world
space; vertex normals under non-uniform world scale are approximated by
transforming the normal with the world basis and renormalizing.

## Effectors

Effectors apply in stack order. Each effector's influence is
`strength * field weight` at the clone's current position, shaped by kind:

- **plain** — full influence for every clone.
- **step** — influence scaled by index fraction `i / (count - 1)`.
- **random** — per-axis hash values in [-1, 1] keyed by
  (spec seed XOR effector seed, stable clone ID, channel), so a clone's
  random transform and color do not change when the clone count changes.
- **time** — sine of `2π(frequency * time + phase) + index * phase_step`.
- **shader** — influence shaped by the field weight itself
  (`strength * field^2`); pair with noise/shader fields.
- **delay** — smoothstep ramp from 0 to 1 over
  `[phase + index*phase_step, +delay]` seconds.
- **spring** — damped-oscillator step response from
  `phase + index*phase_step`, `omega = sqrt(stiffness)`, damping ratio
  in [0, 2]; underdamped springs overshoot. Delay/spring state is
  analytic in time (no stored integrator state), so backward and
  random seeks reproduce sequential evaluation exactly — verified in
  `mograph_depth_tests.blood`.

Offset, Euler rotation (XYZ, applied X then Y then Z) and scale are
interpolated by the shaped influence: `offset * u * w`,
`rotation * u * w`, `1 + (scale - 1) * u * w` per axis, composed in
clone-local space after the distribution transform. `weight` records the
last effector's clamped influence; `color` blends toward the effector
color (random effectors hash a per-clone color). An effector material
override applies only where its field weight is greater than zero. Any
singular resulting clone transform rejects the whole evaluation.

## Fields

`MoField` modulates effector strength spatially: spherical (distance /
radius), box (Chebyshev distance to half-extents), linear gradient
along a direction, radial/cylindrical around an axis line, seeded 3D
value-noise fBm (`detail` octaves 1..8), and shader patterns (checker,
gradient, rings). Spherical/box/radial fields have an inner fraction
inside which weight is 1 and linear or smoothstep falloff to 0 at the
boundary. Every field then passes a remap window
`[remap_min, remap_max]` and gamma, with optional inversion last.
Weight is always in [0, 1]; invalid definitions and samples outside
the noise/shader lattice domain reject. Per-clone intermediate field
weights are recorded in stack order (`field_weights`, exposed by
`mograph.inspect`) for diagnosis.

Each evaluation returns deterministic work counters (clones, effectors,
anchors, field samples, transform composes) — a machine-independent
cost model. Measured on the shared VM (Blood v0.0.22, `-O3`):
10,000 honeycomb clones with a 3-octave noise field + spring effector
evaluate in ~7.4 ms median (`bench_mograph_depth_evaluate_10000`,
20,000 field samples). Per-instance weight/color from the last
materialized evaluation are stored on the cloner asset, survive
authored project save/open, and the color tints the renderer's base
color per clone instance.

## Protocol

- `mograph.create_cloner` — source, distribution name (incl. `spline`
  with spline asset ID in `object` and offset fraction in `angle`,
  `honeycomb` with `counts`), count/counts, step/center/axis/radius/
  angle, anchor object, parent, seed, time.
- `mograph.add_effector` — kind (incl. `shader`/`delay`/`spring` with
  `delay`/`stiffness`/`damping`), strength, offset/rotation/scale/
  color, seed, phase/phase_step/frequency, nested field object
  (sphere/box/linear/radial/noise/shader with direction/seed/scale/
  detail/remap_min/remap_max/gamma), material.
- `mograph.evaluate` — re-evaluate at a time.
- `mograph.inspect` — clone count, time, evaluation counters, and a
  sample (first 64) of per-clone ID/index/instance/origin/weight/
  color/material/intermediate `field_weights`.

Mutations require `expected_revision` and are checkpoint-wrapped like
every other registry operation.

## Limitations / remaining gaps

- No object-edge distribution, no per-clone source-object cycling
  (multi-object cloners), no matrix/fracture-Voronoi cloner, tracer or
  growth yet (#163 remaining scope).
- No inheritance effector, no rigid-body/dynamics coupling with
  clones, no layered field stack with blend modes (one field per
  effector; stack effectors for layering), no volume fields.
- Delay/spring are analytic step responses toward the effector's own
  offset/rotation/scale, not a history buffer of upstream effector
  output.
- Per-clone attributes are weight/color/material/field_weights; color
  tints renderer base color, but attributes are not yet written into
  the M03 attribute system or consumed by shade graphs.
- Clone instances are individual scene objects (shared geometry,
  separate transforms); there is no GPU-style instanced draw path yet.
  10k evaluation is measured above; dedicated-hardware p95 budgets
  remain #169.
- Effector offsets compose in clone-local space, not world space.
