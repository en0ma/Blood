# Perspective construction and screen-space geometry (M30)

Status: vanishing points, horizon overlays, perspective
classification, frustum-clipped measurement, unprojection with
explicit unknowns, and vanishing-point/focal recovery over the
calibrated physical camera. Issue #195 stays open; no acceptance
checkbox closes on this slice alone (independent visual review of
rendered fixtures and dedicated-hardware timing remain).

## Model (`perspective.blood`)

All guides are computed in **undistorted** sensor space from the
camera basis and intrinsics (effective focal, anamorphic squeeze,
film shift), so they agree analytically with `camera.project`.
Vanishing points additionally carry display coordinates with lens
distortion applied, but only in the bounded normalized region
(|x|, |y| <= 4) where the distortion polynomial is trustworthy;
outside it `display_valid` is false rather than a folded guess.

- **Vanishing points** (`PhysicalCamera.vanishing_point`): the
  direction is transformed by rotation alone (camera translation
  never moves a vanishing point) and projected in homogeneous
  coordinates `(hx, hy, hw)`. A direction parallel to the image
  plane within `tolerance_rad` (default 1e-6) is **infinite**:
  `finite: false`, `hw = 0`, and a unit image direction. A distant
  finite point reports its true pixel coordinates however far
  offscreen — never clamped to the viewport. `forward` is the
  signed view-axis component and `conditioning = |forward|` warns
  when the pixel position is ill-conditioned. `d`, `-d` and scaled
  directions share a vanishing point.
- **Orthographic** (`vanishing_point_ortho`): parallel directions
  stay parallel, so every vanishing point is infinite with the
  projected image direction. A direction along the view axis
  projects to a point; its image direction is `(0, 0)`.
- **Horizon** (`PhysicalCamera.horizon`): derived from the ground
  plane **orientation** alone — raising or lowering the camera does
  not move it, only pitch and roll do. Returns the normalized line
  `a*u + b*v + c = 0`, its angle (non-zero = rolled horizon), the
  center-column `center_v`, a viewport-clipped overlay segment and
  conditioning. Looking along the ground normal (straight down/up)
  returns `valid: false`: the horizon is at infinity.
  `horizon_from_vanishing_points` recovers the same line from two
  finite vanishing points.
- **Classification** (`perspective_class`): counts finite vanishing
  points of an explicitly declared orthogonal triad — the classic
  zero-/one-/two-/three-point perspective — with the finite mask,
  worst conditioning, orthogonality residual of the declared triad,
  and an `ambiguous` flag when an axis sits inside twice the
  tolerance band of the image plane.
- **Points** (`perspective_point`): projection with explicit
  status — `visible`, `offscreen`, `behind`, `near`, `far` — plus
  axial depth and NDC, instead of collapsing failures into null.
- **Segments** (`measure_segment`): clipped against the frustum
  (near/far and the four frame sides) before measuring. Reports
  world length (scene scale is preserved; measurement never edits),
  clipped length, projected span, image angle, foreshortening
  ratio against a fronto-parallel segment at the midpoint depth,
  depth range and the clipped parameter range. Entirely behind
  and entirely offscreen are distinct statuses.
- **Overlay** (`perspective_overlay`): vector segments for
  drawing — the horizon, a direction indicator from the principal
  point toward each vanishing point, and axis guides through an
  optional world anchor converging on each vanishing point — all
  clipped to the viewport. Clipping is for drawing only; the
  vanishing points themselves stay unclamped.
- **Unprojection** (`unproject_depth`, `unproject_plane`,
  `direction_for_pixel`): pixel + axial depth, or pixel + plane
  intersection. Missing depth (`missing_depth`), near-parallel
  plane rays (`near_parallel`) and behind-camera results
  (`behind`) return explicit unknown status, never a guessed
  point.
- **Apparent size** (`apparent_size`): projected span and angular
  diameter of a known radius at a world center — the measurement
  behind equal-size-at-depth and forced-perspective checks. Moving
  the viewpoint breaks a forced match while measured world
  dimensions stay unchanged.
- **Residuals**: `horizon_angle_residual`,
  `convergence_residual_px`, `anchor_residual_px` and
  `size_ratio_residual` measure a pose against agent-requested
  horizon, convergence, screen-anchor and apparent-size targets,
  so alternative poses can be scored without editing the scene.
- **Recovery**: `recover_vanishing_point` least-squares-fits a
  vanishing point from image line segments with RMS/max residual
  and conditioning; near-parallel sets return `known: false`.
  `recover_focal_mm` recovers focal length from two orthogonal
  vanishing points given gate/shift/squeeze, rejecting pairs that
  cannot come from orthogonal directions under any focal length.

## Protocol

Three read-only operations (registry now 201):

- `perspective.inspect` — labeled directions, optional triad,
  ground normal and anchor; returns vanishing points, horizon,
  classification and overlay. `projection: "orthographic"` with
  `ortho_width` switches the vanishing-point model.
- `perspective.project` — points with visibility status and
  segments with clipped measurement.
- `perspective.unproject` — pixels with `depth` or
  `plane_point` + `plane_normal`; neither is `missing_depth`.

Example:

```json
{"jsonrpc":"2.0","id":1,"method":"perspective.inspect","params":{
  "camera":{"eye":[0,1.6,10],"target":[0,1.6,0]},
  "width":1920,"height":1080,
  "directions":[{"label":"depth","direction":[0,0,-1]},
                {"label":"side","direction":[1,0,0]}],
  "triad":[[1,0,0],[0,1,0],[0,0,1]],
  "ground_normal":[0,1,0]}}
```

## Verification

`perspective_tests.blood` covers analytical vanishing points and
horizons (level/pitched/rolled/height-invariant/vertical),
one-/two-/three-point classification with an orthographic control,
street-grid line recovery, half-pixel reprojection at two aspect
ratios with shifted crop and near-plane clipping, segment
foreshortening, equal-size and forced-perspective pairs (including
the viewpoint move that breaks the illusion), unprojection
unknowns, focal recovery, overlay clipping, residuals, rejection
and property sweeps. Production smoke exit 193 wires the native
and protocol surfaces.

## Limitations

- Guides are undistorted-space constructions; display coordinates
  are only reported where the distortion model is bounded.
- Occlusion is not measured here: segment/point status is frustum
  visibility, not scene occlusion (use `observe.buffers` /
  candidate compare for occluded evidence).
- Recovery assumes the declared principal point, gate and squeeze;
  it does not jointly solve pose, and line recovery is algebraic
  least squares, not a robust (RANSAC) estimator.
- No rendered-fixture visual review or dedicated-hardware timing
  yet (#169/#172 evidence remains open).

