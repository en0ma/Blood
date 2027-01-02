# Choosing image quality in Blood

Use `quality_profile` on `render.image` or its `job.submit` parameters.
Omitting it preserves the manual workflow. The production flag alone
continues to select bounds. It does not turn on GI.

| Profile | Use | Spatial samples | Light grid | Production bounds | GI defaults |
| --- | --- | ---: | --- | --- | --- |
| preview | Composition and silhouette | 1 | 1 × 1 | Off | Off |
| studio | Direct highlights, reflections and edge inspection | 4 | 4 × 4 | On | Off |
| final | Assess indirect lighting and sampling error | 2 | 2 × 2 | On | 6 bounces, 8 adaptive paths per spatial sample, target 0.025, GI denoise |

The name describes a starting budget. It does not guarantee a final
image. Each explicit field takes precedence over the corresponding
default. For example, a studio request with gi_samples uses GI. Check
the returned `quality.integrator`. Leaving a previous request's samples
or area_grid in place also retains that setting. Profiles never choose
the resolution, environment, seed, exposure, lighting, camera or scene.
Do not combine them with draft mode. Observation buffers and sequences
keep their existing explicit controls.

## Try a still

```json
{"jsonrpc":"2.0","id":1,"method":"render.image","params":{"quality_profile":"final","width":320,"height":400,"seed":19}}
```

Start at a small resolution. For a simple still the maximum path count
is width × height × samples × gi_samples. The default final budget at
1920 × 1080 is 33,177,600 paths, close to the production ceiling of
33,554,432. Aperture, stereo and temporal sampling can add multipliers.
The decoder and job planner enforce existing bounds. Higher requested
quality can require a smaller test frame. A 4 × 4 area grid can cost
sixteen light evaluations per shading point for each area light.

## Read the evidence

Read top-level samples, production, exposure, execution_backend and
denoised when present. GI results include bounces, paths_per_pixel,
actual sample counts, rays_traced and mean_indirect. The quality object
adds the selected profile, actual integrator, light grid, environment
switch, GI adaptation switch and a convergence report.

For plain GI stills the report measures each pixel's linear luminance
before denoising. Its normalized standard error is
`sqrt(variance / sample_count) / (1 + abs(mean_luminance))`.
The target is gi_target_error, including any explicit override.
The adaptive pilot must have at least two observations before stopping
early. A one-observation budget can still be rendered.

| convergence.status | Interpretation | Agent action |
| --- | --- | --- |
| insufficient_samples | Some pixels have fewer than two observations. | Increase gi_samples before interpreting variance. |
| target_missed | At least one measured pixel exceeds the threshold. | Inspect worst_x and worst_y from the top left and over_target_pixels. Raise the path cap within budget or review lighting. |
| target_met | All pixels passed the estimator on this render. | Inspect reference fidelity and compare another seed before acceptance. |
| not_measured | Direct, physical, temporal or dedicated camera output. | Use matched reference renders. A direct render has no path variance estimate. |

Use the machine-readable next field as guidance. A rare light path can
be absent from a short pilot. A constant background can pass with the
wrong colour. Neither variance nor denoising measures artistic quality.
For stronger evidence, use render.quality to compare against a higher
path budget and check flicker across seeds.

The same native defaults run before job admission and for every chunk.
A queued job measures the assembled image once, before filtering.

## Glass trials

These are native Blood renders. Each row keeps the same camera, scene,
lights and display settings. The two GI columns use the same target of
0.025. The retry doubles the path cap and also changes the adaptive pilot.

| Scene | Preview | Studio | Final | Final with gi_samples 16 |
| --- | --- | --- | --- | --- |
| SOLA | ![Preview](trials/profiles/sola-preview.png) | ![Studio](trials/profiles/sola-studio.png) | ![GI](trials/profiles/sola-final.png) | ![Retry](trials/profiles/sola-retry.png) |
| TIDE | ![Preview](trials/profiles/tide-preview.png) | ![Studio](trials/profiles/tide-studio.png) | ![GI](trials/profiles/tide-final.png) | ![Retry](trials/profiles/tide-retry.png) |

Replay [SOLA](trials/fidelity/studio.jsonl) or [TIDE](trials/optics/tide.jsonl)
through `app serve`. In the last request remove production, area_grid,
samples, denoise, denoise_strength and denoise_radius. Set width to 96,
height to 120 for SOLA or 96 for TIDE and select the column's quality_profile.
For the retry set quality_profile to final and gi_samples to 16.

| Scene | GI cap per spatial sample | Mean samples per pixel | Pixels over target | Peak normalized error |
| --- | ---: | ---: | ---: | ---: |
| SOLA | 8 | 8.51 | 3,755 / 11,520 | 0.390 |
| SOLA | 16 | 17.53 | 4,083 / 11,520 | 0.268 |
| TIDE | 8 | 8.69 | 3,127 / 9,216 | 0.297 |
| TIDE | 16 | 18.10 | 3,308 / 9,216 | 0.212 |

Both retries lower peak error while more pixels report misses.
A longer pilot can reveal previously unseen variance. The glass still
shows speckling. Use studio for clean direct-light reviews and inspect
GI against a separate high-sample reference before delivery.

Reusing cached corner normals for the GI caustic solver preserved both
8-path PNGs byte for byte. Single local wall times for full scene replay
fell from 78.69 to 17.54 seconds for SOLA and 16.87 to 6.65 seconds for
TIDE. These small frames ran under variable concurrent load. Repeat on
isolated hardware before projecting production performance.

## Cross-seed stability

Repeat final at 32 × 40 (SOLA) or 32 × 32 (TIDE), gi_denoise false,
seeds 11, 19 and 31. Compare gi_adaptive true and false at the same cap
of 16 total paths per pixel. Compute the root mean square difference
over all three seed pairs, pixels and display RGB channels (0–255).

| Scene | Adaptive RMS | Fixed RMS | Adaptive pixels over target | Fixed pixels over target |
| --- | ---: | ---: | ---: | ---: |
| SOLA | 26.47 | 23.20 | 447–457 | 533–558 |
| TIDE | 24.01 | 20.35 | 358–364 | 466–478 |

Fixed sampling used 16 paths against roughly 8.8 adaptive paths on
average. It reduced visible variation across seeds while flagging more
pixels. This is a cap-matched comparison. It cannot establish efficiency
at equal cost or accuracy against a reference. Prioritize checking early
stops against independent high-sample references in glass regions.
