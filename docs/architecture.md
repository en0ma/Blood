# Agent-native cinematic engine

Goal: independent, headless Cinema 4D-class production engine in Blood, with functional parity as a long-term target, not binary compatibility. Use public SDK documentation as behavioral reference; do not copy proprietary implementation.

References:
- https://developers.maxon.net/docs/py/2026_2_0/
- https://developers.maxon.net/docs/cpp/
- https://github.com/anomalyco/blood/blob/dev/skills/blood/SKILL.md

## Architecture
Scene document owns stable entity IDs, hierarchy, typed properties, assets, timeline and revision. Mutations are transactional; evaluation is a deterministic dependency graph with dirty propagation. Plugins register versioned schemas and evaluators. Headless CLI and JSON-RPC precede MCP and Python bindings.

## Spatial contract
Right-handed coordinates, Y up, meters, radians, camera looks along local -Z. Image origin top-left, pixel centers at half-integers. Depth is positive camera-space axial distance in meters, distinct from ray distance. Explicit invalid/background mask. Each observation carries scene revision, frame, camera ID, intrinsics, extrinsics, resolution and pass definitions. RGB, linear depth, world normals, object IDs, material IDs, motion vectors and visibility masks must align pixel-for-pixel. Expose projection/unprojection, raycasts, bounds, visibility and screen coverage. Preserve stable IDs across renders.

## Parity backlog (all unimplemented initially)
- Scene hierarchy, transforms, undo, layers, takes, selection, typed properties
- Mesh topology, primitives, editing, UVs, splines, generators, deformers, subdivision, sculpting
- MoGraph cloners, effectors, fields, procedural graphs
- Cameras, lights, PBR materials, textures, shader graphs, CPU/GPU rendering, AOVs, color management
- Animation curves, constraints, rigs, IK/FK, skinning, motion tracking
- Rigid/soft bodies, cloth, particles, fluids, volumes, hair
- Asset registry, import/export (glTF, USD, Alembic, OBJ, EXR), plugin SDK
- Agent transactions, observations, spatial queries, render comparisons, rollback

## Delivery gates
1. Math and camera projection: round-trip and coordinate convention tests.
2. Scene graph and mesh primitives: stable IDs, hierarchy, transform and topology tests.
3. CPU reference renderer: actual RGB/depth/normal/ID artifacts, occlusion and projection golden tests.
4. Agent API: create/edit/render/inspect loop, revision checks, rollback and artifact retrieval.
5. Materials, lighting, procedural modeling, animation, simulation, interchange and accelerated renderer.
6. Expand parity matrix to operation-level tests against documented behavior. No feature marked supported until implemented and tested.

CI must compile, lint and test; render tests must upload real artifacts once renderer exists. No claim of full parity until coverage is demonstrated. Blood is pre-alpha; pin compiler and isolate toolchain changes.
