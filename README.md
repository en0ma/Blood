# Blood

An independent, headless, Cinema 4D-class 3D engine written in native
[Blood](https://github.com/anomalyco/blood), designed to be driven by external
agents: agents own creative intent, the engine owns geometry, evaluation,
rendering and observation.

> **Pre-alpha.** Use `protocol.discover` to inspect the running build.
> Agents can author geometry, materials and animation, render previews
> and inspect observations. Scene JSON is a baked export snapshot of
> evaluated content for delivery and inspection, not the save format:
> editable projects save and reopen as authored `blood-project/1`
> documents. See the
> [production review](docs/production-review.md) for proposed release gates.

## What exists today

- Scene document with stable entity IDs, hierarchy, typed properties,
  revision-guarded transactional mutations and deterministic evaluation.
- Mesh topology, primitives, polygon modeling operations, subdivision,
  splines and parametric surfaces, UVs and per-face material bindings.
- Solid geometry and Booleans (union / intersection / difference) with
  coplanar ownership, provenance, mixed materials and atomic batches.
- CPU rendering with sampled direct lighting, material graphs, PNG/PPM
  previews and synchronized observations. Separate BVH/TLAS paths exist.
- Animation curves, MoGraph, rigging, rigid bodies and simulation primitives.
- Native tests, executable smoke scenes and reference artifacts in CI.

## Roadmap

Capability-driven, tracked in GitHub issues: the
[engineering roadmap (#103)](https://github.com/en0ma/Blood/issues/103)
covers M01–M29. M14 checks integration and M29 checks creative workflows
across six domains. A capability is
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

See the [tools guide](tools/README.md) for the Python clients, tests,
benchmarks and creative trials, and how to call the native engine directly.

## Building

Requires Blood v0.0.30 and Clang 16+.

```sh
blood test    # native test suite
blood check   # type check (cold ~1GB RSS; see docs/check-memory.md,
              # or python3 tools/blood_check.py to seed/serialize)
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
- `docs/surface-regions.md` — persistent surface regions, protected scoped sculpt, rebinding (#400)
- `docs/deformers.md` — deformer stack, sculpt layers, array/symmetry generators (M19)
- `docs/mograph.md` — cloners, distributions, effectors and fields (M04)
- `docs/rigging.md` — skeletons, skin weights, FK/IK, blend shapes, constraints, retargeting (M07/M24)
- `docs/rendering.md` — sampled PBR rendering, lights, cameras, AOVs, render/observe protocol ops (M10)
- `docs/mechanism.md` — mechanical assemblies and kinematics: editable bicycle/cargo tricycle, rolling/crank/gear/steering evaluation (A19)
- `docs/body.md` — full-body anatomy construction, landmarks, joint regions, pose stress and physique revision (A20, #413)
- `docs/cameras.md` — physical camera, lens distortion, depth of field, exposure, rigs and takes (M17)
- `docs/tracking.md` — cinematic subject tracking: constraint-solved side/close/overhead shots, planned vs unexpected occlusion, reversible takes (B19)
- `docs/dynamics.md` — rigid-body dynamics, colliders, solver and scene binding (M08)
- `docs/simulation.md` — XPBD cloth, soft bodies and particle emission (M09)
- `docs/particles.md` — particle emitters, forces/fields, trails, cache/seek, instanced rendering (M21)
- `docs/fluids.md` — MAC smoke/fire, PIC/FLIP liquid, SDF volumes, volume rendering, cache/seek (M23)
- `docs/cloth-hair.md` — garment cloth, mesh colliders, tearing, hair grooming (M22)
- `docs/interchange.md` — OBJ/MTL, glTF, STL, PLY and native scene JSON import/export (M13)
- `docs/perception.md` — BVH spatial queries and structured defect inspection (M11)
- `docs/splines-text.md` — spline depth, stroke + user-supplied outline-font text, sweep/wrap and title paths (M18)
- `docs/materials.md` — shade node graphs, procedural/image textures, presets (M15)
- `docs/project.md` — authored project save/open, atomic file transport, staged reopen, session undo (Gate A, M13)
- `docs/performance.md` — scale fixtures, transaction-cost budgets and measured actuals (M26)
- `docs/gate-a-turntable.md` — Gate A product-turntable fixture: branch/reopen/defect-repair evidence and measurements (#172/#169)
- `docs/gate-b-title.md` — Gate B 120-frame title fixture: deterministic frame sequences, per-frame AOV manifests, chunked sequence jobs (#172/#168)
- `docs/agent-alpha.md` — install/connect on-ramp
- `docs/agent-authoring.md`, `docs/agent-protocol.md` — agent interface, implemented protocol, branches/idempotency and cooperative background jobs with cost reporting (Gate A, M12/M28)
- [Production workflows](docs/workflow.md) — discover routes, diagnose a weighted limb, preview a repair and reopen the project (#539)
- `docs/measurement.md` — B04/B05 spatial measurement (#399): surroundings, support/clearance/alignment, physical vs apparent ratios
- `docs/relationships.md` — persistent hinge/distance mechanical relationships, residuals, priority conflicts, rebind (B18 #411)
- `docs/agent-benchmark.md` — B16 external-agent usability baseline (#403): scripted occluded-target task, measured calls/bytes/correctness, published failures
- `docs/animation.md` — curves, tangents, layers, clips and parameter bindings (M06)
- `docs/primitives.md`, `docs/semantic-world.md`, `docs/core-boundary.md`

## License

Copyright © 2026 Enehizena Lawrence. All rights reserved.

This repository is public for viewing purposes only. No license is granted
to use, copy, modify, merge, publish, distribute, sublicense or sell copies
of this software, in whole or in part, without prior written permission
from the copyright holder. See `LICENSE`.
