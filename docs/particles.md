# Particles depth (M21, issue #164)

Deterministic particle systems extending the M09 emitter
(`docs/simulation.md`). Implementation: `particles.blood` + `particles2.blood` (slice 2:
live sources, sprites/ribbons, rotational colliders, compressed
cache, temporal particles) + `particles3.blood` (slice 3:
neighbor interactions, textured sprites, per-particle AOV
identity, temporal GI + particles) over the `ParticleSystem`
asset in `softsim.blood`; protocol surface in `protocol.blood`;
coverage in `particle_depth_tests.blood` + `particle2_tests.blood`
+ `particle3_tests.blood`.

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
   forces and neighbor interactions, apply pair-collision
   corrections/impulses, then collide.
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
  world triangles (degenerate triangles excluded, zero-area
  sources reject); direction along the face normal. Live by
  default (below).
- `volume` — uniform in `origin ± volume_half` (validated bounds).
- `spline` — arc-length-uniform along a scene spline; direction
  along the tangent. Live by default (below).

## Forces and interaction

- `vortex` (tangential, radius falloff), `attractor` (signed:
  negative repels), `turbulence` (analytic seeded sinusoids of
  position/time, bounded), and M20 field forces (field weight
  along the field direction).
- Neighbor repulsion over a uniform spatial hash with stable
  (i, j) pair ordering and a per-particle pair budget
  (`neighbor_max`); applied pairs are counted.
- Slice-3 neighbor interactions (`set_neighbor_interactions`,
  protocol `neighbor_cohesion/alignment/viscosity/collision/
  restitution` on create/materialize, inspect reports config +
  `neighbor_collisions`): cohesion attraction
  `cohesion * (d/radius)` (zero at contact, so separation can
  win), flocking alignment and viscosity as relative-velocity
  exchange `(alignment+viscosity) * (1-d/radius) * (vj-vi)`, and
  particle-particle collision when `d < ri+rj` (positional
  de-overlap, each side `collision/2` of the overlap, plus a
  normal restitution impulse when approaching; equal masses).
  All pair terms are antisymmetric, so total momentum is
  conserved exactly; pairs beyond `neighbor_radius` are not
  considered even if radii overlap. All zero (default)
  reproduces slice-1/2 repulsion exactly. Authored `slice3`
  record, omitted at defaults.

## Collision

Analytic plane/sphere/box colliders plus scene-mesh colliders:
world triangles baked from an object, re-baked on every scene
step so moving objects sweep against particles. The segment test
is swept (fast particles do not tunnel through thin geometry);
penetration resolves by closest-point push-out. Restitution and
friction apply to velocity relative to the collider's surface
velocity: estimated translation plus rotation,
`v + omega x (point - origin)`. Angular velocity is estimated
from the object's world-basis change between scene steps
(`omega = sum(cross(col_old, col_new)) / (2 * span)` over
normalized columns; exact for small steps, under-reads finite
rotation by `sin(theta)/theta`, scale normalized out), so a
rotating paddle drags particles tangentially.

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

## Slice 2: live sources, sprites, ribbons, compression, temporal

### Live emitter sources

Surface and spline sources are **live by default**
(`live_source: true`): every scene step/seek re-bakes the source
from its scene object/spline before stepping, so moving the
source object or replacing the spline moves births. Unchanged
geometry is a no-op and keeps the restart cache valid; changed
geometry invalidates the cache (baked frames were emitted from
the old geometry). A source that no longer resolves (deleted or
degenerate) fails the step atomically instead of emitting from
stale geometry. `live_source: false` restores frozen
bake-at-configure behaviour. Seek replay uses current scene
geometry for all replay ticks; animation-driven source movement
is sampled at the evaluation/subframe time, not per historical
tick. Direct `ParticleSystem.step()` without a scene does not
refresh.

### Render modes: instances, sprites, ribbons

`render_mode` is `instances` (slice 1 linked-instance pool),
`sprites`, `ribbons`, or `sprites_ribbons`. Non-instance modes
hide the instance pool so particles are never drawn twice;
returning to `instances` re-materializes. Shading parameters:
`sprite_scale` (half extent = radius x scale), `sprite_opacity`,
`sprite_softness`, `ribbon_width` (metres), `ribbon_opacity`,
`ribbon_fade` (tail alpha factor). Mode/shading changes do not
touch simulation state or the cache; invalid values reject
without mutation.

- **Sprites** are a renderer compositing pass: camera-facing soft
  discs, depth-tested against center-ray AOV depth (+0.001 bias),
  blended far-to-near into RGB/direct/coverage. Object/material/
  face AOVs remain geometry center-ray identity (like volume
  compositing); sprite-only pixels do not become valid object
  pixels, and GI component AOVs do not include sprite
  contribution. `ParticleSystem.sprites(eye, up)` also returns
  rotated camera-facing quads (corners, right/up axes) for
  agent-side textured quads; the built-in renderer draws
  untextured soft discs. Physical-camera lens distortion is
  ignored for sprites/ribbons (equivalent render camera).
- **Ribbons**: `ParticleSystem.ribbons(eye)` returns strip
  geometry per trail (2 vertices/point tail-to-head, width
  tapering to 25% at the tail, alpha fading to `ribbon_fade`,
  per-vertex color/alpha/uv, strip length; dead trails keep
  `color_end`). The renderer composites screen-space thick
  segments with a soft edge, interpolated depth, and the same
  depth/AOV contract as sprites.
- Composite work is bounded before drawing: estimated splat
  pixels <= 67,108,864 and particles <= 262,144, else the whole
  composite rejects and draws nothing. Unknown/duplicate system
  IDs reject; instance-mode systems are ignored by the composite.

### Compressed cache

Cache frames compress losslessly as `BPC1` v2: counters/IDs as
varints, every f64 field stream byte-plane PackBits over exact
bit patterns (sign/exponent/high-mantissa planes repeat heavily
in simulation state; low mantissa bytes stay near raw). Extreme
values (subnormals, -0, 1e300) round-trip bit-exactly; malformed,
truncated, oversized or trailing-byte input rejects, with the
same count/range validation as the flat authored form. Authored
projects store `cache_compressed` (base64) when every frame
compresses, flat frames otherwise; both forms non-empty rejects.
Slice-2 config persists as a `slice2` record only when
non-default, and mesh-collider angular state only when non-zero,
so earlier documents stay byte-identical. `sim.inspect` reports
`cache_compressed_bytes` vs `cache_raw_bytes` (0 compressed when
any frame cannot compress). The live state frame remains flat.

### Particles in temporal rendering

Temporal (motion-blur/DoF) frames and sequences accept
`particles: [ids]`: systems evaluate absolutely at the center
time, every shutter subframe, and shutter open/close (animation,
then cloners, then particles). Instanced particles motion-blur
through the joint spatial x aperture x temporal ray samples;
sprite/ribbon systems composite per subframe weighted
`1/subframe_count` against center depth (a nonlinear-alpha
approximation). Negative shutter times clamp particle evaluation
to t=0 (no state before the timeline start), keeping a centered
shutter on frame 0 renderable and scrub-exact. Sequential,
chunked and scrubbed temporal frames agree digest-for-digest.
Motion-vector tracked points come from instance-pool objects;
pool slots may represent different particles at shutter open vs
close. Observation streams naming particles reject explicitly
(no silent omission); temporal GI, GI sequences and row-chunked
render jobs accept particles (slice 3, below). Still/GI/physical/volume `render.image` and
`observe.buffers` accept `particles` + `time`, evaluating on a
staged clone so the live scene is untouched.

## Textured sprites and per-particle AOV identity (slice 3)

- `set_sprite_texture(width, height, rgba)` (≤1024×1024, linear
  RGB may exceed 1, alpha 0..1; protocol `sprite_texture
  {width,height,rgba}` on create/materialize, width=height=0
  clears) makes sprites textured quads: texture alpha defines
  the shape, sampled bilinearly in sprite-local UV rotated by
  the particle rotation and tinted by particle color. A
  flipbook atlas (`set_sprite_atlas(cols, rows, mode)`, 1..64
  per axis) selects the frame by age fraction (`age`, default)
  or particle ID (`id`). Untextured systems keep soft discs.
- Compositing records per-particle AOV identity on
  `RenderImage`: dominant `particle_system_ids`/`particle_ids`
  per pixel (-1 = none; identity = largest single alpha
  contribution, ties keep the earlier/farther particle),
  accumulated `particle_coverage` (capped 1) and the dominant
  contribution strength. Sprites, ribbons (trail ID) and
  instance-mode systems (center-ray object via pool slot
  mapping) all record. `observe.buffers` exposes
  `particle_ids|particle_system_ids|particle_coverage`;
  sequence frame digests mix particle identity only when a
  composite ran, so particle-free digests are unchanged.

## Temporal GI + particles (slice 3)

`render_temporal_gi_frame_particles` / `..._rows_particles`
evaluate particle systems absolutely per subframe (seek/replay,
negative shutter times clamp to t=0): instance-mode particles
enter the path tracer as geometry; sprite/ribbon systems
composite per subframe with the beauty delta folded into the
diffuse component, so `diffuse+specular+emission+volume = rgb`
stays exact and per-particle AOV coverage averages across
subframes. GI sequences (`render_sequence_gi_particles`)
composite still frames at frame time and temporal frames per
subframe; chunked/scrubbed/sequential manifests agree.
Protocol temporal GI and GI sequences accept `particles`;
row-chunked render jobs composite particle row bands (still,
still GI and temporal GI) identical to one-shot. Observation
streams naming particles still reject explicitly.

## Bounds

Cap ≤ 1,000,000 alive; burst ≤ 1,000,000; forces ≤ 64; mesh
colliders ≤ 64 × 65,536 triangles; surface source ≤ 65,536
triangles; spline ≤ 8,192 points; trail length ≤ 256 with a
1,048,576-point total budget (oldest trails evict first); cache
≤ 4,096 frames; substeps ≤ 64. Invalid configuration rejects
without mutation.

## Limitations

- Neighbor collision is equal-mass positional/impulse response
  over the neighbor radius (no mass ratios, friction, or
  continuous pair CCD); alignment/viscosity share one exchange
  form. Sprite textures are a single RGBA grid (no mip chain,
  no per-particle texture choice beyond atlas frame).
- Per-particle AOV identity is dominant-particle only (no ranked
  coverage like cryptomatte); instance identity is center-ray.
- Particles in observation streams reject explicitly.
- Sprite/ribbon compositing ignores lens distortion and tests
  depth at pixel centers, so grazing-angle bleed/occlusion is
  possible; temporal sprite alpha is a per-subframe approximation
  against center depth.
- Live-source seek replay uses current geometry for all ticks;
  per-tick historical source poses are not recorded.
- Compressed cache is lossless but bounded by f64 mantissa
  entropy: smooth state compresses below raw, random state stays
  near raw. The 64 MiB project bound applies.

