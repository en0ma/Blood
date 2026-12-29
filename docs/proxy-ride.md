# Proxy ride — B20 stage 1 (#421)

`blood-proxy-ride/1` (`proxy_ride.blood`) is the general native
proxy-ride evaluation that stage 1 of The Cyclist (#421) starts
from. It is deliberately not a cyclist shortcut and not a shot
fixture: any brief with a two-wheel rolling proxy — bicycle,
tricycle, scooter, wheelchair, cart — drives the same mechanics
with different dimensions. Editable assemblies/kinematics belong
to #412, coordinated rider interaction to #414, general camera
choreography to #420, and final visual acceptance to independent
review of rendered frames, which this slice does not claim.

## What it evaluates

Conventions: metres, seconds, radians; travel is +X on flat
ground `y = 0`, lateral is Z.

- **Rolling without slip.** Distance integrates initial speed and
  constant acceleration exactly (`v0*t + 0.5*a*t^2`); speed must
  stay non-negative across the span. Signed rotation about +Z:
  forward travel (+X, Y up) is clockwise viewed from +Z, so
  wheel angle is `-distance / wheel_radius_m` — a front pedal
  moves down and a top pedal moves forward; positive angles
  would pedal backwards (caught by rendering proxy frames).
  Sequence wheel/crank revolutions remain positive magnitudes.
- **Geared crank rotation.** Crank angle is wheel angle divided
  by `gear_ratio` (wheel revolutions per crank revolution).
  Pedal A sits on the crank circle, pedal B exactly opposite;
  both are reported in world coordinates each frame.
- **Contact tolerances.** The authored foot proxy follows the
  pedal with `foot_lag_s` of lag; its frame-relative chord error
  against the moving pedal is measured, never snapped. The
  authored hand proxy sways laterally by
  `hand_sway_m * sin(crank angle)` around the grip. Per frame:
  pedal/grip error, excess over `contact_tolerance_m`, and a
  within-tolerance flag.
- **Tracking camera.** A lateral camera at signed
  `camera_lateral_m` (either side), `camera_height_m`, looking
  `camera_lookahead_m` ahead of the subject centre. Per frame:
  camera position/target, distance to subject centre, subject
  height as a fraction of sensor height
  (`focal_mm / sensor_height_mm * subject_height_m / distance`,
  fronto-parallel stage-1 framing measure), and angular height.
  Exact silhouette coverage remains observation/mask tooling.
- **Reference frames.** Each frame carries a deterministic digest
  over millimetre/milliradian-quantized state (FNV-1a style,
  exactly representable in JSON). A sequence reports first,
  middle and last frame digests plus a whole-sequence digest, so
  a later revision can prove which reference frames moved.
- **Bounded sequence audit and task cost.** `ride.sequence`
  aggregates the whole span in one call — distance, wheel/crank
  revolutions, max/mean contact errors, violation count with the
  first failing frame/time/kind/excess, camera-distance and
  height-fraction ranges against authored framing bounds, and a
  pass flag — with no per-frame array. It reports the cost model
  (1 batched call vs 3 calls/frame for frame+contact+camera);
  clients measure actual serialized bytes. An agent checks a
  360-frame proxy ride compactly, then asks `ride.frame` around a
  reported failure.

## Public interface

- `ride.frame` — one frame (default frame 0). Read-only.
- `ride.sequence` — bounded whole-sequence summary. Read-only.

Both default to the stage-1 dimensions (15 s, 24 fps, 360 frames,
6 m/s, 0.35 m wheels, 50 mm lens, 4 m lateral camera) and accept
overrides for every dimension: wheel radius, wheelbase, crank
length, gear ratio, bottom-bracket height/offset, grip
forward/height, subject height, initial speed, acceleration,
duration, fps (duration × fps ≤ 3600 frames), contact tolerance,
foot lag, hand sway, camera lateral/height/lookahead, focal
length and sensor height. `ride.sequence` also takes
`min_height_fraction` / `max_height_fraction` framing bounds
(defaults 0.1 / 1.0). Unknown fields and out-of-range dimensions
reject with the scene untouched; nothing is approximated into
range.

## Evidence and limits

Native matrix `proxy_ride_tests.blood`: stage-1 defaults,
no-slip rolling and gearing analytical values, forward-pedalling
sign regression (front pedal descends, quarter-turn pedal at
the bottom), acceleration
integration, pedal opposition sweep, exact contact at zero
lag/sway, lag/sway violation reporting with first-failure
verification, camera side mirroring and lens scaling, framing
bound failures, digest determinism/sensitivity, unrelated
small-proxy reuse, rejection matrix, protocol wiring. Alpha
`ProxyRideB20` exercises the public JSON-RPC surface and measures
the bounded summary response size.

Limits, plainly: flat ground and constant acceleration only; no
steering, lean, terrain, rider rig, clothing, environment,
vehicles, lighting or rendering; contact proxies are authored
lag/sway models, not solved limbs (#414); height fraction is a
fronto-parallel measure, not silhouette coverage. Stage 1's
acceptance checkbox also requires recorded reference frames, task
cost and failures from an external-agent run before visual
complexity — this slice supplies the mechanics, digests and cost
model that run consumes; it does not by itself close the
checkbox, and no visual/artistic acceptance is claimed (L1–L3
evidence; L4+ remain open).
