# Production workflows and readiness checks

Start with the intended use of the asset. A rigid prop needs no skinning.
An animated game asset needs deformation and runtime checks. For a close-up,
also review silhouette, expression and final playback. The two reader operations
below are available through JSON-RPC and as MCP tools
`blood_workflow_discover` and `blood_workflow_inspect`.

## Run the repair example

From a checkout with the pinned compiler and Clang installed, run

```sh
blood build
./app script examples/workflow.jsonl
python3 tools/test_agent_alpha.py McpAdapter.test_workflow_repair_and_fresh_process
```

[The script](../examples/workflow.jsonl) creates an eight-vertex limb proxy
with one deliberately wrong weight and a separate rigid stand. It stores
their intended uses, sweeps the child joint, forks a repair branch, tests a
partial repair, tests two more smoothing iterations and checks the original
before committing. The transport test also saves the project and opens it
in a new MCP process with no previous conversation or resubmitted profiles.

| Before | After three smoothing iterations |
| --- | --- |
| ![One corner forms a spike](workflow-before.png) | ![The spike disappears, but the shape still needs review](workflow-after.png) |

| Response ID | Adjacent weight difference | Peak edge length ratio | Sweep | JSON-RPC bytes |
| --- | ---: | ---: | --- | ---: |
| 7, original | 2.000 | 4.713 | Failed both | 1432 |
| 10, one iteration | 0.800 | 2.419 | Failed stretch | 1339 |
| 12, three iterations | 0.192 | 1.269 | Passed | 1335 |
| 16, committed | 0.192 | 1.269 | Passed | 1335 |

Bytes include the newline from the script output. The limits are 1.5 for
both measures and zero detected flips. They are example defaults. Select
appropriate limits before evaluating your own asset. The weight difference
is the sum of absolute changes across joint influences along a bind edge.
A hard boundary can be intentional. Stretch is relative to bind length.

To reproduce the first render, pipe the first seven lines of the script
followed by these three requests into a fresh `./app serve`. Decode the
last result's `image_base64` as a PNG. For the second render, use all 16
lines and replace the two expected revisions with 8 and 9. Posing here is
a separate visualization step. Inspection leaves the authored pose unchanged.

```jsonl
{"jsonrpc":"2.0","id":17,"method":"object.set_visible","params":{"expected_revision":5,"object":0,"visible":false}}
{"jsonrpc":"2.0","id":18,"method":"rig.pose","params":{"expected_revision":6,"rig":0,"joint":1,"rotation":[0,0,-1]}}
{"jsonrpc":"2.0","id":19,"method":"observe.preview","params":{"width":192,"height":192,"samples":4,"camera":{"eye":[-0.4,1,4],"target":[-0.4,1,0],"focal_mm":50,"sensor_width_mm":36},"lights":[{"kind":"directional","direction":[-0.4,0.85,0.45],"intensity":5,"color":[1,0.9,0.75]}]}}
```

## Choose a route

Call `workflow.discover` with no parameters for the profile list, then
supply `profile` for a short guide and registered operation names. Use
`protocol.discover` for the exact schemas. These routes are suggestions.

| Profile | Starting point | When to change course |
| --- | --- | --- |
| static_prop | Hard-surface blockout and edge review | Sculpt organic props. Add UVs if textured. |
| game_character | Block out, sculpt, retopologize and transfer detail | Start with a compatible cage if available. Confirm the runtime budget and test bends before committing to detailed maps. |
| cinematic_character | Fit a base mesh and test expressions | Sculpt unfamiliar anatomy first. Review the silhouette at shot distance and test motion in playback. |

A stage in a guide does not imply an available automatic tool for that stage.
The operation list contains available entry points. Use a different route
when appropriate and run the same checks afterward.

## Inspect and revise

```jsonl
{"jsonrpc":"2.0","id":1,"method":"workflow.discover","params":{"profile":"game_character"}}
{"jsonrpc":"2.0","id":2,"method":"workflow.inspect","params":{"object":0,"profile":"game_character","joint":1,"max_gradient":1.5,"max_stretch":1.5}}
```

Use a live source object. An entity with matching numeric `scene_id` in
`intent.store` can carry a role such as `workflow.game_character`. The
stored role survives project reopen. Missing or conflicting roles require an
explicit profile. An override is reported and never rewrites intent.
Use `expected_revision` to reject stale reads.

- A character without a rig returns a blocker. Select a rig explicitly if
  several share the source. Supply a joint to test motion. Omitted joints
  remain unchecked. A static prop rejects rig parameters.
- A source cage that no longer matches the captured bind positions or output
  connectivity needs review before rebinding. Preserve the original weights.
- The sweep delegates to `rig.validate` with its joint, axis, angle and sample
  limits. Replay on the same scene and branch at the indicated revision.
  Edge witnesses are bind vertex pairs. The first maximum step is indexed
  from zero through the sample count. A gradient is independent of pose.
- Treat causes as hypotheses. Inspect the reported region. Try a candidate
  on a branch, repeat checks on the same pose and protected controls, then
  commit, discard or undo. Global smoothing can destroy necessary motion.
- A passing sweep still returns `review_required`. This example tests a
  synthetic failure, not character quality. A single joint cannot certify
  combined poses. UV coverage warnings do not measure UV quality. Texture
  bake freshness, full dependency invalidation, visual approval, runtime
  delivery and independent unfamiliar-brief trials remain outside this check.

## Track surface attachments through edits

Pin a prop, accessory or marker to the surface vertex it was authored
on by passing its world anchor to `workflow.inspect`. Inspection
re-measures the evaluated vertex in world space, so sculpt, transform
and remesh edits surface as measured drift instead of silently
detaching the attachment:

```json
{"jsonrpc":"2.0","id":3,"method":"workflow.inspect","params":{"profile":"static_prop","object":0,"camera":[0.5,0.5,5],"attachments":[{"name":"badge","vertex":6,"anchor":[0.5,0.5,0.5],"tolerance":0.01}]}}
```

Each of up to 64 attachments reports `attached`, `detached` (drift
past its declared tolerance, default 1 mm) or `missing` (object or
vertex gone), plus `drift_m`, the current world point and the anchor.
Detached or missing attachments block readiness. Supplying a world
`camera` eye also casts an occlusion ray to each current point:
`occluded` with the occluding object/face warns without blocking,
since a hidden attachment may be intentional. Without a camera,
`attachment_occlusion` stays in `unchecked`. Anchors are caller data
kept outside the project, like bake baselines; re-anchor deliberately
after an intended move. Occlusion uses visible evaluated geometry and
alpha cutouts, not a rendered frame, so it does not measure how much
of an attachment-sized prop would show.

## Build a cage from a sculpt

For a tubular segment, [preview the guide rings](trials/cage/README.md) with `retopo.preview`. Resolve missed or ambiguous spokes before `retopo.create`. Check a stored vertex with `retopo.inspect`, then run `uv.report`, `uv.bake` and a new bind and pose test. The strip has two open ends.

## Transfer sculpt detail

Use [uv.bake](trials/bake/README.md) to inspect a high surface against a UV cage. Request maps only when needed. Check `complete` before accepting a transfer, then pass the returned `workflow_bake` record as `bake` to `workflow.inspect` to detect later edits.

## Invalidate an external bake after an edit

For an external projection bake, keep the original input record alongside
the approved map. Pass the low-resolution target as `object`, and the high
surface as `bake.source`. The caller must supply current digests of the
external map bytes and the complete recipe. Include cage parameters,
projection settings, normal and tangent conventions and any other inputs
outside the two evaluated surfaces in the recipe digest. No image transfer
is needed. Example request after unwrapping target 1, using fixture IDs:

```json
{"jsonrpc":"2.0","id":1,"method":"workflow.inspect","params":{"profile":"static_prop","object":1,"bake":{"source":0,"recipe_digest":"test:recipe","map_digest":"test:map"}}}
```

1. At bake time, capture `result.bake.current`. Confirm that the baker saw
   that same scene revision. The first response says `baseline_required`.
2. After an edit or a fresh open, send the saved record as `bake.baseline`
   with the current input digests. Compare inside the same asset lineage.
   The record is external to the project and contains object IDs by digest.
3. On `stale`, inspect `changed` for source or target geometry, target UVs,
   recipe or map differences. Restore an unintended change or review a new
   bake before replacing the baseline. A map-only change needs review even
   when the geometry is identical.
4. On `unknown`, resolve the reported coverage gap. Missing UVs, subdivided
   targets and surfaces above 262,144 evaluated vertices or triangles per
   object cannot establish freshness. An invalid baseline rejects the request.

`unchanged` only means these inputs match. Blood reads evaluated positions,
connectivity, world transforms and the target's per-corner UVs. Moving both
objects together conservatively invalidates world-space inputs. It does not
read the external files, verify image quality or execute a bake. The compact
fingerprints are change indicators, not authentication. A caller that forgets
to update external digests can miss changes. Omitting `bake` preserves the
original workflow report.

Run `blood test -k B25` and
`python3 tools/test_agent_alpha.py McpAdapter.test_workflow_bake_fresh_process_and_sculpt`
to exercise the checks, including a fresh process, a source sculpt and undo.

### Test facial loops before detailing

For a frontal character cage, use `retopo.apertures` on selected face spans,
hide the preserved source, then drive the returned controls with
`rig.blend_weight` and `rig.pose`. Call `retopo.gaps` after each change.
Inspect the face reported by `stretch_face` and review a render alongside
the measurements. The [facial loop trial](trials/apertures/README.md)
includes guide selection, constraints, a replay and limits of the tests.

For eyelids, the optional `globe` guide adds an eye and a thick lid margin.
Check signed clearance, max penetration, rim excess clearance, seam gap and the bounded penetrating face IDs at intermediate weights as well as closure; a deliberate defect should appear in those IDs before repair. The
[two-head trial](trials/lids/README.md) includes a deliberate penetration,
the repair and close-up renders.

For a contoured socket, add the optional brow, fold and lower offsets to
a fitted close patch. Compare the boundary angles, stretch and clearance
with a straight control, then inspect the corners in a close-up. The
[imported head trial](trials/socket/README.md) shows why a wider patch
can look smoother even when the mean boundary angle is higher.

For eye motion, set socket.follow, use rig.pose on each returned gaze_joint
and keep blinking with the original shape controls. Inspect posed clearance
and lid_midpoint. The [gaze trial](trials/gaze/README.md) shows how to use
socket.repair, check unresolved corners and test combined poses.

To animate expressions, enable performance on retopo.apertures and bind
the returned shapes with rig.shape.N tracks alongside the joint tracks.
The [reaction trial](trials/performance/README.md) includes an editable
project, frame-by-frame checks and a short rendered loop.

[Kite](trials/kite/README.md) transfers the same 12 tracks to an original
stylized pilot with a different skull, muzzle and eye spacing. Use the
native example to change the head sections, inspect a blink and verify
clearance on the reopened project.
