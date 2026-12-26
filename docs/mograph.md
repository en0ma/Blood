# MoGraph cloners, effectors and fields (M04)

Implementation: `mograph.blood` (pure evaluation + scene assets),
protocol access via `mograph.*` operations in `protocol.blood`, tests in
`mograph_tests.blood`. Issue: #107.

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
radius) or box (Chebyshev distance to half-extents), with an inner
fraction inside which weight is 1, linear or smoothstep falloff to 0 at
the boundary, and optional inversion. Weight is always in [0, 1];
invalid field definitions reject.

## Protocol

- `mograph.create_cloner` — source, distribution name, count/counts,
  step/center/axis/radius/angle, anchor object, parent, seed, time.
- `mograph.add_effector` — kind, strength, offset/rotation/scale/color,
  seed, phase/phase_step/frequency, nested field object, material.
- `mograph.evaluate` — re-evaluate at a time.
- `mograph.inspect` — clone count, time, and a sample (first 64) of
  per-clone ID/index/instance/origin/weight/color/material.

Mutations require `expected_revision` and are checkpoint-wrapped like
every other registry operation.

## Limitations / remaining M04 gaps

- No spline/object-edge distribution, no honeycomb packing, no
  per-clone source-object cycling (multi-object cloners).
- No shader/texture-driven fields, no delay/spring effector, no
  inheritance effector, no rigid-body interaction with clones.
- Per-clone attributes are weight/color/material only; they are not yet
  written into the M03 attribute system or consumed by the renderer
  (material override is applied to the instance object; color/weight are
  evaluation data for agents).
- Clone instances are individual scene objects (shared geometry, separate
  transforms); there is no GPU-style instanced draw path yet, and large
  arrays (10k) have no measured performance evidence.
- Effector offsets compose in clone-local space, not world space.
