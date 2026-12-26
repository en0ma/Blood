# Particles depth (M21, issue #164)

Deterministic particle systems extending the M09 emitter
(`docs/simulation.md`). Implementation: `particles.blood` over the
`ParticleSystem` asset in `softsim.blood`; protocol surface in
`protocol.blood`; coverage in `particle_depth_tests.blood`.

## Identity and determinism

- A particle's ID is its birth ordinal. IDs never change or
  recycle; live-array compaction preserves them, and trails are
  addressable by ID after death.
- Random draws derive from a splitmix64 hash of
  `(seed, emitter ID, birth ordinal, draw index)` — never a
  sequential stream. Cap drops, restart, cache restore and
  random-access seek cannot shift another particle's attributes.
- `ParticleSystem.digest` / `sim.inspect` digest folds identity,
  attributes and counters: equal digests mean identical state.

## Tick order (exact)

1. **Births** — burst schedule first (`burst_count` every
   `burst_period` ticks from `burst_start`; period 0 = one burst),
   then the fractional rate accumulator (remainder persists).
   Requested / admitted / dropped are counted; cap overflow is
   reported, never silently dropped.
2. **Substeps** (`substeps` 1..64) integrate gravity, wind/drag,
   forces and neighbor repulsion, then collide.
3. **Age** advances by `dt`; rotation integrates angular velocity;
   radius/color follow the age fraction; `age >= lifetime` dies
   and is counted.
4. **Trails** append the post-step position (the death position
   for particles that died this tick), capped per ID.

Conservation per tick: `alive' = alive + births - deaths` and
`requested = admitted + dropped` over any interval.

## Emitters

- `point` — origin + cone spread around `direction`.
- `surface` — area-weighted sampling of a scene object's evaluated
  world triangles (baked at configure time; degenerate triangles
  excluded, zero-area sources reject); direction along the face
  normal.
- `volume` — uniform in `origin ± volume_half` (validated bounds).
- `spline` — arc-length-uniform along a scene spline (baked
  polyline); direction along the tangent.

## Forces and interaction

- `vortex` (tangential, radius falloff), `attractor` (signed:
  negative repels), `turbulence` (analytic seeded sinusoids of
  position/time, bounded), and M20 field forces (field weight
  along the field direction).
- Neighbor repulsion over a uniform spatial hash with stable
  (i, j) pair ordering and a per-particle pair budget
  (`neighbor_max`); applied pairs are counted.

## Collision

Analytic plane/sphere/box colliders plus scene-mesh colliders:
world triangles baked from an object, re-baked on every scene
step so moving objects sweep against particles. The segment test
is swept (fast particles do not tunnel through thin geometry);
penetration resolves by closest-point push-out. Restitution and
friction apply to velocity relative to the collider's estimated
translation velocity.

## Attributes and rendering

Per particle: birth tick, age/lifetime, radius and color lerped
over the age fraction, rotation + angular velocity, source kind.
`sim.particle_materialize` binds a source object and materializes
live particles as linked instances (shared geometry, pool slots
reused by index, surplus hidden), scaled by radius and rotated
about the velocity axis; per-instance color tints the renderer
like M20 clone colors. Scene steps/seeks keep instances in sync.

## Cache, seek, restart, sequence

- `sim.particle_cache` bakes/restores full restart state at a
  tick (particles, trails, rate remainder, burst cursor, next ID,
  counters). Editing emitter/force configuration invalidates the
  cache.
- `sim.particle_seek` evaluates to an absolute time via nearest
  baked frame (or reset) + replay — bit-identical to
  uninterrupted evaluation.
- `render.sequence` accepts `particles: [ids]`, evaluated to each
  frame time; sequential, chunked (job) and scrubbed frames agree
  digest-for-digest.
- Authored projects persist particle config, live state, trails
  and cache in `blood-project/1` (omitted when a scene has none,
  so earlier documents stay byte-identical). A 240-frame run
  restarted from a saved project at frame 120 matches the
  uninterrupted run's digest, counters and trails.

## Bounds

Cap ≤ 1,000,000 alive; burst ≤ 1,000,000; forces ≤ 64; mesh
colliders ≤ 64 × 65,536 triangles; surface source ≤ 65,536
triangles; spline ≤ 8,192 points; trail length ≤ 256 with a
1,048,576-point total budget (oldest trails evict first); cache
≤ 4,096 frames; substeps ≤ 64. Invalid configuration rejects
without mutation.

## Limitations

- Particles in a temporal (motion-blur/DoF) sequence are rejected
  explicitly at the protocol layer until temporal sampling evaluates
  particle state per shutter sample; still sequences evaluate
  particles per frame.

- Surface/spline sources bake at configure time; editing the
  source object afterwards does not move the emitter until it is
  reconfigured (mesh colliders do re-bake per scene step).
- Neighbor interaction is repulsion only (no cohesion/flocking
  alignment, no particle-particle collision response).
- Trails are point history, not rendered ribbons; instanced
  geometry is the render path (no sprite/point rendering).
- Collider velocity is the rigid-translation estimate from origin
  motion; rotational surface velocity is not modeled.
- Cache frames store full particle arrays (no compression);
  the 64 MiB project bound applies.
