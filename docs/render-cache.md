# Render cache, tiles and LOD (P5, Refs #416 #421)

`blood-render-cache/1` (`render_cache.blood`): profile-first CPU
render speed for any scene. No GPU claim, no fake threads.

## Profile first

`Scene.render_hotpath(camera, lights, settings)` reports scene
shape (objects, visible, geometry owners, evaluated faces,
materials, material graphs, PBR-detail materials), the analytic
ray budget by type (primary, shadow, environment, reflection),
the environment share, cached TLAS nodes and hierarchy
build/refit counters, and the dominant cost term
(`environment|shadow|primary|reflection|acceleration_build`).

At defaults the environment term dominates: 32 hemisphere
occlusion rays plus one reflection ray per hit is ~90% of the
ray budget. Draft settings (`env_samples` 2, no reflections, denoise on)
move that term down ~11x; adaptive sampling cuts primary samples
where variance is low. Face count drives acceleration build and
traversal, which is why caching matters below.

## Cached hierarchy everywhere

Previously the still, GI, adaptive and profile paths called
`Scene.object_hierarchy()`, rebuilding every BLAS on every
render call. They now trace `Scene.render_hierarchy()`:
`prepare_object_hierarchy()` builds BLAS/TLAS once per scene
state, refits placements after transform edits, and rebuilds
only when geometry or tree quality demands it.

The protocol session prepares the hierarchy on the session
scene before `render.image`/`observe.buffers`, so repeat renders
in one session reuse acceleration across calls. Preparation is
derived cache only: revision and authored state are unchanged.
Results report `render_cache_format`, `hierarchy_builds` and
`hierarchy_refits` so an agent can verify reuse instead of
assuming it.

## Tiles

`render_tile_plan(settings, lights, tiles)` splits the frame
into independent row bands with per-tile analytic ray cost;
`Scene.render_tiled(...)` renders bands and assembles in fixed
order, byte-identical to the one-shot render (pinned in
`render_cache_tests.blood`). Bands carry full-frame ray
coordinates, so a future worker pool can take them in any order;
today they run sequentially — Blood has no thread primitive and
this slice does not pretend otherwise. Protocol:
`render.image` with `tiles: 1..height` (still path only).

## LOD in the renderer

`Scene.render_lod(camera, lights, settings, policy)` classifies
visible objects with the M26 `LodPolicy` projected-diameter
plan, then renders a derived scene: culled objects hidden,
reduced/proxy non-instance owners simplified to their face
budget. The authored scene is never mutated. The report counts
full/reduced/proxy/culled/skipped and faces before/after with
the saved fraction. Protocol: `render.image` with `lod: true`
(still path only; GI/physical/camera-output/volumes/adaptive/
denoise combinations reject instead of silently ignoring it).

## Sky cache key

`sky_cache_key(sky, width, height)` hashes every input that
changes a baked equirect sky (preset, altitude, azimuth, sun/sky
scale, exposure EV, shadow samples/softness, ground albedo,
bake size). Equal keys may reuse a bake; any difference misses.
GI itself is not cached across frames in this slice.

## Limits

- No GPU backend, no parallel tile execution yet (contract is
  tile independence + fixed assembly).
- LOD simplification is the existing greedy simplify; instances
  share owner geometry and are not simplified per instance.
- Dedicated-hardware p95 and a production-size Cyclist timing
  remain open; shared-VM numbers are order-of-magnitude only.
