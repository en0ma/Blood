# Rendering (M10 + M16 slices 1-2)

Status: sampled PBR direct-light renderer with synchronized observation
buffers and agent protocol operations, plus M16 slice 1 temporal
motion blur, aperture depth of field and the motion-vector AOV on
sequence frames (M16 slice 1), plus path-traced global illumination,
component AOVs, ACES color management and HDR delivery (M16 slice 2,
issue #159). Neither #113 nor #159 closes any acceptance checkbox on
these slices alone; volumetrics and denoising are later M16 slices.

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
  <= 1048576), component buffers, `format: hdr|exr`, `curve: aces`;
  GI does not combine with temporal options or physical cameras yet
  and GI jobs reject at submit (bounded one-shot work).
- Protocol: `render.image` returns a base64 PNG/PPM plus stats;
  `observe.buffers` returns selected AOV arrays (`object_ids`,
  `material_ids`, `depths`, `normals`, `coverage`, linear `rgb`).
  Both are read-only, accept an optional `expected_revision` guard, and
  are bounded to 256×256 pixels, 16 samples and 32 lights per request
  so responses stay transport-sized. A fixed seed reproduces identical
  response bytes.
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
  jobs reject at submit (bounded one-shot work; long temporal work
  chunks as a sequence job). Note the still physical path spreads
  its spatial samples over the aperture disk, so the degenerate
  delegate inherits that sample semantics exactly.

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

- Volumetrics, cryptomatte-style mattes, denoising/guiding,
  emissive-mesh and portal light sampling, rough-refraction blur and
  absorption volumes remain M16; the GI path is a plain seeded path
  tracer (no adaptive sampling). Motion blur is uniform shutter
  sampling (no rolling shutter); deforming topology tracks the
  barycentric point on the evaluated triangle until per-vertex
  velocity lands. Camera rigs are native-only in temporal renders
  (no protocol rig parameter yet).
- Area lights use stratified point sampling, not LTC; spot/area
  contribution to the one-bounce reflection term is not included
  (direct term only).
- Transmission/dielectric transport is wired into the GI path
  (authored `Transmission` records refract/reflect by Fresnel
  roulette); the still `render_image` path remains opaque.
- Uniform sampling only: no adaptive sampling, no denoiser, CPU only.
  Primary, shadow, environment-occlusion and reflection rays trace
  through the TLAS/BLAS hierarchy (built once per render call);
  `render_image_reference` keeps the brute-force trace as the
  equivalence oracle (see `docs/performance.md` for measurements
  and the bounded grazing-ray divergence).
- PNG encoder uses stored (uncompressed) zlib blocks: correct but
  larger than a filtered/deflated encoder would produce.
