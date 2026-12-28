# Spatial measurement (B04/B05, #399)

`blood-measure/1` — surroundings, proportions and relative placement
computed in native Blood (`measure.blood`) from evaluated geometry.
Physical quantities come from world-space evaluated triangles;
apparent quantities from the calibrated camera projection. The two
are always reported separately: a client never rebuilds scene
transforms and never infers metric distance from pixels.

## Operations

- `measure.surroundings` — bounded nearest neighbours of a subject
  (default: all other live visible objects; or explicit `candidates`,
  e.g. door/chair/ground resolved from semantic roles). Each row:
  exact surface `clearance_m` with witness object/face/points,
  signed `center_offset_m`, axis `alignment` cosines, vertical
  `gap_above_m`/`gap_below_m`, `open_surface`. Report level:
  subject bounds/size/center, `height_above_ground_m` (signed),
  support reading (`support_object`, `support_gap_m` — smallest drop
  to an XZ-overlapping candidate below when unsupported, `-1` when
  nothing is below), `candidates_considered`, `truncated`.
- `measure.ratio` — physical height/diagonal ratio vs apparent
  projected-height ratio of two subjects under one perspective or
  orthographic camera. Denominator named; undefined ratios flagged
  (`ratio_defined`/`apparent_defined`), never silently zeroed.
  `equal_apparent_height` reports the forced-perspective signature
  (equal projected height, unequal physical height) without
  correcting it. Occluded/offscreen subjects still measure
  physically; framing is reported (`cropped`, `offscreen`,
  `corners_in_frame`).

Native API: `Scene.measure_surroundings`, `Scene.measure_ratio`,
`Scene.measure_subject`, `Scene.measure_open_surface`,
`measure_landmark_ratio` (explicit world landmarks/anchors),
`measure_signed_clearance`.

## Contract

- Frame: world, right-handed, +Y up. Units: meters (pixels only for
  apparent quantities, named `_px`). Signed quantities name their
  axis/direction.
- Methods: `exact_surface` (triangle–triangle closest point),
  `bounds` (evaluated world AABB; exact for axis extents),
  `projected_bounds` (AABB corners through the camera — exact for
  the bounds, not the silhouette), `landmark` (caller points).
- Uncertainty is a bound in the reported unit (contact tolerance
  for exact surface, 0.5 px for projected bounds), not a statistic.
- Bounded: at most 16 neighbour rows, 256 candidates; truncation
  and full counts reported. Witness handles are stable object/face
  IDs at the report's revision; stale after any revision change.
- Open surfaces are flagged; support/containment readings on them
  are surface readings, not solid readings. Missing/hidden/empty
  anchors reject rather than measuring nothing.

## Evidence and limits

Native matrix in `measure_tests.blood`: equal projected height /
unequal physical height (perspective), orthographic control,
rotated parent + nonuniform scale, occluded/offscreen surroundings,
character vs door/chair/ground with support, camera invariance of
physical readings, undefined ratios, open surfaces, truncation,
determinism, rejection. Alpha `MeasureB04` exercises both ops
through the public protocol.

Limits: apparent size is bounds-projected, not silhouette-measured
(use `observe.mask` for pixel coverage); support is bounds/XZ based,
not contact-patch based; no region/landmark persistence yet (anchors
are caller-resolved IDs/points until #281/#400 land); independent
visual review and dedicated-hardware timing remain open, so no
acceptance checkbox closes on this slice.


