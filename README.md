# Blood

An independent, headless, Cinema 4D-class 3D engine written in native
[Blood](https://github.com/anomalyco/blood), designed to be driven by external
agents: agents own creative intent, the engine owns geometry, evaluation,
rendering and observation.

> **Status: pre-alpha, in active development.** The scene document, mesh and
> solid-geometry core, CPU reference renderer and observation passes work and
> are tested. Production solid Booleans (roadmap M01) are the current focus.
> The agent authoring protocol, asset interchange and several simulation and
> character capabilities are not implemented yet. No feature should be assumed
> supported until it is implemented and tested.

## What exists today

- Scene document with stable entity IDs, hierarchy, typed properties,
  revision-guarded transactional mutations and deterministic evaluation.
- Mesh topology, primitives, polygon modeling operations, subdivision,
  splines and parametric surfaces, UVs and per-face material bindings.
- Solid geometry and Booleans (union / intersection / difference) with
  coplanar ownership, provenance, mixed materials and atomic batches.
- CPU reference renderer: PBR lighting, BVH acceleration, shadows,
  reflections, and synchronized observation output (RGB, depth, normals,
  object/material IDs) as PPM/CSV artifacts.
- Animation tracks, deformers, rigid-body and simulation primitives.
- 290+ native tests plus executable smoke scenes, run in CI on every push.

## Roadmap

Capability-driven, tracked in GitHub issues: the
[engineering roadmap (#103)](https://github.com/en0ma/Blood/issues/103)
covers M01–M14, from production solid geometry through MoGraph, animation,
rigging, simulation, production rendering, agent perception and authoring,
extensibility/interchange, and final production acceptance. A capability is
only closed when its acceptance criteria are verified on `main`.

## Agent alpha: install and connect

```sh
sh install.sh                 # toolchain (checksum-verified) + build + install
blood-engine discover        # typed operation registry
blood-agent script ~/.local/share/blood/examples/district.jsonl
```

Agents connect over MCP (`blood-mcp`, tools generated from the registry)
or raw line-delimited JSON-RPC (`blood-engine serve`). See
`docs/agent-alpha.md` for the on-ramp and honest alpha limits.

## Building

Requires Blood v0.0.22 and Clang 16+.

```sh
blood test    # native test suite
blood check   # type check
blood lint    # lint
blood build   # build the executable
blood run     # render the reference scene (PPM/CSV artifacts)
```

CI pins the Blood toolchain version and verifies its checksum; see
`.github/workflows/ci.yml`. Blood itself is pre-alpha, so the compiler
version is pinned deliberately and upgraded in isolation.

## Design principles

- Native Blood throughout; no proprietary code or binary compatibility.
  Public SDK documentation is used as a behavioral reference only.
- Deterministic, general-purpose authoring: revision guards, atomicity,
  attributes and provenance are preserved across operations.
- Authored and evaluated state are kept separate; external agents own
  creative intent.
- Correctness evidence over claims: analytical fixtures, manifold and
  volume checks, and CI on merged `main` gate every capability.

## Documentation

- `docs/architecture.md` — architecture, spatial contract, delivery gates
- `docs/solid-booleans.md` — Boolean implementation notes and evidence log
- `docs/uv-attributes.md` — UV unwrap/packing, attribute domains and propagation (M03)
- `docs/modeling.md` — modeling operations and remaps (M02)
- `docs/mograph.md` — cloners, distributions, effectors and fields (M04)
- `docs/rigging.md` — skeletons, skin weights, FK/IK and skinning (M07)
- `docs/rendering.md` — sampled PBR rendering, lights, cameras, AOVs, render/observe protocol ops (M10)
- `docs/dynamics.md` — rigid-body dynamics, colliders, solver and scene binding (M08)
- `docs/simulation.md` — XPBD cloth, soft bodies and particle emission (M09)
- `docs/interchange.md` — OBJ/MTL, glTF, STL, PLY and native scene JSON import/export (M13)
- `docs/perception.md` — BVH spatial queries and structured defect inspection (M11)
- `docs/splines-text.md` — spline depth, stroke-font text, sweep/wrap and title paths (M18)
- `docs/materials.md` — shade node graphs, procedural/image textures, presets (M15)
- `docs/agent-alpha.md` — install/connect on-ramp
- `docs/agent-authoring.md`, `docs/agent-protocol.md` — agent interface design and implemented protocol
- `docs/animation.md` — curves, tangents, layers, clips and parameter bindings (M06)
- `docs/primitives.md`, `docs/semantic-world.md`, `docs/core-boundary.md`

## License

Copyright © 2026 Enehizena Lawrence. All rights reserved.

This repository is public for viewing purposes only. No license is granted
to use, copy, modify, merge, publish, distribute, sublicense or sell copies
of this software, in whole or in part, without prior written permission
from the copyright holder. See `LICENSE`.
