# Agent-first protocol (proposed)
External agents own creative intent; the engine owns deterministic authoring, evaluation and evidence. No mandatory language model or natural-language generator.

## Interfaces
Native Blood core with one versioned typed operation registry. JSON-RPC persistent sessions are the initial remote transport; CLI, Python and MCP adapt the same registry. C ABI is a later integration boundary. Do not expose thousands of MCP tools: discover, scene, execute, query, observe, evaluate, validate, render, compare, transaction, assets, script. Discovery returns paginated operation schemas, units, defaults, limits, side effects, supported capabilities and examples. Unknown/unimplemented operations fail explicitly.

## Execution
Requests carry scene ID, expected revision, operation IDs and typed arguments. Atomic batches support local references to created entities; stable opaque IDs survive edits. Return revision, created/changed IDs, diagnostics and structured errors. Separate authored state from evaluated state and observations. Preview/branch/commit/rollback; reject stale revisions, support idempotency keys for retryable mutations. Multi-agent writes use optimistic concurrency and explicit conflict handling. Long jobs return handles with progress, cancellation and artifact manifests. Scripts are sandboxed with resource limits and explicit filesystem/network capabilities; never execute arbitrary host shell by default.

## Perception
Query scopes by entity, component, region, camera, frame and revision. Return units, coordinate spaces, tolerances, validity, provenance and unknown states. Support bounds, topology, distance, contact, raycast, projection, occlusion, visibility, lighting and temporal metrics. Distinguish geometric truth from authored semantic tags and inferred labels. Observation bundles contain actual RGB/depth/normals/IDs and camera metadata; large buffers use artifact handles, not JSON arrays. Return compact summaries first and allow progressive drill-down. Render evidence is necessary for subjective appearance.

## Example acceptance
External agent creates road network and buildings through typed operations, queries connectivity and geometry, detects deliberate missing window, patches only affected entity, compares revisions and verifies actual render. Second fixture checks giant/human/goat world dimensions, projected scale, occlusion, ground contact and lighting. No claim of implemented features until tests pass.

## Build sequence
Spatial kernel -> scene IDs and transactions -> operation registry and typed batch execution -> query engine -> CPU renderer and observation manifests -> JSON-RPC/CLI -> MCP/Python -> expand authoring parity. Keep transport independent of renderer and agent provider.
