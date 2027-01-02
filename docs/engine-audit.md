# Blood engine audit after #661

Baseline [96586e6](https://github.com/en0ma/Blood/commit/96586e64aae5772c76d8496843c84160a9238019). This review covers native source, tests, the RPC catalogue and trial evidence. Only the rendering experiments below were remeasured here. The baseline has 393 root Blood files including 207 test files, 401 discoverable operations and 38 Python files under tools. Operation counts measure surface area. Acceptance requires finishing work with those operations.

## What can an agent finish today?

| Workflow | Evidence in the repository | Remaining acceptance work |
| --- | --- | --- |
| Author and revise | [Protocol](../protocol.blood) exposes discovery, revision guards, history, scene and project restore and observation. | Take an independently authored project through save, reopen, conflicting edits, repair and delivery. Verify IDs, dependencies and output across processes. |
| Model, sculpt and surface | Booleans, curves, lathes, subdivision, [masked reference sculpting](../reference_sculpt.blood), [creative operations](../creative_operations.blood), UV unwrap and [cage baking](../surface_bake.blood) are native. [Kite](trials/kite/) exercises protected edits on a rig. | Repeat on a continuous character mesh with independently authored weights. Check seams, silhouette, brush falloff and deformation through extreme poses. Repeat the same brush controls on a prop. |
| Rig, animate and review | Binding, tracks, MoGraph seek comparisons, sequence rendering, [AVI export](../sequence_export.blood), [audio](../audio.blood) and [native frame review](../sequence_review.blood) support edit and replay. | Compare uninterrupted and restarted shots across arbitrary frame windows. Verify temporal history, motion blur and flicker across cuts and retimes. |
| Simulate | Physics, particle and fluid seek, caches, cloth, hair, [liquid–rigid coupling](../fluids.blood) and simulation validation exist. | Demonstrate coupled motion, collision and cache invalidation after upstream edits. The [SOLA](trials/sola/) fill is a static profiled mesh. A moving container needs a separate slosh test. |
| Light and render | [Direct optics](../lighting.blood), [GI](../gi.blood), sun and sky, HDR environments, physical camera and rolling shutter, ACES, AOVs, EXR and convergence checks exist. Parallel CPU traversal uses scene and mesh hierarchies. [GPU dispatch](../gpu_render.blood) supports an optional [OpenCL runner](../tools/blood_gpu_runner.c) and CPU fallback. | Validate nested dielectric interfaces, transparent shadows and temporal convergence against independent references. Demonstrate real GPU execution before claiming GPU throughput. |

Older gap lists predate several of these implementations. In particular, seeing a liquid mesh through glass establishes visibility. The direct optical path tracks one interior at a time and approximates shadow transmission. It cannot establish correct nested transport from that image alone.

## Next experiments in priority order

1. [SOLA lighting and cost](trials/sola/#independent-light-sampling) isolates the cap light budget and unnecessary scene copies. Keep the automatic budget for previews. Check the finer grid on a second reflective product and a moving camera before changing defaults.
2. Freeze lighting, camera and seed. Vary shoulder tessellation and normal interpolation separately. Then compare an empty shell, liquid alone and both together. Track reflection steps, dark bands and contact continuity through a turn. Use the result to decide between geometry and medium handling changes.
3. Measure direct and GI paths separately on opaque, glass and instanced scenes. Record warm and cold p50/p95, peak memory, rays and image error on a dedicated runner. Check 10,000 instances and 10 million triangles under [#169](https://github.com/en0ma/Blood/issues/169). A tiny preview cannot certify production throughput.
4. Run the product, motion graphics, architecture, character, simulation and broadcast fixtures through independent delivery review. Keep the ten-brief creative review and authoring, motion and scale gates on [#103](https://github.com/en0ma/Blood/issues/103) open. Verify [sequence quality](https://github.com/en0ma/Blood/issues/159) on finished shots.

## Python ownership

Use the [client inventory](../tools/README.md) when retiring code. Keep transport, compiler wrappers, independent measurements, brief data and replay clients. Audit exposure search loops, mirrored scoring and cyclist image processing for shared decisions. For each shared operation, capture a failing trial, implement a discoverable native operation with observable results, migrate callers and remove the old implementation after a second brief passes. Keep independent test oracles separate from production logic.
