# Coordinated character and object interactions (A21, #414)

Independent moving rigs and props are coordinated through authored,
timed **contact locks**. A lock binds an effector (`foot_l`, `foot_r`,
`hand_l`, `hand_r`, `pelvis`, `torso`) to a moving anchor (`pedal_l`,
`pedal_r`, `grip_l`, `grip_r`, `seat`, `prop`, `ground_l`, `ground_r`,
`lap`) over a time window, with:

- **priority** — higher wins an effector; losing locks are counted as
  suppressed in the report, never silently merged;
- **stiffness** — `1` is a hard lock, lower values are a compliant
  spring toward the natural pose and the resulting drift is measured;
- **offset** — an authored displacement from the anchor.

Lock boundaries inside a shot ramp over 0.15 s, so releases and
re-locks do not teleport the effector.

## Solving together

Per frame the pelvis rides its seat/chair/gait root, the torso leans
from the pelvis, and each limb is a two-bone IK chain (knees pole
forward, elbows back/down) whose segment lengths are preserved
exactly — the report carries `segment_error_m` as evidence. Reach
failures clamp the target along the reach direction and report the
residual; a limb is never stretched to hide a failure.

Frame evaluation is a pure function of (spec, locks, index), so
playback, scrubbing out of order, and a reopened shot (spec+locks
encode to a flat authored record and decode exactly) reproduce the
same digest.

## Scenarios

| Scenario | What it measures |
|---|---|
| `ride_flat` | Proxy rider on crank and handlebars: pedal slip, grip drift |
| `ride_turn` | Lean `atan(v²/gR)`, steering-yawed grips, contacts through the roll |
| `ride_bump` | Terrain lift/pitch, compliant pelvis, garment hem lag |
| `seated_reach` | Second interaction: planted feet, lap lock → release → prop lock, torso lean into the reach |
| `walk_run` | Walk-to-run acceleration: planted vs intentional flight feet, coat clearance/response (Pilot #495 diagnostic) |

Every frame measures pedal slip, grip drift, reach residual, joint
limit violation (knee/elbow/hip flexion ceilings), capsule
penetration (thigh vs seat tube, shin vs crank, torso vs bar), lean,
and garment response/clearance. Conflicts return as compact failing
intervals against tolerances declared in the spec before comparison.

## Protocol

- `interaction.solve` — scenario/body/mechanism presets, frames, fps,
  speed ramp, turn radius, bump, authored `locks`, `include_frames`.
- `interaction.revise` — swap rider proportions and/or bicycle
  (`swap_body`, `swap_mechanism`) and verify the same locks remap onto
  the new anchors: before/after digests, slip, grip drift, reach
  failures, segment error.
- `interaction.gait` — walk-to-run contact diagnostic with planted /
  flight frame counts and coat clearance.

All three are read-only.

## Honest limits

Capsule penetration is approximate, garment response is a lagged hem
point rather than cloth simulation, hands and feet are points rather
than articulated digits, and the torso is a single lean segment.
Independent visual review on an unfamiliar brief (L6) and
dedicated-hardware timing remain open; no acceptance checkbox is
closed by this slice.
