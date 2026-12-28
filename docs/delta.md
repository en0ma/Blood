# B13 bounded queries, live deltas, reference transport (#397)

Change tracking lives in the engine. Before this slice the only
change summary (`iterate.summary`) consumed a change list the caller
had to build itself, and answering "what changed?" or "what is
hidden?" meant re-reading the whole scene (`scene.describe`) or the
whole registry (`protocol.discover`, 303,770 of the 366,319 bytes in
the #403 baseline).

## Operations

- `delta.pin` (session, mutates) — record one compact digest record
  per entity, bound to scene slot, branch, project generation and
  revision. Returns the base handle, a `blood-ref/1:delta-base/…`
  reference, an aggregate overview (live/deleted/hidden counts,
  face/vertex totals, bounds union), estimated pinned bytes, TTL in
  session operations (default 1024, max 65536), and any evicted or
  expired-pruned base handles. At most 8 bases are pinned; the oldest
  is evicted and reported.
- `delta.read` (session, read) — diff the live scene against a pinned
  base. Entries are classified `added` / `changed` / `deleted` with
  the exact `changed_fields`; counts (including `unchanged`) are
  always complete even when `kinds` narrows the entries. Field
  selection (`parent|visible|deleted|material|counts|origin|bounds|
  digest|geometry`) names its `omitted_fields`. Pages are bounded by
  `limit` (1..512) and a serialized-byte `max_bytes` budget
  (512..262144); `response_bytes` is the exact encoded result length
  and never exceeds the budget. A budget too small for the envelope
  plus one entry rejects with `-32016` naming the minimum, never a
  silently truncated page.
- `delta.release` / `delta.list` — release a base; list pinned bases
  with scene/branch/generation/base revision, entity count, estimated
  bytes, age and TTL.
- `query.entities` (stateless read) — bounded field-selected entity
  query with `state` (live/deleted/hidden/all), `parent` and
  `material` filters, aggregate counts and bounds union, the same
  cursor paging and byte budget.

Branch routing follows `stream.open`: an explicit `branch` parameter
(or the checked-out branch) selects the target, and a base pinned on
one branch never reads against another.

## Cursors, expiry, references

Cursors are snapshot-bound: `d1.<handle>.<base_revision>.
<head_revision>.<offset>.<fields_key>.<kinds_key>` for deltas,
`q1.<revision>.<object_count>.<offset>.<fields_key>` for queries.
Reusing a cursor after the head revision moved, with a different
field/kind selection, or against another base rejects — `-32015`
(delta base expired) with structured recovery (`repin_delta_base`),
or invalid-params for a selection mismatch. Bases also expire by TTL,
on project generation change (save/reopen), on release and on
eviction; every expiry is the same explicit `-32015`, never a wrong
delta.

Raw geometry never travels. Every entry carries
`ref: blood-ref/1:object/<id>@<revision>`; the `geometry` field
returns `geometry_ref: blood-ref/1:geometry/<id>@<revision>` plus
face/vertex counts only.

Token estimates are reported only for a named tokenizer. No tokenizer
is bundled, so `token_estimate` is `null` and naming a tokenizer
rejects instead of inventing a number; serialized bytes are the
measured unit. Computation is bounded separately from bytes: scans
stop at 65,536 entities and report `scan_truncated` with a warning.

## Evidence

- Native matrix: `delta_tests.blood` — pin/read classification,
  move/edit/delete/undo-rollback, TTL/release/eviction/unknown expiry,
  cross-branch/cross-scene rejection, deterministic cursor paging and
  cross-revision/field cursor rejection, byte-budget truncation and
  budget-too-small, field selection/omissions, reference-only
  geometry, tokenizer honesty, aggregation, incremental-vs-full-rescan
  equivalence, registry/stateless rejection, determinism, and a
  native 10,000-object proof (pin overview and one-change delta each
  under 2,000 bytes, inside a 4,096-byte budget).
- Public-interface measurement: `tools/delta_benchmark.py` builds a
  1,000-object scene through batched creates, pins, edits four
  objects, and reports exact wire bytes for pin/delta/overview versus
  `scene.describe` and `protocol.discover`, against the #403 baseline
  of 366,319 bytes. Alpha coverage: `DeltaB13` in
  `tools/test_agent_alpha.py`.
- Smoke: `delta_smoke` wired into the app (exit 228).

## Limitations (published, not hidden)

- Protocol-level 10k measurement is not run: creates cap at 256 per
  batch, so the 10k proof is native and the wire measurement is 1k.
- No tokenizer: the 250–500 token overview and 50–300 token delta
  targets are assessed via bytes only until a named tokenizer ships.
- Delta records cover entity identity/placement/counts/material/
  visibility/parent/bounds. Material-graph, rig, animation-track and
  other asset-internal changes surface only through revision movement,
  not per-field delta entries yet.
- Bases are session state: they do not persist into `blood-project/1`
  and do not survive save/reopen (generation change expires them).
- Discovery schemas still dominate task cost until #115 progressive
  discovery lands; this slice bounds scene-state reads, not tool
  schemas.
- Independent/human visual review and dedicated-hardware p95 remain
  open; no acceptance checkbox is closed by this slice.
