# Preview images and pixel picking (B07, #398; session handles #171)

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

## Session handles, staleness and editing (#171)

Every preview rendered through a session registers a typed,
session-scoped handle (`blood-preview-session/1`): the `preview`
object carries `{handle, session_scoped, scene, branch, generation,
revision, width, height, crop, display_width, display_height,
ttl_ops, observation_handle}` and the result repeats the token as
`preview_handle`. The handle is bound to the scene slot, branch,
project generation, revision and display mapping it was rendered
from. At most 16 handles live in a session (oldest evicted and
reported in `evicted_preview_handles`); each carries a TTL in
session operations (`ttl_ops`, default 256, max 4096).
`preview.list` reports live handles with age/TTL and sweeps expired
ones; `preview.release` frees one explicitly. Discarding or
committing the branch a preview was rendered on releases its
handles — rollback closes the candidate.

Pass the handle to `observe.pick` as `preview: {handle}` (or the
bare string): unknown, forged, released, evicted, expired,
cross-scene, cross-branch, generation-stale (save/reopen) and
revision-stale handles reject (`-32013`/`-32014`) before any
identity is returned, and omitted width/height/crop/display fields
fill from the bound mapping while supplied ones must match it.
Handles are session state only — not persisted in
`blood-project/1` or the session journal — so a fresh process or
journal restore starts with none and old handles reject as unknown.

A mutation may carry the same guard, `preview: {handle}`: the edit
applies only while the handle still binds the routed
scene/branch/generation at the live revision, so a repair planned
from a preview never lands on IDs from an older observation. A
stateless preview object cannot guard an edit. Previewing against
pinned evidence: pass `observation_handle` from
`observation.snapshot` (#396) and the preview validates that the
snapshot still binds the routed scene/branch at the live revision
and records it on the handle. The legacy stateless handle object
(no `handle` field) still validates revision/mapping in
`observe.pick` for compatibility, but only the session handle
proves provenance.

The intended loop: preview → pick → `branch.create` → edit only the
picked object on the branch (guarded by the branch preview handle)
→ preview/pick the branch to observe the change → `scene.undo` on
the branch (the pre-edit handle goes stale; re-preview) or commit
(branch handles release). This loop is exercised end to end over
MCP in `tools/test_agent_alpha.py` (`PreviewPickB07`,
`PreviewSession171`), including native image delivery, rollback,
stale-write rejection and fresh-process handle rejection.

Limitation: the handle binds identity and mapping, it does not pin
an evaluated frame or pixels across edits. For pinned evidence
across edits use `observation.snapshot` (#396); picks resolve
against the live scene at the guarded revision.

## Measured bytes

Responses carry measured `response_bytes` (encoded JSON length before
the field itself) and, for previews, `image_bytes`. A full-field pick
is a few hundred bytes; a preview's text/structured metadata is
bounded independently of image size because pixels travel once, in the
image block. Exact figures from the alpha run are recorded in the
#398 issue update for this slice.




