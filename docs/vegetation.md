# Vegetation and renderable traffic (A25 #418, #417)

General world-building tools, not Cyclist-specific.

## Vegetation

`vegetation.inspect` (read-only) reports per-tree scatter position,
height, digest and wind offset. `vegetation.assemble` (mutating,
revision-guarded) builds one bark + one canopy object per tree plus
a grass-scatter object as ordinary editable scene meshes.

Controls: `seed`, `species` (`oak`|`pine`|`hedge`), `age` 0..1,
`density` 0..1, `wind_phase`, `wind_amp_m`, `canopy_gap` 0..0.9,
`count` 1..64, `spacing_m`, `origin`, `exclusion_radius_m`
(collision-exclusion disc, deterministically resampled), `grass`.

Oak trees are recursive branch hierarchies (tapered tube shells)
with leaf-cluster ellipsoids at branch tips; a canopy-gap azimuthal
sector is removed. Pines are tiered cone clusters; hedges are dense
low cluster rows. Root flare tubes end exactly at ground
(`max_root_contact_error_m` is measured and reported). Per-tree
variation is hashed from `(seed, index)` only, so revising one tree
leaves neighbour positions/digests unchanged. Wind displaces canopy
clusters by a height-weighted sine of phase, identical across trees
at the same height, so tracking shots and shadows move consistently.

Limits: leaf clusters are shaded shells, not alpha cards; wind is
authored phase displacement, not fluid simulation; no seasonal
growth. Independent visual review (L6) remains open.

## Renderable traffic

`traffic.assemble` (mutating) simulates the default crossing
(same parameters as `traffic.simulate` plus `frame` and `offset`)
and assembles that frame as editable objects: vehicles (body, cabin
glass, wheels, headlights) oriented by heading, pedestrians (legs
to simulated feet, torso, head). Returns object/vehicle/pedestrian
IDs, active count, bounds, simulation digest and clearance.
