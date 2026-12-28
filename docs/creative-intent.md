# Persistent creative intent and semantic scene roles (M41, #281)

Descriptor operations (`intent.blood`, `m41-intent/1`) over a
versioned brief asset, `blood-intent/1`, plus the live semantic
world (`intent2.blood`, `b02-semantic-world/1`, #281 B02/B03):
`intent.store` pins the normalized asset as authored scene state
persisted in `blood-project/1`, and `intent.navigate` /
`intent.resolve` read that stored index without the caller
resending the asset. `intent.inspect` and `scene.query` also fall
back to the stored asset when `asset` is omitted.
The external agent owns interpretation: descriptive goals
(`brief.goal`, mood) stay separate from executable constraints
(locked decisions, permitted deviations), reference documents are
data only (digests pinned, never fetched or executed), and the
engine never scores taste. An empty asset is the intent layer of an
older project.

## The asset

```json
{
  "format": "blood-intent/1", "name": "cola-commercial", "revision": 3,
  "brief": {"goal": "...", "audience": "...", "mood": ["bright"],
            "palette": [{"name": "cola-red", "value": "#c8102e"}],
            "references": [{"id": "board", "digest": "sha256:...",
                            "required": true}]},
  "scopes": [{"id": "film", "kind": "project"},
             {"id": "shot1", "kind": "shot", "parent": "film"}],
  "entities": [{"id": "can", "name": "Can", "scope": "shot1",
                "scene_id": 0}],
  "decisions": [{"id": "d-label", "scope": "film", "topic": "label",
                 "value": "front, unobstructed", "author": "director",
                 "rationale": "brand requirement", "priority": 95,
                 "locked": true, "permitted_deviation": 0,
                 "supersedes": "", "references": ["sha256:..."]}],
  "roles": [{"entity": "can", "role": "hero"}],
  "relationships": [{"from": "label", "to": "can",
                     "kind": "belongs_to", "required": true}],
  "overrides": [{"decision": "d-label", "scope": "shot1",
                 "rationale": "...", "author": "director"}],
  "deviations": []
}
```

Scopes nest `project < sequence < shot < entity`; only a project
scope may be parentless. Entities carry stable IDs (rename-safe)
plus an optional scene object ID. A decision is advisory unless
`locked`; locked decisions require author and rationale.
`supersedes` chains must exist and never cycle.

## intent.bind

Validates and normalizes (canonical ordering everywhere), returns
the normalized asset, an FNV-1a digest pinning it, an index
(counts, roles, relationship kinds, topics, locked decisions) and
unresolved optional references. Dangling *required* references —
required brief references without digests, required relationships
to missing entities — reject atomically; optional unresolved
references are reported, never dropped.

## intent.inspect

Compact context for a scope (or entity): goal/audience/mood/
palette, the scope chain, and effective decisions in priority
order. Inheritance resolves deterministically: per topic the
deepest scope wins, ties break by priority, then revision, then
ID; superseded decisions never win. A locked inherited decision
holds against a differing local preference — protection beats
priority — unless an explicit scoped override with rationale
exists; the conflict is reported with both decision IDs. Decision
history (supersedes chains) and unresolved references ride along,
so a second agent in a fresh process can reconstruct a
commercial's priorities from the project alone.

## scene.query

Semantic index query: entities by role(s) (`match: all|any`, at
most 64 roles), scope, typed relationship (`kind`/`from`/`to` —
`supports`, `belongs_to`, `frames`, `lights`, …) or stable ID, each
returned with its roles and relationships, plus index counts.
Results are bounded and paginated (#115/#278): `limit` 1..512
(default 128) and `offset` page through the canonical normalized
order; `matched_count` is the total, `returned_count` the page,
`truncated`/`next_offset` continue the walk, and pages tile the
match set exactly. Out-of-range bounds reject rather than clamp.
Index name lists cap at 256 entries (`index_list_cap`) and
unresolved references page at the same limit, with exact
`unresolved_count`/`unresolved_truncated` alongside.

## intent.edit

Guarded edit preview; nothing is stored or mutated. Edits:
`rename_entity` (stable ID and all links preserved),
`delete_entity` (orphaned role/relationship links surfaced;
orphaning a required relationship conflicts unless
`acknowledge_orphans`), `set_decision` (changing a locked decision
needs `override_rationale`, recorded as a scoped override),
`deviate` (within `permitted_deviation`, or `approved_by` for an
approved deviation), `add_role` / `remove_role`. A stale
`asset_revision` rejects. Any conflict returns every conflicting
ID with no revised asset — never a partial application. A clean
edit returns the revised asset at `revision + 1` to commit through
the authored project (`blood-project/1`); undo restores the prior
asset revision, unrelated state untouched.

## intent.diff

Base vs current: decisions added/removed/changed, protected
(locked) decisions touched named separately, per-entity role
changes, digests and revisions — the preview evidence candidate
exploration (#278) consumes.

## intent.store / intent.navigate / intent.resolve

`intent.store` (mutating, revision-guarded) validates and
normalizes the asset, pins it on the scene by digest and persists
it in `blood-project/1` under `scene.intent` (omitted when empty,
so intent-free documents stay byte-identical; older documents open
with an empty intent layer). Staged open revalidates and
renormalizes the asset and requires the stored digest to match.
`expected_digest` guards replacement: a stale digest rejects
without mutation.

`intent.navigate` walks world -> region (scope) -> entity ->
component (the entity's relationships): child regions with member
counts, entities in scope (descendants included) with roles and
scene status (`live` / `deleted` / `missing` / `unbound`, so stale
semantic links surface instead of silently resolving), scope
chain and index counts. `intent.resolve` ranks candidates by exact
id (100), name (90), role (80), prefix (60) and substring (40);
equal top scores report `ambiguous` instead of guessing. Both are
bounded: `limit` 1..256 (default 32), `offset` paging over the
canonical order, and `max_bytes` 512..65536 (default 4096) — the
page trims to the serialized budget with `truncated: true`, exact
`matched_count`, and measured `response_bytes`. Out-of-range
bounds reject rather than clamp.

## Limits

The stored index is rebuilt from the normalized asset per call
(bounded by the asset caps); there is no cross-session delta feed
yet (#397), region navigation is scope-based rather than spatial
(#399), and independent review plus dedicated-hardware timing
remain open for #281. No acceptance checkbox is closed by this
slice.



