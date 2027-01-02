# Where Blood loses image fidelity

Reviewed [dbdf689](https://github.com/en0ma/Blood/commit/dbdf689bdd74f86d016a7c84114f9949a2742618) after merging #668. Scope includes the native render and agent paths, the [SOLA concept](trials/sola/concept.png), [TIDE](trials/optics/) and the [matched experiments](trials/fidelity/). Hardware throughput, every material family and final-shot convergence were outside this test.

## Verdict

Blood has a substantial CPU renderer. It can produce a physically shaded image, trace indirect light and report error. The current product studies expose gaps in both asset finishing and light transport. Passing the feature suite does not establish reference fidelity. The most useful acceptance test is a camera-matched, repeatable image across multiple views and frames.

| Domain | What actually runs | Where quality is lost |
| --- | --- | --- |
| Geometry | [Lathes, smooth normals and creases](../scene.blood), [frame interpolation](../render_normals.blood), [cage baking](../surface_bake.blood) and procedural surface detail | The [SOLA replay](trials/optics/studio.jsonl) builds five lathes plus simple boxes. A box label and straight strokes sit on curved glass. They lack the reference's conforming stock, tapered print and edge detail. Higher camera sampling cannot add them. |
| Light and glass | [Direct optics](../lighting.blood), [environment lighting](../ibl_lighting.blood), [daylight](../sky_lighting.blood), [path-traced GI](../gi.blood) and emissive sampling | The published studio shot used two analytic lights, emissive cards, a warm wall, environment off and no GI request. The camera sees surfaces through other surfaces. A branch discarded at one interface can lose most of the light at grazing incidence. |
| Camera and display | [Physical cameras](../camera3.blood), motion sampling, depth of field, [display transform](../render_image.blood), HDR and component buffers | The 432 × 540 proof uses a 95 mm lens at a higher viewpoint than the sheet's front elevation. The viewing angle determines how much of the fill surface is visible. The preview and delivery budgets differ. |
| Simulation | [Liquids and coupled motion](../fluids.blood) are available | SOLA uses a static lathed fill with an air gap. It is a useful optics test but cannot demonstrate contact wetting or a moving liquid. TIDE has an enclosed inclusion and exercises different boundaries. |
| Performance | CPU acceleration, [work estimates](../render_speed.blood), [partitioning and optional device support](../gpu_render.blood) | The ordinary image RPC does not imply GPU execution. Query the selected backend. Doubling both image axes quadruples primary samples. A 4 × 4 emitter grid costs 16 evaluations per shading point before secondary work. |
| Agent workflow | [Protocol](../protocol.blood) provides scene inspection, surface reports, exposure probing, image regions, AOVs, quality measurements and sequence review | A successful render only certifies delivery. An agent must still compare the silhouette, roughness, highlight shapes, material boundaries and lighting against the brief. |

## Diagnosis before implementation

1. The direct path computed Fresnel reflectance on the next air-to-liquid surface behind the glass. It multiplied transmitted light by the remaining fraction, but only followed reflection under total internal reflection. The [isolations](trials/fidelity/) show why tint edits failed to repair the dark band.
2. The shadow routine assumed a single pending medium and normal incidence. On encountering a child it tinted the parent as a sheet. The GI caustic estimator also repeated the initial visibility query, including on unoccluded rays.
3. The rendering protocols separate production limits, spatial samples, area-light integration and GI. In [resolve_gi](../protocol.blood) an authored GI setting activates the path tracer. The production flag alone leaves direct rendering active. Four camera samples and area_grid 4 are not 64 indirect paths.
4. Most of the improvement in cap stability in #668 came from using existing smooth shading. A high-resolution asset test should start with silhouette and normal inspection, then vary lighting and material response independently.

## Changes and remaining tests

This change follows one additional exterior reflection on the primary transmitted path. It stores the active medium inline and saves parents only for nesting. Direct and GI shadow attenuation now use segment distances and refractive indices, with angle-dependent Fresnel loss. GI reuses its first shadow intersection. Shadow visibility still follows the straight connection to the lamp. Angular transmission cannot establish a fully refracted connection through curved glass. The existing GI focusing estimate is separate.

For future trials, agents can use the following sequence without a Python creative operation.

1. Match camera, scale and silhouette to the sheet. Use surface.inspect and realism.inspect, then review the geometry in side and three-quarter views.
2. Check a neutral material, the empty vessel and the filled asset. Compare the same display transform and seed. Measure a named region in the original image at output size.
3. Budget camera, emitter and path samples independently. Confirm the returned dimensions, samples, exposure and backend. For GI, verify gi_bounces, paths_per_pixel, rays_traced and the indirect contribution. Use render.quality for convergence and flicker checks.
4. Test the next bottlenecks on two assets. Prioritize conforming label geometry and print, rough glass transmission, then visibility through curved interfaces. Require stable moving highlights, unchanged silhouettes and paired timings before promoting any default.
