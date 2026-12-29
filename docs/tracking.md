# Cinematic subject tracking (B19, #420)

Status: first implementation. A tracking shot is solved as a
constraint problem against a moving subject and measured frame by
frame; conflicts are reported, never silently relaxed. No
acceptance checkbox closes on this slice: independent visual
review of side/close/overhead shots and dedicated-hardware
timing remain open.

## Model (`tracking.blood`, native)

- Shot kinds: `side` (lateral track; default 4 m distance, 50 mm
  lens, documented 36×24 mm full-frame gate, 1920×1080),
  `close` (shorter distance, same solver), `overhead`
  (heading-up above the subject).
- Authored constraints: side (±1), distance, height offset,
  focal/sensor, frame size, desired subject frame position
  (`frame_u`/`frame_v`), aperture, velocity and acceleration
  limits, minimum obstacle clearance, horizon roll, maximum
  framing error.
- Subject: 2..4096 timed samples (meters, seconds, strictly
  increasing time). Heading is horizontal direction of travel;
  stationary subjects keep a deterministic +X heading.
- Obstacles: up to 256 moving spheres with an active window.
  Occlusion is measured on the eye→subject segment; occlusion
  inside a `planned` window (a deliberate passing vehicle) is
  reported as planned, any other occlusion is a failing
  interval (an unexpected obstruction).
- Measurement per frame: eye/target, focus distance (pulled to
  the subject), subject pixel position through the physical
  camera, framing error in pixels, in-frame, horizon roll,
  camera velocity/acceleration, obstacle clearance,
  occlusion/planned flags, and one-frame focus-lag blur circle.
- Velocity/acceleration limiting is forward-only and honest: if
  limits keep the camera from holding framing, the framing error
  and a `framing` failing interval show it. Limits themselves
  are never violated.
- Diagnostics are compact failing intervals per code
  (`framing`, `velocity`, `acceleration`, `clearance`,
  `occlusion`, `out_of_frame`) with start/end, frame count and
  peak — summary by default, per-frame rows on request.
- Deterministic digest over quantized eye/target path plus a
  subject-motion digest: replay verifies bit-for-bit.
- Takes: a take set remembers the previous selection, so
  selection is reversible (`select`/`undo_select`).
- Revision: opposite side lowered by 0.30 m re-solves the
  camera while the subject digest is provably unchanged.

## Protocol

- `tracking.plan` (read-only): `{shot?, subject?, obstacles?,
  include_frames?}` → summary, intervals, digests; frames only
  when requested (bounded responses).
- `tracking.revise` (read-only): same inputs; returns the
  opposite-side lowered plan plus `previous_digest`,
  `subject_preserved` and `height_delta_m`.

## Gaps

- Obstacles are spheres; no scene-geometry occlusion yet
  (compose with #114 witnesses / #398 picking).
- Focus is pulled exactly to the subject; lag blur is evidence,
  not a focus-motor model.
- No collision avoidance steering — clearance conflicts are
  measured and reported for the agent to resolve.
- Independent visual review (L6) and timing remain open.


