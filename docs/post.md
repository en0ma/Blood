# Post stack + reference compare (`blood-post/1`)

General granular finish operators, composed by the agent in
declared order — no "cinematic" preset.

## `post.apply`
Frame colours row-major (`width*height <= 262144`) plus a node
chain (max 32): `bloom` (threshold/radius/strength),
`vignette`, deterministic seeded `grain`, `sharpen`,
`dof` (amount = focus depth metres, threshold = blur scale,
per-pixel `depths` required), `motion_blur` (per-pixel
`velocities` required). Amount 0 is exact identity. Returns
colours, mean luma before/after, clipped fraction.

## `post.compare`
Candidate vs reference frame, same dimensions: mean luma,
warm_delta (mean R-B), saturation, contrast span, detail
gradient, clipping for both; mean abs diff; worst 4x4 region;
severity-ranked defect queue (`too_cool`, `too_dark`,
`desaturated`, `flat_contrast`, `low_detail`, `clipping`, …)
each with measured vs reference and a repair hint naming the
fixing tool (e.g. `grade.solve_warmth`). No beauty score —
differences are reported, the agent decides. Identical frames
yield zero defects. This is the reference-lock loop: render,
compare, repair the queue, re-render.
