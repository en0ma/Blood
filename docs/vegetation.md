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
(collision-exclusion disc, deterministically resampled), `grass`, `leaf_detail` 0..1 (card density per cluster,
default 1.0), `translucency` 0..1 (leaf transmission, default
0.55), `alpha_cards` (default true), `twig_density` 0..1
(default 0.7).

Oak trees are recursive branch hierarchies (gnarled, furrow-ridged
bark tubes) ending in twig fans that carry bent alpha spray cards:
each card's material holds a procedural leaf-spray cutout mask
(`AlphaCutout`, seeded elliptical leaves along a stem) and primary,
shadow and GI rays discard through mask holes, so one 8-triangle
card reads as a whole spray. Cards sit on irregular
noise-displaced cluster shells so the canopy silhouette breaks up
instead of reading as ellipsoid blobs; a canopy-gap azimuthal
sector is removed. Pines use needle-elongated sprays in tiers with
tier twigs; hedges fill a box volume (flat top, skin + core) with
a twig lattice, not an oval shell. Grass blades are bent
3-segment strips with a tapered blade alpha mask and translucency
transmission. `alpha_cards: false` restores legacy geometric
diamond leaves. Assembly reports `spray_card_count`, `twig_count`
and measured `alpha_coverage` (visible mask fraction). Bark carries a procedural bark PBR detail kind
(longitudinal furrows, dark cracks); leaves carry foliage detail
plus a transmission record for translucency (light through the
canopy, green-yellow tint; `translucency: 0` disables it).
`vegetation.assemble` reports `leaf_card_count`,
`canopy_irregularity` (measured shell radial variance; ellipsoid
blobs score ~0) and `translucency`; `vegetation.inspect` reports
`cards_per_cluster` and irregularity without touching the scene. Root flare tubes end exactly at ground
(`max_root_contact_error_m` is measured and reported). Per-tree
variation is hashed from `(seed, index)` only, so revising one tree
leaves neighbour positions/digests unchanged. Wind displaces canopy
clusters by a height-weighted sine of phase, identical across trees
at the same height, so tracking shots and shadows move consistently.

Limits: the spray mask is procedural, not a scanned leaf texture;
environment/reflection secondary rays still test card geometry
without discard; alpha-cutout records are not yet persisted by
`blood-project/1` (save rejects, like transmission records);
translucency is a transmission record, not a measured leaf BSSRDF;
wind is authored phase displacement, not fluid simulation; no
seasonal growth. Independent visual review (L6) remains open.

## Renderable traffic

`traffic.assemble` (mutating) simulates the default crossing
(same parameters as `traffic.simulate` plus `frame` and `offset`)
and assembles that frame as editable objects: vehicles (body, cabin
glass, wheels, headlights) oriented by heading, pedestrians (legs
to simulated feet, torso, head). Returns object/vehicle/pedestrian
IDs, active count, bounds, simulation digest and clearance.
