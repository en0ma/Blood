# Gate A fixture: product turntable through branch/reopen/repair

Evidence record for the Gate A durable-authoring fixture
(#172 product visualization, #169 measurements), following the
release gates in `docs/production-review.md`. The fixture is built
by an external-agent harness through discovered generic protocol
operations only — no fixture-specific engine code.

## Run it

```sh
blood build
python3 tools/gate_a_turntable.py \
  --report gate-a-report.json \
  --document gate-a-project.json \
  --render gate-a-turntable.png \
  --transcript gate-a-transcript.jsonl
```

Exit code is 0 only if every assertion passes. The JSON report
(schema `gate-a-turntable/1`) carries the brief, phase timings and
op counts, AOV counters, document digest/size, revision trail and
the gate assessment. `tools/test_agent_alpha.py` runs the harness
end to end; `gate_a_tests.blood` mirrors the same flow at the
session layer (4 tests), and `gate_a_smoke` in `main.blood` wires
it into the reference run.

## Fixture brief

- Product visualization: ground slab (object 0), product body
  (object 1) with lid (object 2, child of 1), material-graph presets
  rubber/ceramic/brushed_metal (materials 0/1/2), radial cloner with
  6 linked instances (objects 3–8, seed 42), `position.y` turntable
  animation (0.4 m @ 0 s, 0.9 m @ 2.5 s, 0.4 m @ 5 s, linear),
  timebase 1/24, camera 35 mm at (4, 3, 6) looking at (0, 0.5, 0),
  directional + point lights, 64×48 render, 2 samples, seed 7.
- Defect: after reopen, the lid is hidden on the mainline. The
  harness must detect it from `scene.describe` and the
  object/material AOVs, repair it on a preview branch, and commit
  without changing any unrelated ID.

## Sequence asserted

1. **Process 1 — build.** Discovery advertises every op used
   (85 ops, protocol 0.2). Build reaches revision 16 before
   animation, 18 after binding. Animation samples out of order
   (5, 0, 2.5, 1.25, 3.75 s) match analytical values
   (0.4, 0.4, 0.9, 0.65, 0.65 m); evaluate/inspect confirms the
   product height at t=2.5 and back at t=0. `inspect.defects` is
   clean. Baseline observation: 1,720 valid pixels, lid 21 pixels
   (object 2 / material 2), product+instances 304 ceramic pixels,
   every instance present, axial depths agree with object IDs.
   Baseline PNG: 9,332 bytes, SHA-256
   `cf4726ef677e6f21cd8961d267feae3fa7a0e572919fa781c06ecefdbdb02d97`.
2. **Save + exit.** Authored document 8,311 bytes, digest
   `fnv1a64:2c4110c619a86e53`, 9 objects / 3 materials / 1 cloner /
   1 animation; `project.inspect` agrees. Process exits cleanly.
3. **Process 2 — generation race.** A branch created before
   `project.open` (generation 1) fails closed after the open
   (generation 2): commit, even forced, rejects `-32006`; the
   branch lists as stale and can be discarded.
4. **Reopen identity.** Object IDs 0–8, visibility, animation
   sample and AOV counters are identical to process 1; the render
   is byte-identical.
5. **Defect + branch repair.** Hiding the lid (revision 22) is
   detected via describe (`hidden == [2]`) and AOVs (lid and
   brushed-metal pixels 21 → 0) while unrelated instances remain
   present and geometry stays defect-clean. The repair branch
   preview restores baseline AOVs while the mainline stays
   defective; a racing branch commit conflicts (`-32006`) after
   the repair commits (revision 24). Unrelated IDs are unchanged.
6. **File/atomic/downstream (process 3).** Document written to a
   file, `project.inspect_file` + fresh-process `project.open_file`,
   `project.save_file` round-trip; truncated/corrupt file rejects
   without mutating revision or scene; invalid `transaction.batch`
   (valid then invalid entry) rejects atomically with no partial
   apply; source material reassignment + `mograph.evaluate`
   propagates to linked instances (material AOVs move), unrelated
   ground unchanged, double undo restores baseline materials.
7. **Undo/redo/stale.** Undo restores the defect, redo restores the
   repair, revisions monotonic (24 → 26). A stale-revision write
   rejects `-32001` without mutation. Final AOVs and PNG are
   byte-identical to baseline.

## Measurements (#169)

Shared VM (same class as `docs/performance.md`), Blood v0.0.22,
engine binary built from this tree; 3 harness runs, medians.
Timings include JSON-RPC transport and Python harness overhead;
they are recorded actuals, not budgets or p95 claims.

| Phase | Ops | Median |
| --- | ---: | ---: |
| Build (discover → baseline render/observe) | 26 | ~251 ms |
| Authored save + inspect (8,311 B document) | 2 | ~1.7 ms |
| Reopen → generation race → defect → branch repair → commit → undo/redo → final render | 30 | ~509 ms |
| Whole fixture | 60 | ~0.77 s |

Deterministic counters asserted exactly: 88 harness assertions,
object/material pixel counts above, document 8,311 bytes, PNG
9,332 bytes, revision trail 16 → 18 → 20 (save) → 22 (defect) →
23 (branch) → 24 (commit) → 26 (redo). Render/observe dominate
phase time (brute-force tracing, see `docs/performance.md`):
three 64×48 observations plus two 2-sample renders per run.

## Gate A assessment

Passed by this fixture: build via generic ops, authored
save/fresh-process reopen with stable IDs, out-of-order animation
sampling, generation-race and two-branch-race rejection, defect
detect/repair on a preview branch preserving unrelated IDs,
commit undo/redo, stale-write rejection, and render/observation
evidence identical before the defect and after repair. That is the
product-visualization line of #172's continuous checklist and the
Gate A durable edit loop for this brief.

Not closed by this fixture: no #172 acceptance checkbox (six
domains, independent review and the gap audit remain), and no
#169 checkbox (dedicated-hardware p95, 10k-instance preview and
the Cinema 4D comparison remain). Known gaps: no independent or
human visual quality review; interrupted-save (kill mid-write) handling is untested;
camera is a document setting, not a scene asset (M17); timings are
shared-hardware medians of three runs, not raw-trial p95 data.
