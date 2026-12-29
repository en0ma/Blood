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


