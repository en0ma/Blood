# Cameras, lenses and cinematography (M17)

Status: physical camera model, lens distortion, depth of field,
exposure, rigs, multi-camera takes and a physical render path.
Issue #160 stays open; this slice does not close any acceptance
checkbox on its own (stereo/360 are ray/project models, not yet
render outputs; camera animation curves are a follow-up). Camera
assets persist in authored `blood-project/1` documents (below).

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
EV, gain), `camera.project`, `camera.ray`, `camera.guides`,
`camera.add`, `camera.set_active`, `camera.list`. `render.image` and
`observe.buffers` accept a `physical_camera` object that overrides
the simple camera, or a `camera_id` naming a stored camera asset;
both render through the physical path (including as cooperative
jobs) and are mutually exclusive. Camera
objects default to full-frame 35mm, f/2.8, focus 5m, 180-degree
shutter at 24fps, ISO 100; unknown fields and out-of-range optics
reject.

## Limitations

- Thin-lens model only: no bokeh shape/blades, chromatic aberration,
  focus breathing, or lens flare.
- Distortion coefficients are authored, not calibrated from images.
- Shutter angle/fps drive M16 temporal sampling
  (`render_depth.blood`): motion blur over the shutter interval and
  aperture depth of field on sequence frames, with a motion-vector
  AOV. No rolling shutter.
- Stereo and 360 are ray/project models; dedicated stereo/360 render
  outputs are not wired yet.
- Camera takes are not serialized by interchange formats yet (M27;
  authored project documents do carry them), and camera parameters
  are not animation-binding channels yet (M25).
