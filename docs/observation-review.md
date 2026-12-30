# Observation review queue (`blood-observation-review/1`)

General granular review primitives — the studio dailies loop for
agents. No presets, no beauty score: evidence surfaces cheaply so an
agent (or human) judges.

## Operations

| Operation | What it does |
|---|---|
| `observe.review` | Turntable views (1..12) around the camera target, tiled as a contact sheet PNG (colour, or `greyscale: true` for a value check). Per view: mean/p10/p50/p90 luma, contrast, clipped dark/bright fractions, coverage, 8-bin histogram, diff vs view 0 (mean/changed/worst 4×4 region). Auto error queue ranks clipped/low-contrast/low-coverage defects. `include_image: false` returns token-cheap metadata only. |
| `observe.queue` | Rank agent-supplied defects `{code, severity, area_fraction, frame, x, y}` by severity × √area, truncation reported, `best_frame` = least total weight. |

Native API (`observation_review.blood`): `review_value_stats`,
`review_greyscale`, `review_contact_sheet`, `review_turntable`,
`review_diff` (version/reference diff with worst region),
`review_error_queue`.

## Why

Research: quality comes from many review-gated iterations against
reference, and agents miss small errors in single frames. A contact
sheet + greyscale value check + prioritised defect queue recreates
dailies in one bounded call instead of N full previews.

## Limits

Value stats use display-transformed luma; diffs are per-pixel (no
perceptual metric); auto defects are thresholds the agent can
override by supplying its own queue. Visual acceptance remains a
human judgement.
