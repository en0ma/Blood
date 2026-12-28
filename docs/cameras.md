# Cameras, lenses and cinematography (M17)

Status: physical camera model, lens distortion, depth of field,
exposure, rigs, multi-camera takes and a physical render path.
Slice 2 adds aperture-blade bokeh with cat-eye clipping, lateral
and axial chromatic aberration, focus breathing, image-space lens
flare, rational distortion terms plus least-squares calibration
from correspondences, rolling-shutter row timing/rendering, and
dedicated stereo / equirect-360 render outputs. Slice 3 combines
those outputs with GI and temporal rendering, evaluates scene
motion during rolling-shutter readout, and includes lens flare in
row-chunked jobs and observation streams identical to one-shot.
Slice 4 adds the intrinsics export for perspective/reference
matching, a locked-parameter calibration preview/commit workflow
against stored takes, animated stereo whose eye pair follows the
animated base camera per subframe, and a cinematography fixture
report.
Issue #160 stays
open; no acceptance checkbox closes on this slice alone
(independent visual review and dedicated-hardware budgets remain).
Camera assets persist in authored `blood-project/1` documents
(below); every slice-2 field defaults to identity, so slice-1
cameras and documents render and serialize byte-identically.

## Physical camera (`camera.blood`)

`PhysicalCamera` authors like a real camera:

- Pose: eye/target/up look-at (right-handed, looking down local -Z).
- Gate: `focal_mm`, `sensor_width_mm`, `sensor_height_mm`; derived
  horizontal/vertical/diagonal FOV, crop factor vs full frame and
  equivalent focal length.
- Aperture/focus: `aperture_fstop`, `focus_distance_m`, `coc_mm`
  (acceptable circle-of-confusion diameter). Thin-lens math:
  hyperfocal distance, near/far depth-of-field limits (far may be
  infinity), blur-circle diameter at any distance or world point.
- Exposure: `shutter_angle_deg`, `fps`, `iso`; derived shutter
  seconds, EV100 and a linear exposure gain relative to
  f/2.8, 1/48s, ISO 100 (gain 1). `stops_from` compares two cameras.
- Lens: Brown-Conrady distortion (`k1/k2/k3` radial, `p1/p2`
  tangential) in normalized sensor coordinates
  `x = X/(depth*squeeze)`, `y = Y/depth`, with iterative
  undistortion; vignetting (authored strength/falloff plus natural
  cos^4); `anamorphic_squeeze` widens the horizontal field;
  tilt-shift: `shift_x_mm/shift_y_mm` move the principal point,
  `tilt_x_deg/tilt_y_deg` rotate the focus plane (Scheimpflug).
- `project` / `ray` round-trip through distortion, shift and squeeze.
  `lens_ray` samples the aperture disk through the focus plane, so
  in-focus subjects stay sharp and out-of-focus subjects blur with
  the f-stop. `aperture_disk_sample` is a deterministic golden-angle
  spiral.
- Row-major projection/view matrices (OpenGL clip convention) agree
  analytically with `project` for the undistorted lens.
- Framing: guide rectangles, action/title/graphics safe areas,
  aspect crop rectangles (letterbox/pillarbox), rule-of-thirds lines.
- Stereo toe-in pairs with baseline/convergence and disparity in
  pixels; equirectangular (360) ray/project round-trip.
- Slice-2 optics (all identity by default): `aperture_blades`
  (0 circular, 3..16 polygon) + `aperture_rotation_deg` shape the
  aperture sample, so out-of-focus discs take the blade polygon;
  `bokeh_cat_eye` squeezes the aperture radially toward the
  corners (mechanical vignetting). `lateral_ca` scales the
  red/blue sample radius about the principal point and `axial_ca`
  shifts red/blue focus distance; the physical render traces each
  channel at its own pixel/focus (green is the reference and
  carries AOV accounting). `focus_breathing` scales the effective
  focal length by `1 + breathing * ln(reference / focus)` in
  projection, rays, FOV and matrices. `flare_strength` /
  `flare_ghosts` / `flare_threshold` drive a deterministic
  image-space flare (ghost discs mirrored through the principal
  point, halo ring, horizontal streak) over full frames.
  `rolling_readout_s` gives per-row capture times
  (`row_time_s`). Rational distortion denominator terms
  `k4/k5/k6` extend Brown-Conrady.

## Rigs and takes

`CameraRig` evaluates deterministically at a time in seconds:
target/aim moves, orbit, dolly (framing offset preserved), crane
(fixed target), handheld (seeded bounded noise on eye and target),
and spline-path following at constant arc-length speed with
look-ahead. Scenes hold up to 256 append-only camera takes
(`Scene.add_camera`, `set_active_camera`, `update_camera`) with
revision guards; take switching preserves all IDs, and checkpoint
rollback restores the take list.

## Rendering and protocol

`Scene.render_physical_camera` renders through the M10 shading path
with distortion in ray generation, thin-lens aperture sampling for
depth of field (samples spread over the aperture disk; one sample is
the chief ray), vignetting and relative exposure applied to linear
RGB. AOVs come from the pixel-center chief ray. Primary, shadow,
environment and reflection rays trace through the TLAS/BLAS hierarchy
built once per render, exactly as `Scene.render_image` (brute-force
fallback only when hierarchy construction fails).
`Scene.render_physical_camera_rows` renders a row range for
cooperative jobs and assembles byte-identically to the one-shot
render. `Scene.render_active_camera` uses the active take.

Camera takes are authored scene assets: `project.save` writes every
camera record (pose, gate, aperture/focus, exposure, distortion,
vignette, squeeze, tilt/shift, near/far) plus the active camera ID
into the `blood-project/1` payload, and staged `project.open`
validates and restores them with stable IDs. Pose, intrinsics and
projected landmarks are identical after reopen (tested). Documents
written before camera assets omit the records and reopen with no
cameras.

Protocol operations: `camera.describe` (FOV, crop, hyperfocal, DoF,
EV, gain, effective focal and slice-2 optics), `camera.project`,
`camera.ray`, `camera.guides`, `camera.add`, `camera.set_active`,
`camera.list`, and `camera.calibrate` (least-squares k1/k2/k3/p1/p2
fit from normalized ideal->observed correspondences with RMS/max
reprojection error; degenerate sets reject). `render.image` and
`observe.buffers` accept a `physical_camera` object that overrides
the simple camera, or a `camera_id` naming a stored camera asset;
both render through the physical path (including as cooperative
jobs) and are mutually exclusive. Camera
objects default to full-frame 35mm, f/2.8, focus 5m, 180-degree
shutter at 24fps, ISO 100; unknown fields and out-of-range optics
reject.

Dedicated outputs (`camera2.blood`): `Scene.render_stereo`
(side-by-side / top-bottom / red-cyan anaglyph),
`Scene.render_equirect` and `render_equirect_stereo` (top-bottom
VR pair), and `Scene.render_rolling_shutter` (pose/optics
interpolated top-to-bottom row over the readout; start == end
equals the global-shutter render, flare included).

Slice 3 (`camera3.blood`) composes every dedicated output with
GI, temporal and temporal-GI rendering: `render_stereo_gi`,
`render_image_gi_equirect`, `render_equirect_stereo_gi`,
`render_equirect_temporal`, `render_stereo_temporal`,
`render_equirect_stereo_temporal` and their temporal-GI
counterparts preserve the GI component partition (flare folds
into emission) and lay motion vectors out in the output frame
(equirect longitude wraps). Equirect aperture samples act as
extra spatial samples (spherical capture has no lens); stereo
temporal keeps the eye pair fixed across subframes while the
base camera animates at the center time. Rolling shutter with
scene motion (`render_rolling_shutter_animated` plus GI /
temporal / temporal-GI variants) evaluates animation, cloners
and particles at each row's capture time through the
interpolated camera; readout 0 with start == end equals the
still at the start time.

Protocol: `camera_output`
(`stereo_sbs|stereo_tb|anaglyph|equirect|equirect_stereo|
rolling_shutter`) plus `stereo_baseline_m`,
`stereo_convergence_m` and `rolling_camera_end` on
`render.image`/`observe.buffers` combines with GI, temporal and
temporal GI. Still renders evaluate animation/cloners/particles
at the request time; rolling shutter evaluates them per row
across the readout (top row at the request time). Volumes
without GI and particles in equirect layouts reject explicitly.
Row-chunked jobs include lens flare identical to one-shot
(per eye for stereo layouts); still camera_output/flare
observation streams slice the finished frame identically, while
camera_output streams combined with temporal/GI/volumes/
particles stay one-shot. Temporal non-GI jobs remain
unchunked, matching mono.

Slice 4 (`camera4.blood`): `PhysicalCamera.intrinsics` exports
one record for #195/#197 consumers — K matrix in undistorted
space (squeeze folded into k_fx), fx/fy and principal point in
pixels, world-space right/up/forward basis, gate, crop factor,
equivalent focal and the full distortion set; `project_ideal`
through K alone agrees with `project` for a distortion-free
lens. Calibration workflow: `calibration_preview` reports
locked-group violations (position, orientation, focal, gate,
principal point, distortion, exposure), parameter deltas and
landmark reprojection RMS before/after without mutating;
`Scene.calibration_commit` applies a fitted camera to a stored
take only when the expected revision is current and no locked
group moved, returning the previous camera — in a session the
commit is one undoable step and `scene.undo` restores the prior
calibration exactly. Protocol: `camera.intrinsics`,
`camera.calibration_preview`, `camera.calibration_commit`.
Animated stereo (`Scene.render_stereo_animated`) re-derives the
eye pair from the evaluated base camera at every subframe, so
camera-channel animation moves both eyes through the shutter
interval (slice 3 froze the center-time pair); it reports the
per-subframe eye positions and total eye travel, averages
rgb/coverage per eye, and takes AOVs from the middle subframe.
`cinematography_fixture` is the deterministic evidence report:
dolly/orbit/handheld/crane shots of known landmarks with
projection and distortion round-trip errors, analytic exposure
stops, bounded reproducible handheld offset, exact orbit radius
and dolly framing, take-switch ID preservation and stereo eye
travel along the dolly.

## Limitations

- Thin-lens model: bokeh shape is the aperture polygon with cat-eye
  clipping (no apodization/soap-bubble rim weighting); axial CA is
  a per-channel focus shift, lateral CA a radial channel scale.
- Flare is an image-space model over full frames (jobs/streams
  assemble then flare, per eye for stereo; anaglyph jobs/streams
  flare the mixed frame, so ghost placement differs from
  one-shot). No spectral ghost tracing.
- Calibration fits distortion coefficients from correspondences
  with authored pose/gate; pose/focal solving lives in
  `camera.pose_solve` / `camera.match` / `camera.refine`, whose
  fitted cameras feed the slice-4 preview/commit workflow.
  Principal point is authored (shift) or supplied to the solver,
  not solved from images, and rational k4/k5/k6 are authored
  only (the linear fit covers k1/k2/k3/p1/p2). Animated stereo
  is a native API; the protocol stereo-temporal path still
  freezes the center-time eye pair.
- Shutter angle/fps drive M16 temporal sampling
  (`render_depth.blood`): motion blur over the shutter interval and
  aperture depth of field on sequence frames, with a motion-vector
  AOV. Rolling shutter interpolates camera pose/optics per row
  and evaluates scene motion per row; it is not yet in
  `render.sequence`.
- Particles do not composite in equirect layouts; stereo
  temporal eye pairs are fixed across subframes; equirect
  temporal-GI job bands extract from a deterministic full frame
  per chunk. Equirect ignores vignette/distortion by design.
- Camera takes are not serialized by interchange formats yet (M27;
  authored project documents do carry them).

