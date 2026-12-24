# Semantic world construction and cinematic perception

The engine must support description-driven creation, inspection and targeted correction of persistent worlds, not just render geometry. This is a requirements specification; capabilities are not implemented by this document.

## Intent and evidence
Maintain a versioned semantic specification separate from evaluated geometry. Stable entity IDs link descriptions, constraints, assets, geometry, animation and observations. Agents decompose natural language into typed scene operations and constraints; preserve ambiguity and distinguish hard requirements from aesthetic preferences. Each constraint reports pass/fail/unknown, measured evidence, tolerance and scene revision. Never infer unseen geometry from a beauty image alone. Agents may inspect alternate cameras, isolated objects, sections, topology and numeric measurements. Edits are transactional with targeted regeneration and rollback.

## City acceptance scenario
Create a district with connected road graph, junctions, sidewalks, plots, houses, entrances and utilities. Road endpoints and junctions must connect within tolerance; report disconnected components, grade discontinuities, intersections and inaccessible entrances. Houses have floor count, dimensions, roof type, facade orientation, window and door count, materials and room relationships. Generate geometry from typed parameters and verify semantic counts against actual evaluated geometry and visibility. Deliberately omit a specified window, detect mismatch, repair only affected house and confirm unrelated IDs and geometry remain unchanged. Provide aerial, street-level and isolated inspection cameras. Use seeded generation and spatial indexing for large scenes.

## Scale and cinematic acceptance scenario
Example heights: giant 10 m, human 1.8 m, goat 0.9 m. Verify evaluated world-space bounds and ground contact; distinguish physical height from projected pixel coverage. Compare cameras at different focal lengths and distances; preserve world dimensions. Report occlusion, depth ordering, projected bounds, framing, contact and shadow visibility. Use explicit mass, gravity, material and collision parameters rather than assuming height determines physical behavior. Animate locomotion, contacts and camera tracking; inspect per-frame poses, penetration, foot sliding, motion vectors and temporal continuity. Lighting checks include shadow direction, exposure, clipping and visibility. Artistic quality requires agent review of real renders, not solely numerical thresholds.

## Agent loop
Describe -> compile intent -> validate constraints -> construct -> evaluate -> render synchronized RGB/depth/normals/IDs -> inspect spatial and semantic evidence -> propose targeted patch -> re-evaluate -> compare -> accept or rollback. Use revision guards and bounded iteration budgets. Return actual artifact paths and measurements; never fabricate render outputs or claim semantic correctness without evidence.

## Milestone gates
After spatial kernel and scene graph, implement semantic entity schemas, constraints, procedural building/road generators, observation queries, and a city fixture. Add scale fixture with simple proxies before detailed assets, then animation, physics and lighting. Full parity remains a long-term goal; distinguish proxy geometry from finished production assets.
