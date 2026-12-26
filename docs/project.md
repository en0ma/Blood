# Authored project document (Gate A, issue #116)

`project.save` / `project.inspect` / `project.open` persist the
**authored** scene as a versioned `blood-project/1` document. This is
the durable edit loop: an agent builds a shot, saves, exits, reopens
in a fresh process, and keeps editing the same recipes with the same
stable IDs. Evaluated interchange (`io.export`) stays separate and
lossy by design; save/open naming is reserved for this lossless
authored format.

## What round-trips

- Source meshes (vertices/faces), hierarchy, visibility, delete
  tombstones (IDs stay retired after reopen), local
  transforms, linked-instance sources, per-face materials, corner UVs
  (authored and base), modifier stacks with fields/modes, subdivision
  level, smooth shading, selections.
- Material parameters and shade graphs, including procedural nodes and
  image texels (each image carries a digest, also listed in the
  manifest asset table).
- Lights and environment.
- Cloner recipes (distribution, effectors, seed) with their instance
  object IDs and stored time; instances re-evaluate on open reusing
  those IDs.
- Animation assets: bindings, layer stacks, curves with tangents and
  extrapolation, captured base values.
- Splines, generator recipes and links, compositions.
- Document settings: camera record, rational timebase, units
  (`meters`), axes (`right_handed_y_up`), source revision, next-ID
  counters.

Derived state is rebuilt on open, never stored: acceleration caches,
compiled graph order, subdivision output, generator/composition
packets, cloner placement, evaluation stamps.

## Envelope and integrity

The document is canonical JSON: a manifest (`project_id`, FNV-1a
`digest` over the payload) plus the payload (format, version,
`min_reader`, settings, counters, asset table, typed records with
`type`/`schema`/`id`). IDs must be sequential per record kind;
duplicate/gap IDs, missing references, parent/source cycles by
construction, invalid graphs and non-finite numbers reject. Documents
are bounded at 1 MiB in this version.

- **Corruption** — digest mismatch rejects before decode.
- **Future versions** — `version` or `min_reader` above the reader
  rejects explicitly; nothing is guessed.
- **Migration** — version 0 bare-payload documents (no manifest,
  digest, timebase or camera) migrate on open with defaults filled.
- **Unsupported authored records** — rigs, physics worlds,
  cloth/soft-body/particle assets, transmission/pattern/map/binding
  records and displacement are not yet persisted; save fails naming
  the record instead of silently dropping it.

## Staged open and undo

Open decodes and evaluates into a fresh staging scene first; only a
fully valid document replaces the live scene, under the caller's
`expected_revision`. Any failure leaves the live scene bit-identical,
revision included. The reopened scene keeps every ID, receives a
fresh monotonic revision above both the live and source revisions,
and a new checkpoint generation, so stale writes and receipts from
before the open cannot target it.

`scene.undo`/`scene.redo` (agent-session level) restore the scene
from before the last mutating operation — including an edit made
after reopening — under a fresh monotonic revision. Each successful
open also advances the session project generation, so preview
branches created before the open conflict fail-closed instead of
committing onto the reopened project (see `docs/agent-protocol.md`).

## Evidence

`authored_project_tests.blood` (10 tests): turntable round-trip with
stable IDs and out-of-order animation sampling, edit-after-reopen +
session undo, corrupt/future/stale/truncated atomic rejection, v0
migration, unsupported-record save failure, save determinism,
protocol end-to-end, empty scene, generator/spline/composition/
modifier/subdivision round-trip, missing-reference and duplicate-ID
rejection. `examples/turntable.jsonl` builds the Gate A fixture
through protocol ops only and saves it; `tools/test_agent_alpha.py`
reopens that document in a fresh engine process, edits, and undoes.
`tools/gate_a_turntable.py` extends this to the full Gate A loop
(branch preview, defect detect/repair, commit race, undo/redo,
render/observation evidence, measurements); see
`docs/gate-a-turntable.md`.

## Limitations

- 1 MiB document bound (inherits the protocol JSON bound); large
  scenes need asset packaging (M27) or a raised bound.
- No file-path save/open yet: documents travel as protocol text, so
  atomic file replacement / interrupted-save handling belongs to the
  transport slice that adds paths.
- `project_id` is content-derived until a persistent identity asset
  exists; identical authored state yields the identical ID.
- Camera is a document setting, not yet a scene asset (M17).
- Plugin records/sandboxing remain open for M13 closure; unknown
  record types reject rather than evaluate.
