# Rigid-body dynamics (M08)

`dynamics.blood` is the production rigid-body path. The older
axis-aligned `Simulation` in `simulation.blood` remains as a prototype;
new work should use `PhysicsWorld`.

## Model

- **Colliders**: sphere, oriented box, capsule (local +Y axis), infinite
  plane (half-space, static only). Volume and diagonal local inertia are
  analytical for uniform-density solids; `DynBody.from_density` derives
  mass from volume × density. Capsule inertia uses the solid-cylinder
  approximation (documented, not exact for the spherical caps).
- **Bodies**: position/orientation, linear/angular velocity, mass,
  restitution, Coulomb friction, linear/angular damping, gravity scale,
  constant force/torque, CCD flag, sleeping state. Dynamic bodies must
  have positive mass and inertia; invalid bodies are rejected atomically.
- **Integration**: semi-implicit Euler at a fixed `dt`, split into
  substeps. Angular integration uses the local-frame Euler equations
  including the gyroscopic term. Same inputs produce bit-identical state
  (deterministic replay is tested).
- **Collision**: broadphase by bounding-sphere reach (planes exempt),
  narrowphase for every shape pair: sphere–sphere, sphere–box (including
  center-inside exit), sphere/capsule segment closest points,
  capsule–box alternating projection, box–box SAT over 15 axes, and
  support-point plane tests. Face contacts generate manifolds (one point
  per participating corner) so stacks do not rock on a single point.
- **Solver**: sequential impulses, configurable iterations (default 10).
  Normal impulse with restitution (combined by max, applied only above
  1 m/s impact speed to avoid rest jitter), Coulomb friction (geometric
  mean coefficient, clamped by accumulated normal impulse plus a
  gravity-fed static term, divided across manifold points), angular
  response through the world inverse inertia tensor, and split positional
  correction with slop. Friction is applied once per substep after the
  normal iterations, using the accumulated normal impulse.
- **Sleeping**: bodies below 0.12 m/s and 0.12 rad/s for 0.5 s sleep and
  are treated as static; impulses, forces, velocity sets and impacts
  from moving awake bodies wake them.
- **CCD**: bodies flagged `ccd` boost the substep count so per-substep
  travel stays under half their smallest feature radius (capped at 256
  substeps), and additionally get swept time-of-impact clamping: exact
  for a moving sphere/capsule/box support extent against a plane, a
  moving sphere against a static oriented box (slab test on the
  radius-expanded box) and a moving sphere against a static sphere
  (quadratic). On a hit the body stops at the impact point and its
  normal velocity is removed or reflected by restitution, so a fast
  body cannot tunnel through thin static geometry in one substep
  regardless of speed. Fast contacts (normal approach above 5 m/s)
  and TOI events are counted in diagnostics.
- **Warm starting**: accumulated normal/tangent impulses are cached
  per contact feature (stable body pair + quantized point/normal hash)
  and re-applied at the start of the next substep. The solver uses
  accumulated-impulse clamping, so a stale cached impulse can only be
  reduced toward zero, never overshoot into separation energy. The
  cache is rebuilt from each substep's contacts (stale features drop),
  is part of snapshots, and persists in `blood-project/1`
  (`contact_cache`, omitted when empty) so continuation after reopen
  stays bit-identical.
- **Snapshot/restore and cached seeking**: full body state, tick and
  contact cache; restore requires the same body count and replays
  identically. Worlds also capture checkpoints every
  `checkpoint_interval` ticks (default 60, capacity 64;
  `physics.create_world` parameter, 0 disables).
  `PhysicsWorld.seek` / `physics.seek` restores the newest checkpoint
  at or before the target tick and steps forward deterministically —
  seeking back then forward reproduces the uninterrupted state hash.
  Seeking before the oldest retained checkpoint rejects with the
  world/scene unchanged. External mutations (add body, set
  velocity/force, impulse, configure, CCD toggle) clear the seek
  timeline so a seek never resurrects pre-edit state.
- **Diagnostics** (`PhysicsWorld.diagnostics`, `physics.inspect`):
  total momentum, kinetic energy (linear + rotational), awake count,
  last-step contact count, maximum penetration, broadphase pairs
  tested vs narrowphase candidates, warm-start hits, cache entries,
  TOI events, fast contacts, checkpoint count/oldest tick, and a
  deterministic ordered-state hash for replay/restart comparison
  (Gate D).

## Scene integration

Physics worlds are scene assets (`Scene.add_physics_world`), so
checkpoint/rollback and protocol atomicity cover them. Bodies bind to
scene objects by ID: initial pose comes from the object's world
transform (orientation extracted from the basis, scale preserved), and
`Scene.physics_step` writes simulated poses back to the same object IDs
atomically under a revision guard. Unbound free bodies (planes, walls)
are added with `Scene.physics_add_free_body`.

Protocol operations: `physics.create_world` (with
`checkpoint_interval`), `physics.add_body` (object-bound or free),
`physics.step`, `physics.inspect` (diagnostics above), and
`physics.seek` (cached solver seeking).

Physics worlds persist in `blood-project/1` (`physics_world`
records: dt, gravity, substeps, iterations, ticks, diagnostics and
full body state), omitted when a scene has none so physics-free
documents stay byte-identical. Continuation after reopen is
bit-identical (M29 simulation shot, `docs/simulation-shot.md`).

## Limitations

- No joints/constraints in `PhysicsWorld` yet (distance joints exist only
  in the prototype `Simulation`); no motors, ragdolls or breakable links.
- No convex-hull or triangle-mesh colliders; agents approximate meshes
  with box/sphere/capsule compounds (multiple bodies) for now.
- Broadphase is O(n²) pair testing with a bounding-sphere reject
  (4096-body cap), not a BVH/grid; candidate counts are published in
  diagnostics so the cost is measurable at increasing body counts.
- Swept TOI covers fast bodies against static plane/box/sphere;
  fast-vs-dynamic and capsule/box movers rely on CCD substep boosting
  (256-substep cap), and there is no continuous collision for rotation
  (fast-spinning thin bodies).
- Checkpoints are in-memory only (not persisted); after a project
  reopen the seek timeline re-seeds at the reopened tick.
- Sleeping is per-body, not island-based; a sleeping body supporting an
  awake one is treated as static until struck.
- Capsule inertia and capsule–box contact points are approximations.
- No soft bodies, cloth or fluids in this world (M09/M21–M23).

