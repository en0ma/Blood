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
are bounded at 64 MiB (4M JSON nodes, 262,144 objects) in this
version. Compact transform/record encoding (M26 slice 2, #169)
stores identity-basis transforms as origin only, diagonal bases
as 3 numbers, pure rotations as x/y columns (z = cross(x, y)
exactly), and omits object fields at their decode defaults;
tiers are emitted only when decoding is bit-exact. The Gate C
10k-instance fixture is now ~0.81 MiB (was ~3.2 MiB), and a
100k-instance document fits the format bound. Older documents
with full bases and every field still decode.
Documents carried as protocol text remain limited by the 1 MiB
request line; larger documents travel through the file transport
below.

- **Corruption** — digest mismatch rejects before decode.
- **Future versions** — `version` or `min_reader` above the reader
  rejects explicitly; nothing is guessed.
- **Migration** — version 0 bare-payload documents (no manifest,
  digest, timebase or camera) migrate on open with defaults filled.
  Schema-0 plugin records migrate to schema 1 (empty capabilities
  and data); the open result reports `migrated` plus a named
  diagnostic per record.
- **Unsupported-record recovery** — strict open rejects unsupported
  plugin records (future schema, unknown capability, malformed
  evaluator) and unknown scene record collections atomically with
  the record path in `diagnostics`. `project.open` with
  `recovery: true` quarantines exactly those records (named
  diagnostics, `quarantined` count) and loads the rest; structural
  corruption still rejects in both modes. See `docs/plugins.md`.
- **Unsupported authored records** — cloth/soft-body assets, scene
  image records, transmission/pattern/map/binding records and
  displacement are not yet persisted; save fails naming the record
  instead of silently dropping it. Rigs, physics worlds, garments,
  hair grooms, particle systems and fluids persist with full live
  state and continue bit-identically after reopen.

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

`project_file_tests.blood` (7 tests, MemFs): atomic save/open
round-trip, overwrite with stale-temp interruption, failed-save
preservation, missing/corrupt/truncated/stale rejection, path
bounds, session generation/undo, and the 10k-instance fixture
saving/reopening past the old 1 MiB bound. Alpha tests cover the
real filesystem across fresh engine processes, including an
oversized sparse file rejecting on stat.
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

## File transport

`Scene.project_save_file` / `project_open_file` /
`project_inspect_file` (native API, `needs { std.sys.Fs }`), the
session delegators on `ProtocolSession`/`AgentSession`, and the CLI
verbs move the same document through the filesystem:

```sh
blood-engine project save examples/turntable.jsonl shot.blood
blood-engine project inspect shot.blood
blood-engine project open shot.blood edit.jsonl   # fresh process
blood-agent project-save|project-inspect|project-open ...  # same verbs
```

Save writes a temporary package beside the destination
(`<path>.blood-tmp-<digest>`), syncs it to stable storage, reopens
and verifies it (digest/counts/bytes), then atomically renames it
over the destination and syncs the parent directory. Any failure
before the rename removes the temporary package and leaves the
previous file byte-identical; an interrupted save leaves at most a
stale temporary file. Open stats first (regular file, within the
64 MiB bound) so oversized paths reject before reading, then runs
the staged open above. Paths are bounded (4096 bytes, no control
bytes, no directory destination, parent must exist; no implicit
mkdir). Rename replaces a destination symlink itself; open follows
symlinks. Session file open advances the project generation and
pushes one undo step, exactly like protocol `project.open`.

The JSON-RPC protocol itself stays effect-free: there are no
`project.*_file` protocol operations yet, because adding a
filesystem effect to dispatch would propagate `needs { std.sys.Fs }`
through every protocol caller and test. Agents use the CLI verbs
(or the native/session API) for paths and protocol text for
documents that fit the request line.

## Limitations

- 64 MiB document bound; larger scenes need asset packaging
  (M27). Compact encoding brings a linked instance record to
  ~81 B; unique-geometry scenes still pay full mesh payloads.
- No `project.*_file` JSON-RPC operations yet (see above); MCP
  tools are generated from protocol discovery, so file transport
  is CLI/native only for now.
- `project_id` is content-derived until a persistent identity asset
  exists; identical authored state yields the identical ID.
- Camera is a document setting, not yet a scene asset (M17).
- Plugin evaluators are declarative and isolated (schema-validated,
  fuel-bounded, capability-gated, dependency-tracked); no host code
  execution, signing or external-process isolation yet. See
  `docs/plugins.md`.
