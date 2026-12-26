# Creative-domain gap audit (M29, #172)

Cross-domain synthesis over the six M29 acceptance fixtures, all
landed and external-agent-built through generic protocol
operations only: product visualization (`docs/product-viz.md`),
motion-graphics spot (`docs/motion-graphics.md`), archviz
interior/exterior (`docs/archviz.md`), character short
(`docs/character-short.md`), simulation shot
(`docs/simulation-shot.md`), and broadcast/title design
(`docs/broadcast-title.md`, `docs/gate-b-title.md`). Each fixture
builds, renders with synchronized observation, saves the authored
project, reopens in a fresh process, detects an injected defect
from observation, and repairs it on a branch preserving unrelated
IDs. This audit records what that evidence does and does not
prove. **No M29 acceptance checkbox closes on this audit**:
independent/human visual review and dedicated-hardware p95
budgets (#169) are still missing everywhere, and each domain
keeps the production gaps below.

## Closed since the fixtures landed

Depth slices after the fixtures closed several gaps the fixture
docs originally recorded; the per-domain docs keep their original
gap lists as fixture-time evidence, superseded here:

- **Sequence solver evaluation (this slice).** `render.sequence`
  now steps rigid physics worlds and garments (`physics` /
  `garments` params) to each frame in frame-interval increments,
  in the still, temporal and GI sequence paths, chunked jobs,
  streams and journal replay. One-shot, chunked and scrubbed
  manifests agree digest-for-digest; the simulation shot no
  longer freezes its crate stack and banner. Solvers are
  forward-only (no seek): frame times before the pinned solver
  time reject, and temporal frames evaluate solvers at the frame
  center, so solver objects have no subframe motion blur yet.
- **Camera channels in sequence pixels (this slice).** A stored
  camera named by `camera_id` is read back after animation
  evaluation at the frame center, every temporal subframe and
  both shutter boundaries, in temporal, physical and GI
  sequences (and single temporal/GI frames and row-chunked
  jobs). The broadcast focal push now changes sequence pixels.
  An inline `physical_camera` remains an authored snapshot by
  design; a camera rig and `camera_id` together reject.
- **Character posing and attachments.** Rig-pose animation
  channels let `render.sequence` animate characters (no more
  per-frame agent posing), BVH/mocap import, contact intervals,
  and evaluated rig-joint / scene-object garment attachments end
  the treadmill walk. Exact vertex-face/edge-edge cloth CCD,
  anisotropic cloth, tear remeshing and two-way rigid
  box/capsule coupling landed with them.
- **Materials, cameras, text, rendering depth.** Normalized-
  diffusion BSSRDF, mip-sampled shade graphs, tessellated
  displacement and layered glTF material round-trip; aperture-
  blade bokeh, chromatic aberration, focus breathing, flare,
  rational distortion calibration, rolling shutter and dedicated
  stereo/equirect outputs; CFF/CFF2 outlines, GPOS/GSUB shaping,
  variable fonts and COLR v0; volumetrics in the GI path, light
  guiding, secondary cryptomatte, temporal denoising and GI
  sequences. Physical-camera GI exists, so archviz/product GI
  evidence is no longer simple-camera-only in capability (the
  fixtures themselves still record their original runs).
- **Interchange and agent workflow.** Whole-package re-import,
  render-generated thumbnails, baked cache assets, glTF
  CUBICSPLINE and material/light animation, USDA timeSamples;
  `protocol.conformance`, camera candidate compare/select, and
  an external MCP/CLI fixture. Particle sprite/trail-ribbon
  render modes and live emitter sources; fluids tile-sparse
  storage, two-way rigid coupling and volume multiple
  scattering; 100k-object staged project open in ~0.93 s median
  on shared hardware.

## Remaining gaps by domain

- **Product visualization.** The hero is still an opaque glossy
  bottle in the fixture: layered clearcoat/transmission/
  subsurface closures exist but liquid-through-glass is unproven
  in a fixture, the silhouette is box-primitive (no lathe/sweep
  profile or label typography exercised), and delivery assets
  are hash-verified in-process, not in a separate consumer.
- **Motion graphics.** Stroke-font title in the spot fixture
  (filled production-typeface path proven by title v2 and the
  text depth slice, not yet re-run inside this spot), no
  hidden-source/multi-object cloner recipe exercised, no audio
  or compositing passes beyond the AOV manifest, temporal cost
  at delivery resolution unmeasured.
- **Archviz.** No sun/sky model operation (directional sun +
  gradient environment only; no time-of-day, geographic sky or
  HDRI import in the fixture path), no IES/photometric lights,
  glass caustics unproven, box-primitive architecture in the
  fixture (no pitched roof, stairs, railings, vegetation cards).
- **Character short.** Stylized segmented body, not a single
  watertight production mesh with painted weights and corrective
  sculpting; facial performance is driven blend shapes (no
  lip-sync, eye rig or expression library, no facial solver);
  contact is measured/locked, not solved against the floor with
  toe roll and pressure; no retargeted-performance comparison.
- **Simulation shot.** No two-way coupling between systems
  (crates do not push the banner, smoke does not lift cloth);
  garments/physics have no cache/seek (forward-only sequence
  evaluation above); no subframe solver motion blur; open cloth
  sheets always report boundary-edge defects; a production shot
  document exceeds the inline protocol line, so file transport
  is load-bearing.
- **Broadcast/title.** No alpha-channel/keying output, safe-area
  burn-in, caption/subtitle track, loudness/audio, interlaced
  fields, or HDR broadcast profile (HLG/PQ); fixture fonts are
  synthetic outlines (production typefaces import through the
  same path but no licensed-font package has been reviewed);
  per-glyph rewording does not reflow neighbours; 1920×1080
  sequence cost unmeasured.

## Cross-cutting gaps

- **Independent/human visual review** of every fixture's frames
  and reference matching: manifests prove determinism and AOV
  presence, not that the work looks production-grade. This is
  the single largest acceptance blocker.
- **Dedicated-hardware p95 budgets** (#169): all timings are
  shared-VM measurements, order-of-magnitude only.
- **Solver seek/caches** for rigid and garment state, two-way
  multi-system coupling, and subframe solver motion blur.
- **Learned denoising** and spatial-directional guiding caches;
  equiangular volume sampling; rolling shutter inside GI/
  temporal paths.
- **Complex text shaping** (combining marks, bidi) and COLR v1;
  animated USDA cameras; TLS/multi-user agent transport if the
  spec requires it.
- **Delivery verification in separate consumers** (interchange
  round-trips are in-engine), and alpha/keying/audio/caption
  delivery profiles for broadcast.

## Verdict

Breadth is proven: an external agent can build, animate,
simulate, render, save, reopen, defect-check and repair work in
all six domains through generic operations, deterministically,
with observation evidence at every step. Production quality is
not yet proven: that needs the visual review, the p95 budgets,
and the per-domain depth above. M29 stays open, and #103 closes
only after it.
