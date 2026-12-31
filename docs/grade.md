# Comp/grade operators (`blood-grade/1`)

General granular grading for agents: no "cinematic" preset, no
domain pack. The agent authors a node chain; Blood applies it
exactly, in declared order, unclamped, and reports what clipping
cost. This mirrors studio practice — a colourist's node tree of
small reversible operators, checked against a declared look.

## `grade.apply`

`colors` (1..4096 linear RGB) plus `nodes` (max 64), each
`{kind, amount?, pivot?, color?}`:

| kind | amount | effect |
|---|---|---|
| `exposure` | stops −16..16 | multiply by 2^amount |
| `contrast` | factor >0..8, `pivot` default 0.18 | scale around pivot |
| `saturation` | factor 0..8 | scale distance from luma |
| `temperature` | −4..4 | warm/cool channel multipliers |
| `tint` | −4..4 | green/magenta multipliers |
| `lift` | −1..1 | raise shadows, highlights stay |
| `gamma` | >0.05..8 | power 1/amount |
| `gain` | >0..16 | multiply |
| `fade` | −1..1 toward `pivot` grey | film fade |
| `channel_gain` | `color` multipliers | per-channel gain |
| `channel_offset` | `color` offsets | per-channel offset |

Returns graded `colors`, `inverse_nodes` (the exact undo chain),
`reversible`, `clipped_fraction`, `max_overshoot`, and mean luma
before/after. Reversibility is honest: clipping against [0,1],
full desaturation, fade to 1, or lift (no closed-form inverse)
set `reversible=false` instead of pretending.

## `grade.atmosphere`

Depth blend toward a declared fog colour:
`out = fog + (colour − fog) · exp(−density · depth)`.
Returns blended and exact inverse colours, per-colour
`transmittance`, `min_transmittance`, and `reversible=false`
when fog is opaque (transmittance ≤ 1e-6) and originals are
unrecoverable.

## `grade.inspect`

Measurement only: luma mean and p10/p50/p90, `contrast_span`
(p90−p10), mean saturation, low/high clipping fractions, mean
colour, `warm_ratio` (mean red / mean blue) and `warm_delta`
(mean red − mean blue, signed: negative is a cool frame).
Agents declare a value plan and warm/cool balance, then check
it here instead of eyeballing. `render.image` also reports
`display_warm_delta` / `display_warm_ratio` from
`display_mean_rgb`, so a rendered frame's warmth is measured
without decoding the PNG.

## `grade.solve_warmth` — bible closure

Measure → solve → apply → re-measure, instead of nudging
temperature by eye. Given measured `colors` and a declared
`target_warm_delta`, Blood bisects the exact temperature
amount against final post-exposure warmth and solves exposure
stops jointly to attain `target_mean_luma` (omit to preserve
measured luma). Returns graded colours, `nodes` +
`inverse_nodes`, before/after `warm_delta` / `warm_ratio` /
mean luma, residuals, and `feasible`. Bounds
(`max_temperature`, `max_exposure_stops`) clamp honestly:
unreachable targets report `feasible=false` with the true
residual, never a silently relaxed bible. This is the repair
for a golden-hour frame that measured cool (warm_delta
negative): declare the warm target, apply the returned nodes.

## Limits

Operators act on colour sets, not spatial masks (vignette, local
qualifiers belong with region tools). Luma is Rec.709 on linear
RGB, not a perceptual appearance model. No production-quality
claim: L6 visual review by a human remains the gate.
