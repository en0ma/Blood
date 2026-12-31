# External-agent usability benchmark (B16, #403)

Baseline measured against main `3615238` (268 protocol operations)
**before** bounded observation (#396), deltas/budgets (#397),
native previews and pixel picking (#398) and surroundings
measurement (#399). Those interfaces repeat the identical task
and correctness checks; this page is the number they must beat.

## The task

One scripted client, public protocol only (`tools/agent_benchmark.py`):

> Find the partially occluded object. Compare its apparent and
> physical proportions against the nearer comparison object. Move
> only the occluded object +0.25 m in x. Verify from a second
> camera, undo and redo, then save and reopen. The protected
> object must not change.

The scene is built through public operations: a 1.8 m target 8 m
from camera 1, half covered by an occluder; a 0.9 m comparison
3.2 m from the camera, so the target is physically twice as tall
yet projects smaller (apparent ratio 0.8 — screen size is not
physical size); an unrelated protected object; a second stored
camera. The client selects the target from `observe.mask` state
(`partially_occluded`, visible fraction 0.5), not from setup IDs;
the harness uses ground truth only to verify the choice.

Eight correctness checks, matching the native scoring oracle:
found occluded target, proportion correct (physical 2.0, apparent
0.803 measured vs 0.8 expected), edited correct target, protected
object unchanged, stale replay rejected, second camera verified
(mask `visible`, 0 occluded pixels, render digest pinned),
undo/redo exact, fresh-process reopen with stable IDs, both
cameras and a byte-identical second-camera render.

## Baseline cost (measured, exact wire bytes)

| Phase | Calls | Bytes | Errors |
| --- | ---: | ---: | ---: |
| discovery (3 pages of schemas) | 3 | 304,038 | 0 |
| find occluded (describe + mask ×4 + probe) | 6 | 12,219 | 1 expected |
| proportions (inspect ×2, project, composition) | 4 | 8,239 | 0 |
| edit + protect (incl. 2 rejected probes) | 7 | 2,957 | 2 expected |
| second camera (incl. rejected `camera_id` mask) | 3 | 16,431 | 1 expected |
| undo/redo | 4 | 1,251 | 0 |
| save + fresh-process reopen | 7 | 21,184 | 0 |
| **Task total** | **34** | **366,319** | **4 expected** |
| Work excluding discovery | 31 | 62,281 | 4 expected |

Setup (6 calls, 1,207 bytes) is excluded from task totals.
Discovery schema responses alone are 303,770 bytes — 83% of the
task byte cost — because the agent must page through all 268
operation schemas to find the dozen it needs. The second-camera
image is 9,332 bytes (64×48 PNG, base64 inside JSON); the saved
`blood-project/1` document is 2,622 bytes and is paid twice
(save response, reopen request). Elapsed was ~0.29 s on the
shared development VM; that is a measurement, not a budget —
dedicated-hardware timings remain open (#169/#279).

Published budgets for the repeat runs: ≤48 task calls and
≤400,000 task bytes, with identical correctness checks. Beating
the baseline means fewer calls/bytes at the same 8/8 score, not
a weaker task.

## Failures and limitations (published, not hidden)

- **No bounded overview or pick.** Finding the occluded object
  costs one `scene.describe` plus one `observe.mask` per
  candidate. That is linear in scene size and is exactly what
  #396 (bounded inspection) and #398 (pixel picking) must cut.
- **`observe.mask` rejects stored camera IDs.** Passing
  `camera_id` fails (`-32602`, plain-camera still only); the
  agent must resend the plain eye/target/focal description and
  loses the link to the stored take. `render.image` and
  `composition.inspect` accept `camera_id`; masks do not.
- **No partial transform edit.** `object.set_transform` with
  only `origin` is rejected; the agent must first
  `object.inspect` and resend the full x/y/z/origin basis.
- **Unknown-object probes cost a full call** (`observe.mask` on
  a missing ID, `-32002`) with no cheaper existence check.
- **Stale replay is correctly rejected** (`-32001`,
  `stale_revision`, structured recovery) and applies nothing —
  the one failure here that is the system working as designed.
- **Scripted, not a model.** No live model runs in CI. Model and
  client versions beyond `scripted-baseline/1`, token counts and
  reviewer judgment are reported as unavailable (`null`) in the
  JSON report, never estimated. The separate unfamiliar-brief
  run below records prompt/attempts with model/tokens/reviewer
  still `null`; a real external-model run is still required.
- **Small scene.** Four objects; describe/mask costs will grow
  with scene size until bounded observations land. The scripted
  client also knows the scene layout it built, so this measures
  interface cost and correctness, not creative judgment.

## Native vs Python split

Native Blood owns the oracles: `agent_benchmark.blood` holds the
canonical task spec, projected-size and apparent-vs-physical
proportion math, the occlusion-share interval oracle, attempt
scoring (8 checks) and cost/budget accounting, all covered by
`agent_benchmark_tests.blood` (analytical values, inversion,
property sweeps, rejection matrix) and wired into the app smoke
(exit 227). Python is transport and report assembly only:
subprocess JSON-RPC, exact byte metering, fresh-process replay.
It never recomputes engine geometry to decide correctness;
expected values mirror the native spec and are pinned by the
native tests.

### `tools/character_short.py` inventory

Separating reusable engine behaviour from example choreography,
as #403 requires:

| Engine behaviour (native, reusable) | Example choreography (Python, this fixture only) |
| --- | --- |
| Rig creation, dual-quaternion skinning, blend shapes, point constraint, IK/FK blend (`rig.*`) | Segmented-box humanoid OBJ generation and per-vertex weights (`body_obj`) |
| Garment cloth + mesh collider, hair dynamics (`garment.*`, `hair.*`) | 17-joint layout, walk-cycle pose curves, smile ramp timing (`pose_walk`) |
| Layered/driver/clip camera animation (`animate.*`) | Camera arc keyframes, material palette, stage layout |
| Render + object-ID/depth AOVs, defect inspection (`render.*`, `observe.buffers`, `inspect.defects`) | Hiding the hair as the injected defect; manifest assembly and thresholds |
| Branch preview/commit repair, authored save/fresh-process reopen (`branch.*`, `project.*`) | Per-frame orchestration loop: pose → step cloth/hair → evaluate → render, 48 times |

The last row is the measurable choreography cost: joint poses are
not animation channels, so the external agent supplies roughly
fifteen `rig.pose` calls per frame plus stepping and rendering —
hundreds of calls for two seconds of walk. That is client
choreography compensating for missing engine surface, and it is
the kind of cost this benchmark exists to make visible. The
JSON-RPC client, revision tracking, phase timing and digest
comparison patterns are shared harness code across fixtures;
they are transport, and stay in Python.

## Reproduce

```sh
blood build
python3 tools/agent_benchmark.py --commit "$(git rev-parse --short HEAD)"
python3 tools/agent_benchmark.py --json --report report.json
```

Exit code 0 only at 8/8. The alpha suite
(`tools/test_agent_alpha.py`, `AgentBenchmarkB16`) runs the
fixture against the real binary in CI and asserts the report
schema, score, published failures and measured totals.

## Unfamiliar brief (second run, separate scene)

`tools/agent_unfamiliar_brief.py` delivers a different brief
only as a saved `blood-project/1` document plus prompt text,
through the public protocol: a 2.4 m gallery totem partly
behind a screen at 10 m, a 1.0 m plinth at 3 m (physical ratio
2.4, apparent 0.727 measured vs 0.72 expected), three decoys, a
protected object, different cameras and 96×72 frames. The
client selects the totem from mask state and the plinth from
inspected heights, never setup IDs; the same eight checks score
it. Measured on main `e9f39f0`:

| Phase | Calls | Bytes |
| --- | ---: | ---: |
| discovery | 3 | 305,071 |
| open document | 1 | 4,167 |
| find occluded (describe + mask ×7) | 8 | 20,469 |
| proportions (inspect ×7, project, cameras, composition) | 10 | 10,925 |
| edit + protect all others | 9 | 3,648 |
| second camera | 4 | 32,189 |
| undo/redo | 4 | 1,292 |
| save + fresh-process reopen | 6 | 38,170 |
| **Task total** | **45** | **415,931** |
| Work excluding discovery | 42 | 110,860 |

8/8 checks, 2 expected errors (stale replay, mask `camera_id`),
attempts 1, model/tokens/reviewer `null`. Against the merged
#408 baseline that is +11 calls and +49,612 bytes (ratio
1.135) at the same score — **not an improvement**, and not an
identical task: seven objects instead of four makes
per-candidate masking and inspect-everything proportions grow
exactly as the baseline failure predicted, and discovery grew
to 304,803 schema bytes as operations were added. That growth
is the measurement #396 (bounded overview), #398 (picking) and
#399 (surroundings) must reverse. Elapsed on the shared VM
under parallel load was ~14.9 s; bytes/calls are the comparable
numbers, elapsed is not a budget.

`tools/agent_benchmark_compare.py` compares any two reports
(or one against the pinned #408 baseline with `--baseline`)
using the native `benchmark_compare` verdict: improvement
requires at least the same score at strictly fewer bytes, and
different briefs are labelled cost-at-equal-checks, never
identical-task improvement. Native oracles for the unfamiliar
spec, pinned baseline constants and comparison live in
`agent_benchmark.blood` with tests in
`agent_benchmark_tests.blood`.

No acceptance checkbox on #403 closes on these runs alone: a
real external-model unfamiliar-brief run with model/prompt/
attempts/tokens/reviewer recorded, and the #396–#399
identical-task comparison repeats, remain open.

## Progressive discovery comparison (B15 #115)

The baseline discovery phase paid 303,770 schema bytes (3 calls)
because the only discovery surface was full schemas for all
operations. `protocol.discover` now supports categories -> names /
index -> task-scoped compact -> exact full schemas, with byte
budgets and continuation; full discovery remains the compatible
default. Measured on the 282-operation registry (serialized JSON-RPC
response, 1 call each): categories 3,056 B; names 5,251 B;
index 67,771 B; compact 110,216 B; full 319,419 B;
camera task-scoped compact under an 8,192 B budget 6,508 B
(30 matched, 8 returned, continuation); one exact full schema
1,832 B. A task agent starting categories -> camera compact ->
two exact schemas pays roughly 3k + 6.5k + 3k instead of the
303,770 B full-schema discovery in the baseline. Relative sizes
are asserted in
`protocol3_tests.blood` (categories < names < index < compact <
full; camera-scoped compact under 1/8 of full; two exact schemas
under 1/32 of full). The identical-task repeat with progressive
discovery belongs to the #403 comparison run; scripted discovery
alone does not close #403's unfamiliar-brief/model evidence.

## Identical-task repeat through bounded interfaces (#403)

`tools/agent_benchmark_repeat.py` reruns the baseline scene,
prompt, spec and eight checks through the interfaces that
landed after the baseline: progressive discovery (#115),
bounded observation (#396), deltas (#397), preview/pick
(#398) and measurement (#399). Setup is identical and excluded
the same way. The known baseline failure probes (unknown
object, partial transform, mask `camera_id`) are not repeated
— paying again for published failures would measure the
probes, not the task; the stale-replay rejection is a
correctness check and is repeated. Measured on the
321-operation registry:

| Phase | Baseline calls/bytes | Repeat calls/bytes |
| --- | ---: | ---: |
| discovery | 3 / 304,038 | 2 / 14,005 |
| find occluded | 6 / 12,219 | 2 / 7,169 |
| proportions | 4 / 8,239 | 1 / 1,237 |
| edit + protect | 7 / 2,957 | 5 / 4,921 |
| second camera | 3 / 16,431 | 3 / 19,400 |
| undo/redo | 4 / 1,251 | 4 / 2,191 |
| save + fresh-process reopen | 7 / 21,184 | 4 / 24,039 |
| **Task total** | **34 / 366,319** | **21 / 72,962** |
| Work excluding discovery | 31 / 62,281 | 19 / 58,957 |

8/8 checks, 1 expected error (stale replay), attempts 1,
model/tokens/reviewer `null`. Against the pinned #408
baseline that is −13 calls (ratio 0.618) and −293,357 bytes
(ratio 0.199, an 80.1% byte saving) at the same score — an
identical-task improvement under the native
`benchmark_identical_repeat` verdict, which requires strictly
fewer calls **and** bytes at the same score and reports the
discovery/work split separately.

Published honestly, the split matters: almost all of the byte
saving is discovery (303,770 schema bytes → compact schemas
for exactly the 17 operations the task needs). Work excluding
discovery falls 31 → 19 calls but only 62,281 → 58,957 bytes
(−5.3%), and three phases cost *more* bytes than the baseline:
edit + protect (observation entity + delta pin/read responses
carry identity/conventions the baseline inspect pair did not),
second camera (snapshot + preview + pick vs mask + render),
and save/reopen (a snapshot overview replaces four small
reads). Every snapshot/entity result repeats the full identity
and conventions block; that repetition, plus image and saved
document bytes paid in both runs, is now the dominant work
cost. Apparent ratio here is bounds-projected
(`measure.ratio`, 0.770) where the baseline projected segment
spans (0.803); both pass the same 0.05 tolerance around 0.8,
and the physical ratio is exactly 2.0 in both.

No acceptance checkbox on #403 closes on this run alone: a
real external-model unfamiliar-brief run with model/prompt/
attempts/tokens/reviewer recorded remains open, as does the
#410 generator authoring-cost comparison.

## Matched guidance harness (#403 production-workflow acceptance)

`tools/agent_matched_benchmark.py` is the pre-registered matched
harness for isolating the #539 guidance effect: guidance enabled
versus existing discovery on identical tasks. Native verdicts in
`agent_benchmark.blood` (`benchmark_matched_pair`,
`benchmark_matched_aggregate`, `benchmark_preregistration`,
`benchmark_guided_first`) own the rules; Python is transport and
metering only.

Pre-registration, declared before measuring and carried in every
report: two comparable briefs, a late revision (attachment
tolerance 0.01 m → 0.001 m, verdict repeated in both arms),
per-arm limits (12 calls, 200,000 bytes, 60 s), sample of two
pairs, prior experience (scripted client, no prior scene access),
acceptance threshold 5/5 checks, counterbalanced order and the
blind-review declaration. `benchmark_preregistration` counts
every missing declaration instead of defaulting it.

Each pair is the same brief, scene setup, limits and readiness
check in both arms; the only intended difference is the route to
the check. The guided arm calls `workflow.discover` (profile
list, then the `static_prop` guide) and `workflow.inspect`. The
control arm uses the competent existing-discovery route —
`protocol.discover` categories, then names, then compact schemas
for the workflow operations — and the same `workflow.inspect`.
(The index discovery level costs ~119k bytes on this registry;
using it as the control would inflate the guidance saving, so it
is not the control route.) Pair 0 runs guided first, pair 1
control first. Brief A is a sculpt-drifted badge attachment
(detached, blocks readiness); brief B is the clean control
(attached, back marker occluded, warning only). Five checks per
arm: badge status, occluded count, blockers, late-revision
status, scene unchanged.

Measured on main `b5b5ac4` (399 operations), scripted client:

| Pair | Control calls/bytes | Guided calls/bytes | Delta |
| --- | ---: | ---: | ---: |
| drifted-badge (guided first) | 5 / 15,660 | 4 / 3,428 | −1 / −12,232 |
| clean-badge (control first) | 5 / 15,638 | 4 / 3,406 | −1 / −12,232 |

Both arms pass 5/5 on both pairs, so quality is matched and the
cost delta is comparable under the native verdict; aggregate is
counterbalanced (1 guided-first, 1 control-first), failures
included 0, guided byte wins 2/2, mean delta −1 call /
−12,232 bytes. The saving is discovery-route cost (names list +
compact schemas versus the profile guide), not a different
readiness check: both arms pay the same two `workflow.inspect`
verdicts.

Published limits, not hidden: this is a scripted regression.
Model, tokens and reviewer judgment are `null`; corrective
prompts and interventions are zero by construction, not measured
human effort; elapsed time is shared-VM wall time. The native
aggregate verdict refuses a productivity claim for scripted
cohorts, and one pair per brief cannot establish comparative
speed. Unrun cohorts — experienced artists in their usual tools
and with Blood plus Codex, novice creators, live Codex alone,
the same agent in another 3D environment, blind visual ratings —
are reported `unknown` in the report, never scored as zero.
Failed and timed-out attempts are first-class arm records in the
native verdict and are included in aggregates, never dropped.
No acceptance checkbox on #403 closes on this harness alone; it
is the matched instrument the live trials must run through.
