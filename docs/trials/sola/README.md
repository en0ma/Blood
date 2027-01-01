# SOLA / 01 · perfume pack shot

[Original generated reference sheet](concept.png) · [Editable scene](studio.json.gz) · [JSON-RPC replay](studio.jsonl)

The brief calls for a 60 mm clear cylindrical bottle, 112 mm overall
height, a 36 mm black cap, an amber fill line and an ivory label.
The reference guided the profiles and camera. No reference pixels are
used as geometry, textures or backgrounds. The bottle, contents, cap,
collar and gold disc are five editable spline lathes. The liquid is a
separate static mesh. This is a development exercise for #158 and #172.

## Same requests before and after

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

## Limits

Secondary continuation is bounded to 12 hits and assumes air gaps
between dielectric objects. It follows total internal reflection but
omits additional secondary reflection branches. Tint is applied on entry
and is independent of distance. Intersecting media, true volumetric
absorption and caustics remain open. The planar label and simplified
logo, shoulder highlights and dark glass edges differ from the reference.
The reference's 70% annotation is a visual fill target, not a measured
volume. A timed commercial reveal and independent review are pending.

## Closer pack shot

![SOLA bottle with a black cap and amber fill](hero.png)

Replay [hero.jsonl](hero.jsonl) for the 216 × 288 frame at four samples
per pixel. This version changes the camera, lighting and radial mesh
resolution together. Use the matched frames above to isolate the engine
change. The render took 312 seconds while tests shared the machine.
Noise remains visible on the cap and glass shoulder.
