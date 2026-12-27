# Agent productivity and creative iteration (M39, #278)

Five read-only descriptor operations (`productivity.blood`,
`m39-productivity/1`). The agent supplies assemblies, constraints
and candidate axes as data; the engine validates, compiles, solves,
estimates and reports. Nothing mutates the scene: compilation emits
the registry operations to run, placement solving happens in
descriptor space (the branch the agent commits once under a revision
guard), and candidate ratings stay external.

## assembly.compile

Declarative assemblies as data:

- **Parameters**: `{name, kind: number|bool|text, default, min, max,
  locked, depends_on}` — typed, ranged, lockable, dependency-checked
  (cycles reject with the cycle named).
- **Instances**: `{name, template: box|plane|spline|text|duplicate,
  tags, overrides, locked, depends_on}`. Overriding a locked
  parameter, or any override on a locked instance, rejects
  atomically — locked geometry is never overridden.
- **Selectors**: `{name, tags}` semantic tag queries; an instance
  matches when its tags are a superset of the selector's.

The result lists registry operations in dependency order with local
`$name` references, `depends_on_refs`, and each instance's resolved
parameters (defaults merged with overrides), plus a pre-execution
estimate: `allocations = 4·instances + 2·parameters + selectors`,
`affected_ids = instances + selector matches`,
`observation_bytes = 256·instances + 64·parameters + 128·operations`,
and a budget verdict against optional `max_allocations` /
`max_observation_bytes`. `executed` is always `false`; a digest pins
the assembly descriptor.

## placement.solve

Screen-space placement constraints: subject `height_fraction` and
center against a target fraction/center with a tolerance (0.01 = one
percentage point), hard `min_scale`/`max_scale`/`max_offset` bounds,
and background anchors that are preserved exactly. Solving is a
deterministic bounded iteration in descriptor space; the result
carries scale, offset, achieved height fraction, residuals (fraction
and percentage points), combined / scale-only / offset-only
alternatives, and the single `branch.commit` step under the current
revision guard.

Contradictory requirements — a locked subject that would have to
grow or move, a needed scale outside the hard bounds — return
`status: "infeasible"` with named conflicts and the closest
achievable residual. Requirements are never silently relaxed
(`requirements_relaxed: false`).

## iterate.summary

Revision-bound summaries and deltas: per-object
`added|changed|deleted|unchanged` counts and bytes between
`base_revision` and `current_revision`, selection by tags and change
state paginated with `next_offset`, `error_paths`, and the union of
`affected_constraints`. A head revision that no longer matches the
scene is flagged `stale`. The commit block names the single
`branch.commit` under the revision guard; retry and undo preserve
unrelated state.

## candidate.explore

Bounded creative exploration over 1–6 axes (lighting, framing,
material, …) with a deterministic seed: same seed, same candidate
set. Each candidate records lineage (`parent`, `seed`, enumeration
`index`, isolated `explore/<name>` branch), axis values, changed IDs
declared per axis, cost, and a matched low-cost 160×90 preview spec.
Protected decisions and `<=`/`>=`/`==` constraints reject impossible
candidates early, with reasons; the candidate count and cost ceiling
are hard budget bounds. The contact sheet carries frame annotations
and raw axis measurements with `rubric`/`rating` left `null` —
ratings and reasons stay external to engine defaults. `promote`
names one surviving candidate for a full `render.image`.

## assembly.merge

Three-way merge of parameter groups (`base`/`left`/`right`, each
`{group: {parameter: value}}`), optionally restricted to
`selected_groups`. Compatible edits combine (the lighting choice
from one branch, the framing choice from another); a parameter both
sides changed differently is a conflict — the preview keeps the base
value and both alternatives are preserved until explicitly
discarded. References pointing at parameters the merge dropped are
reported as stale, and declared dependencies missing from the merged
result are dependency conflicts. The result carries a preview digest
and single-commit readiness under the revision guard.

## Limits

Descriptors are not persisted authored assets; assemblies compile to
operations but do not execute them, placement solving is
descriptor-space (it does not move scene geometry or re-render), and
candidate previews are specifications, not rendered images. The
unseen-brief direct-vs-declarative comparison, blind preference
review, and dedicated-hardware timing in #278 remain open; no
acceptance checkbox is closed by this slice.
