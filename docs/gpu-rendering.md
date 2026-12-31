# GPU acceleration and interactive rendering (A23, #416)

## Honest state

**There is no GPU backend in this build and no device
enumeration.** The CPU reference (brute force) and CPU
accelerated (TLAS/BLAS) paths are the only renderers.
`render.backends` says so in its device list: the GPU slot is
reported `available: false` with the reason, never as a fake
device with invented memory, driver or hardware-ray-tracing
claims.

This slice builds the contract a GPU backend must satisfy,
exercised end to end on the CPU paths:

- **Capability negotiation** (`render.backends`,
  `negotiate_backend`): devices declare kind, memory, maximum
  dimension and a feature mask (ray tracing, compute, HDR,
  AOV IDs, motion blur, depth of field, denoise, volumes,
  fp64, hardware ray tracing). A request declares
  prefer/require GPU, fallback permission, required features,
  minimum device memory and frame size. Negotiation is a pure
  function over the device list, so an enumerated GPU later —
  or a synthetic device in tests — goes through identical
  rules. Requiring an absent GPU is **rejected**, never
  silently downgraded. Preferring one falls back only with
  caller permission, and the fallback is reported with its
  reason. Required features no device provides are reported
  as an unsupported mask.
- **Progressive preview** (`render.preview`,
  `PreviewSession`, `Scene.render_preview`): the frame is
  planned into row bands; stepping renders bands under a
  caller budget and reports progress plus work-to-first-preview
  in deterministic pixel units (not wall clock). Cancellation
  is terminal and idempotent; row invalidation resets only
  overlapping completed bands for incremental updates after a
  local edit. A completed preview is compared against the
  brute-force CPU reference under predeclared exact tolerances
  through `render_compare_images` — the matched comparison
  harness a GPU candidate will be judged by (identity, depth,
  normals, radiance, invalid-pixel diagnosis).
- **Partitioning and recovery** (`render.partition`,
  `partition_frame`, `retry_partitions`): balanced row
  partitions whose assembly is bit-identical to the one-shot
  render; a retry plan names exactly the failed partitions so
  an interrupted distributed frame redoes only missing work.
- **Streaming plan** (`stream_plan`): geometry/texture bytes
  against a device-memory budget with a reserve fraction;
  reports resident fit, chunk counts and peak bytes for
  beyond-device-memory scenes. This plans streaming; it does
  not execute it.
- **Temporal stability** (`temporal_stability`): frame-to-frame
  radiance delta and identity churn for matched sequences.

## Remaining for #416

An actual GPU backend on one documented device (shared
geometry, camera rays, visibility, shading), real driver and
hardware-tracing reporting from enumeration, wall-clock p95
time-to-preview and final-frame timings on that device,
denoising/motion-blur/depth-of-field parity on GPU, executed
texture/geometry streaming beyond device memory, and
distributed partitioning across workers. None of that is
claimed here; no acceptance checkbox closes on this slice.



## R8/Q1 CPU render speed (blood-render-speed/2)

Profile first: per spatial sample the still renderer traces 1
primary ray, shadow rays per light, 32 hemisphere occlusion
rays for environment diffuse, 1 environment-reflection ray and
1 mirror ray (`Scene.render_profile` reports the analytic ray
budget plus measured BVH bounds/object tests per primary ray on
a bounded camera grid). At production size that fixed cost
dominates, so R8 cuts sample count, not shading quality:

- **Adaptive sampling** (`render.image` params
  `adaptive_samples`, `adaptive_min_samples`,
  `adaptive_threshold`; native `Scene.render_image_adaptive`):
  `samples` is the maximum budget; each pixel takes pilot
  samples then doubling batches only while relative standard
  error exceeds the threshold. Flat sky/wall pixels stop early,
  edges keep the budget. Deterministic per seed. Result fields
  report samples used/fixed, mean samples, saved fraction,
  early-stopped pixels and mean variance. Still path only (no
  GI/temporal/physical camera yet).
- **Guided denoise** (`denoise`, `denoise_radius`,
  `denoise_strength`; native `RenderImage.denoise_guided`):
  bilateral filter guided by center-ray object id, normal and
  depth — no bleed across silhouettes; strength 0 is identity.
- Measure with `tools/render_speed_measure.py [engine] [w h
  samples]` (default 768x432x8, fixed vs adaptive+denoise wall
  time through the public protocol).

- **Draft iteration render** (`render.image` params `draft`,
  `draft_max_dimension` 16..1024 default 384; native
  `RenderSettings.draft` / `Scene.render_draft`): same scene,
  camera, sky and display scaled to the long-edge cap, 1 sample,
  no mirror reflections, 2-ray environment quadrature
  (`env_samples` 1|2|4|8|16|32 on `RenderSettings` and as a
  `render.image` param, default 32; explicit value wins over
  draft), guided denoise on by default (`denoise:false` opts
  out). Denoise-only renders post-process the single render
  instead of double-rendering through the adaptive path, and
  combine with tiles/LOD.
  A 768x432x4 frame becomes 384x216x1 with >90% fewer analytic
  rays; `DraftReport` reports source/draft size, scale and ray
  saving. This is the agent look-iteration path: dozens of draft
  rounds against a declared bible, one production render at the
  end. Draft never upscales and preserves aspect/exposure/seed.

No GPU backend is claimed; `gpu_available` stays false until a
real backend lands. Every `render.image` result now reports
`execution_backend`, `gpu_available`, `parallel_tiles` and
`render_workers` (Q1): CPU accelerated TLAS, sequential tiles,
one worker — honest reporting, not implied parallelism.
Alpha-cutout occlusion (shadow and environment) is any-hit
traversal that early-exits on the first visible blocker and
lets environment fill through spray-card holes; previously
shadow rays paid nearest-hit tracing with up to 64 advancing
retraces and environment rays ignored cutouts entirely.
Remaining: adaptive on GI/temporal/physical paths, real
parallel/GPU execution, dedicated-hardware p95, L6 review.


## GPU depth plans (blood-gpu-depth/1)

`Scene.gpu_upload_plan` sizes a real backend upload from the
evaluated scene (declared layout: vertex 32B, index 12B/triangle,
instance 64B, material slot 128B, framebuffer 16B/pixel) and
reports device fit — `gpu_available` stays false, nothing executes.
`gpu_dispatch_plan` tiles a frame into workgroups with wasted-thread
accounting. `gpu_parity_verdict` judges a candidate frame against
the CPU reference at a caller-declared tolerance (identity exact).
These are the contracts a backend must meet; no GPU is claimed.
