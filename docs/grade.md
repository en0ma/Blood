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
colour, `warm_ratio` (mean red / mean blue). Agents declare a
value plan and warm/cool balance, then check it here instead of
eyeballing.

## Limits

Operators act on colour sets, not spatial masks (vignette, local
qualifiers belong with region tools). Luma is Rec.709 on linear
RGB, not a perceptual appearance model. No production-quality
claim: L6 visual review by a human remains the gate.
