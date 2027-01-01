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
- Progressive discovery (B15 #115): the full listing above remains
  the compatible default. Cheaper levels compose with filters so an
  agent pays only for the schemas its task needs:
  `detail=categories` (namespace counts), `detail=names`,
  `detail=index` (name/mutates/summary), `detail=compact`
  (summary plus `name:type!`/`name:type?` params), then
  `detail=full` with `names=[...]` for exact per-operation schemas.
  Filters: `task` (every term must match name/namespace/summary;
  synonyms animation/sculpt/simulate/measure/save), `namespace`,
  `names` (max 64 exact; unknown names reject with suggestions),
  `mutates`, plus `offset`/`limit` over the matched set and
  `max_bytes` (256..1MiB) bounding the serialized response with
  `truncated`/`next_offset` continuation. Every level reports
  `total`, `matched`, `returned` and a deterministic
  `registry_pin` pin. CLI: `blood-engine discover --categories`,
  `--compact --task camera --max-bytes 4096`,
  `--name object.create_box,scene.describe`. MCP:
  `BLOOD_MCP_DISCOVERY=compact` exposes only `blood_discover` +
  `blood_call` (+ file tools) in `tools/list`; default MCP tool
  listing is unchanged. Measured sizes are recorded with the #403
  comparison in `docs/agent-benchmark.md`.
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

## Implemented: Gate A session depth (session_depth.blood, #171/#115)

`ProtocolSession` (behind `AgentSession` serve/script/MCP) adds, at
protocol version 0.2:

- **Typed batch references**: a `transaction.batch` entry may bind its
  result with `"as": "alias"`; later entries reference earlier result
  fields anywhere in params as `{"$ref": "alias.object"}` or typed
  `{"$ref": "alias.object", "$type": "object_id"}`. Forward refs,
  duplicate aliases, unknown fields and type mismatches reject; the
  alias map returns only on success. An entry omitting
  `expected_revision` guards on the staged revision. Nested batches,
  session operations and `project.open` reject inside a batch; the
  one-checkpoint atomicity above is unchanged.
- **Preview branches with project generation**: `branch.create`
  returns a typed handle `{branch, handle, generation, base_revision,
  project_id}`. Edits route via the `branch` param or
  `branch.checkout`; `branch.commit` is one undoable mainline step.
  Every successful `project.open` advances the slot generation: a
  branch created before the open is stale afterwards and routed edits,
  checkout and commit fail closed (-32006, retryable) — only
  `branch.discard`/`branch.list` still work. Two branches racing to
  commit: the first moves the mainline, the second conflicts unless
  `force` is explicit (force never overrides a generation change).
- **Idempotency keys**: mutating operations accept
  `idempotency_key`; identical retries replay the stored result with
  `idempotent_replay: true` without re-executing, key reuse with a
- Idempotency keys are journaled (M28) and capped at 1024 FIFO.
- **Multi-scene routing**: `scene.create/list/select/delete` (max 32
  slots), per-operation `scene` routing, per-scene/branch snapshot
  undo/redo (`scene.undo`/`scene.redo`).
- **Object delete**: `object.delete` tombstones the object (ID never
  recycled, tombstone round-trips through project save/open) with
  dependent cleanup reported in the result.
- Structured errors carry `error.data.kind` and `retryable` alongside
  reason and revision. New codes: -32003 idempotency conflict, -32005
  scene not found, -32006 branch conflict, -32007 branch not found,
  -32008 job not found, -32009 job conflict (retryable).
- **Conflict recovery contract (M12 acceptance depth, #115)**: every
  error also carries `error.data.current_revision` and
  `error.data.recovery = {action, retryable, reread, guidance}`, the
  identical object on serve, CLI script, MCP and HTTP (all forward
  the engine error verbatim; session framing errors use the same
  shape). Actions are distinct per conflict: stale revision →
  `reread_revision_and_retry`, idempotency conflict →
  `use_original_request_or_new_key` (not blind-retryable), branch
  conflict → `reread_branch_and_mainline`, job conflict →
  `poll_job_then_decide`, stream conflict →
  `inspect_stream_then_reopen`, session conflict →
  `inspect_session_then_retry`, unknown method → `rediscover`.
  `retryable` means re-read the named state, then re-issue the
  intent — never blind-retry the identical request. Conflicts apply
  nothing: scene, branch and recorded idempotent results are
  untouched, and the documented recovery then succeeds.
  `protocol.conformance` self-checks the contract
  (`conflict_recovery_contract`, `bounded_semantic_query`).
- **Background jobs with cost reporting**: `job.submit` pins a
  snapshot of the routed scene/branch bound to project generation and
  base revision, for `render.image`, `observe.buffers`,
  `render.sequence` (frame-chunked; manifest identical to one-shot),
  `io.export`,
  `sim.step`, `physics.step`, `scene.evaluate`, `animate.evaluate`
  and `mograph.evaluate`. Execution is cooperative and honest about
  the single process: there is no worker thread, `job.poll` advances
  bounded deterministic chunks (render rows, sequence frames,
  sim/physics steps) and
  `job.status` is a pure read. Read-only jobs observe the pin even
  after live edits; mutating jobs stage on the pin and commit
  atomically as one undoable step only if the live target is still at
  the base revision in the same generation, otherwise they fail
  closed with the live scene untouched. `job.cancel` stops at a chunk
  boundary retaining the checkpoint; `job.resume` continues it.
  Chunked render rows assemble byte-identically to a one-shot render
  (`Scene.render_image_rows`), and chunked stepping replays the same
  fixed steps. A reopen (generation change), slot replacement or
  branch discard makes outstanding jobs stale: poll/resume fail
  closed, status reports `stale`, cancel/list still work. Every
  handle carries deterministic cost: unit, units total/done, chunk
  size/count, estimated/work-done counters (pixels x samples, steps,
  evaluated faces), pinned object/face counts and result bytes;
  `max_units` rejects over-budget jobs at submit. `job.submit`
  honours `idempotency_key` (identical retry returns the original
  handle). Max 64 active jobs, 64 chunks per poll.

### Limitations of this slice

- Single-unit job kinds (evaluate/export/animate) cannot be
  interrupted mid-operation, only cancelled before their chunk runs.
  (Authentication, HTTP, streaming and restart recovery landed in
  M28 below.)
- See [rendering](rendering.md) for the implemented render and
  observation operations.
- IDs and revisions are JSON numbers, exact up to 2^53-1.
- A standalone mutation or atomic batch still clones the full scene.
  A batch of N mutating children now takes one protocol snapshot
  instead of N + 1. This count excludes internal engine allocations.
  No wall-clock speedup has been measured.

## Implemented: M28 agent workflow depth (agent_workflow.blood, #171)

- **Session journal / restart recovery**: `session.snapshot`
  serializes recovery state as `blood-session/1`
  (`{manifest:{digest}, payload}`): scene slots and preview branches
  as authored `blood-project/1` documents with exact revision
  counters, idempotency records (fingerprint + committed result),
  job descriptors with pinned/staged documents and resume hashes,
  handle counters and cost counters. `session.restore` validates
  digest, bounds, uniqueness, cross-project handle binding
  (branch/job `project_id` must match its slot) and resume hashes,
  decodes every document staged, replays render/sequence job
  checkpoints deterministically (chunked == one-shot, so pixels are
  recomputed, not journaled), then swaps the session atomically.
  A dirty live session requires `force`; `expected_project_id`
  guards cross-project restore. Retries after a lost response replay
  committed results after restart; branch commit and job
  cancel/resume keep their generation/base-revision meaning; handle
  counters never recycle. Slice 2 journals undo/redo stacks and
  open streams additively (below); older journals without those
  fields restore with empty history/streams. A scene/job whose
  authored state
  `blood-project/1` cannot persist yet (physics, cloth, ...) makes
  snapshot fail explicitly naming it. Journals travel as protocol
  text under the 1 MiB line, or via `session.journal_save/load`
  file transport (atomic temp/verify/rename) and the
  `blood-engine journal save|load` CLI verbs.
- **Session preview handles (#171)**: every `observe.preview`
  rendered through a session registers a typed handle
  (`blood-preview-session/1`, `preview_session.blood`) bound to
  scene slot, branch, project generation, revision, frame/crop/
  display mapping and an optional pinned `observation_handle`
  (#396). Bounded at 16 handles with TTL in session operations
  (`ttl_ops` default 256); `preview.list`/`preview.release` manage
  them, branch discard/commit releases branch handles, and
  `observe.pick` plus any mutation carrying `preview: {handle}`
  reject unknown/forged/expired/cross-scene/cross-branch/
  generation-stale/revision-stale handles before returning
  identity or applying an edit. Handles are session state only:
  a fresh process or journal restore starts with none. See
  [preview-picking](preview-picking.md).
- **Observation streaming**: `stream.open` pins a snapshot like a
  job (`kind: observe` render rows with `object_ids|depths|rgb|coverage`
  buffers, or `kind: sequence` frame manifests).
  `stream.next` produces numbered, checksummed chunks through a
  bounded unacked `window` (default 4, max 16): a full window
  returns `blocked` with no new chunks — slow-consumer backpressure
  instead of unbounded buffering. `stream.ack` frees the window;
  the final manifest chunk carries data-chunk count, digest over
  chunk checksums, and cost; acking it completes the stream.
  Reassembled chunks equal the one-shot observation/manifest
  exactly. (Slice 3 extends streams to temporal/GI/volume/particle
  observations and temporal/GI sequences; see below.) Generation
  change makes a stream stale: `next` fails
  closed (-32011), cancel/list still work. Max 16 open streams.
- **Cost reporting**: `session.cost` aggregates deterministic
  counters (operations, mutations, idempotent replays, jobs
  submitted, stream chunks/bytes, journal snapshots/restores) with
  active counts and limits, alongside per-job/per-stream cost on
  their handles and `max_units` budgets at submit/open.
- **Auth/HTTP**: native pure HTTP/1.1 parser, bearer-token
  authorization with project scoping (`x-blood-project` must match
  the configured project), and response writer in
  `agent_workflow.blood`; socket transport in `tools/blood_http.py`
  (`blood-agent http`, installed as `blood-http`). The token
  (`BLOOD_HTTP_TOKEN`) is mandatory — the server refuses to start
  without one; binds loopback by default; plain HTTP, so non-loopback
  exposure belongs behind TLS. Stdio stays local/unauthenticated.
- **MCP file tools**: filesystem effects stay out of the pure
  registry; the transport layer (`AgentSession.handle_line_fs`,
  used by serve/script/request) intercepts `project.save_file`,
  `project.open_file`, `project.inspect_file`,
  `session.journal_save`, `session.journal_load`, and the MCP
  adapter exposes them as explicit tools. MCP/CLI discovery now
  pages through the whole registry (it outgrew one 100-op page).
- **Plugin records/sandboxing basics**: authored records
  (`plugin.register/list/inspect/remove/data`) persisted in
  `blood-project/1` (omitted when empty; plugin-free documents stay
  byte-identical). Declared capabilities are allowlisted
  (`read_scene|mutate_scene|render|observe|io_export|io_import|jobs|stream`);
  unknown capabilities reject at registration and on project open.
  Data is bounded JSON (64 records, 64 keys, 64 KiB per record); a
  declarative evaluator in `data.evaluator` is schema-validated at
  registration and runs only through the isolated, fuel-bounded
  `plugin.validate`/`plugin.evaluate` interpreter — no host code
  execution. See `docs/plugins.md`.
- **Persistent project identity**: `project.set_identity` adopts a
  stable `project_id` surviving edits and save/open (digest stays
  content-derived); changing it forks and requires `force`. Until
  adopted, `project.save` derives the ID from content as before.
  New error codes: -32010 stream not found, -32011 stream conflict,
  -32012 session conflict.

### M28 slice 2 (agent_workflow2.blood, #171/#196/#197)

- **Stream + undo/redo journaling**: `blood-session/1` payloads now
  carry additive `streams` and per-slot/branch history fields.
  Buffered stream chunks journal verbatim with their checksums;
  restore re-validates sequence contiguity, window bounds, checksum
  recomputation, slot/project/generation binding and handle
  non-recycling before swapping, so a tampered chunk rejects with
  the live session untouched. Undo/redo stacks (main and branch)
  restore as authored documents, so undo after restart behaves
  exactly as before shutdown. Journals written before slice 2 (no
  `streams`/history fields) restore with empty history/streams.
  History/stream bytes count toward the 64 MiB journal bound; a
  dirty live session (including history- or stream-only dirt)
  still requires `force`.
- **Protocol conformance**: `protocol.conformance` returns a
  deterministic `blood-protocol-conformance/1` report: operation
  and mutating counts, a registry digest over the canonical
  registry JSON, and named checks (unique namespaced names,
  parameter schemas, dispatch-table parity, discovery pagination
  tiling, error-code allocation, workflow surface, transport/session
  limits). Adapters and external agents can pin the digest to
  detect registry drift.
- **Camera candidates (#196/#197 support)**: isolated preview
  branches are compared on matched frame evidence with
  `camera.candidate_compare` — every candidate must share one
  base revision and current generation; subjects are measured
  visible and isolated (coverage, centroid, bbox, margins, edge
  contact, visible fraction, silhouette overlap) at one
  resolution/seed, with residuals against agent-supplied targets
  and weights. The score ranks closeness to those targets; it is
  explicitly not a beauty score, and geometry digests plus
  changed-object IDs prove candidates differ only where intended.
  `camera.candidate_select` validates the whole set, then commits
  the selected branch as one undoable step and discards the rest;
  a moved mainline conflicts unless `force`. This is candidate
  measurement/selection support: composition continuity tracking
  (#196) and reference-camera pose solving/refinement (#197)
  remain their own slices.
- **HTTP hardening**: native parser rejects request-smuggling
  shapes (space before header colon, non-token header names,
  control bytes in values/paths, backslash/fragment paths,
  absolute-URI targets, `Expect`, non-JSON declared content type,
  leading-zero Content-Length); responses carry security headers
  (`cache-control: no-store`, `nosniff`, frame denial, no-referrer)
  and 429/Retry-After support. The Python transport adds per-client
  token-bucket rate limiting before auth (default burst 120,
  refill 60/s; `--rate-capacity`/`--rate-refill`), strict
  Content-Length validation before reading any body (411/400/413
  without unbounded reads), header count/size bounds, duplicate
  header rejection, socket timeouts and one request per connection.
- **External fixture**: `tools/agent_workflow_fixture.py` drives
  MCP tools/call (conformance, candidate compare/select, idempotent
  retry + key conflict, cancellable render job, stream
  backpressure, journal save) and then the CLI in a fresh process
  (discover, journal load, restored stream window) and emits an
  `agent-workflow/1` JSON evidence report.

### M28 slice 3 (agent_workflow3.blood, #171/#196/#197)

- **Multi-user HTTP + TLS**: named users with bearer tokens, roles
  (reader = read operations only, editor = + mutations, admin =
  + journal snapshot/restore and scene delete) and per-user
  project scopes. The authorization decision is native and pure
  (`http_authorize_user`/`http_role_allows` in
  `agent_workflow3.blood`); the socket adapter mirrors it, taking
  each operation's mutates flag from `protocol.discover` so there
  is no divergent table, and records a bounded audit trail (user,
  role, method, status; never tokens). Operators configure users
  with `--users-file`/`$BLOOD_HTTP_USERS_FILE`: a JSON list of
  `{name, role, projects, token_env}` -- tokens resolve from the
  environment, a raw token in the file rejects. Single-token mode
  remains one implicit admin. `--tls-cert`/`--tls-key` terminate
  TLS 1.2+ in the adapter (stdlib `ssl`); binding beyond loopback
  without TLS refuses to start unless `--allow-plain-nonloopback`
  is explicit. Sessions are still one engine process per server;
  per-user session isolation is a later slice.
- **Composition continuity (#196)**: `composition.continuity`
  measures an ordered shot list (1..64 shots, each with its own
  camera/time/animation) on matched observation evidence:
  per-subject visible/isolated coverage, centroid, margins and
  headroom, hierarchy cues reported individually (coverage share,
  luminance contrast, mean depth), negative-space clearance and
  centre from a mask distance transform, and silhouette overlap.
  Transitions report centroid drift, screen direction, coverage
  ratio and headroom change per subject, with violations against
  agent thresholds; declared cuts (`cut_before`) reset continuity
  checks, and hidden subjects are flagged uncertain rather than
  passed. Measurement only -- no beauty score, nothing moves.
- **Camera pose solving (#197)**: `camera.pose_solve` recovers
  pose (and optionally focal length) from 6..512 supplied 2D-3D
  correspondences by robust Levenberg-Marquardt: Huber weighting,
  MAD outlier rejection with refit, deterministic holdout RMS
  (every 5th point), locked position/focal support, and explicit
  planar-ambiguity warnings / collinear rejection from the point
  covariance spectrum. It returns residuals, inliers/outliers and
  a `physical_camera` object for branch preview + candidate
  select; the live scene is never mutated. Automatic landmark
  detection from a reference image remains a later slice --
  correspondences are agent-supplied.
- **Reference-guided rig sculpt**. Send `rig.sculpt_preview` a live
  `rig`, bind `vertex`, brush `radius` in bind-space metres, per-axis
  `max_delta` in metres, `max_edge_ratio` from 1 to 2 and 1–4 `views`.
  Each view supplies a physical `camera` and the desired center pixel
  `u,v` from the upper left. Set `width,height` explicitly when the frame
  differs from 1920 × 1080. Limit components are nonnegative and no
  larger than the radius. Zero locks that bind axis. Use a current rig
  with a visible output, a matching source and no subdivision, displacement
  or modifiers on those meshes. The limit is 100,000 bind vertices.
  The brush floods connected unlocked vertices inside the rest-space
  sphere. Influence is the square of one minus squared normalized
  distance. The optional `protect` array pins additional vertex IDs.
  Present values in the source's vertex-domain `aperture_rim` attribute
  automatically pin the marked vertices, including zero-valued tags.

  Blood probes the current pose's skinning response and searches for a
  bounded bind-space offset that reduces total squared reprojection error
  without worsening any view beyond numerical tolerance. It tries smaller
  steps to avoid flipped faces, excessive stretching or compression relative
  to the starting pose and movement outside the brush. An infeasible request
  returns an error without changing the scene. The result gives the proposed
  shape ID, affected count, bind delta, largest bidirectional edge ratio and
  `errors_px` as [before, after] pairs in view order.

  Pass the same inputs to `rig.sculpt_commit` with the preview's revision
  as `expected_revision`. It recomputes and installs a single blend shape at
  weight 1. Use `rig.blend_weight` to adjust its effect or `scene.undo`
  immediately after the commit to remove it. Validate the animation and
  inspect contacts separately. The operation checks the current pose only
  and does not infer occlusion, prevent all self-intersections or solve
  depth ambiguity. See the [Kite chin trial](trials/kite/sculpt.md).

- **Regional sculpt from concept art**. Replace `vertex` with
  `region: {min,max,iterations,tolerance_px}`. The inclusive min and max
  vectors select eligible bind positions in metres. Specify 1–6 iterations
  and a nonnegative horizontal tolerance in render pixels. The same pins,
  radius, cumulative axis limits and current-pose edge guards apply.
  Give each view a pinhole `camera`, `width,height`, RGB `png_base64`,
  `placement: [u0,v0,scale]`, `rows` (2–16) and `contrast` (0,1].
  Placement maps the crop's upper left edge to render coordinates with
  a positive uniform scale. Use a clean background at both margins.
  Each sampled row uses its leftmost pixel as background and takes the
  outer edges of pixels at least `contrast` away in linear RGB distance.
  Keep the encoded field within 1 MiB and the crop within 2048 per side
  and 262144 pixels. Total boundary samples times either vertex or face
  count must stay within one million.

  Blood measures the whole rig output at the same rows. It blends brushes
  at the nearest endpoints of silhouette edges outside tolerance. A step
  must lower summed squared view RMS without increasing any view RMS
  beyond numerical tolerance. Individual samples can worsen. Read
  `rms_px` per view, global `worst_px` and counts `outside` as before/after
  pairs. Each view’s final `peak_samples` entry gives [side, row, target u,
  target minus measured u, nearest edge endpoint ID]. Zero accepted
  revision unchanged even on commit. Check remaining errors and inspect
  renders before accepting. This measures the outer contour only and
  ignores occlusion by other objects. See the [Kite cheek trial](trials/kite/region.md).

- **Surface attachments and contact checks**. Bind soft details before
  sculpting with `deform.add` on each detail, `kind: "surface"`, the
  evaluated rig output as `target` and `rate: 1`. The existing surface
  deformer binds individual vertices in mesh-local coordinates. Use a
  common local frame for host and details. Binding can deform a detail.
  For rigid accessories use a separate constraint strategy.

  Supply optional `contacts` to `deform.inspect` on the host or to either
  `rig.sculpt_preview` or `rig.sculpt_commit` on its rig. Specify 1–32
  distinct visible object IDs in `details`, a nonzero world-space `axis`
  pointing outward and nonnegative `min_exposure` and `max_gap` in metres.
  Each mesh is limited to 100000 vertices and 200000 triangles with
  2000000 total triangle tests including the host per probe.

  Each probe casts along the negative normalized axis through the centre
  of the detail's evaluated world bounds. Relative to the first host
  crossing, `exposure` measures the front of the detail and `gap` measures
  its back. Positive is outward. The report includes `failed` and `rows`
  with object ID, distances and status (`ok`, `low_exposure`, `detached`
  or `miss` when either crossing is absent, with distances omitted).
  Preview reports the proposed pose. Commit rejects a failing edit
  atomically. Check again after animation evaluation. A centre line cannot
  certify visibility or full contact, particularly on hollow or concave
  details. See [Kite's freckles](trials/kite/contacts.md).

- **Character visibility over time**. Use `observe.witnesses` with a
  `sweep` instead of the single-still `object` parameter. Supply a
  `physical_camera` or stored `camera_id`, plus `width,height` in pixels
  (1–16384 per axis, default 1920 × 1080). Use an undistorted pinhole
  camera. A stored take follows its animated camera channels. The
  operation evaluates on a private scene copy. It accepts an optional
  `expected_revision` and returns the original scene revision.

  The sweep takes `objects` (1–32 distinct object IDs), `start_frame`
  (0–10000000), `frame_count` (1–240), `fps` (0.001–10000), `min_pixels`
  (1 to image area) and `min_fraction` (0–1). Supply the `animation`
  ID to evaluate at frame/fps. Without it, a single frame measures the
  current pose. Limits are 2048 object-frames and two million candidate
  pixels over all projected bounds. Use shorter intervals for close-ups.

  A pixel counts as visible if the closest scene hit belongs to the
  subject. Fraction is visible pixels divided by the subject's isolated
  in-frame coverage, or zero without coverage. Both thresholds must pass.
  Each subject has inclusive failing `ranges` of [first, last, status,
  leading blocker ID or null]. Status can be `hidden`, `depth_clipped`,
  `offscreen`, `no_coverage`, `too_small`, `ambiguous` or `occluded`.
  Offscreen and depth clipping require the entire bounding box to be
  outside. No coverage means no isolated pixel-centre hit.

  `worst` prioritizes failed frames, then fewer visible pixels, lower
  fraction and earlier frame. The minimum fraction and its frame are
  also returned independently. A blocker requires a nearer hit.
  `witness` is [zero-based column, row, ray-distance gap in metres]
  or null. These opaque geometry tests ignore transparency, lighting,
  blur and subpixel coverage. Review a render for readability.
  See the [Kite camera trial](trials/kite/visibility.md).

- **Rendered detail readability**. Pass an optional `readability` object
  to `render.image` (PNG or PPM, also supported in render jobs). Supply
  1–32 distinct `objects`, positive integer `min_pixels`, and
  `min_luma_delta` and `min_fraction` in (0, 1]. Set `report_only: true`
  to skip returning image bytes while retaining render statistics and
  the report. The render still runs. For an animation, use the visibility
  sweep first and render selected frames at the delivery resolution.

  The object mask comes from the renderer's centre-ray IDs. For each
  selected pixel, compare its final display colour with each in-frame
  horizontal or vertical neighbour belonging to another object or the
  background. Each such pair contributes once for that subject. Compute
  luma as 0.2126 R + 0.7152 G + 0.0722 B on the same normalized 8-bit
  display values used by the encoder. A strong pair has absolute luma
  difference at least `min_luma_delta`. The fraction of strong pairs
  must reach `min_fraction`. This test measures value separation.
  Equal-luma colours can still be distinguishable.

  Each subject reports `status` (`ok`, `no_coverage`, `too_small`,
  `no_boundary` or `weak_boundary`), counts and a suggested experiment
  in `next`. When boundaries exist, the report includes mean inside and
  outside luma, mean absolute luma difference, mean maximum absolute
  channel difference, and the weakest pair's zero-based pixel coordinates
  with neighbouring ID (null for background). Where available,
  `mean_motion_px` averages valid shutter displacements. Thresholds apply
  to the final sampled colours. A blurred trail can extend outside the
  centre-ray mask. Review the actual render before changing the shot.
  See the [Kite material trial](trials/kite/readability.md).

- **Multi-view outline fitting**. Use `camera.fit_outline` on a visible
  leaf mesh outside the rig. Pass `object`, an evaluated vertex index as
  `anchor`, and `max_scale_delta` as three local-axis bounds from 0 to 0.5.
  A bound of 0.1 permits scaling between 0.9 and 1.1. Zero locks scale
  on that axis. Optional `shear: [from, to, bound]` allows one additional
  off-diagonal coefficient between ±bound (0 to 0.5). Axis indices are
  0 for X, 1 for Y and 2 for Z. For example, [1,2,0.25] adds up to
  0.25 times the original local Y offset from the anchor to local Z.
  Translation compensates for the basis change to keep the anchor fixed.

  Give 1–4 `views`, each with an undistorted physical `camera`, optional
  `width` and `height` (defaults 1920 × 1080) and 1–32 `samples`.
  A row `["right",u,v]` measures the largest projected X on the horizontal
  line at v. Use "left" for the smallest. "top" and "bottom" measure
  the smallest and largest Y at u. A numeric first element instead of
  a side selects an evaluated vertex and measures both coordinates.
  Pixel coordinates are relative to the upper left. Use consistent frame
  sizes for comparable errors. This measures the isolated outer contour
  of projected triangles, including geometry hidden by other objects.
  It cannot match internal contours or holes. Clipped depth or any
  scanline missing the starting mesh rejects the request. Budget limits
  are 32,768 vertices, 65,536 faces and 300,000 face/sample pairs total.

  The read-only search tests seven decreasing step sizes. It minimizes
  the sum of per-view mean squared distances and rejects candidates that
  miss a line or increase any view's RMS relative to the start. Individual
  samples may worsen. Each view reports before and after RMS and target
  minus fitted pixel offsets in input order. `set_transform` is null when
  no improvement was found. Otherwise review these parameters and pass
  them unchanged to `object.set_transform`, which checks the revision.
  Use `scene.undo` for rollback. This is a bounded local search and does
  not check collisions, attachment clearance or other animation times.
  See the [Kite replay](trials/kite/outline.md).
- **Fixed-camera landmarks**. After registration, use `camera.landmarks`
  with the same physical camera and frame size as `camera.project`. Supply
  1–256 rows in `points`, each `[object, evaluated_vertex, target_u, target_v]`.
  Pixels start at top left and increase right and down. Match the sensor
  aspect to your render. Send the current `expected_revision` and refresh
  vertex correspondences after topology changes. Hidden or missing objects,
  missing vertices, targets outside the frame and clipped depth reject
  the request. Offscreen projections retain signed errors.
  `rms_px`, `max_px` and `outside` (strictly above `tolerance_px`, default
  zero) cover all rows. `limit` bounds only `worst` (default 8, zero for
  summary only). Its zero-based input indices break ties in ascending order.
  `delta_px` points from projection to target. `delta_world_m` is one
  suggestion at fixed camera depth, null if inverse projection fails its
  round trip. It is in world space, so convert to local space before editing.
  The command does not infer depth, test occlusion or mutate the scene.
  The [Kite comparison](trials/kite/README.md) reuses one query across two rigs.
- **Reference matching (#197, M32)**: `camera.match` registers a
  reference (original dimensions, crop, orientation, principal
  point), normalizes display landmarks into the uncropped frame,
  and returns ranked hypotheses (primary/focal-locked/
  position-locked) with residual overlay, unresolved DOF and
  assumptions; supplied line families recover vanishing points
  with rejected lines, orthogonal families give focal evidence,
  and known dimensions check scale (unknown scale is reported,
  never claimed). `camera.refine` iterates solve/drop-outliers/
  resolve for bounded rounds with perturbation sensitivity and an
  optional constrained reframe to a new aspect preserving locked
  eye/target/up/focal via sensor height and film shift. Both are
  read-only candidates for branch preview + candidate select; see
  `docs/reference-matching.md`.
- **Temporal/GI/volume streaming**: observation streams now chunk
  temporal (motion vectors included), GI (component AOVs
  diffuse/specular/emission/indirect/volume/variance), in-path
  volumetric, still volume-composited and particle observations by
  rows, and sequence streams chunk temporal and GI frame
  manifests -- all reassembling to the one-shot result exactly
  (GI/temporal-GI by true row bands; temporal stills and still
  volume compositing recompute the frame per chunk and slice the
  band, at recompute cost). Denoised streams (assembled-frame
  filter) and `camera_output` streams still reject explicitly.

### M31 composition depth (composition_depth.blood, #196)

- **Pinned-frame inspect**: `composition.inspect` measures one
  frame on matched observation evidence (visible + isolated subject
  masks): anchor distances to thirds/center/safe-frame defaults
  plus agent custom anchors, negative-space pockets and per-region
  clearance from a mask distance transform, leading-line alignment
  from weighted projected edges (object boundaries + luminance
  steps, orientation histogram reported raw), hierarchy cues
  individually (coverage share, projected area, luminance contrast,
  sharpness, motion via temporal vectors on request, mean depth),
  subject depth distributions (512-bin histogram quantiles),
  pairwise occlusion order, and an annotated overlay (guides,
  bboxes, pockets, leading segments) retained only with
  `overlay:true`. Coordinates are normalized, so measurements are
  resolution-invariant up to mask rasterization. Hidden,
  out-of-frame, transmissive and partial-coverage subjects are
  flagged uncertain with named reasons.
- **Constraints and compare**: agent constraints carry kind,
  subject/anchor, target, tolerance, weight, hard-vs-preference and
  a validated unit (normalized / meters / luminance /
  frame_diagonals); conflicting accepted intervals are reported
  individually. `composition.compare` measures 2..16 candidate
  frames at one resolution/seed (mismatched resolutions reject),
  ranks lexicographically by hard violations, hard excess, then
  preference excess, and exposes per-constraint residuals,
  tradeoffs and the Pareto set. There is no beauty score and
  nothing moves to satisfy a heuristic; opposing briefs rank
  differently by construction.
- Limits: center-ray masks at bounded resolution (8..256),
  leading lines from raster edges (not vector geometry), depth
  quantiles bin-width accurate, motion cue needs `motion:true`.
  Independent visual review and the 120-frame defect-injection
  acceptance remain open for #196.

### M35 loopable environments (loopable.blood, #202)

- **Bind/preview/inspect**: `loop.bind` validates a loop asset
  (rational duration/frame rate giving an exact frame count, seeded
  channels with value/velocity/triangle continuity, integer-cycle
  closure and period compatibility reported by name, pinned digest).
  `loop.preview` evaluates absolute ticks — phase is tick modulo
  period, so seeking is deterministic in any order — with effects
  independently selectable: stylized water (integer-cycle wave
  components, analytic normals, depth tint, shoreline foam,
  adjustable reflection), coherent wind and wrapped drift, wrapped
  particles with stable spawn IDs and pre-roll, and fog/shafts/
  embers/glow atmosphere layers. `loop.inspect` measures the seam:
  virtual frame N vs frame 0 and the N-1 to 0 transition against
  adjacent transitions per channel and per effect, three
  consecutive loop digests, shutter phases across the wrap (frame 0),
  optional cached overlap blending for nonperiodic channels with
  jump diagnostics and stale-digest rejection, single-channel
  retime with unaffected stability digests, and injected-seam
  fault detection. See docs/loopable.md.
- Limits: analytic effects only (no live fluid coupling), water is
  a heightfield with mask-based foam/tint, the asset is a pinned
  descriptor rather than a persisted authored asset, and playback
  review plus dedicated-hardware timing remain open for #202.
### M34 painterly (painterly.blood, #201)

- **Style assets**: `style.inspect` validates a versioned style
  (palette roles, diffuse/specular ramps, shadow hue, rim, painted
  normals, breakup, line rules, hatch space, stable-ID overrides,
  ordered compositing layers, isolated display transform);
  `style.apply` returns separate linear color/line/value/
  atmosphere/alpha/display passes with digests, premultiplied
  alpha and unchanged object IDs; `value.report` measures
  histogram, palette coverage, subject contrast and per-depth-layer
  clipping. Cyclic layers, stale masks and non-linear encodings
  reject; cuts/disocclusion/style changes invalidate history.
  See `docs/painterly.md`. Independent visual review of the
  warm/nocturne briefs remains open for #201.

### M37 procedural environments and world building (world.blood, #276)

- **Bind/build/inspect**: `world.bind` validates a world asset
  (shared tile coordinates, seeds, authored masks over terrain,
  path, assembly and scatter nodes), rejecting disconnected
  required routes, invalid footprints and unsolvable grade limits
  atomically with a pinned digest. `world.build` generates tiled
  elevation/erosion fields with shared borders and halos, derives
  slope/drainage/exposure/biome/wear masks, solves the road/path
  graph (junctions, offsets, grade limits) into parcel boundaries
  and sockets, and samples vegetation/growth with deterministic
  per-cell seeds, spacing tests and exclusion masks; fields are
  baked only on explicit request and budget overruns reject.
  `world.inspect` compares opposite tile generation orders for
  cracks, duplicate instances and ID changes, checks connectivity,
  slope limits, placement collisions and budgets, toggles detail
  layers (primary/secondary/tertiary/micro) independently, varies
  age, repairs floating fittings, compares silhouettes at three
  distances, reports LOD cost, and measures path-edit touched vs
  unaffected tiles plus camera traversal memory. See docs/world.md.
- Limits: analytic terrain/scatter descriptors rather than
  persisted authored assets or live simulation coupling, parcel
  overlap via conservative rotated AABBs, and independent craft
  review plus dedicated-hardware timing remain open for #276.
### M39 agent productivity (productivity.blood, #278)

- **Compile/solve/summarize/explore/merge**: `assembly.compile`
  validates declarative assemblies (typed parameters, tags,
  selectors, instance overrides, locks, dependencies; cycles and
  lock violations reject atomically) and emits registry operations
  in dependency order with local references plus a pre-execution
  cost estimate (allocations, affected IDs, observation bytes).
  `placement.solve` solves screen-space height/center constraints
  under hard bounds with locked subject/anchors preserved,
  alternatives and named infeasibility — never silent relaxation.
  `iterate.summary` returns revision-bound deltas paginated by
  selection with error paths and affected constraints.
  `candidate.explore` enumerates a bounded seeded candidate set on
  isolated branches with lineage, protected decisions, cost ceiling
  and a contact sheet whose ratings stay external.
  `assembly.merge` three-way merges parameter groups, preserving
  conflicting alternatives and reporting stale references. See
  docs/agent-productivity.md.
  `constraint.preview`/`constraint.commit` (blood-constrained-edit/1)
  feed #399 measurements into real-geometry constraints: apparent
  height fraction/center, physical height ratio, clearance, ground
  clearance and frame margin solved as one uniform scale plus
  camera-plane translation, infeasibility reported with named
  conflicts/residuals, commit applies one verified subject transform
  under the revision guard (infeasible commits nothing), undo via
  scene.undo.
- Limits: descriptors are not persisted authored assets, compilation
  does not execute, placement solving is descriptor-space, previews
  are specifications, constrained edits are single-subject uniform
  scale + camera-plane translation with projected-bounds apparent
  size; unseen-brief comparison and blind review remain open for
  #278.
### M38 compositing and finishing (compositing.blood, #277)

- **Bind/render/inspect**: `comp.bind` compiles a comp asset —
  versioned image sockets (data window containing the display
  window, frame identity range at rational fps, transfer
  linear|srgb|rec709|pq|hlg, primaries
  rec709|rec2020|p3|acescg, alpha premultiplied|straight|none,
  pass channel semantics), acyclic graph with socket-kind
  checking, corrupt-LUT rejection, per-node digests and spatial
  pad, pinned asset digest. `comp.render` finishes one frame in
  scene-linear premultiplied color (masks/mattes, depth fog and
  DOF, lens, glow, grade, 3D LUT, grain, multi-pass merges):
  zero alpha protected, numeric IDs/depth/motion preserved
  through color nodes, HDR unclamped, temporal history rejected
  across cuts/frame gaps/disocclusion, padded-tile evaluation
  compared to full-frame with tile cache keys; mixed timebases
  and missing required passes reject atomically. `comp.inspect`
  verifies identity-LUT/alpha-edge/HDR/transfer probes, sequence
  checkpoint publication, shot-manifest continuity and selective
  re-render ranges (#282), moving mattes, and regrade node
  reuse. See docs/compositing.md.
- Limits: descriptor not yet a persisted authored asset, box
  filters for blur/glow/DOF, radial lens warp, HLG OETF
  approximation, no motion-vector history warp; independent
  package review and dedicated-hardware timing remain open.

### M41 creative intent (intent.blood, #281)

- **Bind/inspect/query/edit/diff**: `intent.bind` validates a
  versioned brief asset (`blood-intent/1`: goal/mood/palette/
  reference digests separate from executable constraints,
  project/sequence/shot/entity scopes, decisions with author/
  rationale/priority/permitted deviation/locked protection,
  semantic roles on stable IDs, typed relationships), rejecting
  dangling required references atomically and reporting optional
  unresolved ones. `intent.inspect` resolves inheritance
  deterministically (deepest scope wins; locked inherited
  decisions hold against local preferences without an explicit
  scoped override, conflict reported with both IDs) and returns
  compact priority context plus decision history. `scene.query`
  indexes by role/scope/relationship with bounded pagination
  (`limit` 1..512 default 128, `offset`, `matched_count` total vs
  `returned_count` page, `truncated`/`next_offset`; index name lists
  and unresolved references capped with exact counts). `intent.edit` previews
  guarded edits (rename preserves links, delete surfaces orphans,
  locked changes and over-permitted deviations need explicit
  approval, stale revisions reject, conflicts return before any
  commit). `intent.diff` names protected changes for previews.
  See docs/creative-intent.md.
- Limits: descriptor asset not yet persisted inside
  `blood-project/1`, indexes rebuild per call, independent review
  and dedicated-hardware timing remain open for #281.
### M40 visual quality and benchmarking (quality.blood, #279)

- **Bind/compare/inspect**: `quality.bind` versions a fixture
  manifest (brief version, asset permissions, seed, engine build,
  renderer, camera, resolution, linear plus preview passes,
  tolerances, expected digest), separating deterministic
  invariants from perceptual thresholds and independent review,
  with a pinned digest. `quality.compare` compares baseline and
  candidate frame artifacts (ID masks, luminance/numeric passes,
  normals, UV stretch, delivery colour, assets, stale frames,
  temporal residuals, flicker) with per-check verdicts, failing
  frames, a bounded diff and a reproduction command; injected
  faults prove each named check fails, and a reviewed deliberate
  style change never auto-baselines. `quality.inspect` reports
  evidence completeness (missing evidence cannot pass),
  baseline-change review, blinded playback scores with
  disagreement separate from defects, warm/cold distributions
  and matched-benchmark speed-claim gating. See docs/quality.md.
- Limits: bounded numeric passes rather than decoded image
  files, descriptor rather than persisted asset; published
  replay/CI/artifacts, blinded professional review and
  dedicated-hardware results remain open for #279.

### M42 multi-shot direction (direction.blood, #282)

- **Edit/preview/inspect**: `sequence.edit` edits an authored
  shot list (stable IDs, storyboard panels, blocking, subject
  roles over shared assets, shot-local overrides, camera takes,
  half-open source ranges, timeline ticks, handles, transition
  curves) with trim, ripple-trim, reorder, move, insert,
  remove, split, set-transition and set-override, atomically
  under an `expected_digest` guard; handles, missing cameras
  and overlaps validate before publishing, and the result
  carries the edited asset, an undo descriptor, changed/
  unchanged shots and invalidated ranges. `sequence.preview`
  maps rational sequence time to shot time with half-open
  ranges, builds the animatic frame map from storyboard
  panels, replaces individual previews with delivery frames,
  resets temporal caches at hard cuts and composites dissolves
  in linear light. `sequence.inspect` reports eyelines,
  action-axis crossings, motion direction, pose, prop state,
  projected scale and lighting across every cut with frame
  pairs, uncertainty and scoped exceptions, plus storyboard/
  animatic/final stage comparison and pacing statistics.
  See docs/direction.md.
- Limits: frame maps and continuity measurements, not rendered
  pixels or taste; the descriptor is not yet a persisted
  authored asset, and independent pacing review plus
  storyboard/animatic/final playback comparison remain open
  for #282.

### M28 limitations

- Journal restore replays render/sequence checkpoints by recomputing
  `units_done` work; very large checkpoints cost that recompute.
  Stepped-job progress rides in the staged authored document, so
  jobs whose staged scene is unpersistable (physics/cloth) block
  snapshot explicitly.
- Denoised/camera-output streaming and per-vertex velocity remain
  later slices; temporal-still and still-volume stream chunks
  recompute the frame per chunk. HTTP serves one engine session
  per process (users share it, role-gated); rate limiting is per
  peer address, so shared-NAT clients share a bucket. TLS
  certificates are operator-supplied; no ACME/rotation automation.
- Composition/pose measurement uses center-ray subject masks at
  bounded resolution and agent-supplied correspondences; automatic
  reference-image landmark detection and independent visual review
  remain open for #196/#197 (leading-line estimation landed with
  M31 composition depth above).
- Plugin evaluators are declarative expressions only (no host code
  execution, signing, or marketplace); recovery open quarantines
  unsupported records explicitly rather than guessing. Cost is
  deterministic work counters, not wall-clock or billing.

`attribute.evaluated` (read-only) reports named channels for
evaluated/subdivided geometry derived from cage channels without
baking, with subdivision level, evaluated counts and a channel-set
digest; cage channels stay editable while subdivided.

### B16 external-agent benchmark baseline (#403)

`tools/agent_benchmark.py` runs one scripted task through the
public protocol — find the partially occluded object, compare
apparent vs physical proportions, edit only that object, reject a
stale replay, verify from a second camera, undo/redo, save and
reopen in a fresh process, protected object unchanged — and
reports exact calls, wire bytes, errors and correctness per
phase. Native oracles, task spec, scoring and cost accounting
live in `agent_benchmark.blood`; Python is transport/reporting
only and no live model runs in CI. Baseline on main `3615238`:
8/8 checks, 34 task calls, 366,319 task bytes, of which
discovery schemas are 303,770 bytes; work excluding discovery is
31 calls / 62,281 bytes. Published failures include
`observe.mask` rejecting stored `camera_id`, no partial
transform edit, and per-candidate masking with no bounded
overview or pick. Full report, budgets and the
`tools/character_short.py` engine-vs-choreography inventory:
`docs/agent-benchmark.md`. A separate unfamiliar brief
(`tools/agent_unfamiliar_brief.py`, gallery totem/plinth, seven
objects, document-plus-prompt input) measured 8/8 at 45 calls /
415,931 bytes — cost growth with scene size, not improvement;
`tools/agent_benchmark_compare.py` compares reports against the
pinned baseline. The identical-task repeat
(`tools/agent_benchmark_repeat.py`) reruns the baseline scene,
prompt and eight checks through progressive discovery (#115),
bounded observation (#396), deltas (#397), preview/pick (#398)
and measurement (#399): 8/8 at 21 calls / 72,962 bytes vs the
baseline 34 / 366,319 (byte ratio 0.199), with work excluding
discovery at 19 calls / 58,957 bytes vs 31 / 62,281 — almost
all byte saving is discovery, published with the split in
`docs/agent-benchmark.md`.

Character head construction (#402): `head.create` builds an
editable head object from cage proportions and returns landmark
vertex IDs, eye/mouth loops and front/profile/three-quarter
measurements; `head.inspect` and `head.expression`
(blink/smile/jaw gaps, edge stretch, weight error) preview
without mutating; `head.cheek_edit` sculpts a cheek in-scene
while protecting eye/lip landmarks exactly. See
`docs/character-head.md`. Independent visual review on an
unfamiliar brief remains open; scripted evidence alone does not
establish original character creation.
### B01 observation identity (observation.blood, #396)

`blood-observation/1` pins one evaluated frame (M05) plus its
authored scene in the session, bound to project generation, scene
slot, branch, revision, evaluation time, camera, resolution, crop,
samples and seed. `observation.snapshot` returns a bounded overview
(paginated, truncation reported) and optionally one entity;
`observation.overview`/`observation.entity`/`observation.point`
read the same pinned state (authored vs evaluated records separate,
crop-relative pixels, center-ray method, pixel-footprint
uncertainty, measured request/response bytes). At most 8 snapshots
and 64 MiB estimated pinned bytes per session with oldest-first
eviction reported; TTL in session operations; expired, released,
evicted, cross-scene/branch and generation-stale (save/reopen)
handles reject with `-32013`/`-32014` and structured recovery.
Mutations carrying `observation: {"handle": …}` validate the
binding against the live revision before applying. Full contract,
example and limitations: `docs/observation.md`.

### B13 bounded queries and live deltas (delta.blood, #397)

Engine-side change tracking replaces caller-supplied change lists:
`delta.pin` records compact per-entity digest records bound to scene
slot, branch, project generation and revision (max 8 bases, TTL in
session operations, eviction reported) and returns an aggregate
overview; `delta.read` diffs the live scene against the base and
returns only added/changed/deleted entries with exact
`changed_fields`, field selection with named `omitted_fields`,
deterministic snapshot-bound cursor paging (cross-revision,
cross-selection and cross-base cursors reject), and a serialized-byte
budget enforced on the exact encoded result (`response_bytes`), with
explicit budget-too-small `-32016` instead of silent truncation.
Expired/released/evicted/cross-scene/cross-branch/cross-generation
bases reject `-32015` with `repin_delta_base` recovery.
`query.entities` is the stateless bounded counterpart
(state/parent/material filters, aggregation, same paging/budget).
Geometry travels by reference only (`blood-ref/1:object/…`,
`blood-ref/1:geometry/…` plus counts); `token_estimate` stays null
until a named tokenizer ships. Native matrix `delta_tests.blood`
(incl. a 10,000-object bounded proof), wire measurement
`tools/delta_benchmark.py` against the #403 baseline, full contract
and published limitations: `docs/delta.md`.

Spatial measurement (#399, `blood-measure/1`): `measure.surroundings`
(bounded nearest neighbours, exact clearance with witnesses, signed
offsets/alignment, support and ground height) and `measure.ratio`
(physical vs apparent proportions, perspective and orthographic,
undefined ratios flagged). See `docs/measurement.md`.

### B09 temporal exception inspection (#401)

`animate.exceptions` evaluates an animation on a staged clone
over a frame range at a rational fps timebase and returns only
merged exception intervals — contact drift inside declared
contact intervals, AABB penetration, ground penetration,
container clipping and centre discontinuities — with peak
errors in metres, affected object IDs, bounded review frames
with world-space crop regions, explicit missed-coverage
accounting for sampled (`stride > 1`) scans, and an optional
baseline diff returning only added/removed/changed intervals.
Forward, reverse and stride-permuted evaluation produce the
identical digest; the live scene is never mutated. Full
contract, evidence and limitations: `docs/temporal-exceptions.md`.

### B20 stage-1 proxy ride (proxy_ride.blood, #421)

`blood-proxy-ride/1` is the general native proxy-ride evaluation
behind The Cyclist stage 1 — not a shot shortcut: rolling without
slip, geared crank/pedal rotation, authored foot/hand contact
error and excess over a stated tolerance, lateral tracking camera
with subject height fraction, deterministic reference-frame
digests, and a bounded whole-sequence audit (first failure,
framing ranges, batched-vs-per-frame task cost, no per-frame
array). `ride.frame` evaluates one frame, `ride.sequence` the
whole span; both read-only, defaulting to the stage-1 dimensions
(15 s, 24 fps, 360 frames) with every dimension overridable.
Full contract and limits: `docs/proxy-ride.md`.

### Cyclist stage-2 visible assembly (visible_assembly.blood, #421)

`blood-visible-assembly/2` turns a solved interaction frame into
visible editable geometry — general tools, no cyclist shortcut.
`interaction.posed` (read-only) previews the posed rider part
meshes (shirt/pants/skin/shoes/hair/eyes/iris/teeth/lips counts, head/pelvis, head_faces/eyelid_gap_m/lip_gap_m/identity_digest, contact
measurements, signed wheel/crank angles) without touching the
scene. `interaction.assemble` (mutating, revision-guarded)
builds the ride assembly in the scene: mechanism with wheels and
crank rotated to the frame, posed rider parts with authored
materials, optional road strip; returns object IDs, bounds,
counts, contact measurements and digest, rear axle at origin.
Head controls: blink/smile/jaw expression on the #402 cage,
melanin, hair_length, hair_strands, gaze_yaw_deg; materials
from the #419 look. Forward pedalling is clockwise about +Z (negative angles), the
convention mechanism/interaction/proxy-ride now share. Full
contract and limits: `docs/visible-assembly.md`.

### Fitted garment shells (garment_fit.blood)

`blood-garment-fit/1` fits shirt and trousers to any solved
interaction frame as lofted cloth shells: elliptical torso
profile, single-shell sleeves/legs through elbow/knee,
wrinkle displacement, seam piping, collar/cuff/waistband
bands. `garment.fit` (read-only) fits one frame and reports
joint clearance after an ease iteration that tightens the
fit until opposing-shell clearance meets the authored
target; `garment.clearance` scans an interval and returns
only exception intervals. The posed rider
(`interaction.assemble`) wears these shells. Full contract
and limits: `docs/garment-fit.md`.
