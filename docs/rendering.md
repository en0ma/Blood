# Rendering (M10 + M16 slices 1-4)

Status: sampled PBR direct-light renderer with synchronized observation
buffers and agent protocol operations, plus M16 slice 1 temporal
motion blur, aperture depth of field and the motion-vector AOV on
sequence frames (M16 slice 1), plus path-traced global illumination,
component AOVs, ACES color management and HDR delivery (M16 slice 2,
issue #159), plus emissive-mesh/portal sampling, adaptive allocation,
cryptomatte coverage, AOV-guided denoising, GI combined with temporal
motion blur and physical cameras, and GI job chunking (M16 slice 3),
plus volumetrics inside the GI path, light-guided continuation,
secondary cryptomatte, temporal denoising, temporal GI jobs, GI frame
sequences, tiled checkpoint resume and per-vertex velocity (M16
slice 4). Neither #113 nor #159 closes any acceptance checkbox on
these slices alone.

## What exists

- `RenderLight` (`render_image.blood`): directional (irradiance), point
  and spot (radiant intensity, inverse-square, smooth inner/outer cone
  falloff) and single-sided rectangular area lights (radiance,
  stratified sampling over the rectangle, soft shadow edges as the
  sample budget grows). Every light is shadow-tested by ray tracing
  against evaluated scene geometry.
- Materials: the existing `Material` model (base color, roughness,
  metallic, emission) shaded with GGX distribution, Smith geometry and
  Schlick Fresnel (`Material.brdf`); dielectric F0 = 0.04, metals tint
  F0 with the base color. Face materials, mapped normals and surface
  material maps are honored through the scene accessors.
- Environment: gradient environment diffuse (cosine-weighted
  quadrature with occlusion) and mirror reflection, plus one-bounce
  reflected radiance for directional/point lights. Background pixels
  sample the environment when present.
- `RenderCamera`: perspective by focal length / sensor width
  (millimeters) or orthographic by frame width (meters), look-at pose,
  near/far clipping.
- `Scene.render_image(camera, lights, settings)`: deterministic seeded
  stratified sampling (Halton offsets rotated by seed; 1 sample is the
  pixel center), 1–64 samples/pixel, bounded total sample budget.
  Empty light list falls back to authored scene lights.
- Synchronized AOVs from the pixel-center ray, in row-major order:
  object ID, material ID, face, ray-distance depth, shading and
  geometric normals, direct-light lit/shadowed counts, plus per-pixel
  coverage fraction from the sample set and `RenderStats`
  (valid pixels, mean coverage/RGB, depth range).
- Sun/sky environment (`sky_lighting.blood`, `blood-sun-sky/1`):
  general calibrated lighting for any scene — `day`,
  `golden_hour` and `overcast` presets with authored altitude/
  azimuth, sun/sky scale, exposure EV, shadow samples/softness
  and ground albedo. Sun irradiance is calibrated (~7.5 day,
  ~6.8 golden before altitude attenuation) so an 18% grey card
  lands near 0.6 display luminance through ACES + sRGB at
  exposure 1 instead of near-black; `grey_card_display` and
  `calibrate_exposure_ev` expose/re-target that math. The sky
  is an analytic HDRI-ish environment (zenith/horizon/ground
  gradient + sun disc/forward glow, equirect bake) consumed by
  background, hemisphere GI fill (occlusion-aware diffuse
  quadrature), layered reflection and GI path misses. Soft
  shadows come from a deterministic disc of directional sun
  samples (irradiance conserved as samples grow; partial
  occlusion = penumbra). Default display is ACES fitted.
  Protocol: `sky: {preset, altitude_deg, azimuth_deg,
  sun_scale, sky_scale, exposure_ev, shadow_samples,
  shadow_softness_deg, ground_albedo}` on `render.image`,
  `observe.buffers`, `observe.mask`, `observe.preview`,
  `render.sequence` and `render.compare`; sun samples append
  to authored lights, explicit `exposure`/`curve` win over sky
  defaults. Evidence in `sky_lighting_tests.blood` (calibration
  matrix, warmth/altitude response, disc conservation, mask
  brightness percentiles, penumbra partial-lit pixels,
  render.compare delivery gate, GI indirect, determinism).
- Display: exposure with linear/Reinhard/filmic/ACES-fitted tone
  curves and sRGB encoding (`DisplayTransform`; curve 3 is ACES with
  input/output matrices, `aces_tonemap` in `gi.blood`), exported as
  PNG (in-repo encoder, 8-bit RGB, stored zlib blocks), binary PPM
  (P6), Radiance RGBE `.hdr` or OpenEXR scanline float (both linear,
  no tone mapping or exposure). `base64_encode` provides RFC 4648
  transport encoding.
- Global illumination (M16 slice 2, `gi.blood`): seeded path tracing
  with cosine diffuse, GGX specular and dielectric transmission
  lobes, next-event direct light at every vertex (same light model
  as the still path), Russian roulette, and per-pixel luminance
  variance. `Scene.render_image_gi` with `GiSettings` (bounces 0..8,
  paths 1..1024 per spatial sample, total-path budget); GI off
  delegates to `render_image` byte-identically, bounces 0 is direct
  light plus emission. Component AOVs diffuse/specular/emission sum
  to the beauty (reconstruction error reported in `GiStats`), plus
  an indirect subset and variance/standard-error. Evidence in
  `gi_tests.blood`: closed emissive enclosure rises monotonically
  toward the analytical `E / (1 - rho)` bound, a white sphere in a
  uniform environment returns the environment radiance (furnace
  energy conservation), and error/standard-error fall with path
  samples against a 512-path reference. Protocol: `gi_bounces` /
  `gi_samples` on `render.image`/`observe.buffers` (total paths
  <= 1048576), component buffers, `format: hdr|exr`, `curve: aces`.
- GI depth (M16 slice 3, `gi.blood` + `render_depth3.blood`):
  emissive mesh triangles and portal rectangles (`GiPortal`,
  single-sided, normal `cross(half_u, half_v)`) are next-event
  sampled by power at every path vertex, replacing emission gather
  at bounce >= 1 so nothing double counts (graph emission is
  evaluated at the triangle centroid; scan/list caps fall back to
  gather rather than biasing). Adaptive allocation runs pilot
  rounds then doubling rounds until the luminance standard error
  meets `target_error * (1 + mean)` or the path budget ends;
  `sample_counts` reports paths actually used per pixel.
  Cryptomatte-style ranked coverage (4 entries/pixel, object and
  material IDs with primary-sample coverage fractions, -1/0
  padding, `cryptomatte_hash` for float mattes). Denoising is a
  deterministic AOV-guided variance-aware a-trous bilateral filter
  (same object/material only, normal/depth guides, range sigma from
  the pixel's standard error; components filtered with shared
  weights so the partition survives; strength 0 is identity).
  Physical-camera GI carries distortion, thin-lens aperture
  samples, exposure gain and vignette; temporal GI path-traces
  every stratified subframe (animation/cloners/rig evaluated
  absolutely, per-subframe seed decorrelation from quantized center
  time, pooled variance, merged cryptomatte, motion AOV). GI
  `render.image`/`observe.buffers` jobs chunk by rows (physical
  camera, portals, adaptive and denoise-at-assembly included) and
  assemble identically to one-shot, including cancel/resume and
  session-journal replay; temporal GI jobs chunk by rows from
  slice 4. Protocol: `gi_emissive_sampling`,
  `gi_adaptive`, `gi_target_error`, `gi_denoise`,
  `gi_denoise_radius`, `gi_denoise_strength`, `gi_portals`, plus
  `sample_counts` / `cryptomatte_*` observe buffers; the protocol
  path budget includes aperture and temporal multipliers. Evidence
  in `render_depth3_tests.blood` (emissive/portal energy, no
  double count vs gather, adaptive pilot/budget, cryptomatte
  sums/ranking, denoise MSE vs 256-path reference and edge
  preservation, exposure ratio, motion/scrub/static equivalence,
  job one-shot byte equality).
- GI depth (M16 slice 4, `gi.blood` + `render_depth4.blood`):
  authored smoke volumes scatter and absorb inside the path tracer
  (`GiSettings.volumetrics`; protocol `volumes: true` with GI):
  every path segment and shadow/next-event ray marches the grids
  with the authored volume settings, inscatter is its own
  component so diffuse+specular+emission+volume = rgb exactly, and
  volumetrics off is byte-identical to slice 3. Diffuse
  continuation can be light-guided (`gi_guiding`,
  `gi_guide_strength` 0..0.9): a mixture proposal toward
  emissive/portal area sources (capped at 64, renormalized) with
  the exact mixture pdf in the estimator weight, so guiding
  changes variance, not the mean; next-event accounting is
  unchanged and `guided_bounces`/`volume_steps` report the work.
  Secondary cryptomatte ranks first-bounce object/material
  coverage over paths traced (`cryptomatte_secondary_*`, -1 =
  background/miss/no continuation). Temporal denoising
  (`gi_temporal_denoise` on GI sequences) reprojects the raw
  previous frame through the motion AOV, rejects on surface
  identity/depth/normal disagreement, clamps history luminance
  to the current 3x3 neighborhood and blends components with one
  shared weight (cap 0.9); history is always the raw previous
  frame and a chunk renders one seed frame first, so chunked,
  scrubbed and sequential manifests agree exactly. Temporal GI
  `render.image`/`observe.buffers` jobs chunk by rows (motion
  rows included) and assemble identically to one-shot.
  `render.sequence` accepts the full `gi_*` option set: still GI,
  physical-camera GI and temporal GI per frame with component,
  variance, rays, volume/guided counters, motion and denoise
  statistics in the manifest (particles/smoke/liquid system
  evaluation in GI sequences rejects explicitly; authored smoke
  grids still scatter with `volumes: true`), and GI sequence jobs
  chunk by frames. Tiled rendering (`render_image_gi_region`,
  `GiTileCheckpoint`) renders rectangular tiles with full-frame
  sample addresses in any order, checkpoints to
  `blood-gi-tile-checkpoint/1` JSON with a digest, and resumes
  only missing tiles in a fresh process, assembling identically
  to one-shot. Per-vertex velocity (`Scene.vertex_velocity_field`)
  diffs absolute evaluations at two times into world-space
  velocity per evaluated vertex (topology change rejects), with
  barycentric face interpolation and camera motion projection.
  Evidence in `render_depth4_tests.blood` (guide pdf math and
  mean agreement, volume partition/attenuation/off-identity,
  secondary coverage ranking, temporal-denoise
  identity/history/rejection, tile assembly/checkpoint
  resume/tamper rejection, temporal row bands, GI sequence
  chunk/scrub/denoise identity, analytical vertex velocity,
  protocol buffers/rejections, job one-shot byte equality).
- Protocol: `render.image` returns a base64 PNG/PPM plus stats;
  `observe.buffers` returns selected AOV arrays (`object_ids`,
  `material_ids`, `depths`, `normals`, `coverage`, linear `rgb`).
  Both are read-only, accept an optional `expected_revision` guard, and
  are bounded to 256×256 pixels, 16 samples and 32 lights per request
  so responses stay transport-sized. A fixed seed reproduces identical
  response bytes.
- Production frames (PQ8): `render.image`/`render.sequence` accept
  explicit `production: true`, lifting bounds to 1920×1080, 64 samples,
  `width*height*samples <= 33554432`. GI path budget scales to
  33,554,432 and temporal (motion blur / depth of field) joint budget
  to 67,108,864; denoising is the existing GI denoiser. Preview and
  observation caps are unchanged without the flag. Results report
  `production` and `pixel_samples`. Native `RenderSettings.valid`
  allows up to 3840px / 8,294,400 pixels / 67,108,864 pixel-samples;
  protocol bounds remain the transport gate. Sequence total budget
  (33,554,432 frame-pixel-joint-samples) still applies, so a 1080p
  sequence is a few frames per request — chunk long films as jobs.
  `tools/cyclist_production_frame.py` renders a 1920×1080 Cyclist
  proof frame and runs feedback checks (preview/pick/mask/composition/
  render.compare/quality) at preview size before the production render.
- Frame sequences (Gate B): `render.sequence` renders a deterministic
  rational-timebase frame range (animation/cloners evaluated per
  frame on a pinned clone, cached TLAS built once and refit across
  frames) and returns a per-frame AOV manifest with digests instead
  of frame images; the same request runs as a frame-chunked
  cooperative job. See `docs/gate-b-title.md`.
- Temporal rendering (M16 slice 1, `render_depth.blood`): a frame
  exposes over a shutter interval (`TemporalSpec`: shutter seconds
  or camera angle/fps, shutter phase 0..1 with 0.5 centered,
  stratified seeded subframe times). Animation, cloners and camera
  rigs are evaluated absolutely at every subframe; spatial,
  aperture (thin-lens disk, #160 f-stop/focus) and temporal samples
  form one joint sample set whose linear average is the pixel, so
  exposure energy is conserved by construction. AOVs stay on the
  pixel-center chief ray at the frame time; the motion AOV tracks
  that surface point (object/face/barycentric) between shutter open
  and close and reports projected pixel displacement, invalid on
  background or when the face/depth range is lost. Exact
  equivalences are pinned in `render_depth_tests.blood`: shutter 0
  (or one temporal sample) with one aperture sample is
  byte-identical to the current physical-camera frame, a
  time-invariant scene's motion blur equals its still, blurred
  emissive energy matches the still within sampling tolerance, and
  motion vectors match analytical projected velocity. Protocol:
  `render.sequence` accepts `physical_camera`/`camera_id` plus
  `shutter_seconds`, `shutter_phase`, `temporal_samples`,
  `aperture_samples` (manifest gains motion statistics and a
  temporal digest; frame-chunked jobs identical to one-shot);
  `render.image`/`observe.buffers` accept the same options plus
  `time`/`animation`/`cloners`, and `observe.buffers` gains the
  `motion_vectors` + `motion_valid` buffers. Temporal single-frame
  jobs chunk by rows when GI is enabled (slice 4); temporal
  non-GI jobs reject at submit (bounded one-shot work; long
  temporal work chunks as a sequence job). Note the still physical path spreads
  its spatial samples over the aperture disk, so the degenerate
  delegate inherits that sample semantics exactly.

## Sampled vs accelerated comparison (M10 acceptance depth, #113)

`render.compare` (native `Scene.render_compare`, report format
`m10-render-compare/1`) renders the same evaluated frame, camera,
lights and seed through the accelerated TLAS/BLAS path and the
brute-force `render_image_reference` oracle and publishes the
difference instead of asserting equivalence in prose:

- Identity evidence is exact: valid/object/material/face and
  lit/shadowed mismatch counts, coverage mismatches, and the first
  mismatch pixel index/coords. Identity mismatches never pass,
  regardless of the over-tolerance allowance.
- Error extrema: max depth error (absolute and relative), minimum
  shading/geometric normal dot, max/mean/RMSE linear-RGB error.
- Invalid radiance (non-finite or negative channels) is counted
  per path with the first offending pixel index, per the spec's
  diagnose-don't-hide failure handling.
- Published delivery tolerances (`RenderCompareTolerances.delivery`):
  per-channel RGB 0.05 (one environment-quadrature step, the known
  grazing divergence), mean RGB 0.001, depth 1e-9 absolute + 1e-9
  relative, normal dot at least 1-1e-9, coverage exact, zero pixels
  over tolerance. Direct-light comparisons use the exact gate
  (all zeros, dot 1) and are bit-identical, digests included.
- Deterministic work/memory accounting: primary and center rays,
  shadow-ray bound, evaluated faces, brute-force face-test bound,
  hierarchy nodes/accelerations, and image/hierarchy byte
  estimates. The engine has no wall clock, so elapsed-time and
  peak-memory evidence still belongs to external benchmarks
  (#159/#169); these counters are reproducible substitutes, not
  measurements.
- Optional convergence: strictly increasing sample counts (1..16,
  at most 8) measured against a fixed reference count, reporting
  max/mean/RMSE RGB error, valid pixels, mean radiance and primary
  rays per point. Error falls toward the reference and is exactly
  zero at the reference count.

Protocol bounds: width/height 1..512, samples 1..16,
width*height*samples <= 262144, convergence work
width*height*(reference + sum(counts)) <= 1048576. The operation is
read-only (reader role) and revision-guarded. Native tests cover
delivery-aspect environment/reflection comparison, bit-exact direct
light, near/far clipping, a moved instance with a transmissive
material (still path opaque; transmission transport remains the GI
path), per-channel fault injection, invalid-radiance diagnosis and
convergence monotonicity. Independent visual review and
dedicated-hardware p95 / error-vs-elapsed benchmarks remain open.

## Render quality measurement (M16 slice 5, #159)

`render.quality` (native `Scene.render_quality`, format
`m16-render-quality/1`) measures the mechanisms earlier slices
built, in one deterministic read-only report:

- **Convergence ladder**: GI path counts (default 4/16/64)
  against a fixed high-path reference (default 256) at the same
  scene/camera/lights/seed: RMSE/mean/max linear-RGB error,
  mean/max standard error, rays traced, the log-log convergence
  exponent (Monte Carlo error falls near paths^-0.5) and the
  first-to-last standard-error ratio.
- **Rolling-shutter GI validation**: zero readout with identical
  start/end cameras must reproduce the global-shutter physical
  GI frame exactly, and row-band assembly (the job path, flare
  stripped on both sides because bands apply flare once at
  assembly) must reproduce the one-shot rolling frame exactly.
  The authored readout/end camera is measured against global
  shutter as skew evidence (identity-mismatch pixels, mean/max
  radiance delta), nonzero exactly when the readout moves the
  capture.
- **Flicker**: consecutive static frames differing only by
  sampling seed quantify the Monte Carlo component of temporal
  flicker: adjacent-frame RMSE/max delta, relative exposure
  drift of mean luminance, denoised flicker, and raw vs denoised
  bias against the reference, so flicker reduction bought with
  bias stays visible.
- **Delivery checks**: component reconstruction error
  (diffuse+specular+emission+volume vs beauty), invalid-radiance
  count, and Radiance .hdr / OpenEXR round-trip relative error
  of the reference frame.

`pass` gates on `RenderQualityTolerances.delivery()` (largest
ladder RMSE <= 0.05, raw flicker RMSE <= 0.1, exposure drift
<= 0.05, reconstruction <= 1e-6, no invalid pixels, .hdr
<= 0.01, EXR <= 1e-6, rolling exactness); the first three are
protocol-overridable. Every number is reported whether it
passes or not. Protocol bounds: width/height 1..256, samples
1..4, ladder strictly increasing 1..256 (max 8), reference at
least the largest ladder count and <= 1024, flicker frames
2..8, total path work
width*height*samples*(reference + sum(ladder) +
(flicker_frames+4)*largest) <= 8388608. Native callers may also
pass GI portals; the protocol operation does not expose them
yet. Seed flicker measures sampling noise on a static shot, not
animated-content flicker; independent visual review and
dedicated-hardware p95 remain open for #159 acceptance.
The report is deterministic for a fixed scene, camera set,
lights and seed, so agents can diff it across revisions
and gate delivery on the published tolerances.

## Conventions

- Right-handed, Y up, meters. Camera looks down its local −Z.
- Depth is ray distance from the eye (orthographic: from the eye
  plane), matching `Pixel.depth` in the diagnostic renderer. The existing
  `depths`, clipping distances and depth statistics keep this convention.
- Request `{"buffers":["axial_depths","object_ids"]}` with `observe.buffers`
  for positive camera-axis depth in meters at pixel centers. Background
  has depth zero and object ID -1. This optional channel is omitted by
  default. Native callers pass the original camera to
  `image.axial_depths(camera)`. For perspective, divide ray distance by
  sqrt(1 + dx² + dy²) using normalized image-plane offsets. Orthographic
  depths are unchanged. Use center IDs for validity, since sample coverage
  can be positive when the center misses.
- Linear RGB is unclipped radiance; tone mapping applies only to the
  display image, never to AOVs or stats.

## Limitations

- Rough-refraction blur and absorption volumes remain M16.
  Guiding is source-guided only (no learned spatial-directional
  cache); the volume model is the still path's single-scatter
  inscatter with shadow march and multiple-scatter term, marched
  per segment (no equiangular sampling or volume phase-function
  choice). Denoising is bilateral + temporal reprojection (no
  learned model); cryptomatte covers primary and first-bounce
  IDs (no deeper ranks); emissive radiance is constant per
  triangle. Motion blur is uniform shutter sampling (no rolling
  shutter). Camera rigs are native-only in temporal renders (no
  protocol rig parameter yet). Dedicated-hardware p95 budgets and
  independent visual review remain open for #159 acceptance.
- Area lights use stratified point sampling, not LTC; spot/area
  contribution to the one-bounce reflection term is not included
  (direct term only).
- Transmission/dielectric transport is wired into the GI path
  (authored `Transmission` records refract/reflect by Fresnel
  roulette); the still `render_image` path remains opaque.
- CPU only; no learned denoising.
  Primary, shadow, environment-occlusion and reflection rays trace
  through the TLAS/BLAS hierarchy (built once per render call);
  `render_image_reference` keeps the brute-force trace as the
  equivalence oracle (see `docs/performance.md` for measurements
  and the bounded grazing-ray divergence).
- PNG encoder uses stored (uncompressed) zlib blocks: correct but
  larger than a filtered/deflated encoder would produce.

## Backend negotiation and progressive preview (A23, #416)

`render.backends`, `render.preview` and `render.partition`
(format `a23-render-backend/1`) are the GPU/interactive
foundation: honest device reporting (no GPU backend compiled
in; the GPU slot reports unavailable with its reason),
capability negotiation that rejects a required-but-absent GPU
instead of silently downgrading, progressive band preview
with cancellation and exact comparison against the CPU
reference, balanced frame partitioning with retry plans, and
geometry/texture streaming plans. See `docs/gpu-rendering.md`.

