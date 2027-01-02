# SOLA · liquid surface and shadow transport

[Engine audit](../../render-fidelity-audit.md) · [Concept sheet](../sola/concept.png) · [Previous studies](../optics/)

## Matched engine comparison

| Main at dbdf689 | Updated optics |
| --- | --- |
| ![Dark secondary interface](before.png) | ![Secondary reflection retained](after.png) |

Both frames use [compare.jsonl](compare.jsonl), 216 × 270, two camera
samples, a 2 × 2 emitter grid, seed 19, direct lighting and environment
off. Both use the same ACES display settings. Only the executable changed.

| Region in the PNG | Mean luma before | Mean luma after | Below 32 before | Below 32 after |
| --- | ---: | ---: | ---: | ---: |
| Central fill surface | 21.46 | 140.95 | 92.05% | 1.14% |
| Amber below | 134.37 | 135.24 | 0% | 0% |

Measure display RGB bytes with weights 0.2126, 0.7152 and 0.0722.
Both crops use x in [86,130) from the top left. Use y in [136,142)
for the fill surface and [144,149) for the amber control. The measurement
tests for lost light at one boundary. It is not a target brightness
for other assets.

### Isolations on the original renderer

For these checks use 160 × 200 with one sample and area_grid 1. Make
one edit per fresh replay. Removing the fill removed the line. Hiding
the glass exposed a brighter, narrower surface. White liquid tint left
the band visible. Setting the fill IOR to 1 removed it. Lowering camera
eye y to 0.054 m reduced the visible top area. A brighter floor changed
the reflected colour. Keep the authored IOR of 1.36 for evaluation.

The old direct path attenuated light by Fresnel transmission at a
second dielectric, but dropped the reflected part unless the ray was
totally internally reflected. The updated path follows one extra
exterior reflection behind the first wall. A child cannot branch
again. Internal reflection continues while the largest cumulative
throughput channel exceeds 0.000001, within the existing bounce cap.

## Separate studio pass

![Material and lighting study](studio.png)

[Studio replay](studio.jsonl) uses Blood's existing procedural concrete,
a revised label and plinth, two reflection cards, a key, directional
fill, two point lights, a lighter tint and a lower viewpoint. The
384 × 480 output uses four camera samples, area_grid 3 and native
guided denoising. This shot tests art direction separately from the
engine comparison. The label remains planar and the liquid is static.

## Reproduction

Build with Blood 0.0.30. Run each file from the repository root in
a fresh process. The final response contains the native PNG.

```sh
./app serve < docs/trials/fidelity/compare.jsonl | tail -n 1 | jq -er '.result.image_base64' | base64 -d > compare.png
```

For a smaller direct timing case use the isolation settings. Replay
[GI](gi.jsonl) separately at 320 × 400, one camera sample, one path and
up to six bounces. The [TIDE control](../optics/tide.jsonl) is a second
asset with a fully enclosed core. Time process launch through response
transfer. Alternate main then candidate and candidate then main. Compare
repeats within each build. GI timings here test cost, not convergence.
