# Reference-image camera matching and constrained reframing (M32)

Status: registration, ranked hypotheses, residual overlay,
line-family vanishing points with rejected lines, orthogonal focal
evidence, known-dimension scale checks, iterative refinement with
perturbation sensitivity, and constrained aspect reframing over
`camera.pose_solve` (#288) and M30 perspective recovery (#292).
Issue #197 stays open; no acceptance checkbox closes on this slice
alone (a permissioned architectural reference with independent
visual review, automatic landmark/line detection, and
dedicated-hardware timing remain).

## Registration (`reference_match.blood`)

A reference is `{handle?, width, height, crop?, orientation?,
principal_point?}`: original pixel dimensions, the crop rectangle
in original pixels, and the clockwise rotation (0/90/180/270)
applied to the cropped image for display. Landmarks are annotated
in **display** coordinates and normalized into the uncropped
original frame before solving, so the principal point (declared, or
assumed at the original centre) is where it actually sits — a crop
does not silently move it. `reference_normalize_pixel` /
`reference_denormalize_pixel` are exact inverses (continuous
coordinates); overlay evidence is reported back in display pixels.
Returned `physical_camera` objects carry film shift reproducing the
registered principal point at the original size.

## `camera.match`

6..512 landmarks `{point:[x,y,z], pixel:[u,v], label?}`, optional
initial camera / `focal_px`, `locked:{position, focal}`, and
`hypotheses` (default true). Solves the primary variant plus
focal-locked and position-locked variants when they are meaningful,
ranks them by held-out RMS (every 5th landmark, else fit RMS), and
returns per-hypothesis eye/target/up, focal, residuals,
inliers/outliers, planar flag, `unresolved_dof` and `assumptions`,
plus a display-space residual overlay (observed vs projected,
delta, status inlier/outlier/holdout/behind) for the winner.

- **Line families** (`line_families`, up to 16 × 256 segments in
  display coordinates, optional declared world `direction`):
  recovered to vanishing points in the original frame with RMS/max
  residuals, conditioning, per-line `rejected_lines` exposed for
  correction, and the residual against the solved camera's
  predicted vanishing point. Two orthogonal declared families give
  **focal evidence** (`fx² = -(a0·a1 + b0·b1)` about the principal
  point); with no camera/focal supplied it seeds the solve and
  `focal_source` says so.
- **Scale evidence** (`known_dimensions`, `scale_known`): declared
  dimensions are checked against landmark coordinates (consistent
  within 2%). `scale_status` is `known_dimensions`,
  `declared_metric`, or `unknown` — metric scale is never claimed
  from one uncalibrated view; unknown scale appears in
  `unresolved_dof` with a warning.
- Planar landmark sets keep the second-solution ambiguity explicit;
  collinear/coincident sets reject through the pose solver.

## `camera.refine`

Requires the camera to refine (typically a match hypothesis).
Bounded rounds (1..8, default 3): solve, drop landmarks beyond
`outlier_threshold_px` (keeping at least 6 and at least half),
resolve from the refined camera. Reports per-round points/RMS/
holdout/dropped indices, the final overlay over **all** landmarks,
and annotation-perturbation sensitivity (deterministic ±pattern,
eye/focal shift). `max_iterations` bounds each solver round.

**Constrained reframe** (`reframe:{width, height, anchors,
safe_margin?}`): aspect change preserves eye/target/up/focal
(locked geometry); only sensor height (following the new aspect)
and film shift move, placing the anchor centroid on its normalized
target. Per-anchor projected position/residual and safe-area
violations are reported; a shift beyond the sensor rejects instead
of moving the camera.

Both operations are read-only candidates: preview on a branch and
commit via `camera.candidate_select` under a revision guard. The
live scene and previous camera stay intact on any rejection.

## Limitations

- Landmarks and line families are supplied, not detected: no
  automatic edge/line/landmark proposals from pixels yet, and no
  image decoding — `handle` is an opaque agent reference.
- Landmarks are assumed undistorted (zero or pre-corrected lens
  distortion); distortion is not jointly solved here
  (`camera.calibrate` fits it at known pose).
- Square pixels and one focal length; principal point is declared
  or assumed central, not solved.
- Line recovery is algebraic least squares with residual-based
  rejection, not seeded robust consensus (RANSAC).
- Planar second solutions are reported as ambiguity, not enumerated
  as a second hypothesis.
- No permissioned-reference fixture, independent visual review, or
  dedicated-hardware timing yet (#169/#172 evidence remains open).
