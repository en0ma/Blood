# Preview images and pixel picking (B07, #398)

An external agent can look at the scene and point at what it sees:

- `observe.preview` renders a still (plain `camera`, `physical_camera`,
  or stored `camera_id`), crops a source rectangle, resamples it to a
  display size, and returns PNG bytes plus compact metadata.
- `observe.pick` maps one display pixel back through the same
  crop/resize (and physical-camera undistortion) to the evaluated
  scene and returns the surface identity behind that pixel.

Both are read-only, revision-guarded (`expected_revision`), and reject
GI/temporal/`camera_output`/animation/cloner/particle/volume options
rather than silently rendering a different observation.

## MCP image delivery

Through `tools/blood_mcp.py`, a preview result is a native MCP image
content block (`{type: "image", data: <base64 PNG>, mimeType:
"image/png"}`) followed by a text block with the metadata. The base64
payload is stripped from the text block and from `structuredContent`,
so encoded pixels appear exactly once in the response. The same
treatment applies to `render.image`.

`include_image: false` is the bounded nonvisual fallback: metadata,
valid-pixel count, mean coverage, observation identity and preview
handle only, no pixels.

## Coordinate mapping

Pixel convention: row-major, top-left origin, pixel centers at integer
+ 0.5 in corner-origin coordinates (the `blood-observation/1`
convention). A display pixel `[x, y]` (integer indices or fractional
positions) maps to source-frame coordinates

```
u = crop.x + (x + 0.5) * crop.width  / display_width
v = crop.y + (y + 0.5) * crop.height / display_height
```

and the inverse mapping is exact. The preview image itself is a
nearest-source-pixel resample of the crop, so what the agent sees at a
display pixel is the source pixel the pick resolves. Physical cameras
pick through the undistorted lens model (`PhysicalCamera.ray`), so
distortion, shift and anamorphic squeeze are preserved across resize;
orthographic cameras pick parallel rays and report axial depth equal
to ray distance on-axis.

## Pick result

Core fields are always present: `revision`, `state`
(`hit | background | ambiguous_hit | ambiguous_background`),
`ambiguous`, `object` (-1 background), `coverage`, `source_pixel`,
`footprint` (source pixels per display pixel), `attribution:
"chief_ray"`, and measured `response_bytes`. On a chief-ray hit:
`world`, `distance` (ray meters), `axial_depth` (camera-axis meters),
`barycentric`. On demand via `fields` (default all): `instance_source`
(-1 when not an instance; the picked object is the instance itself),
`face`, `material`, `local`, `uv` (null when the surface has none),
`normal` + `geometric_normal`, and `contributors`.

Attribution honesty:

- Identity is the **chief ray** through the pixel center. Shading
  contributors (reflection, refraction, GI paths) are never claimed.
- A stratified sample grid over the display pixel footprint
  (`grid` 1..8 per axis, default 4 = 16 samples) measures `coverage`
  and per-object/face `contributors` with shares. Partial coverage or
  multiple contributors mark the pick ambiguous — antialiased
  silhouettes and shared-instance boundaries report both sides instead
  of pretending one owner. A chief-ray miss with positive coverage is
  `ambiguous_background`, never plain background.
- Occlusion returns the front surface only. A transparent chief
  surface (transmission material) is ambiguous and additionally
  reports `behind_object`/`behind_face`/`behind_distance`.

## Staleness and editing

`observe.preview` returns a `preview` handle
`{revision, width, height, crop, display_width, display_height}` plus
the bound observation identity. Pass the handle to `observe.pick`:
a stale revision (scene edited since the preview) rejects with
`-32001` before any identity is returned, and dimension/crop/display
mismatches reject as invalid params. Passing the observation identity
as `observation` to any operation is likewise stale-checked. The
intended loop: preview → pick → `branch.create` → edit only the picked
object on the branch → preview/pick the branch to observe the change →
`scene.undo` on the branch or commit. This loop is exercised end to
end over MCP in `tools/test_agent_alpha.py` (`PreviewPickB07`).

Limitation: the preview handle is revision-bound and stateless — it
proves the scene has not changed since the preview, but does not pin
an evaluated frame across edits. For pinned evidence across edits use
`observation.snapshot` (#396, merged); picks resolve against the live
scene at the guarded revision.

## Measured bytes

Responses carry measured `response_bytes` (encoded JSON length before
the field itself) and, for previews, `image_bytes`. A full-field pick
is a few hundred bytes; a preview's text/structured metadata is
bounded independently of image size because pixels travel once, in the
image block. Exact figures from the alpha run are recorded in the
#398 issue update for this slice.


