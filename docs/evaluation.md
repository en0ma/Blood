# Unified dependency evaluation (M05)

One typed dependency graph spans every authored subsystem that can
invalidate evaluated geometry, so an agent can ask what will recompute,
recompute only that, and prove nothing else moved.

## Graph

`Scene.evaluation_graph()` returns `EvalGraph { nodes, order, cycle }`.
Node kinds: `0` spline, `1` generator, `2` composition, `3` object,
`4` material, `5` cloner. Edges (`dependencies`, node indices that must evaluate
first) cover:

- spline → generator (generator sources)
- generator → generator (procedural links)
- material-source object → generator
- composition source objects → composition
- generator/composition → its output object
- parent object → child object; instance source → instance
- material → assigned object
- cloner source/anchor objects and effector materials → cloner → clone instances

`order` is a deterministic topological order (lowest ready index first).
If the graph contains a cycle — possible across subsystems, e.g. a
generator reading its material from a composition built from that
generator's object — `order` is empty and `cycle` holds one concrete
cycle path with the first node repeated at the end.

## Dirty detection

Dirty state is stamp-based, not flag-based. Each object and material
carries an authored-state checksum (mesh/topology revisions, local
transform, parent, instance source, material and face-material bindings,
visibility, modifier stack, subdivision; material colour/roughness/
metallic/emission, pattern and texture binding) recorded at the last
successful evaluation. Any edit path is therefore detected without every
mutator remembering to set a flag. Generator and composition dirtiness
reuses their existing stamp checks. Dirty then propagates along graph
edges in topological order: editing a root dirties its subtree, editing a
leaf dirties only the leaf. Objects driven by scalar modifier bindings
are additionally dirty when the evaluation time changes.

## Evaluation

`Scene.evaluate_scene(expected_revision, time, full)` is transactional:
it runs on a staged clone and commits only when every evaluated node
succeeds. It returns `.None` — scene bit-identical, revision included —
on a stale revision guard, a non-finite time, a dependency cycle, a
failed generator/composition rebuild, or an invalid evaluated object.

Incremental mode recomputes only dirty nodes; full mode forces every
node. `EvalOutcome` reports nodes/evaluated/skipped plus per-subsystem
generator/composition/object counts. Per-object counters
(`Scene.object_evaluations`) and generator/composition `evaluations`
fields persist across runs, so untouched subtrees are provably not
recomputed. `Scene.evaluation_runs()` counts committed evaluations.

`Scene.evaluated_snapshot()` captures per-object evaluated counts,
material, visibility, world origin and a checksum over evaluated vertex
positions. Incremental and full evaluation of the same authored state
produce equal snapshots (`EvalSnapshot.equal`, revision excluded); the
test suite asserts this including on a 1000-node chain.

Protocol: `scene.evaluate` (mutating, revision-guarded, optional
`time`/`full`) and `evaluation.report` (read-only graph summary).

## Immutable frame publication

`Scene.evaluate_frame(expected_revision, time, seed, full)` (protocol
`evaluation.frame`, format `m05-evaluation/2`) publishes one immutable
`EvalFrame`: the unit queries, preview and final rendering share.
Publication rejects — scene unchanged, previous frame still valid — on
a stale revision, non-finite time, a dependency cycle, a dangling
authored reference (`Scene.evaluation_missing_producers()` counts them;
`evaluation.report` exposes the count), a failed rebuild, or an invalid
evaluated object. Frame identity records project generation, scene
revision, geometry and placement revisions, time, seed, an asset digest
over graph structure and authored stamps, and a frame digest over the
identity plus evaluated entries. Identical scenes publish identical
digests; incremental and full publication of the same state agree.

Each node record carries both edge directions (`dependencies` and
`dependents`), its evaluation counter, and a dirty reason: `0` clean,
`1` initial (no prior stamp), `2` authored (its own stamp changed),
`3` dependency, `4` time (binding/cloner time change), `5` forced by
full evaluation. Per-object entries record vertex/face counts, material,
visibility, world origin, bounds, an evaluated-position checksum and the
evaluation counter. `EvalFrame.diff` classifies changes between two
frames as geometry, placement (origin/bounds moved, checksum identical),
material binding, visibility, added or removed.

The frame holds a private authored-state snapshot, so later live edits
cannot change its answers: `frame.render`, `frame.query_ray`,
`frame.closest`, `frame.bounds` and `frame.entry` describe the published
state, and `frame.current(live_scene)` reports whether the live scene
still matches. `frame.agreement(camera, pose, width, height)` (protocol
`evaluation.agreement`, read-only, at most 128x128) renders diagnostic
pixels and casts the same camera rays through the spatial query index,
requiring identical object/face/material per pixel — the renderer and
the query index provably describe the same frame.

Publication also prepares the derived caches and reports measured
deltas: geometry-BVH, hierarchy and per-object BLAS builds, geometry and
hierarchy refits, query-index builds/hits, and an estimated cache size
in bytes (fixed per-record estimates; the counters are exact). A
material-only edit — `Scene.set_material` / protocol `material.update`,
which bumps only the scene revision, never geometry/placement revisions
— recomputes the material and its assigned objects with zero geometry
rebuilds and zero refits; the query index still refreshes material IDs
for the new revision and reports that as `query_builds`. A placement
edit refits bounds without rebuilding per-object geometry; a source
mesh edit rebuilds. After `project_open` the derived caches start cold
(`Scene.derived_caches_warm()` all false) and the first publication
records the rebuilds.

## Limitations

- Scalar modifier bindings are supplied by the caller at bind/evaluate
  time and are not stored in the scene, so `evaluate_scene` marks
  binding-driven objects dirty on time change and revalidates them, but
  applying new binding rates remains `Scene.evaluate_bindings`.
- Stamps quantize floats to 1e-6; sub-quantum edits may not dirty a node.
- Evaluation is single-threaded; node evaluation order is deterministic
  but not parallel. No partial/targeted evaluation (evaluate one subtree)
  yet, and no persistent cross-session cache.
- Lights, environment and cameras are not graph nodes yet; they do not
  invalidate evaluated geometry.
- A published frame is a deep authored-state copy: memory cost is one
  scene snapshot per retained frame. Cache bytes are an estimate, and
  the agreement check is bounded to 128x128 diagnostic pixels.

