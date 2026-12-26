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
flatten (toward a plane), pinch (toward center), with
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

## Limitations

- Smooth is live but recomputes neighbor positions per vertex
  (O(faces) per vertex at that stack depth); shrinkwrap is brute force
  over target faces per vertex. Both are correct-first; acceleration
  (BVH closest, cached adjacency) is future work.
- Sculpt layers bind to evaluated vertex indices: topology edits that
  change the vertex count make evaluation fail closed until the layer
  is removed or baked. No multiresolution sculpt levels or crease
  weights yet; subdivision is Loop without creases.
- FFD cage is axis-aligned in local space; no surface/collision/jiggle
  deformers, metaball/volume builder yet.
- Array/symmetry generators bake geometry (not live recipes); lathe/
  loft/extrude/sweep remain live generator assets.
