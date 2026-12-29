# Temporal exception inspection (B09, #401)

`animate.exceptions` inspects an animation interval and returns
only the exceptions, so an external agent does not have to pull
every frame into context to find the three frames that are
wrong. It is the temporal counterpart of the bounded spatial
observations in the B-track: the world (here, the evaluated
animation) stays inside Blood; the agent receives intervals,
peak errors, affected IDs and review frames.

## What it measures

The animation is evaluated on a staged clone at each sampled
frame; the live scene is never mutated and its revision does
not move. Each inspected object contributes its evaluated
world AABB and centre per sampled frame. Native code in
`temporal_exceptions.blood` then measures:

- **contact_drift** — inside a declared contact interval
  (`contacts: [{object, anchor, offset, start_frame,
  end_frame}]`) the contact point `centre + offset` is expected
  to stay at `anchor`. Drift beyond `drift_tolerance_m` is
  reported. Movement outside a declared interval is intentional
  by declaration and is never reported as drift; that is how a
  planted foot sliding is distinguished from a foot lifting.
- **penetration** — pairwise evaluated-AABB overlap depth
  (smallest axis overlap) beyond `penetration_tolerance_m`,
  with both object IDs.
- **ground_penetration** — bounds below `ground_y`, depth
  measured from the plane.
- **clipping** — bounds excursion outside a declared
  `container` box, beyond `clipping_tolerance_m`.
- **discontinuity** — centre step beyond
  `max_step_m_per_frame` (scaled by the sampled frame gap) or
  velocity change beyond `max_velocity_change_m`. Both default
  to 0 = disabled, because a legitimate cut or teleport is an
  authoring choice the caller must opt into policing.

Adjacent sampled violations of the same kind and entities merge
into one interval with `start_frame`, `end_frame`,
`peak_frame`, `peak_time_seconds`, `peak_error_m` (the measured
quantity in metres, not the excess over tolerance),
`violating_samples` and `exhaustive_span`. Intervals are
returned earliest-first. `review_frames` gives, per interval,
the peak frame/time and a world-space crop region (peak bounds
expanded 10% + 1 cm) an agent can render or pick through; no
pixels are returned. `review_tiles` expands that to the peak
frame plus its immediate neighbours (clipped to the scanned
range), each tagged `before`/`peak`/`after`; a tile inside a
sampled gap is `observed: false` with null crops, so an
unobserved neighbour is never presented as clean evidence.
This is the review-tile evidence #495 asks for; rendering the
tiles through `observe.preview` (#398) is the caller's step.

## Timebase, sampling and missed coverage

Frames are addressed under a rational timebase
(`fps_num`/`fps_den`, default 24/1); frame time is computed
from the frame index (`frame * fps_den / fps_num`), never
accumulated, so access order cannot drift. `order` may be
`forward`, `reverse` or `stride` (evens then odds); all three
produce the identical report and digest, which is how
out-of-order scrubbing is verified against sequential playback.

`stride > 1` samples every Nth frame. Unsampled frames are
**unknown**, and the result says so numerically:
`coverage.{total_frames, sampled_frames, missed_frames,
unknown_gap_runs, coverage_ratio, exhaustive}`. A one-frame
failure inside a gap produces no interval, and the coverage
block is the evidence that its absence proves nothing. An
interval spanning sampled frames with unknown frames between
them has `exhaustive_span: false`.

Budgets bound the response and the work, never the truth:
`max_intervals` (default 64) truncates the returned list with
`truncated: true` and the full `total_intervals`;
`max_samples` (default 20000) rejects a scan whose
sampled-frames × objects would exceed it, naming the numbers,
instead of silently sampling less.

## Changed intervals after an edit

Pass the previous scan's `intervals` as `baseline` and the
result contains only `changes`: `added`, `removed` and
`changed` (peak moved, with `peak_delta_m`) intervals matched
by kind, entities and span. Unchanged exceptions are not
resent. The `digest` (`fnv1a64:…`, quantized to 1e-9 m over
the full interval set plus coverage) identifies a scan for
fresh-process replay comparison: the same project scanned in a
new process, or in reverse order, must produce the same
digest.

## Evidence

Native tests (`temporal_exceptions_tests.blood`, 15 tests)
inject a one-frame ground dip and a sustained contact slide
with hand-computed peaks (drift 0.4 m over frames 1–4, ground
depth 0.3 m at frame 10 only, penetration frames 13–23 peaking
at 1.0 m), verify the exhaustive scan against an independent
brute-force oracle (`temporal_oracle_intervals`), sampled-gap
honesty (the dip seen at even stride, missed-but-unknown at
odd stride), out-of-order replay identity, clipping excursion,
velocity-kink detection, intentional-movement distinction,
changed-interval diffing after an edit, budget truncation,
rational timebase exactness and the rejection matrix. The
alpha suite (`TemporalExceptionsB09`) drives the same shape
through the public protocol: sustained slide + one-frame dip,
reverse-order digest equality, stride coverage, baseline
changed-only, fresh-process replay and discovery at 322
operations.

## Limitations

- Penetration and clipping use evaluated world AABBs:
  conservative for rotated geometry (may report overlap where
  exact surfaces clear), exact for axis-aligned bounds. An
  interval is a measured review prompt, not a contact proof.
- Drift is centre-based with a declared offset; per-vertex or
  skin-contact drift can build on the surface regions in #400
  (landed) but is not yet a temporal subject.
- Only object bounds are inspected; rig joints, cloth vertices
  and particle systems are not yet temporal subjects.
- Review crops are world-space regions, not rendered pixels;
  render them through `observe.preview` (#398, landed).
- No independent visual/playback review yet; that remains open
  for #401 acceptance, as does comparison against the #403
  baseline task costs.
