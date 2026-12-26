# Cloth, hair and grooming (M22)

Garment cloth and groomed hair on top of the M09 XPBD core
(`docs/simulation.md`). Implementation: `cloth_hair.blood`; tests:
`cloth_hair_tests.blood` (17 tests).

## Garment cloth

`GarmentCloth.from_mesh(mesh, particle_mass, structural_compliance,
shear_compliance, bend_compliance, dt, gravity)` builds particles from
mesh vertices and distance constraints from topology: structural edges,
shear diagonals across shared edges, and bend constraints between
opposite vertices of adjacent triangles. Closedness (every edge in
exactly two faces) is measured at construction.

- **Mesh colliders**: `MeshCollider.from_mesh(mesh, center, friction,
  thickness)` with linear/angular velocity (`set_velocity`). Contact is
  swept segment-triangle continuous collision from the pre-step position
  to the solved position (anti-tunnelling), plus proximity projection
  within thickness. Friction blends particle tangential velocity toward
  the collider surface velocity `v + omega x r`, so moving/rotating
  colliders drag cloth.
- **Two-way rigid coupling**: `RigidSphere` bodies integrate gravity and
  exchange positional correction and inelastic normal impulse with cloth
  particles and cloth faces (barycentric distribution), split by mass.
- **Tearing**: `set_tear_threshold(ratio)`; structural constraints whose
  post-solve or predicted (`pos + v*dt`) stretch exceeds the threshold
  are removed, faces sharing the torn edge leave the surface, a
  `TearEvent {tick, a, b, stretch}` is recorded, and `topology_version`
  increments. Vertex IDs stay stable.
- **Pressure**: `set_pressure` on closed garments only (rejected on open
  meshes); per-vertex force from incident face area vectors.
- **Attachments**: `attach(particle, anchor, velocity)` pins a particle
  to a constant-velocity kinematic anchor (moving character proxy).
- **Seams**: `add_seam(a, b, compliance)` distance constraints.
- **Cache/replay**: `bake(steps)` records per-frame positions, topology
  version and torn edges; `snapshot`/`restore` capture full solver
  state (network, faces, tears, colliders, rigid spheres, attachments)
  for exact deterministic replay.

Scene assets: `Scene.add_garment`, `garment_step` (writes the current
surface back to the bound object), `garment_add_mesh_collider`,
`garment_add_rigid_sphere`, `garment_attach`, `garment_inspect` — all
revision-guarded.

## Hair and grooming

`HairGroom.new(scalp_mesh, segments, dt, gravity)`; roots are
`HairRoot {face, barycentric, seed}` on the scalp surface (validated:
face in range, barycentrics finite, non-negative, summing to 1).

- `add_guide(root, length)` guide strands grown along the scalp normal
  with droop and seeded lean.
- `set_density(face, scale)` per-face density; `generate_children(
  per_guide, seed)` spawns children with seeded barycentric jitter,
  count scaled by face density, shape blended toward the guide. Strand
  IDs are append-only and stable.
- `groom(clump, curl, noise)`: children pulled toward the nearest guide
  rest shape, helical curl around the strand axis, seeded noise growing
  toward the tip. Fully deterministic for a given seed set.
- Dynamics: Verlet integration, roots pinned to the moving scalp
  (`set_scalp_velocity`), length constraints from rest segment lengths,
  bend smoothing toward rest direction; `root_drift()` measures pre-pin
  root error. `snapshot`/`restore` for exact replay.
- `repair_root(id, root)` re-roots one strand preserving its ID, guide
  flag and every other strand exactly.
- Rendering geometry: `tube_mesh(radial)` radius-tapered tubes with
  parallel-transported frames; scene asset binds an optional material.

Scene assets: `Scene.add_hair_groom` (tube mesh written to the bound
object), `hair_step`, `hair_inspect`.

## Protocol

`garment.create` (grid garment, pin edge, tear threshold, damping),
`garment.add_mesh_collider` (box collider with velocity/angular
velocity), `garment.step` (optional bake), `garment.inspect`,
`hair.create` (box scalp, guides, children, grooming, radius, material,
scalp velocity), `hair.step`, `hair.inspect`. All mutations are
revision-guarded.

## Authored project

Garments and grooms persist in `blood-project/1` as `garments` /
`hair_grooms` scene records (schema 1): full solver state including
constraints, colliders, rigid spheres, attachments, tears and topology
version for garments; scalp, strands (roots, points, rest shape),
density and grooming parameters for hair. Records are validated on
staged open; invalid records reject the whole open. Scenes without
garments/grooms serialize byte-identically to before. Strand seeds are
masked to the exact JSON integer range.

## Limitations

- Mesh contact is particle-vs-triangle (swept + proximity), not
  triangle-triangle continuous collision or edge-edge contact.
  Self-collision remains the M09 particle-thickness projection.
- No anisotropic continuum stretch/shear tensor; tearing removes faces
  without duplicating corner attributes (UV/material) or remeshing.
- Rigid coupling covers dynamic spheres, not general rigid bodies with
  angular response. Attachments are constant-velocity anchors, not yet
  bound to evaluated character transforms.
- Hair guide weights are implicit (nearest guide for clumping); density
  is per-face scalar, not texture maps. No hair self-collision or scalp
  collision beyond root pinning; tubes only, no curve renderer.
- Cache frames are in-memory; authored projects persist solver state,
  not cache frames. Legacy cloth/soft-body/particle assets still fail
  project save explicitly.
