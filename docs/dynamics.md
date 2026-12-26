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
  substeps). This is substepping, not swept time-of-impact solving.
- **Snapshot/restore**: full body state + tick count; restore requires
  the same body count and replays identically.
- **Diagnostics**: total momentum, kinetic energy (linear + rotational),
  awake count, last-step contact count and maximum penetration.

## Scene integration

Physics worlds are scene assets (`Scene.add_physics_world`), so
checkpoint/rollback and protocol atomicity cover them. Bodies bind to
scene objects by ID: initial pose comes from the object's world
transform (orientation extracted from the basis, scale preserved), and
`Scene.physics_step` writes simulated poses back to the same object IDs
atomically under a revision guard. Unbound free bodies (planes, walls)
are added with `Scene.physics_add_free_body`.

Protocol operations: `physics.create_world`, `physics.add_body`
(object-bound or free), `physics.step`, `physics.inspect`.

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
- No warm starting or contact caching across steps; large stacks rely on
  substeps + iterations. Broadphase is O(n²) pair testing with a
  bounding-sphere reject (4096-body cap), not a BVH/grid.
- CCD is substep boosting only; extremely fast small bodies against
  thin geometry can still tunnel past the 256-substep cap.
- Sleeping is per-body, not island-based; a sleeping body supporting an
  awake one is treated as static until struck.
- Capsule inertia and capsule–box contact points are approximations.
- No continuous collision for rotation (fast-spinning thin bodies), no
  soft bodies, cloth or fluids (M09/M21–M23).
