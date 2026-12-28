# MoGraph cloners, effectors and fields (M04 + M20 depth)

Implementation: `mograph.blood` (pure evaluation + scene assets, incl.
multi-source arrays, survivor-keyed instance slots, object-edge
distribution and SDF volume fields), `mograph_depth2.blood`
(fracture/glue, tracer, growth, delay-history buffer) and
`mograph3.blood` (animated fields, evaluation digest/compare,
delayed-field seek comparison), protocol access via `mograph.*`
operations in `protocol.blood`, tests in `mograph_tests.blood`,
`mograph_depth_tests.blood`, `mograph_depth2_tests.blood`,
`mograph_multisource_tests.blood` and `mograph3_tests.blood`.
Issues: #107, #163.

## Model

A `ClonerSpec` is authored data: a source object ID, a
`ClonerDistribution`, an ordered effector stack and a deterministic seed.
Evaluation is a pure function of (spec, anchors, time) — the same inputs
always produce identical clone transforms, stable clone IDs and per-clone
attributes (`weight`, `color`, optional material override).

The scene layer stores cloner assets (`Scene.add_cloner`,
`Scene.set_cloner`, `Scene.evaluate_cloner`, `Scene.add_cloner_effector`)
and materializes evaluated clones as **linked instances** of their
assigned source object: geometry is shared through the existing instance
mechanism, never copied per clone. Instance slots are keyed by **stable
clone ID**, not index: a survivor reuses its instance object across
grow / shrink / restore, distribution edits that renumber indices (grid
axis growth), and source-list edits; a slot is never recycled for a
different clone ID, so restored clones get their original instance back
and surplus instances are hidden, not deleted.
`Scene.cloner_instance_for_clone` is the survivor lookup.

**Multi-source arrays** (#107 next step): `ClonerSpec.sources` is an
ordered list of up to 64 source objects (`source` mirrors `sources[0]`;
empty = legacy single source). Assignment is keyed by stable clone ID,
never index, in three modes: `cycle` (clone ID modulo source count),
`random` (seeded hash of seed + clone ID), and `weighted` (same hash
against positive `source_weights`). Survivors therefore keep their
source when the array grows, shrinks or is restored. Editing the source
list itself may reassign survivors; their clone and instance IDs do not
change and the instance relinks to the new source geometry in place
(material/smoothing follow the new source unless an effector overrides).
Duplicate source entries are allowed. Sourcing a cloner's own instance
rejects. Deleting one source object keeps the cloner running on the
remaining sources (its clones relink on next evaluation); the cloner is
removed only when no source remains. All scene operations are atomic
(staged) and revision-guarded, and cloner assets participate in scene
checkpoint/rollback. Multi-source and slot-keying fields persist in
`blood-project/1` only when driven, so legacy single-source records
stay byte-identical.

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
| `matrix` | centered grid of matrices with per-cell hashed jitter (fraction of step) and Euler rotation (bounded radians), keyed by packed ID | packed (x, y, z) |
| `fracture` | Voronoi seed points hashed inside box `center ± step` (count ≤ 512); origins are the seed points shared with fracture cell construction | index |
| `volume` | seeded points filling box `center ± step`, or sphere of `radius` (cube-root radial profile) when radius > 0; raising count appends | index |
| `inheritance` | evaluated transforms of another cloner asset (`object` = cloner ID), full basis | source clone ID |
| `object_edges` | `count` samples evenly spaced by arc length along the unique edges of the anchor object's evaluated (triangulated) mesh, start offset fraction wraps; basis x = edge tangent | sample index |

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
- **inheritance** — morphs each clone's transform (origin + basis
  columns lerp) toward the corresponding anchor transform by clamped
  `strength * field weight`; anchors come from `inherit_from` cloner's
  evaluated clones, or the distribution anchors. Offset/rotation/scale
  still compose on top. Self-inheritance and feedback cycles reject
  (depth cap 8).
- **delay_history** — blends the upstream stack's current clone state
  (transform/color/weight) toward the same upstream stack evaluated at
  `time - delay`, by clamped `strength * field weight`. The delayed
  state is reconstructed deterministically from the spec, so
  sequential, scrubbed and backward seeks agree exactly; nesting depth
  is capped at 8. An explicit `DelayHistory` buffer (record/sample
  with interpolation, FIFO capacity) covers externally driven clones.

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
the noise/shader lattice domain reject.

**SDF volume fields** (slice 3): `sdf_box` / `sdf_sphere` sample the
true signed distance to the surface — weight 1 at least `band`
inside, 0.5 exactly on the surface, 0 at least `band` outside,
curve-shaped between (box corners round by Euclidean distance,
unlike the Chebyshev box falloff). Protocol: `sdf_box` takes
`half_extents` + `radius` as band; `sdf_sphere` takes `radius` +
`scale` as band.

**Animated fields** (slice 3, `mograph3.blood`): `AnimatedMoField`
moves a field center analytically in time (linear velocity + XZ
orbit, Hz + phase in cycles) — no integrator state, so seeks are
exact. `mograph3_animated_evaluate` drives one effector of a spec
with it; `mograph3_animated_digests` returns per-frame digests for
a Gate B sequence. The descriptor is caller-authored data, not yet
persisted inside the cloner recipe. Per-clone intermediate field
weights are recorded in stack order (`field_weights`, exposed by
`mograph.inspect`) for diagnosis.

**Layered field stack:** an effector may carry up to 16 `MoFieldLayer`s
over its base field. Each layer declares a blend mode (multiply, add,
max, min, screen, subtract, average, difference — clamped to [0, 1]
after blending, then lerped by opacity), a coordinate space (world,
distribution-local, clone-local, index fraction) and an optional
source-object provenance ID validated at scene evaluation. Layers
apply in order; `field_weights` records the base weight then the
running weight after each layer. No layers = legacy single-field
behaviour, byte-identical evaluation and authored documents.

Each evaluation returns deterministic work counters (clones, effectors,
anchors, field samples, transform composes) — a machine-independent
cost model. Measured on the shared VM (Blood v0.0.22, `-O3`):
10,000 honeycomb clones with a 3-octave noise field + spring effector
evaluate in ~7.4 ms median (`bench_mograph_depth_evaluate_10000`,
20,000 field samples). Per-instance weight/color from the last
materialized evaluation are stored on the cloner asset, survive
authored project save/open, and the color tints the renderer's base
color per clone instance.

## Fracture, tracer, growth

**Fracture/Voronoi** (`mograph_depth2.blood`): `fracture_box` clips the
spec box against every seed bisector half-space; cap faces are tagged
with the neighbour they came from, so cap area is the glue area between
cells. Cell volumes conserve the box volume (pinned analytically),
centroids/neighbours/glue areas are derived, and meshes are
centroid-local. `fracture_glue_links` gives breakable links
(`break_impulse = area * threshold`); `glue_step` is the deterministic
break test over per-link impulses. `Scene.add_fracture` creates one
ordinary mesh object per cell (authored persistence automatic);
`Scene.fracture_bind_physics` binds cells to an M08 rigid world with
box colliders from cell bounds and mass = density × volume. Two-way
glue constraint solving inside the rigid solver is not claimed: agents
step physics and feed impulses to `glue_step`.

**Tracer:** `TracerState` records per-clone origin trails (min-distance
filter, FIFO cap) from successive evaluations; `tracer_ribbons` builds
camera-independent ribbon meshes and `tracer_lengths` reports trail
lengths. **Growth:** `growth_fraction`/`growth_count` reveal curve;
`Scene.grow_cloner` applies it to a spline cloner's authored count
(partial counts redistribute clones along the spline — documented).

**Clone attributes into shade graphs:** the `clone_attribute` shade
node (kind 16) reads per-clone color/weight/stable ID/index
fraction/seeded value from the shade context, filled by surface
shading for clone instances (`Scene.cloner_instance_identity`), with an
authored fallback for non-clone surfaces.

## Seek / restart comparison (slice 3)

`mograph3_evaluation_digest` hashes clone IDs, sources, transforms,
weights, colors, materials and intermediate field weights
(1e-9 quantum); `mograph3_compare` breaks two evaluations down
exactly (identity/material mismatches, origin/weight error extrema).
`mograph3_seek_compare` (pure spec form and read-only
`Scene.mograph3_seek_compare`) evaluates sequential frames at
rational fps, then revisits every frame in reverse and
stride-permuted order, comparing each revisit against its
sequential digest (exact compare on boundary frames) and reporting
mismatched frames plus total field-sample/compose counters. Only
digests are retained between passes, so it runs at 10,000 clones.
Verified in tests: delayed stack (time + spring + delay-history
over an SDF field with layered noise) exact over 120 frames,
10,000 clones × 12 frames exact, and save/open restart reproducing
first/last digests with identity preserved after an effector edit.

## Protocol

- `mograph.create_cloner` — source, optional `sources` list with
  `source_mode` (`cycle`|`random`|`weighted`) and `source_weights`,
  distribution name (incl. `spline`,
  `honeycomb`/`matrix` with `counts`, `fracture`/`volume` with `step`
  as half extents, `inheritance` with source cloner ID in `object`),
  count/counts, step/center/axis/radius/angle, anchor object, parent,
  seed, time.
- `mograph.add_effector` — kind (incl. `inheritance` with
  `inherit_from`, `delay_history` with `delay`), strength,
  offset/rotation/scale/color, seed, phase/phase_step/frequency,
  nested field object, `layers` array of
  `{field, blend, space, opacity, source}`, material.
- `mograph.fracture` — Voronoi cells + glue links, optional physics
  world binding (`world`, `density`).
- `mograph.tracer` — sample a cloner at `times`, build ribbon objects.
- `mograph.growth` — reveal a spline cloner prefix by growth curve.
- `mograph.evaluate` — re-evaluate at a time.
- `mograph.seek_compare` — read-only delayed-field seek comparison
  (`cloner`, `start`, `frames` 1..960 default 120, rational
  `fps_num`/`fps_den`): equal/mismatched frames, error extrema,
  counters, first/last digests; scene unchanged, reader role.
- `mograph.inspect` — clone count, `sources`/`source_mode`, time,
  evaluation counters, and a sample (first 64) of per-clone
  ID/index/instance/source/origin/weight/color/material/intermediate
  `field_weights`.

Mutations require `expected_revision` and are checkpoint-wrapped like
every other registry operation.

## Limitations / remaining gaps

- No sound effector (excluded by spec). Object-edge samples follow
  triangulated mesh edges (face diagonals included); there is no
  quad-edge preservation. SDF fields are analytic box/sphere only —
  no mesh-SDF sampling. Animated-field descriptors are not yet
  persisted in `blood-project/1`.
- Fracture is box-domain Voronoi only (no arbitrary-mesh fracture, no
  inside/outside detail noise on cut faces); glue breaks are decided
  by `glue_step` over agent-supplied impulses, not solved as two-way
  constraints inside the rigid solver. Clone dynamics coupling beyond
  fracture cells (per-clone rigid bodies for arbitrary cloners) is not
  claimed.
- Tracer ribbons are camera-independent strips (no curve renderer, no
  UVs); growth redistributes spline clones at partial counts.
- Clone attributes reach shade graphs and the renderer tint, but are
  not written into the M03 attribute system as named sets.
- Clone instances are individual scene objects (shared geometry,
  separate transforms); there is no GPU-style instanced draw path yet.
  10k evaluation is measured above; dedicated-hardware p95 budgets
  remain #169.
- Effector offsets compose in clone-local space, not world space.


