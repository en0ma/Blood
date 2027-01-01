# Pose and motion reference comparison (`blood-pose-compare/1`, #527)

`pose.compare` (read-only) compares evaluated candidate landmark
samples and beat events against an annotated pose sheet or motion
clip bound by the caller to a named rig and declared timebase
(`fps`). It is a general granular tool: any rig, any landmarks,
any beats — no walk/run/pedal presets.

## What it separates

- **Timing from shape.** Event offsets (`cand_frame - ref_frame`)
  are reported as late/early/missing beats with mean and max
  offset; landmark residuals are pixels in the reference camera.
  A late foot plant classifies `timing_error` with zero shape
  residual, never averaged into a pose score.
- **Contact slip from shape error.** Samples flagged `contact`
  over tolerance form `contact_slip` exception intervals;
  other over-tolerance samples form `shape_error` intervals.
  Intervals are contiguous runs with start/end and peak frame.
- **Arc/follow-through.** Per-landmark velocity difference
  against the previous matched sample; jumps over twice the
  tolerance raise `arc_error`.
- **Intentional holds pass.** `held` samples matching the
  reference count as `held_pass`; stillness is not a defect.
  Exaggeration is whatever the declared reference says.
- **Uncertainty is explicit.** `uncertain` correspondences are
  counted and excluded from residuals; missing candidate
  samples are `gap_unknown`, never treated as zero error.

Classification: `within_tolerance`, `timing_error`,
`shape_error`, `timing_and_shape`, or `needs_more_evidence`
(no matched samples). Defects are severity-ranked and bounded
by `max_defects` with truncation reported. No metric depth is
inferred from an uncalibrated clip, and there is no beauty
score — weight, rhythm and personality stay with independent
visual assessment.

## Limits (L1–L3)

Caller supplies projected landmarks/events; automatic landmark
detection, silhouette-mask comparison, rendered crops tied to
snapshots, retime/replay-after-reopen proof and side-by-side
playback remain open, as do L6/L7 evidence.
