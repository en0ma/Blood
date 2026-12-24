# Agent-first authoring
This specification clarifies docs/semantic-world.md: natural-language generation is not the core product. Users brief external agents; agents operate a general-purpose Cinema 4D-class headless authoring engine. Semantic descriptions and constraints are optional agent-authored data, not mandatory inputs to modeling. No embedded LLM is required.

## Two equal APIs
Authoring: granular editable topology, transforms, procedural graphs, materials, lights, cameras, animation, rigging, simulation, rendering and plugins. Perception: evaluated world geometry, spatial relations, metric distances, contact, occlusion, visibility, projection, depth, normals, lighting evidence and temporal queries. Both operate on the same revision and frame. Return stable entity/component IDs, units, coordinate spaces, tolerances, provenance and unknown states. Distinguish authored metadata, measured facts and agent inference.

## Agent autonomy
External agents interpret briefs, plan operations, choose tools, inspect evidence, evaluate artistic intent and apply targeted edits. The engine supplies deterministic measurement and actual render artifacts, not fabricated semantic understanding. RGB/video remain essential for subjective appearance; structured spatial evidence complements them and avoids requiring screenshots for every measurement.

## Acceptance
An external agent builds a scene using granular tools without a natural-language scene generator. It can detect and repair deliberate scale, placement, topology, occlusion, lighting and animation defects using structured queries and actual renders. Test world-space vs projected scale, road connectivity, mesh openings, ground contact, shadow visibility and frame-dependent collisions. Verify edits preserve unrelated entities. Feature parity remains a long-term target, not a claim of current implementation.
