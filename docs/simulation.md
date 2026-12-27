# Advanced simulation (M09): cloth, soft bodies, particles

`softsim.blood` is the production M09 path: XPBD cloth, XPBD soft
bodies and deterministic particle emission on one fixed-timestep
particle/constraint core. It sits beside the M08 rigid-body world
(`dynamics.blood`, docs/dynamics.md); the older `Simulation` in
`simulation.blood` remains a prototype.

## Model

- **Core (`XpbdNetwork`)**: particles with inverse masses and optional
  pins; distance constraints solved with XPBD compliance
  (alpha in m/N, 0 = rigid), so stiffness is independent of timestep
  and iteration count in the XPBD sense. Fixed `dt`, configurable
  substeps (default 8) and constraint iterations (default 1). Gravity,
  wind with drag (`a += (wind - v) * drag`), and per-step velocity
  damping (scaled to substeps, so solver settings do not change feel).
  Same inputs replay bit-identically.
- **Cloth (`Cloth.grid`)**: rectangular grid oriented by two step
  vectors `u`/`v` (spacing and orientation in one), structural + shear
  + bend constraints with independent compliances, edge/particle
  pinning, thickness self-collision over a uniform grid hash
  (constraint neighbours excluded), snapshot/restore, and cache
  bake/playback (one frame per fixed step, exact replay).
- **Soft body (`SoftBody.box_lattice`)**: particle lattice filling an
  axis-aligned box; structural, face-diagonal and body-diagonal
  distance constraints plus an XPBD volume-preservation constraint
  over the boundary triangulation (gradient by the divergence theorem).
  Rest volume is analytical; squash/recovery is tested.
- **Particles (`ParticleSystem`)**: seeded splitmix64 emission (cone
  spread, ±25% speed jitter, lifetime range), exact long-run rate via
  an emission accumulator, alive cap, gravity/wind/drag, and
  restitution + friction collisions. Particle IDs are stable and
  monotonic; snapshot/restore replays exactly. M21 depth (emitter
  shapes, bursts, forces/fields, neighbors, trails, cache/seek,
  instanced rendering, project persistence) is in `docs/particles.md`.
- **Colliders (`SimCollider`)**: static plane / sphere / axis-aligned
  box (reusing M08 `Collider` shapes; capsule rejected), with surface
  thickness, friction (tangential bleed for cloth/soft bodies,
  Coulomb-style clamp for particles) and particle restitution.

## Scene integration

Cloth and soft bodies are scene assets (`Scene.add_cloth`,
`Scene.add_soft_body`) bound to new mesh objects at identity transform
(particle positions are world space); stepping writes simulated
vertices back to the same object ID atomically under a revision guard,
so checkpoint/rollback and protocol atomicity cover them. Particle
systems are point-data assets (`Scene.add_particle_system`).

Protocol operations: `sim.create_cloth`, `sim.create_soft_body`,
`sim.create_particles`, `sim.add_collider`, `sim.add_dynamic`,
`sim.step` (with cloth `bake`), `sim.inspect` (time, sampled
positions, stretch / volume / alive diagnostics, dynamic bodies),
`sim.validate` (read-only acceptance fixture report).

## Two-way coupling, bake invalidation, shutter (M09 acceptance depth)

- **Dynamic bodies (`SimDynamicBody`, `softsim2.blood`)**: rigid
  sphere / axis-aligned box bodies with mass, velocity, friction,
  restitution, thickness and gravity scale, coupled two-way with a
  cloth or soft-body network. Contacts split the positional
  correction by inverse mass, so a heavy body barely moves and a
  light body is pushed by the sheet (and vice versa); bodies also
  collide with static colliders (exact support radius for a box on a
  plane, bounding radius otherwise) and with each other. Restitution
  is computed from the predicted pre-projection velocity, because
  XPBD velocity reconstruction after projection loses the impact
  velocity. Bodies are translational only; rotating two-way bodies
  live in the garment path (M22). Momentum and kinetic energy
  accounting include bodies; snapshots include them.
- **Bake / seek / invalidate (`ClothBake`)**: frames record tick,
  positions, an FNV-1a digest over micrometre-quantised positions,
  and full solver snapshots at a configurable checkpoint interval.
  The header input digest covers solver version, `dt`, substeps,
  iterations, particle count, colliders and dynamic bodies.
  `seek(tick)` restores the closest checkpoint at or before the tick
  and replays forward, reproducing the baked frame exactly.
  `invalidate(from_tick)` drops only the suffix from the earliest
  edited tick (frame 0 is always kept) and rewinds to the last kept
  frame; `edit_add_collider` is the collider-change path: the
  rebuilt suffix matches a clean run applying the same edit at the
  same tick bit-for-bit in the validation fixture.
- **Subframe shutter (`sim_shutter_samples`)**: stratified samples
  centred on the tick boundary over a shutter fraction, reporting
  per-vertex centroids (the midpoint for linear motion), swept
  bounds, and max/mean displacement — the motion-blur evidence for a
  baked tick pair. Interpolation between tick states is linear; it
  does not re-run solver substeps.
- **`sim.validate`** runs the border-pinned trampoline fixture (a
  2 kg sphere dropped on a pinned sheet), bakes it, and reports
  measured body/cloth response, contact count, penetration, seek
  error, collider-edit invalidated frame count, rebuilt-suffix error
  against a clean run, and shutter displacement/centroid error.

## Evidence

`softsim_tests.blood` (21 tests) and `softsim2_tests.blood` (12 tests): analytical free fall, pinned drape
with exact pins and bounded stretch, compliance-vs-stretch ordering,
plane/sphere/box drape non-penetration, wind displacement,
self-collision separation with momentum conservation, bit-identical
replay and snapshot restore, bake cache matching live stepping,
soft-body analytical rest volume, drop/squash/settle volume bounds,
particle rate/lifetime/cap accounting, per-seed determinism, bounce
restitution, drag/wind trajectory bending, rejection matrix, scene
write-back with revision guards, protocol end-to-end, and a 33×33
self-colliding cloth stability run.

## Limitations

- Static colliders are primitive (plane/sphere/box); no
  mesh/triangle colliders and no animated colliders yet. Two-way
  dynamic bodies are translational sphere/box only (no rotation, no
  capsule/convex), body-vs-static-sphere/box and body-vs-body use
  bounding-radius reach, and they are not yet unified with the M08
  rigid-body world or persisted in `blood-project/1`.
- Self-collision is particle-thickness projection, not continuous
  triangle collision; fast cloth can tunnel through itself between
  substeps. The pair scan is grid-hashed by cell but still checks
  candidate pairs directly, so very large self-colliding cloth is
  O(n · neighbours), not BVH-accelerated.
- Soft bodies are lattice-based (box rest shape); no tetrahedral FEM,
  no plastic deformation, tearing, or pressure model beyond the
  volume constraint. Cloth has no tearing, sewing, or anisotropy
  beyond per-kind compliance.
- Particles do not interact with each other (no SPH/fluid coupling;
  that is M23) and have no size/rotation/render attributes yet.
- Wind is a uniform field with linear drag, not aerodynamic
  normal-based pressure; no turbulence fields (M20/M21 depth).
- Cache bake stores full positions per frame in memory; no compressed
  or on-disk cache format yet (M13/M27 interchange). `ClothBake`
  covers cloth; soft-body and particle bakes are not yet unified
  under the same seek/invalidate contract, and shutter sampling
  interpolates linearly between tick states rather than sampling
  solver substeps. Independent visual review and dedicated-hardware
  p95 timings remain open for M09 acceptance.

Garment cloth with mesh colliders, tearing and hair grooming build on this core; see `docs/cloth-hair.md` (M22).


