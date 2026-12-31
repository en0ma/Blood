# Sun/sky production lighting (`blood-sun-sky/1`)

General calibrated sun + sky environment for any scene — not
tied to a particular film or subject.

## Why

A directional light at intensity ~3 through the PBR BRDF
(diffuse albedo / π) renders saturated mid-tone materials
near-black under the display transform. That was the Cyclist
stage-2 "black rider": correct normals, wrong calibration.

Sun/sky derives every number from one target: an 18% grey card
facing the sun (cosine 0.7) plus sky fill, through ACES fitted
+ sRGB at exposure 1, lands near 0.60 display luminance; a 50%
card stays below clipping. Calibrated sun irradiance is ~7.5
(day) / ~6.8 altitude-attenuated (golden hour).

## Use

Add `sky` to `render.image`, `observe.buffers`, `render.compare`,
`render.sequence`, `observe.mask` or `observe.preview`:

```json
{"sky": {"preset": "golden_hour"}}
{"sky": {"preset": "day", "altitude_deg": 35, "azimuth_deg": -40,
         "sun_scale": 1.0, "sky_scale": 0.6, "exposure_ev": 0,
         "shadow_samples": 9, "shadow_softness_deg": 0.9,
         "ground_albedo": [0.36, 0.28, 0.20]}}
```

Presets: `day`, `golden_hour` (default), `overcast`. All fields
are authored starting points, ranges validated
(altitude −5..90, scales 0..4, EV −4..4, shadow samples 1..16,
softness 0..3, ground albedo channels 0..1).

## What it does

- **Sun**: colour temperature from altitude (~2400K horizon →
  6500K high sun, softened toward white), altitude-attenuated
  calibrated irradiance, sampled as a deterministic disc of
  directional lights (sunflower distribution). Each sample
  shadow-tests independently, so penumbrae emerge from partial
  occlusion; total irradiance is conserved as samples grow.
  Sun samples append to authored `lights` (48-light limit).
- **Sky**: analytic HDRI-ish gradient (zenith/horizon/ground)
  plus sun disc + forward-scatter glow for background pixels,
  hemisphere GI fill (occlusion-aware environment diffuse),
  environment reflection and GI path misses — one sky for
  background, fill and reflection. Equirect bake available
  natively (`SunSky.bake_equirect`, ≤256×128).
- **Exposure**: ACES fitted at calibrated exposure by default
  in sky renders; explicit `exposure`/`curve` always win.
  Default render settings are now ACES (curve 3).
- **Feedback oracles** (native): `grey_card_display(albedo,
  cosine)` and `calibrate_exposure_ev(target)` (bisection) so
  agents measure and re-target instead of guessing intensities.

## Feedback loop

`tools/cyclist_sky_frames.py ENGINE OUTDIR` renders the posed
rider under legacy dim sun vs day/golden/overcast, measures
subject brightness via `observe.mask` + preview pixels, and
iterates exposure EV until the subject mean lands in target
range — detect → repair → re-render, with evidence JSON.

## R7: EV, warmth, glass, priors

- `sky.exposure_ev` always multiplies authored `exposure`
  (previously silently ignored when exposure was authored).
  `render.image` reports `exposure` and `display_mean_rgb`
  (post-transform; `mean_rgb` is linear radiance and does
  not move with EV — measure display mean for feedback).
- Golden-hour sun softening shrinks at low altitude and the
  warm horizon is stronger, so golden hour reads gold, not
  washed pale.
- `SunSky.priors()` (native): sun/horizon/zenith warm ratios,
  sun/sky luminance ratio, grey card, defect flags
  (washed sun / cool horizon / zenith not cooler / weak sun /
  grey outside band) and conformance — steer without a
  reference image.
- Glass: architecture glass carries a transmission record
  (0.85, IOR 1.5) and scene transmission composites in the
  render path (refraction + Fresnel reflection);
  `SunSky.glass_reflection(normal, view, roughness)` exposes
  the Fresnel sky term generally.

## P6: warmth actually achieved

Golden defaults rebalanced (sky fill 1.1 → 0.7, sun 1.0 →
1.15): blue zenith fill was dominating shade/background, so
frames measured cool (mean R−B negative) despite the preset.
`SunSky.priors()` now reports `grey_warm_delta` (grey-card
display R−B) with defect flag 32 when a golden sky's card is
not warm. `SunSky.solve_warmth(target_warm_delta,
target_grey)` closes the loop at lighting level: bisect
`sky_scale` (blue fill) against grey-card warmth, then
re-calibrate exposure EV so grey luminance returns to target
— warmth without exposure drift, infeasible targets clamped
with residuals. Pair with `grade.solve_warmth` (docs/grade.md)
for frame-level closure against a declared bible, measured
via `render.image` `display_warm_delta`.

## Limits

Analytic sky, not measured HDRI capture; no volumetric clouds/
god rays; soft shadows are disc-sampled directional (no PCSS
contact hardening); hemisphere fill quadrature is fixed 32
directions. Independent visual review and dedicated-hardware
timing remain open (L6/L7).
