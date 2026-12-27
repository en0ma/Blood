# Visual quality, regression and production benchmarking (M40, #279)

`quality.blood` owns reproducible validation infrastructure and
review records, continuous across scale (#169) and acceptance
(#172). It is a stateless descriptor slice: three read-only
protocol operations, no scene mutation, nothing auto-baselined
and no beauty judgement — measurements, thresholds and missing
evidence are named, and external agents/artists own creative
choices.

## quality.bind — versioned fixture manifest

Each fixture pins brief version, seed, engine build, renderer,
camera, resolution, frame count, tolerances, expected digest and
asset permissions (`owned|licensed|public_domain|permissioned`;
anything else rejects). Every fixture must store a raw `linear`
pass and a reviewable `preview` pass. The result returns a pinned
manifest digest, per-fixture summaries, six-domain coverage
(product, archviz, character, motion, simulation, broadcast)
with missing domains named, and the separation that governs the
whole slice:

- **Deterministic invariants** — `frame_set`, `id_mask`,
  `normal_direction`, `delivery_colour`, `asset_presence`,
  `stale_frame`. These never yield to taste.
- **Perceptual thresholds** — `luminance`, `numeric_pass`,
  `temporal_residual`, `flicker`, `uv_stretch`. These may be
  reviewed as a deliberate style change.
- **Independent art review** — blinded playback scores recorded
  in `quality.inspect`; they never override an invariant.

## quality.compare — frame artifact comparison

Baseline and candidate frame sets (`index`, `digest`,
`luminance`, optional `id_mask`, `normals`, `depth`,
`uv_stretch`, `color_space`, `transfer`, `assets`, `timestamp`)
are compared check by check. Each check reports status
(`pass|fail|reviewed`), measured value, threshold and failing
frame indices. The result also carries ID-mask mismatch counts,
missing asset names, a bounded diff summary (pixels over
tolerance, max delta, first failing frame/pixel, first-frame
diff mask, diff digest), baseline/candidate digests and an exact
reproduction command.

Fault injection proves the checks bite: `inject` applies any of
`incorrect_normals`, `missing_asset`, `uv_stretch`,
`stale_frame`, `flicker`, `color_mismatch` to a candidate copy
and records the check each must fail. A deliberate style change
(`style_change: {rationale, reviewer, approved}`) turns
perceptual failures into `reviewed` while deterministic
invariants still fail, and never replaces the baseline.

## quality.inspect — evidence, review, benchmark

The evidence report cannot pass on missing evidence: commit, CI
runs, clean-install replay, per-domain artifacts, at least one
blinded independent review and a complete dedicated benchmark
are all required, and every gap is listed in
`missing_evidence`. Schedule tiers are validated separately
(PR tier: native, protocol, fresh-process replay, image/motion;
scheduled tier: full sequence, interchange consumers, hardware
profile).

Baseline changes are never automatic: `auto: true`, a missing
rationale/reviewer, or an unchanged digest is `rejected`; a
reviewed change is `approved_for_review` and still does not
replace the baseline in this operation.

Blinded playback review aggregates composition, finish,
legibility, motion and brief-adherence scores with per-dimension
spread; disagreement counts stay separate from technical defect
counts. Benchmark warm/cold samples are reported as
distributions (count, min, median, mean, p95, max, stddev —
nearest-rank percentiles, so p95 is an observed sample). A
matched creative benchmark must pin hardware, agent model, time
and token budgets and brief, randomize tool order, blind
reviewers and predeclare rubrics; tools with unavailable
operations are marked unverified, and a speed claim is allowed
only for the faster tool at matched quality (within 0.02) and
matched success rate. Paired quality/success deltas and sample
stddev uncertainty are reported either way.

## Limits

Frame artifacts are bounded numeric passes supplied by the
caller, not decoded image files; the diff is a bounded mask and
digest, not a stored diff image. The manifest is a pinned
descriptor, not a persisted authored asset. Clean-install
replay, CI links, per-domain artifacts, blinded professional
review and dedicated-hardware benchmark results remain evidence
to publish for #279 acceptance — this slice verifies that
missing evidence cannot pass, it does not manufacture it. No
acceptance checkbox closes on this slice.
