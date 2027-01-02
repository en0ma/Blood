# SOLA / 01 · perfume pack shot

[Original generated reference sheet](concept.png) · [Editable scene](studio.json.gz) · [JSON-RPC replay](studio.jsonl)

The brief calls for a 60 mm clear cylindrical bottle, 112 mm overall
height, a 36 mm black cap, an amber fill line and an ivory label.
The reference guided the profiles and camera. No reference pixels are
used as geometry, textures or backgrounds. The bottle, contents, cap,
collar and gold disc are five editable spline lathes. The liquid is a
separate static mesh. This is a development exercise for #158 and #172.

## Tint distance in global illumination

| Main 83c0d31 | Updated GI and shadow rays |
| --- | --- |
| ![Nearly clear fill](gi-before.png) | ![Amber fill](gi-after.png) |

Both images use the same 40 mm reference distance, geometry, lights,
camera, seed 19, eight bounces and 64 GI paths per pixel at 108 × 144.
Denoising is enabled. To reproduce, send all except the last line of
[studio.jsonl](studio.jsonl), then [amber.jsonl](amber.jsonl), then
[gi.jsonl](gi.jsonl) in one fresh engine session.

The old GI path treated the reference distance as one metre. At 96 × 120
and four paths per pixel without denoising, changing just that setting
from 1 m to 40 mm returned identical PNGs on main. The updated path
changes the fill. In the 64-path comparison, the region just below
the meniscus (x 42–65, y 77–79 inclusive) went from mean display RGB
(199,170,131) to (201,125,45). Clear glass (x 45–62, y 59–64) stayed
at (202,176,143). Both measurements are rounded.

Run `blood test -k 'glass reference distance'` for the independent slab
test. At normal incidence, a green transmittance of 0.5 at 300 mm
becomes 0.25 at twice the reference thickness. The test checks direct,
GI and shadow rays, including an angled shadow segment and a blocker.
Shadow rays remain straight and approximate interface losses at normal
incidence. The two renders took 190 s and 199 s respectively under
concurrent workloads. These are indicative times only.

## Production transmission and tint distance

| Main 883e2e5 | Same requests with continued transmission | Liquid tint at 40 mm |
| --- | --- | --- |
| ![Opaque shading behind the glass](main657.png) | ![One metre default](unit.png) | ![Amber at product scale](amber.png) |

The production renderer stopped at the next surface after leaving glass.
The original two-pane regression exercised a different light path. These
first two images replay the same [studio requests](studio.jsonl) before
and after the production fix. The second image shows why a tint measured
at one metre looks nearly clear through a few centimetres of liquid.

For the third image, insert [one material update](amber.jsonl) before
the final render. The chosen 40 mm reference distance is an artistic
setting. At 40 mm the target transmittance is (1, 0.57, 0.15). At 80 mm
each channel transmits the square of that value, before interface losses.
The bottle, lights, camera and 144 × 180 resolution stay fixed.

| Sample region, inclusive | Main | One metre | 40 mm |
| --- | --- | --- | --- |
| Clear glass, x 57–86 and y 75–86 | 126,120,109 | 201,176,145 | 201,176,145 |
| Liquid, x 57–86 and y 94–98 | 148,91,30 | 177,150,118 | 180,106,41 |

Values are rounded mean display RGB. The clear region stays unchanged
when only the liquid distance changes. On a shared CPU a single run of
the original requests took 12.6 s on main and 15.3 s with continuation.
These timings are indicative.

[Editable revised project](amber.json.gz) · [Camera replay](../../../tools/sola_reveal.py)

![Timed stills with an extended tabletop and amber liquid](amber.gif)

The new preview uses 17 distinct Blood stills at 96 × 120, 8 fps and
one sample per pixel. FFmpeg encodes the GIF. The tabletop covers the
opening corner and the five-pixel margin audit passes. Run
`python3 tools/sola_reveal.py --frames /tmp/sola` after building.

### Agent controls and limits

Set `attenuation_distance` on `material.set_graph` alongside the graph
that drives `transmission_tint`. Use a positive distance in metres.
The default is 1. Read it back with `material.inspect`. Project files
omit the default for compatibility. Direct, GI and shadow rays
use segment length for closed objects and one tint for a sheet without
a matching exit. Secondary paths stop after 12 hits and assume separated
media. Intersecting volumes, secondary reflection branches beyond total
internal reflection and caustics remain open. This shot uses
static liquid geometry. The original comparisons below are historical.

## Original trial before and after #653

| Main 03c2770 | Updated renderer and lathes | Label revision |
| --- | --- | --- |
| ![Black interior](before.png) | ![Amber fill](after.png) | ![Teal label](teal.png) |

All three views are native 144 × 180 Blood renders at one camera sample
per pixel. Before and after use identical requests. The upper clear region
(x 57–86, y 75–86 inclusive, zero-based) went from mean display RGB
(0, 0, 0) to (227, 209, 182). This detects the black interior failure.
It does not establish a match to the reference. The baseline took about
11.6 s and the changed version 15.4 s in single runs on a shared machine
under varying load. These timings are indicative only.

## Reusable changes

- A refracted ray that left the front glass wall previously shaded
  the next surface as opaque. Secondary optical samples now continue
  across additional separated dielectric surfaces, including authored
  material graphs and native transmission records. A regression sends
  light through two differently tinted panes in front of a white emitter.
  It verifies four Fresnel losses, one tint per pane and an opaque blocker.
- The lathe generator ignored `caps: true`. Full revolutions now use the
  existing end triangulation and UVs. The bottle gains two centre
  vertices and 96 triangles. Uncapped mode remains open. A partial sweep
  with caps is rejected because the cut sides would still be open.
  Use positive profile radii and order the outer wall from top to bottom
  for outward normals. Checks cover manifold edges, winding and UV count.

## Replay and edit

Run `blood build` from the repository root. Send `studio.jsonl` to
`./app serve` in a new session and decode the final `image_base64`.
Alternatively decompress `studio.json.gz`, use `project.open_file` with
the absolute path at revision zero and send the last line of the replay.
Camera and lights are in that request. The source scene contains 13
objects, eight materials, five splines and five generators.

Run `python3 tools/sola_trial.py --revision-image /tmp/sola-teal.png`
to rebuild, save and reopen in a fresh process, verify the PNG and
change only label material 4. Run
`blood test -k 'lathe caps' -k 'optical sample'` for the native checks.

## Original trial limits

Secondary continuation is bounded to 12 hits and assumes air gaps
between dielectric objects. It follows total internal reflection but
omits additional secondary reflection branches. Tint is applied on entry
and is independent of distance. Intersecting media, true volumetric
absorption and caustics remain open. The planar label and simplified
logo, shoulder highlights and dark glass edges differ from the reference.
The reference's 70% annotation is a visual fill target, not a measured
volume. Independent review and a finished commercial remain pending.

## Closer pack shot

![SOLA bottle with a black cap and amber fill](hero.png)

Replay [hero.jsonl](hero.jsonl) for the 216 × 288 frame at four samples
per pixel. This version changes the camera, lighting and radial mesh
resolution together. Use the matched frames above to isolate the engine
change. The render took 312 seconds while tests shared the machine.
Noise remains visible on the cap and glass shoulder.

## Earlier two-second camera move · #172

| Original last frame | Revised move |
| --- | --- |
| ![Cap and base cropped](cropped.png) | ![Camera push toward the bottle](reveal.gif) |

The camera moves from an elevated three-quarter view to the front.
The animation keys drive the stored camera in Blood. Each of the 17
frames is a native 96 × 120 render at 1 sample per pixel. FFmpeg encodes
the preview at 8 fps. The first and last samples are two seconds apart.
The glass and cap stay still. The opening frame exposes the edge of the
table at lower right. This is a framing study, with no fluid motion,
motion blur or final lighting pass.

The original visibility thresholds passed every frame even with the
cap and base cut off. The visible fraction uses only pixels inside the
image. An agent can now set `observe.witnesses` → `sweep.min_margin_px`
to require clear rows and columns around each isolated silhouette.
The threshold here is five pixels. Only the camera's final Z key changes.

| End Z | Failed subject-frames out of 34 | Minimum base clearance | Minimum cap clearance |
| --- | ---: | ---: | ---: |
| 190 mm | 14 | 0 px | 0 px |
| 285 mm | 1 | 4 px | 8 px |
| 300 mm | 0 | 7 px | 10 px |

In the first take the body fails on frames 9–16 and cap on 11–16.
Each subject's `tightest` reports the earliest minimum, edge and
margin in pixels, or null if no isolated samples hit. Zero means
edge contact. It cannot quantify geometry beyond the image. Other
visibility failures retain priority. Omitting the threshold preserves
existing pass/fail decisions. Measurements use undistorted pinhole
pixel centres and exclude lens blur and secondary light paths.

## Timed stills and set coverage

On 971cdaa the same animated take at 0 and 2 seconds produced identical
PNGs unless we requested temporal sampling. The preview above used
`temporal_samples: 1` and `shutter_seconds: 0`. The revised script uses
ordinary still requests with `camera_id: 0`, `animation: 0` and
`time: frame / 8`. The tabletop also grows from 260 × 165 mm to
380 × 260 mm to cover the lower-right corner. Its height and the
camera keys stay fixed. Table size is a scene edit.

For ordinary stills Blood evaluates the requested animation and then
cloners on a private scene, reads the evaluated camera take and keeps
the authored revision. This applies to `render.image`, `observe.buffers`,
their row jobs and observation streams. Time alone does not choose an
animation. Temporal sampling, motion vectors and dedicated camera
outputs retain their own evaluation paths.

Run `python3 tools/sola_reveal.py` after building to audit all three
takes. Add `--frames /tmp/sola` to render the revised move as individual
stills and check for repeated frames. Use `blood test -k 'timed still'`
for the box camera and animated cloner regressions.

## GI background and render cost

[Replay the isolated glass and liquid](glass.jsonl) with
`./app serve < docs/trials/sola/glass.jsonl`. Decode the final result's
`image_base64`. Both images use the same pale blue camera background,
no environment, 96 × 120 pixels, 16 paths, eight bounces and seed 19.

| Main after #660 | Camera background through glass |
| --- | --- |
| ![Opaque black silhouette](glass-before.png) | ![Clear wall above amber liquid](glass-after.png) |

Previously, only an unoccluded camera ray could see this background.
Now a path through dielectric interfaces can also see it. A diffuse
bounce still receives no light from the background. The isolated slab
test uses IOR 1 to compare transmission with direct rendering. The
curved vessel still has dark residuals at the rim and base. A finite
bounce budget and the single active medium model limit this test.

### Fixed-quality timing

Use a black background for performance comparisons to isolate work
reuse from the visible correction above. The benchmark includes process
startup, scene construction, rendering and JSON transfer. Run from the
repository root with both binaries built using the same compiler settings.

```sh
PYTHONPATH=tools python - ./app-660 ./app <<'PY'
import base64, hashlib, statistics, sys, time
from sola_trial import serve, studio_requests

requests = studio_requests()
requests[-1]["params"].update(width=54, height=72, gi_samples=12,
                              gi_bounces=8, seed=19, background=[0, 0, 0])
times = [[], []]
digests = set()
for i in [0, 1, 1, 0, 0, 1]:
    start = time.perf_counter()
    result = serve(sys.argv[i + 1], requests)[-1]
    times[i].append(time.perf_counter() - start)
    digests.add(hashlib.sha256(base64.b64decode(result["image_base64"])).hexdigest())
assert len(digests) == 1
print(times, list(map(statistics.median, times)), digests)
PY
```

Two local runs reduced median elapsed time from 3.99 to 2.47 seconds
and from 4.32 to 3.12 seconds under concurrent test load. All six
images within each run matched byte for byte. The first run used the
GI changes alone. The second included native region statistics in the
binary with reporting disabled. This tiny preview measures repeated
camera intersections and shading work at one sample budget. Scenes
dominated by secondary rays may see a smaller gain.

## What a larger frame fixes

| Steering preview | Higher-resolution check |
| --- | --- |
| ![144 by 180 at one sample](amber.png) | ![432 by 540 at four samples](proof.png) |

Both use the amber studio scene and direct optical renderer. The [larger
request](proof.jsonl) uses production bounds, 432 × 540, four camera
samples and seed 19. To reproduce it, send all but the last line of
[studio.jsonl](studio.jsonl), then [amber.jsonl](amber.jsonl), then
[proof.jsonl](proof.jsonl) to one `./app serve` process. The local run
took 537 seconds under concurrent load. This is a visual check, not a
controlled speed comparison. Resolution, sampling and seed differ.

The label edges and cap silhouette read more clearly. The cap highlight
is still granular. The shoulders and base show broken dark bands, the
vertical reflections have visible steps and the liquid line looks almost
black. The environment is off. Production mode raises budget limits
without enabling GI or selecting shading quality.

For the next test, hold the camera and seed fixed and vary one factor at
a time. Compare light sampling on the cap, lathe tessellation and normals
on the shoulder, then the glass and liquid interfaces against a single
medium. Judge each against the concept sheet at output size. Use timing,
highlight crops and temporal stability alongside the reference comparison.

## Independent light sampling

Replay [cap.jsonl](cap.jsonl) through `./app serve`. Change only the last
request as listed below. All frames are native 192 × 192 PNGs with seed
19. The rightmost frame adds camera samples using the same fine light
grid. It is an internal convergence target, not a physical reference.

| Automatic, 4 samples | area_grid 4, 4 samples | area_grid 4, 64 samples, production enabled |
| --- | --- | --- |
| ![Automatic](cap-auto.png) | ![Fine](cap-fine.png) | ![Reference](cap-reference.png) |
| 0.66 s | 1.10 s | 14.77 s |

The root mean square difference over RGB byte values against the last
frame fell from 11.65 to 5.51 in the highlight (x 62–83, y 52–133,
inclusive, origin top left). Whole-frame error fell from 3.09 to 1.86.
Timings here are single runs. The finer grid increases lamp evaluations
per shading point from four to sixteen. It leaves camera coverage alone.

Agents can omit `area_grid` for automatic selection or pass an integer
from 1 to 4 to `render.image`, `render.compare` or `render.sequence`.
The value counts cells per axis for analytic area lights. Direct and GI
renders can use the override. Increasing it does not enable GI.

### Matched performance check

Build main at 96586e6 and this branch with the same compiler. Replay
`studio_requests()` from [the trial client](../../../tools/sola_trial.py)
with the final width 54, height 72, samples 4 and seed 19. Leave the
light grid automatic. Time a fresh serve process including scene setup
and response transfer for each run, alternating main/branch, branch/main,
main/branch.

| Build | Wall seconds | Median |
| --- | --- | --- |
| Main | 10.152, 9.984, 11.184 | 10.152 s |
| Reused optical hierarchy | 1.837, 1.343, 1.397 | 1.397 s |

All six decoded PNG files had SHA-256
`cea16ac77e98d6f1522768c784132b2d54ef4cc9f93f950fb4f6a5622e25083a`.
This measures a small glass-heavy direct render on one host. It gives
no GI, full-resolution or general performance guarantee.

For a GI smoke test, set width and height to 32, samples to 1,
gi_samples and gi_bounces to 2 in the last cap request. Grid 1 traced
1,574 rays. Grid 4 traced 8,996 rays and yielded identical PNG bytes on
two runs. This verifies deterministic budget control, not GI convergence.

### Full bottle check

| Automatic | Grid 4 |
| --- | --- |
| ![Automatic light sampling](proof.png) | ![Fine light sampling](grid4.png) |

Substitute [grid4.jsonl](grid4.jsonl) for proof.jsonl in the larger
replay above. The requests differ only by area_grid. The cap stripe is
less grainy. The shoulder breaks, vertical steps and dark liquid edge
persist. The new frame took 226 seconds during concurrent tests. Use
the paired preview timings above for the controlled speed comparison.
