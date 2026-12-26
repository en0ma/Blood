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

## Implemented: thin slice (protocol.blood, M12)

`protocol_dispatch(scene, request_text) -> response_text` is a pure,
transport-independent JSON-RPC 2.0 endpoint over a typed operation
registry (`operation_registry()`), so CLI, socket, Python and MCP
adapters can wrap it without re-implementing semantics.

- Discovery: `protocol.discover` returns protocol version, units
  (meters), coordinates (right-handed, Y up), limits and every
  operation with typed parameter schemas, paginated by offset/limit.
  Discovery serializes the same table dispatch validates against.
- Example operations include `scene.describe`, `object.create_box`,
  `object.create_plane`, `object.duplicate`, `object.set_transform`,
  `object.set_visible`, `object.reparent`, `object.inspect`,
  `boolean.create` (union/intersection/difference), `query.raycast`,
  `transaction.batch`. Each wraps the real Scene API; results carry the
  new scene revision and stable object IDs.
- Optimistic concurrency: mutations require `expected_revision` equal
  to the current revision; reads accept an optional guard. Stale
  requests reject with code -32001 and the current revision in
  `error.data`, without mutating.
- Atomicity: one scene checkpoint covers the entire transaction.
  Children use the same validation and dispatch as standalone requests.
  The batch owner restores its snapshot on the first failing child. A failed
  operation or `transaction.batch` (entries guard on the revision the
  previous entry produced; nested batches reject; 256-entry limit)
  restores the exact prior state, revision counters included, because
  the intermediate state was never exposed. Checkpoint generation still
  advances, invalidating earlier receipts/checkpoints.
- JSON-RPC framing: single requests, batches (independent entries,
  order preserved) and notifications (execute, no response; empty
  return text). Named params only; unknown request fields, unknown
  parameters, duplicate JSON keys and wrong types reject explicitly.
  Error codes: -32700 parse, -32600 invalid request, -32601 unknown
  method, -32602 invalid params, -32001 stale revision, -32002 engine
  rejection.
- JSON layer: strict RFC 8259 parser (no leading zeros, no
  NaN/Infinity, finite numbers only, full string escapes with surrogate
  pairs) bounded to 1 MiB input, depth 64, 65536 nodes; canonical
  encoder (insertion key order, integer form for integral numbers,
  shortest round-trip floats), so identical request streams produce
  byte-identical responses.

### Limitations of this slice

- Transport landed in the agent alpha (`server.blood` AgentSession +
  `blood-engine serve` stdio, CLI, MCP adapter; see
  `docs/agent-alpha.md`). Still no authentication or multi-scene
  routing; one scene per server process.
- No object delete in the engine: `object.set_visible(false)` is the
  removal mechanism and discovery says so.
- No local references inside batches (entries use real IDs and the
  evolving revision), no idempotency keys, jobs, preview/branch
  sessions, or durable project sessions. See [rendering](rendering.md) for the
  implemented render and observation operations.
- IDs and revisions are JSON numbers, exact up to 2^53-1.
- A standalone mutation or atomic batch still clones the full scene.
  A batch of N mutating children now takes one protocol snapshot
  instead of N + 1. This count excludes internal engine allocations.
  No wall-clock speedup has been measured.
