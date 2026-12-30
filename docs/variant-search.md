# Variant search (`blood-variant-search/1`)

General granular tools for the iterate-and-select loop studios
run with contact sheets, A/B takes and dailies. The agent
declares axes, criteria, directions, thresholds and
preferences; Blood owns the search arithmetic. There is no
preset, no domain pack and no invented beauty score: a
weighted score exists only when the agent supplies weights.

## Operations (all read-only)

- `variant.generate` — seeded samples over declared axes.
  `method` 0 Latin hypercube (every stratum hit once per
  axis), 1 uniform random, 2 grid (`count` levels per axis,
  total ≤ 512). Returns `values`, per-axis ranges, normalised
  coverage (`min_pair_distance`, `mean_pair_distance`) and a
  replay `digest`. Same seed + axes + count replays exactly,
  so a chosen variant is reproducible in any later session.
- `variant.rank` — Pareto-rank measured criteria vectors
  (from `measure.*`, `realism.inspect`, render feedback, …).
  `directions` is +1 maximise / −1 minimise per criterion.
  Optional `thresholds` are hard bounds in the declared
  direction; `violation` is the summed shortfall normalised
  by each criterion's observed range and infeasible variants
  rank last. Returns Pareto `fronts`, `dominates` /
  `dominated_by` counts, `crowding` (diversity within a
  front), `feasible`, `order`, `front_count`, `pareto_count`.
  Optional `weights` opt into `weighted_score` over min-max
  normalised criteria; without weights it stays zero.
- `variant.tournament` — A/B preferences
  `[[winner, loser, weight?], …]` fitted to Bradley–Terry
  `rating`s with a weak prior (undefeated/winless stay
  finite), plus `wins`, `losses`, `win_rate`, `order`, and
  `cycles`: directed 3-cycles in the win graph. Preference
  inconsistency is surfaced, not averaged away.
- `variant.lineage` — breed seeded children from two parents:
  uniform crossover (`crossover_rate` = probability a gene
  comes from parent B) plus bounded mutation
  (`mutation_scale` as a fraction of axis span), clamped to
  the declared axes. Returns `values`, per-gene `sources`
  (0 = parent A, 1 = parent B), `mutated` flags and `digest`.

Bounds: 1–512 variants, 1–16 axes/criteria, ≤ 8192
tournament pairs. Invalid input rejects; nothing is silently
clamped except lineage mutation into the declared axes
(recorded via `mutated`).

## Typical loop

1. `variant.generate` over the axes that matter (key angle,
   fill stops, saturation cap, detail density…).
2. Build/render each variant at proxy fidelity, measure with
   the measure/realism/render tools.
3. `variant.rank` the measured criteria; inspect the Pareto
   front instead of collapsing tradeoffs into one number.
4. `variant.tournament` on human/agent A/B picks.
5. `variant.lineage` the winners into the next generation;
   digests and sources keep the family tree replayable.

Native module: `variant_search.blood`
(`variant_generate`, `variant_rank`, `variant_tournament`,
`variant_lineage`), tests in `variant_search_tests.blood`,
alpha class `VariantSearchT5`.
