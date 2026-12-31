# Deformers, generators and sculpting (M19, #162)

Non-destructive deformer stack on scene objects: the source cage, UVs,
selections and face materials are preserved; evaluated vertices are a
pure function of cage + stack, so cage edits, reorder, bypass and
authored reopen all re-derive identically.

## Stack entries

Each entry is a `Modifier` (origin/axis/rate/enabled) plus a
`DeformationMode` kind, an optional spherical/axial falloff field
(`SpatialField`, scales the entry rate), and parallel lattice/delta
stores for FFD and sculpt layers.

| kind | name | parameters |
| --- | --- | --- |
| 0 | twist / taper | rate per unit axial distance |
| 1 | shear | direction, rate |
| 2 | bend | direction, rate |
| 3 | bulge | rate, amount = axial extent; radial factor `1 + rate(1-(h/extent)^2)^2` inside the window, identity outside, collapse rejects |
| 4 | squash | volume-preserving: axial `1+rate`, radial `1/sqrt(1+rate)` |
| 5 | wrap | direction, amount = cylinder radius; tangent coordinate becomes arc length |
| 6 | ffd | aux = cage extents, grid dims 2..5 per axis, Bernstein-blended control offsets; outside the cage is identity |
| 7 | displace | direction, rate = amplitude, amount = frequency (deterministic sine wave) |
| 8 | smooth | amount = lambda in [0,1]; live Laplacian neighbor average at the previous stack depth |
| 9 | shrinkwrap | target object, rate = blend in [0,1]; live closest point on the target's evaluated surface; self/cyclic targets reject |
| 10 | sculpt | per-vertex delta layer, amount = strength scale; delta count must match the evaluated vertex count or evaluation fails closed |

Operations: `Scene.add_modifier`, `set_modifier` (bypass/rate),
`set_modifier_mode`, `set_modifier_field`, `set_modifier_lattice`,
`swap_modifiers` (reorder; fields/lattices/deltas/bindings follow),
`remove_modifier` (bindings shift), `bake_modifiers` (write evaluated
positions into the cage and clear the stack; topology/UVs/selections
untouched; subdivided objects reject).

Protocol: `deform.add/set/remove/swap/inspect/bake`.

## Sculpt brushes

`Scene.sculpt` / `deform.sculpt` appends one stroke as a sculpt layer
(kind 10) computed from currently evaluated positions: grab, inflate
(along evaluated vertex normal), smooth (toward neighbor average),
flatten (toward a plane), pinch (toward center), crease (groove
along the direction axis through center: pull toward the axis and
inward along the vertex normal), asymmetry (deterministic
position-hashed normal noise breaking perfect symmetry at authored
scale), with
`(1-(d/r)^2)^2` falloff. Optional symmetry mirrors the brush across a
plane; each vertex takes the stronger contribution, so seam vertices
are never double-displaced. Layers are ordinary stack entries: bypass,
reorder, strength-scale (amount), remove and bake all apply. Subdivided
objects reject (sculpt the cage).

## Generators

Existing spline generator assets cover sweep, loft, extrude and lathe
(revolve); `deform.generator` exposes lathe/loft/extrude over spline
assets. New mesh generators bake evaluated world-space geometry into a
new object with material/face materials replicated:

- `Scene.array_object` / `deform.array`: grid copies, optional
  coincident-vertex welding.
- `Scene.symmetry_object` / `deform.symmetry`: mirror across a plane,
  flipped winding, seam welding within epsilon.

## Authored projects

Stack entries serialize in `blood-project/1` including mode
amount/aux/grid/target, FFD lattice offsets and sculpt deltas. Older
documents without the additive fields decode with identity defaults.

## Limitations (slice 1, superseded below)

Slice 2 below closes the acceleration, multires/crease,
surface/collision/jiggle, metaball/volume and live-recipe gaps
listed here originally. FFD cage remains axis-aligned in local
space.

## Slice 2 (M19 depth)

Stack kinds 11-13, all local-space like shrinkwrap, revision-guarded
and atomic, with falloff-field weighting where applicable:

| kind | name | parameters |
| --- | --- | --- |
| 11 | surface | target object, rate = blend in [0,1]; each vertex binds barycentrically to its closest target face at bind time (`Scene.bind_surface_deform`, BVH-accelerated) with signed normal offset preserved, so target edits carry vertices |
| 12 | collision | target object, amount = clearance, rate = blend; vertices inside the clearance band push out along the closest-point direction (face normal when on the surface) |
| 13 | jiggle | rate = stiffness omega^2, amount = time seconds, aux.x = damping ratio in [0,1), aux.y = initial lag amplitude, direction = impulse direction, grid = impulse phase ms; damped-spring lag is a pure function of authored parameters, so scrubbing is exact with no time-keyed cache to go stale |

Self/cyclic surface and collision targets reject, as with
shrinkwrap. `deform.add` accepts `surface|collision|jiggle`
(surface/collision require `target`; jiggle takes `damping`,
`amplitude`, `phase_ms`).

### Accelerated evaluation

`TriangleIndex` is a median-split BVH over evaluated triangles
(leaves of 8, AABB pruning, exact ties to the lowest face ID) whose
closest queries report triangles actually tested.
`Scene.evaluated_positions` evaluates the whole stack in batch:
adjacency built once for smooth entries, one BVH per
shrinkwrap/collision target, results identical to per-vertex
`evaluated_vertex` (pinned by tests) with `triangles_tested`
reporting the accelerated work. Bake, sculpt, array and symmetry
builders run on the batch path.

### Creases and multiresolution sculpt

Authored `EdgeCrease` weights live on the cage (`Scene.set_crease`,
`deform.crease`/`deform.creases`; weight 0 removes, >= 1 sharp,
fractional semi-sharp blending smooth/sharp rules, decaying by 1
per subdivision level via `crease_propagate`). Creased Loop
subdivision (`loop_subdivide_creased`) keeps the same topology and
vertex order as `Mesh.loop_subdivide` and matches it exactly with
no creases; sharp edge points are midpoints, vertices with two
sharp creases follow the boundary rule along them, other sharp
vertices are corners. `set_subdivision_level` and crease edits
regenerate the refinement with creases at both levels.

`Scene.sculpt_multires` / `deform.sculpt` with `level` evaluates the
brush on the creased refinement at level 0..2 and stores the delta
layer bound to that level's vertex count (level recorded in the
entry grid); the cage and lower levels are untouched. Changing the
subdivision level afterwards makes the layer fail closed until
removed, exactly like a topology edit. Level 0 is identical to
legacy `sculpt`.

### Metaball / volume builder

`metaball_field` sums `strength * (1 - (d/radius)^2)^2` sources
(negative strength subtracts); `metaball_mesh` / `deform.metaball`
extracts the iso surface by marching tetrahedra with exact edge
welding (closed manifold for a single ball, volume checked against
the analytical iso radius). `field_mesh` is the shared extractor.
`Scene.volume_builder_object` / `deform.volume` combines evaluated
objects as closest-face signed-distance fields (BVH-accelerated)
with polynomial smooth union (`blend`) and subtraction, extracting
the zero surface in world space. Grid dimensions are bounded at 64
per axis; empty surfaces reject.

### Live array/symmetry recipes

`Scene.add_array_recipe` / `add_symmetry_recipe` (or
`deform.array`/`deform.symmetry` with `live: true`) create an output
object plus a recipe record. `evaluate_deform_recipe(s)` /
`deform.recipe_evaluate` rebuilds outputs whose source stamp
(mesh/topology/subdivision/stack/world transform) changed; clean
recipes are a no-op without a revision bump, failed rebuilds keep
the previous output, chained recipes settle over passes.
`bake_deform_recipe` / `deform.recipe_bake` makes the output an
ordinary editable object; `deform.recipes` lists dirty state and
evaluation counts.

### Authored projects (slice 2)

Attachments, creases and recipe records serialize in
`blood-project/1`, omitted when empty so earlier documents stay
byte-identical; staged open validates bounds, barycentric weights,
crease endpoints/duplicates and recipe references. Recipe outputs
are authored meshes in the document; the reopened source stamp is
adopted so only later source edits rebuild them.

### Remaining limitations

- Surface/collision/shrinkwrap evaluate in object local space;
  world-space binding across differently transformed objects is not
  modelled (same as slice 1 shrinkwrap).
- Jiggle is a single-mode spring per entry, not per-vertex
  simulation with velocity inheritance from animation.
- Crease blending is a single-level smooth/sharp blend, not full
  semi-sharp Loop with crease-tagged vertex rules at every valence;
  no vertex creases.
- Multires layers bind to one level's vertex count; editing at a
  lower level does not reproject higher-level deltas.
- Volume-builder sign uses the closest face normal (exact for
  convex sources, approximate in deep concavities); grids are dense
  and bounded at 64^3 cells.
- Recipes rebuild whole output meshes; no partial/incremental
  update, and recipe outputs cannot themselves be subdivided while
  live.

## Slice 3 (binding survival, vertex creases, UV replication)

Issue next step — verify UV and source binding survival after
stacked topology changes — is now measured and repaired instead of
assumed:

- `Scene.deform_binding_report` / `deform.bindings` (read-only):
  valid/stale stack entries, sculpt/surface layer staleness (delta
  and attachment counts, attachment face/barycentric validity),
  crease and vertex-crease counts with stale creases (edge/vertex
  no longer on the cage), subdivision level, source vs evaluated
  vertex/face counts, UV currency and assigned coverage, and
  evaluated bounds (`evaluated_ok` false, bounds zero, when a stale
  binding makes evaluation fail closed).
- `Scene.rebind_deform_bindings` / `deform.rebind`: drops creases
  whose edge/vertex vanished (refreshing the refinement, rolling
  back on failure), reprojects stale sculpt layers between
  subdivision levels, and re-attaches surface layers from their
  pre-entry evaluated positions to the target's current surface
  (explicit rebind: identity at rate 1 until the target moves).
  Layers that cannot be repaired this way stay stale and counted;
  bindings are never invented by truncating or padding by index.
  A no-change rebind succeeds without a revision bump.
- Cross-level sculpt reprojection (`sculpt_delta_reproject`,
  `Scene.reproject_sculpt_layer`, `deform.reproject`): refining
  keeps original-vertex deltas and averages endpoint deltas onto
  new edge points; coarsening keeps original vertices and drops
  edge-point detail. Refine-then-coarsen is exact. The layer's
  level is inferred from its delta count; a count matching no
  level of the current cage rejects unchanged. Reprojecting also
  moves the object to the target level so the layer evaluates.
- Vertex creases: `a == b` in `deform.crease` / `Scene.set_crease`
  pins that vertex through subdivision (fractional weights blend
  toward pinned, weight decays by 1 per level like edge creases),
  without creasing incident edges. They serialize in
  `blood-project/1` in the existing crease list.
- UV and face-material survival through generators: array and
  symmetry replication now carry per-face UVs (mirrored faces swap
  b/c UVs with their corners) and face materials, including from
  subdivided sources (cage parent face = evaluated face / 4^level).
  Welding filters per-face data by surviving face index instead of
  desynchronizing and discarding it.
- Live recipe outputs can be subdivided: rebuilding a recipe
  re-refines the new cage at the output's level (creases included)
  and subdivides replicated cage UVs, instead of rejecting.
  Baking while subdivided keeps the refinement.

Gate B stacked-product fixture (in `deformer3_tests.blood`): UV'd
box with edge + vertex creases, subdivision, twist, multires
sculpt and surface bind; authored reopen reproduces positions,
UVs and binding report exactly; a cage edit after reopen
(drop to cage, edit, re-refine) re-derives deterministically with
UVs and bindings intact.

### Remaining limitations (slice 3)

- Surface/collision/shrinkwrap still evaluate in object local
  space; world-space binding across differently transformed
  objects is not modelled.
- Jiggle is a single-mode spring per entry, not per-vertex
  simulation with velocity inheritance from animation.
- Crease blending is a single-level smooth/sharp blend, not full
  semi-sharp Loop with crease-tagged vertex rules at every valence.
- Sculpt reprojection is exact only between subdivision levels of
  the same cage topology; a cage topology edit (bevel, collapse)
  leaves delta counts matching no level, reported stale for manual
  removal rather than transferred by proximity.
- Volume-builder sign uses the closest face normal (exact for
  convex sources, approximate in deep concavities); grids are dense
  and bounded at 64^3 cells.
- Recipes rebuild whole output meshes; no partial/incremental
  update. Named attributes are not yet replicated through
  array/symmetry generators (UVs and face materials are).
- Independent visual review and dedicated-hardware p95 remain open
  for acceptance.
