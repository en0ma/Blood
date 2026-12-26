# Scale and performance budgets (M26, issue #169)

Gate A/C continuous measurement: deterministic scale fixtures
(`performance.blood`), reproducible benchmarks
(`performance_benchmarks.blood`, `blood bench -k scale`), and
counter-based regression tests (`performance_tests.blood`). This
document publishes budgets, measured actuals and misses. Targets
from the roadmap (Gate C) remain **unverified** until measured on
dedicated hardware with the comparative protocol in
`docs/production-review.md`; nothing here is a Cinema 4D comparison.

## Measurement context

- Commit base `7583beb` plus this slice; Blood v0.0.22, `-O3` bench.
- Shared VM: AMD EPYC 9D25 (4 vCPUs visible), 8 GiB RAM, Linux
  x86_64. Other work was running on the machine, so run-to-run
  variance is large (project-open and checkpoint medians moved up
  to ~2x between runs). Treat numbers as order-of-magnitude with
  the stated ranges, not as regression thresholds.
- Command: `blood bench -k scale --samples 3` (21 benchmarks).
  Fixture construction is setup, outside the timed step loop.
- CI does not run these benchmarks (the CI bench step is blocked on
  the GitHub App `workflows` permission). Shared CI gates the
  deterministic counters in `performance_tests.blood` instead:
  object/instance/face counts, project bytes, cache build/refit
  counts and revision deltas. A 10% wall-clock regression gate
  waits for dedicated-hardware repeatability, per #169.

## Fixtures

- **Instances**: one unit-box source plus linked instances on a
  100-column grid (`scale_instance_fixture`). 10k objects =
  9,999 instances, 1 geometry owner, 120,000 evaluated faces.
- **Unique**: every object owns a box mesh (`scale_unique_fixture`),
  the checkpoint-clone contrast.
- **Cloner**: grid cloner materializing linked instances
  (`scale_cloner_fixture`); 10k clones = 10,001 objects.

## Transaction cost (P0)

A standalone protocol mutation pays one full scene checkpoint
(clone) plus the edit; `transaction.batch` pays one checkpoint for
all children (#193). Measured checkpoint clone cost:

| Operation | Median | Peak RSS |
| --- | ---: | ---: |
| Checkpoint, 100 instances | ~10 µs | 2.5 MiB |
| Checkpoint, 1k instances | ~0.12 ms | 5 MiB |
| Checkpoint, 10k instances | ~1.3–1.9 ms | 29 MiB |
| Checkpoint, 1k unique meshes | ~0.24 ms | 7 MiB |
| Standalone mutation (checkpoint + edit), 1k | ~0.12 ms | 5 MiB |
| Standalone mutation, 10k | ~1.4–2.0 ms | 29 MiB |
| 100 edits standalone (100 checkpoints), 1k scene | ~11.5 ms | 6 MiB |
| 100 edits under one checkpoint (batch model), 1k | ~0.12 ms | 6 MiB |

Findings:

- Checkpoint cost is linear in object count (~0.12 µs/object for
  linked instances, ~2x that when every object owns geometry).
  At 10k objects every standalone mutation clones ~29 MiB of scene
  state. Batching is worth ~100x on edit-heavy agent turns; agents
  should batch, and the engine still needs shared immutable
  payloads / touched-record journals before 10k-object interactive
  editing is cheap (production-review P0, still open).
- **Optimization in this slice**: cloner materialization no longer
  rewrites unchanged clones. Previously every re-evaluation wrote
  visibility + transform per clone (two revision increments per
  instance) and each visibility write invalidated the geometry
  cache, forcing a full BVH rebuild (~1 s at 10k, below) after any
  cloner re-evaluation, even when nothing moved. Now an unchanged
  re-evaluation is exactly one revision and preserves the cache;
  a seek that moves every clone refits instead of rebuilding.
  Dirty marking also became append-only with a lookup set at cache
  prepare: the previous deduplicating scan made bulk placement
  edits quadratic (10k-clone seek measured 36 ms with skip-writes
  alone, 1.9 ms after the lookup fix).

| Cloner operation | Median |
| --- | ---: |
| Create 1k / 10k clones | ~0.11 ms / ~1.2 ms |
| Re-evaluate unchanged 1k / 10k | ~0.17 ms / ~2.0 ms |
| Seek (all clones move) 1k / 10k | ~0.18 ms / ~1.9 ms |

Re-evaluation still clones the staged scene per call, which is
most of its cost at 10k (~1.3 ms of the ~2 ms).

## Project save/open (Gate A durability)

| Operation | Size | Median |
| --- | ---: | ---: |
| Save, 100 instances | 32,665 B | ~0.51 ms |
| Save, 1k instances | 322,201 B | ~5.2 ms |
| Save, 1k unique meshes | 503,020 B | — |
| Save, 1k cloner clones | 333,626 B | — |
| Open, 1k instances (322 KB document) | — | ~80–160 ms |
| Save, 10k instances | ~3.2 MiB document | fits 64 MiB bound (#116 file transport) |

- Authored size is linear at ~322 B per linked instance (full
  transform basis per record). The format bound was raised to
  64 MiB with the #116 file transport, so the 10k-instance Gate C
  fixture (~3.2 MiB) saves and reopens through
  `project_save_file`/`project_open_file` (pinned by tests in
  `project_file_tests.blood` and `performance_tests.blood`).
  Protocol-text documents remain capped by the 1 MiB request line.
  Compact transform encoding (origin + quaternion + scale) would
  still cut per-instance bytes several-fold (M27).
- Open is ~15–30x slower than save at 1k objects and is the
  cold-open bottleneck for Gate A. Profiling the staged-open
  decode/validation path is the next measurement step; no
  optimization is claimed here.

## Geometry cache and warm edit

| Operation | Median | Peak RSS |
| --- | ---: | ---: |
| BVH build, 10k instances (120k faces) | ~1.0–1.35 s | 81 MiB |
| Warm placement edit + refit, 10k | ~9–12 ms | 117 MiB |

- Warm edit + refit at 10k instances is ~10 ms, inside the Gate C
  target of p95 < 100 ms for warm transform + evaluation — but
  that target also includes evaluation and protocol overhead, and
  this is a shared-VM median, not a dedicated-hardware p95.
- A full BVH rebuild at 10k costs ~1 s, so anything that
  invalidates the cache (visibility writes, topology edits) is a
  frame-budget event. Refit quality degradation still falls back
  to rebuild. BLAS sharing by geometry version and TLAS refit
  (production-review P1) remain open; the current tree is one
  evaluated-face BVH, rebuilt/refit as a unit.

## Render/observe

`render_image` now traces through the TLAS/BLAS hierarchy (one
BLAS per geometry owner, shared by linked instances; TLAS over
placements, built once per render call): primary, shadow,
environment-occlusion and reflection rays are all accelerated,
and at 1 spp the center AOV ray is shared with the shading ray.
Hits are recomputed in world space after TLAS face selection, so
shading inputs match the brute-force reference
(`render_image_reference`, kept as the equivalence oracle)
bit-for-bit when both paths select the same face; only grazing
face selection / secondary-ray occlusion can differ, bounded by
`render_accel_tests.blood` (exact IDs/depth/normals/lit/shadowed/
coverage; exact RGB direct-only; RGB within a few
environment-quadrature steps with environment/reflections on
rotated/scaled fixtures).

Before acceleration (brute force, same fixtures, previous
report): 128x128 on 100 instances ~2.2–2.5 s; 64x64 on 1k
instances ~5.2–5.9 s; 512px on 10k extrapolated to hours.

After acceleration (this slice, shared VM, median of 3,
`-O3`, 1 spp, directional light with shadows and reflections):

| Operation | Median | Peak RSS |
| --- | ---: | ---: |
| Render 128x128, 100 instances (1,200 faces) | ~4.5 ms | 5.3 MiB |
| Render 64x64, 1k instances (12,000 faces) | ~2.9 ms | 4.0 MiB |
| Render 128x128, 1k instances | ~8.5 ms | 5.9 MiB |
| Render 128x128, 10k instances (120,000 faces) | ~79 ms | 17.2 MiB |
| Render 512x512, 10k instances | ~0.89 s | 85 MiB |
| TLAS/BLAS build alone, 10k instances | ~18 ms | 14.4 MiB |

That is roughly 500x (128px/100) to 1900x (64px/1k) faster than
brute force on the same fixtures, and the 512px/10k first
preview is inside the Gate C < 1 s target on this shared VM
(median, hierarchy construction included) — still not a
dedicated-hardware p95. Observe buffers ride the same rays.
Remaining render cost at 10k is per-ray TLAS traversal plus the
~18 ms hierarchy build per render call; a cached/refit TLAS
across renders (the scene cache exists for other paths) is the
next step if preview latency at small sizes matters.

## Gate A fixture measurements

`tools/gate_a_turntable.py` runs the Gate A product-turntable
fixture (#172) through generic protocol ops in two engine
processes and records phase timings, op counts, revisions,
document/render sizes and AOV counters in a JSON report; see
`docs/gate-a-turntable.md` for the evidence record. Shared-VM
medians of 3 runs: build 26 ops ~251 ms, authored save+inspect
(8,311 B) ~1.7 ms, reopen/branch/defect-repair/commit/undo/redo/
final render 30 ops ~509 ms. Render/observe dominate. These are
recorded actuals with transport overhead included, not budgets;
the dedicated-hardware raw-trial protocol above still applies
before any threshold is enforced.

## Budgets vs targets

| Gate C target | Measured | Status |
| --- | --- | --- |
| Warm transform + evaluation p95 < 100 ms @ 10k instances | Edit + refit median ~10 ms (shared VM) | Plausible, unverified p95 |
| First useful 512px preview < 1 s @ 10k | TLAS render 512x512 @ 10k median ~0.89 s incl. hierarchy build (shared VM) | Plausible, unverified p95 |
| 10k instances / 10M evaluated triangles | 10k instances = 120k faces measured; 10M triangles not yet fixtured | Open |
| Project save/open at gate scale | 10k instances save/reopen via file transport (64 MiB bound); timings shared-VM | Plausible, unverified p95 |
| 2x faster median accepted revision vs C4D | No matched comparison run | Unverified |

## Next measurement steps

1. Profile staged project open at 1k–10k objects; publish the
   decode/validation split.
2. Cache/refit the render TLAS across calls and re-measure
   preview at 512px / 10k instances as a dedicated-hardware p95
   against the reference hits.
3. Compact authored transform encoding and asset packaging;
   re-measure file save/open wall-clock at 10k (bound raised and
   round-trip pinned; timing not yet published).
4. Registry/dispatch cost per protocol operation and 100-op batch
   through `AgentSession` (kernel batch model measured here;
   JSON/protocol overhead not yet isolated).
5. Dedicated-hardware raw trials (30+ warm repetitions, median /
   p95 / RSS) before any regression threshold is enforced.

## Slice 2 measurements (26 Dec 2026, main 32d02b4 base)

Shared VM, Blood v0.0.22 `-O3`, `--samples 3`, medians. Same
caveats as above: order-of-magnitude, not dedicated-hardware p95.

### Dispatch cost isolation

`operation_lookup` rebuilt the full 157-spec registry (every param
and summary string) on every dispatch. Measured before: cheap
read dispatch (`object.inspect`) ~25.1 µs, unknown method
~22.9 µs — almost all registry construction. Dispatch now
binary-searches a name-only table (`operation_mutates`, pinned
against the registry by `scale2_tests.blood`); discovery still
serializes the full registry. After: inspect ~2.7 µs (9x),
unknown ~0.65 µs (35x). Remaining inspect cost is handler +
result JSON + the read/mutation if-chains.

### Compact authored encoding

Exact tiers only (bit-identical decode, including zero signs):
identity basis = origin only, diagonal = 3 numbers, pure
rotation = x/y columns, else full basis; object fields at decode
defaults are omitted. Per linked instance ~322 B -> ~81 B;
10k-instance document ~3.2 MiB -> 814,854 B (under the 1 MiB
protocol-text bound); 100k-instance save ~232 ms. Authored
object cap raised 65,536 -> 262,144 (64 MiB / 4M-node bounds
unchanged). Save 10k ~19.8 ms.

### Query index caching

Protocol queries rebuilt the evaluated-face BVH per call: build
at 10k instances ~86 ms. `Scene.query_index_cached` caches by
scene revision (every mutation bumps it; checkpoint snapshots
drop the cache): cached call ~1.8 ms (index clone), ~49x.
Build/hit counters are exposed for tests and agents.

### Larger fixtures

- 100k linked instances: fixture + report counters pinned;
  checkpoint clone ~84.6 ms median, peak RSS ~317 MiB — linear
  extrapolation of the 10k checkpoint, still the transaction
  cost ceiling at this scale.
- 10M evaluated triangles (501 objects, one 20k-face grid owner,
  10,020,000 evaluated faces): 64x64 TLAS preview ~320 ms
  median including hierarchy build, peak RSS ~21 MiB.
- Temporal frame (96x54, animated box, 4 temporal samples):
  ~30.2 ms. Spatial offsets and the static-camera vignette grid
  are precomputed once per frame with identical values (output
  bytes unchanged; equivalence pinned by render_depth_tests).
- Particle neighbors (10k alive, radius 0.25, cap 16): step
  ~74 ms vs ~102 ms reported for the same bench in the M21
  slice. Result-preserving fixes: capped particles skip the
  27-cell scan, candidate buffer reuse, squared-distance
  prefilter. Shared-VM variance applies; treat as ~25% class.

### Updated budgets vs targets

| Gate C target | Measured | Status |
| --- | --- | --- |
| Warm transform + evaluation p95 < 100 ms @ 10k | Edit + refit median ~10 ms (slice 1) | Plausible, unverified p95 |
| First useful 512px preview < 1 s @ 10k | ~0.89 s median incl. build (slice 1) | Plausible, unverified p95 |
| 10k instances / 10M evaluated triangles | 10M-tri 64px preview ~320 ms; 100k instances fixtured | Measured shared-VM, unverified p95 |
| Project save/open at gate scale | 10k doc 0.81 MiB; 100k save ~232 ms | Open at 100k is the bottleneck (see below) |
| 2x faster median accepted revision vs C4D | No matched comparison run | Unverified |

Remaining gaps: staged project open at 100k objects measured
~6.8-9.7 s across runs (JSON parse + decode + evaluate; needless
deep clones of the payload/record trees were removed without a
measurable change beyond shared-VM variance, so the cost is in
parse/decode/evaluate proper), checkpoint clone cost/RSS at 100k
(shared immutable payloads), dedicated-hardware p95 trials,
LOD/proxy streaming, parallel evaluation/render tasks, C4D
comparison. No acceptance checkbox closes on this slice.

## Slice 3 measurements (26 Dec 2026, main a28fc15 base)

Shared VM, Blood v0.0.22 `-O3`, `--samples 3`, medians. Other
work was running; treat as order-of-magnitude, not
dedicated-hardware p95.

### Staged open at 100k: root cause and fix

Baseline this session: 100k-instance staged open ~7.2 s median
(peak RSS ~537 MiB), consistent with the slice-2 range. Profiling
by isolation found three compounding costs, none of them JSON
parsing proper:

1. **Whole-tree clones per field lookup.** `pget` cloned its entire
   input tree before searching one field, and decode looked up
   ~24 sections on the scene tree plus manifest/payload fields on
   the document tree: dozens of deep clones of a 100k-object JSON
   tree per open. `Json.field_clone` now borrows and clones only
   the matched subtree; decode/parse/counts call sites no longer
   clone `scene_json`/`payload`/`document` either.
2. **Quadratic evaluation graph.** The Kahn ready set selected the
   lowest-index ready node by linear scan: 100k instances sharing
   one source become ready together, ~5e9 comparisons. A min-heap
   ready set preserves the exact deterministic order in
   O(log n) per node. Per-object generator/composition/cloner
   dependency scans (quadratic on cloner-heavy scenes) became
   reverse maps built once. Graph construction at 100k instances:
   ~21.8 ms median.
3. **Redundant transactional clone.** Staged open evaluated via
   `evaluate_scene`, cloning the private staged scene it would
   discard on failure anyway. `evaluate_scene_in_place` skips that
   copy for staged callers; `evaluate_scene` keeps exact atomicity.

After: **100k staged open ~0.93 s median** (bench p95 ~1.37 s,
peak RSS ~395 MiB), roughly 8-10x faster than the same-session
baseline. Isolation: parse + digest + counts alone
(`bench_scale_project_inspect_100000`) ~492 ms, so about half the
remaining open cost is the front half (JSON parse of the ~8 MiB
document, canonical re-encode for digest verification); decode +
evaluate is the rest. No acceptance checkbox closes on this.

### Checkpoint: derived caches no longer duplicated

`Scene.checkpoint_snapshot` omits derived caches (evaluated-face
BVH, render TLAS/BLAS, query index, per-object
acceleration/displacement caches) instead of cloning them and
dropping only the query index afterwards; rollback already
discarded them and they rebuild lazily. With no caches warm it
takes the bulk-clone fast path. Cold checkpoint at 100k instances:
~98 ms median, peak RSS ~316 MiB (unchanged class; authored
payloads are still deep-cloned, see gaps). Warm-cache checkpoint
at 10k instances (query index + TLAS built): ~1.9 ms median,
peak RSS ~86 MiB. The live scene keeps its caches across a
checkpoint; only the snapshot omits them.

### LOD/proxy planning basics

`scale3.blood`: deterministic planning pass, no authored mutation.
`LodPolicy` thresholds on projected bounding-sphere diameter
(default full >= 128 px, reduced >= 32 px, proxy >= 8 px, else
culled from preview), face budgets per level (full / quarter /
12-face bounding-box proxy / 0), `Scene.lod_report` with owner
bounds computed once per geometry owner and reused by linked
instances, and `Scene.proxy_mesh` (world bounding-box mesh).
Hidden/deleted/bounds-less objects count as skipped, never
silently culled. LOD report at 100k instances: ~6.5 ms median,
one owner scanned. Renderer/streaming integration is not in this
slice; the report is the planning contract agents consume.

### Updated budgets vs targets

| Gate C target | Measured | Status |
| --- | --- | --- |
| Warm transform + evaluation p95 < 100 ms @ 10k | Edit + refit median ~10 ms (slice 1) | Plausible, unverified p95 |
| First useful 512px preview < 1 s @ 10k | ~0.89 s median incl. build (slice 1) | Plausible, unverified p95 |
| 10k instances / 10M evaluated triangles | 10M-tri 64px preview ~320 ms; 100k instances fixtured | Measured shared-VM, unverified p95 |
| Project save/open at gate scale | 100k save ~232 ms (slice 2); 100k open ~0.93 s median (slice 3) | Measured shared-VM, unverified p95 |
| 2x faster median accepted revision vs C4D | No matched comparison run | Unverified |

Remaining gaps: checkpoint authored-payload clone is still linear
deep copy (~98 ms / ~316 MiB RSS at 100k; shared immutable
authored payloads or a touched-record journal remain the design
step, derived caches are now excluded), parse+digest front half
of open (~492 ms at 100k), dedicated-hardware p95 trials, LOD
renderer/streaming integration, parallel evaluation/render tasks,
C4D comparison. No acceptance checkbox closes on this slice.
