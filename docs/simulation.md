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
`sim.create_particles`, `sim.add_collider`, `sim.step` (with cloth
`bake`), `sim.inspect` (time, sampled positions, stretch / volume /
alive diagnostics).

## Evidence

`softsim_tests.blood` (21 tests): analytical free fall, pinned drape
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

- Colliders are static and primitive (plane/sphere/box); no
  mesh/triangle colliders, no two-way coupling with M08 rigid bodies,
  no moving/animated colliders yet.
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
  or on-disk cache format yet (M13/M27 interchange).

Garment cloth with mesh colliders, tearing and hair grooming build on this core; see `docs/cloth-hair.md` (M22).
