# M37 procedural environments and world building (#276)

Composable terrain, path, assembly and scatter nodes over shared
tile coordinates, with stable feature IDs, seeds and authored
masks. External agents own creative choices; the engine owns
deterministic generation, constraint solving and evidence.

## Operations

All three operations are reads over a stateless asset descriptor
(`world.bind` / `world.build` / `world.inspect`, registry
211 → 214). Nothing is persisted as an authored project asset yet;
the pinned digest identifies the descriptor exactly, so reopening
the same asset reproduces the same world byte-for-byte in digests.

### world.bind

Validates and normalizes the asset and returns a pinned digest,
extent, tile grid, path solve summary, assembly/species inventory
and budget. Rejects atomically (no partial state):

- disconnected required path routes,
- invalid footprints (non-positive, outside world bounds, socket
  outside its parcel, overlapping parcels),
- path grade limits that cannot be solved within locked node
  elevations,
- structural errors (unknown fields, duplicate IDs, out-of-range
  tile/resolution/erosion parameters, unordered ranges).

### world.build

- **Terrain**: value-noise fBm elevation in global coordinates
  (adjacent tiles share border samples exactly), thermal erosion
  with collected deltas (order-independent), D8 drainage
  accumulation, and derived slope, exposure, moisture, biome and
  wear masks per tile. Halo samples feed slope/mask derivation at
  tile edges. Height/drainage fields are returned only with
  `bake: true` — bake only by explicit request.
- **Paths**: road/path graph with junction degrees, left/right
  offset polylines, and grade solving that relaxes unlocked node
  elevations until every edge respects `max_grade` (locked
  conflicts reject at bind). Parcel boundaries (rotated corners)
  and socket world positions feed reusable assemblies.
- **Scatter**: vegetation/growth sampled per global cell with
  deterministic seeds, filtered by slope/elevation/moisture,
  exclusion masks, path clearance and parcel footprints, accepted
  greedily in seeded priority order under spacing tests. Instance
  IDs are stable (`species:cell_x:cell_z`), geometry is shared by
  name, and LOD cost is reported per tile and in total.
  `reverse_tiles: true` generates in the opposite tile order;
  digests and instances must match forward order.
- **Budgets**: instance/triangle overruns reject instead of
  truncating silently.

### world.inspect

Evidence, not opinion:

- opposite tile generation orders compared: tile digests,
  instance digest, duplicate instance count, shared-border crack
  maximum;
- connectivity (components, disconnected required nodes), terrain
  slope-limit violations, path grade vs limit, placement
  collisions recounted independently, footprint issues, budget
  status;
- detail hierarchy: per-assembly layer counts with independent
  `disabled_layers` toggles, density, floating fittings with
  optional repair to support height (parent attachment preserved),
  footprint intersections, repeated-pattern maximum (intentional
  uniformity is a valid authored option), age-driven wear and
  material history, silhouettes/readability at the requested
  distances (default 10/30/100), and LOD triangle cost;
- optional `path_edit`: moving one node reports touched tiles
  (incident-edge bounds expanded by `influence_radius`) vs
  unaffected tiles/instances, whose digests must match — rebuild
  only touched tiles;
- optional `traversal`: camera tile sequence, unique tiles and
  cache memory at a given tile-cache size.

## Detail hierarchy

Authored layers: `primary` silhouette, `secondary` construction,
`tertiary` fittings, `micro` microdetail. Each part tracks parent
attachment, contact anchor (`y` vs `support_y`), scale, material,
variation seed and projection footprint. Wear and irregularity are
driven by editable masks (`exposure`, `use`, `contact`,
`drainage`, plus derived path/drainage wear) and the asset `age`.
Density, repeated patterns, floating parts, intersections and
readability at shot distance are exposed per assembly.

## Asset sketch

```json
{
  "seed": 7, "tile_size": 10, "tiles_x": 3, "tiles_y": 3,
  "resolution": 8,
  "terrain": {"amplitude": 2.5, "frequency": 0.06,
              "erosion_iterations": 6, "sea_level": -1.5},
  "paths": {"nodes": [{"id": "a", "x": 2, "z": 15}],
            "edges": []},
  "assemblies": [{"name": "storefront", "kind": "storefront",
                  "x": 10, "z": 10, "width": 6, "depth": 5,
                  "sockets": [{"name": "sign", "dy": 3, "dz": 2}],
                  "parts": [{"name": "shell", "layer": "primary",
                             "y": 2, "support_y": 0, "scale": 4,
                             "material": "brick", "seed": 3,
                             "footprint": 5, "triangles": 400}]}],
  "scatter": {"species": [{"name": "pine", "density": 0.7,
                           "spacing": 2.5, "max_slope": 0.8,
                           "seed": 11, "geometry": "pine",
                           "triangles": 220, "base_scale": 3}]}
}
```

## Limitations (plain terms)

- The asset is a digest-pinned descriptor, not yet a persisted
  authored project asset; scatter/terrain are analytic fields, not
  live-coupled to fluid/particle simulation state.
- Parcel overlap uses conservative rotated AABBs; scatter spacing
  acceptance is priority-greedy, not a global packing optimum.
- No independent craft review of the storefront/prop fixture, no
  dedicated-hardware timing, and no acceptance checkbox closes:
  PRs use Refs #276 until acceptance evidence lands on main.



