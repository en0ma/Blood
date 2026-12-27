# Persistent creative intent and semantic scene roles (M41, #281)

Five read-only descriptor operations (`intent.blood`,
`m41-intent/1`) over a versioned brief asset, `blood-intent/1`.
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

## Limits

The asset is a descriptor: it is not yet persisted inside
`blood-project/1` authored documents (serialize/diff/preview are
the operations above; storage is the caller's project file),
derived indexes rebuild per call rather than on open, and
independent review plus dedicated-hardware timing remain open for
#281. No acceptance checkbox is closed by this slice.
