# Cloth, hair and grooming (M22)

Garment cloth and groomed hair on top of the M09 XPBD core
(`docs/simulation.md`). Implementation: `cloth_hair.blood` + `cloth_hair2.blood` (slice 2);
tests: `cloth_hair_tests.blood` (17) + `cloth_hair2_tests.blood` (16).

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

### Grow fibres on a scene object

Send this request after creating object 0 at revision 1. Replace the IDs
with values from the current session.

```json
{"jsonrpc":"2.0","id":2,"method":"hair.create","params":{"expected_revision":1,"surface_object":0,"count":500,"length":0.003,"segments":2,"radius":0.0001,"comb":[1.5,0,0],"seed":7,"render_mode":1}}
```

- `surface_object` captures the evaluated mesh in world space at creation
  (1–65,536 triangles and up to 196,608 vertices). Omit it for the
  original box. By default the groom keeps its initial snapshot. To track subsequent
  source poses, set `follow_surface` to true at creation.
- Supply either explicit `guides` or `count` (1–4,096) and positive
  `length` in metres. For scattering, optional `faces` restricts roots to
  1–64 unique evaluated triangle IDs. The response reports the selected
  area in `scatter_area_m2` (zero for explicit roots). Divide the guide
  count by this area to compare guide density across objects. Child
  density textures affect subsequent child generation.
- Omit `comb` for the existing seeded lean. An explicit vector replaces
  lean with the normalized sum of the face normal and the vector's
  projection into its tangent plane. A zero vector grows straight out.
  Magnitude is limited to 10. Curl and noise apply afterwards.
- Ribbons face the supplied `view_direction` (toward the camera).
  A segment parallel to that direction has no projected width and is
  skipped. Use tubes for views around the asset. Query `hair.inspect`
  with the returned hair ID and inspect a render after each change.

See the [ear and textile trial](trials/groom/README.md) for replay requests.

### Refresh a groom after a pose change

Use `surface_object` with `follow_surface: true` and zero scalp velocity.
Bind to the evaluated output mesh of the rig or simulation. This binding
persists when saving and reopening the project.

Timeline sampling through `animate.evaluate` refreshes following grooms after
the rig is skinned. Garment steps refresh them after cloth mesh writeback.
This includes sequence playback. The enclosing edit commits once, without
advancing hair dynamics. Unchanged surfaces skip groom regeneration.
An invalid binding rejects the staged update. Inspect the groom before
retrying or undo the incompatible source change.

For direct edits such as `rig.pose` outside the timeline, refresh explicitly.

1. Pose the source. Read `hair.inspect` using the returned hair ID.
   `surface_valid` checks the ordered triangles, root frames and groom
   transform. If false, restore the source or recreate the groom.
   `max_root_gap_m` measures current separation. `stale_strands` also
   counts changed tangent frames even when the root did not translate.
2. Send `hair.step` with the current revision, hair ID and `steps: 0` to
   transport the current, previous and rest points to the new frames
   without advancing time. Positive step counts sample the source once
   before simulating. A still render of the current scene uses the
   existing geometry.
3. Inspect again. Expect zero stale strands and zero current separation.
   The older `root_drift` records the previous correction, so it can stay
   positive after a successful refresh.

Keep the generated hair object's transform at identity. Topology changes,
deleted sources and degenerate root triangles reject the update atomically.
Frame transport preserves local strand lengths under source scaling.
It does not add inertial impulses or resolve collisions on a zero-step refresh.

## Slice 2 depth (`cloth_hair2.blood`)

- **Exact CCD**: `ccd_vertex_face`, `ccd_edge_edge` and
  `ccd_triangle_triangle` solve coplanarity cubics for the earliest
  time of impact in the step; `GarmentCloth.set_ccd(enabled,
  thickness)` rolls each vertex back to its earliest contact
  (self, collider and rigid-body faces) so fast cloth cannot tunnel
  through faces or edges. `ccd_contacts` / `ccd_toi` report the last
  step.
- **Anisotropic cloth**: `set_anisotropic(warp_direction, warp, weft,
  shear)` projects stretch along warp/weft axes with separate
  compliances plus a shear term; `strain()` reports measured
  (warp, weft, shear) strain diagnostics.
- **Tear remeshing**: `set_tear_remesh(true)` duplicates vertices
  along torn edges instead of dropping faces, preserving corner UVs
  (`set_corner_attributes`, `corner_uv`), per-face materials
  (`face_material`) and vertex provenance (`vertex_source` traces a
  duplicate back to its original vertex). `surface()` exposes the
  remeshed surface.
- **Rigid coupling beyond spheres**: `RigidBox` / `RigidCapsule`
  bodies with analytical inertia, angular velocity and friction
  exchange positional correction and impulse with cloth particles
  and faces two-way (`add_rigid_box` / `add_rigid_capsule`), with
  constraint re-projection after contact.
- **Evaluated character attachments**: `Scene.garment_attach_rig`
  pins a particle to a rig joint (plus offset) and
  `Scene.garment_attach_object` to a scene-object vertex; anchors are
  re-evaluated from the current pose/transform on every step, so a
  cape follows a travelling, turning character instead of a
  constant-velocity proxy. `garment_attachment_kind` distinguishes
  anchor kinds.
- **Hair collision and rendering**: `HairGroom.set_collision(
  self_thickness, scalp_thickness)` adds strand self-collision and
  scalp-surface collision (`collision_count` diagnostics);
  `curve_segments()` exposes strand polylines and `ribbon_mesh(
  view_direction)` builds camera-facing ribbons;
  `set_render_mode` selects tubes vs ribbons for the bound object.
- **Texture density**: `set_scalp_uv` / `generate_scalp_uv` plus
  `apply_density_texture(width, height, values)` drive per-face
  density from a texture sampled at face UV centroids.

## Slice 3 depth (`cloth_hair3.blood`)

- **Rigid convex coupling**: `RigidConvex.from_mesh` accepts any
  closed convex polyhedron (validated: closed edge manifold, outward
  winding, centroid inside every face plane, every vertex behind
  every face plane) with exact volume, volume centroid and solid
  inertia (diagonal of the exact inertia tensor; off-diagonal
  products are dropped, exact for axis-symmetric hulls).
  `add_rigid_convex` / `Scene.garment_add_rigid_convex` couple it
  two-way with cloth particles and face centroids (positional
  correction, angular impulse, friction, constraint re-projection),
  and swept vertex-face CCD against the hull stops tunneling in both
  directions. `support`, `query` (signed distance) and `contains`
  expose hull geometry.
- **Tear retriangulation**: `set_tear_retriangulate(true)` refines
  the crack boundary instead of only duplicating along it: each face
  sharing a torn edge is split at a new midpoint particle (averaged
  position/velocity, interpolated corner UVs, copied face material,
  structural constraints at half rest length), the far side separates
  onto duplicated endpoints, and `retriangulations()` counts split
  faces. Sub-triangle areas partition the original face.
- **Attachment substeps**: `set_attachment_substeps(1..64)` subdivides
  each garment step so evaluated anchors are re-sampled inside the
  step; `Scene.garment_step_animated` evaluates an animation at every
  substep end, so attachments follow the animated pose path (a swing
  out and back inside one step drags the cloth along it) instead of
  yanking to the end pose. Tick/time accounting stays one tick per
  whole step and bake still records one frame per step.
- **Strand shading**: `HairGroom.set_shade(root, tip, roughness,
  specular, transmission, shift, light)` authors Kajiya-Kay strand
  shading (shifted-tangent diffuse, specular lobe, backlit
  transmission, root-to-tip albedo gradient, deterministic per-strand
  variation). `strand_shade(light, view)` returns per-segment
  samples; `vertex_shade_colors()` aligns colours with the tube or
  ribbon render mesh, and the bound scene object carries them as a
  vertex-domain `hair_shade` colour attribute, refreshed on step.

## Protocol

`garment.create` (grid garment, pin edge, tear threshold, damping,
slice-2 CCD/anisotropy/tear-remesh options, slice-3
tear-retriangulation and attachment substeps),
`garment.add_mesh_collider` (box collider with velocity/angular
velocity), `garment.add_rigid` (two-way box/capsule/convex body;
convex takes `vertices`/`faces`), `garment.attach` (evaluated
rig-joint or object-vertex anchor), `garment.step` (optional bake,
or `animation` + `start_time` for substep-sampled animated
attachments), `garment.inspect` (incl. CCD, strain, rigid-body,
retriangulation and substep diagnostics), `hair.create` (box or mesh snapshot,
guides, children, grooming, radius, material, scalp velocity,
collision, render mode, density texture, strand-shade parameters),
`hair.step`, `hair.inspect` (incl. shade diagnostics). All mutations
are revision-guarded.

## Authored project

Garments and grooms persist in `blood-project/1` as `garments` /
`hair_grooms` scene records (schema 1): full solver state including
constraints, colliders, rigid spheres, attachments, tears and topology
version for garments; scalp, strands (roots, points, rest shape),
density and grooming parameters for hair. Records are validated on
staged open; invalid records reject the whole open. Scenes without
garments/grooms serialize byte-identically to before. Strand seeds are
masked to the exact JSON integer range. Slice-2 state (CCD/anisotropy
settings, rigid boxes/capsules, evaluated attachments, corner
attributes, hair collision/render mode/density texture) persists in
additive `slice2` records; garments/grooms not using slice-2 features
serialize byte-identically to slice 1. Slice-3 state (rigid convex
hulls, tear-retriangulation flag/count, attachment substeps, strand
shade parameters) persists in additive `slice3` records on the same
terms.

## Limitations

- CCD rolls vertices back to earliest contact; it is not a full
  impact-zone / simultaneous-contact solver, and very dense
  self-contact can still leave residual interpenetration for the
  proximity projection to resolve.
- Anisotropy is a warp/weft/shear projection model, not a full
  continuum tensor with measured fabric parameters. Tear
  retriangulation refines the crack boundary with midpoint splits;
  it does not heal tears or adaptively refine away from the crack.
- Rigid coupling covers spheres, boxes, capsules and convex hulls;
  non-convex mesh rigid bodies and two-way coupling with the M08
  PhysicsWorld remain open. Convex inertia drops off-diagonal
  products of inertia.
- Hair guide weights are implicit (nearest guide for clumping).
  Strand shading is Kajiya-Kay evaluated per segment/vertex, not a
  full curve renderer with multiple scattering or shadowed
  self-occlusion.
- Cache frames are in-memory; authored projects persist solver state,
  not cache frames. Legacy cloth/soft-body/particle assets still fail
  project save explicitly.
