# Sketch-guided authoring (M33, #200)

Reference sketches, masks and vector strokes as editable guides. The
agent supplies the drawing and every depth decision; the engine
traces, projects and measures. Hidden geometry is never inferred:
without an explicit depth hypothesis, projection returns `unknown`
with the alternatives and creates nothing.

## Reference layers — `guide.import`

A layer carries a name, optional asset `digest` (verified against
the strokes; a mismatch rejects as stale/missing), stack `order`,
`opacity`, normalized `crop` and optional `mask` rectangles, stroke
paths in image pixels (`closed`, `hole`, `locked` flags), and stable
named `anchors`. Import validates everything atomically and reports
per-stroke length, area, bbox, contour parent and nesting depth,
plus `hole_mismatch` when a declared hole flag disagrees with
nesting parity. Layers come back in stack order. The original input
is preserved separately from any fitted curve.

Locked strokes are deliberate 2D cheats (foreground ink, graphic
linework): they stay drawn unless the agent explicitly projects
them with `include_locked`.

## Tracing — `guide.trace`

Fits an editable polyline to each contour within an explicit
`tolerance_px` (Ramer–Douglas–Peucker). The fitted curve stays
within tolerance of every original point; measured `max_error_px`
and `rms_error_px` are reported against the untouched original.
Sharp turns are exposed as `corners`, ambiguous turns as
`uncertain_joins` — the agent decides which to keep. Per-stroke
`corrections: [{index, point}]` move fitted control points before
anything is committed to geometry.

## Projection — `guide.project`

Projects traced strokes through the reference camera under one
declared hypothesis:

- `plane` — unproject onto a world plane (`plane_point` +
  `plane_normal`); near-parallel or behind-camera strokes reject
  atomically with the scene unchanged.
- `depth` — a constant axial-depth layer (foreground / midground /
  background planes from a layered sketch).
- `card` — a camera-facing card at a declared depth; flagged as a
  cheat, not solid geometry.

Generation modes: `spline` (editable profile asset), `extrude`
(closed profiles, depth along the plane normal or away from
camera; open strokes in a layered sketch stay spline-only), `sweep` (tube linework of `tube_radius`), `card` (crop
rectangle as a closed profile), `none` (world points only).
Results link every created spline/generator/object back to its
source layer and stroke name, include world points and UVs in crop
space, and `repeat: {count, step}` places repeated instances.
Revision-guarded and undoable like every mutation; stale anchors
(bad digest), invalid profiles and missing hypotheses never
half-apply.

## Compare — `guide.compare`

Projects generated world points back through the reference camera
and measures them against the original sketch: per-point
residuals, inliers, silhouette (bbox edge) error, and anchor error
against the declared tolerance. With `second_camera` it also
reports coverage, uncovered points (holes from that view),
centroid/bbox and parallax in pixels — what a locked 2D cheat
cannot produce, flagged via `cheat_preserved`.

## Limitations

- Strokes are supplied as vector paths; raster sketch tracing
  (image → contours) is not included — the agent or an external
  tracer provides paths, this layer fits and projects them.
- Projection targets planes, depth layers and cards; projecting
  onto an existing mesh surface is not yet supported.
- Guide layers are validated per call, not persisted as authored
  scene assets; generated splines/generators persist and reopen
  editable, and re-running import/trace/project from the same
  sketch reproduces them deterministically (digest-pinned).
- Extrude caps use the generator's profile triangulation; very
  concave profiles should be checked with `inspect.defects`.
- Independent visual review and dedicated-hardware timing remain
  open acceptance items; no #200 checkbox closes on this slice.

