# Observation identity and bounded world inspection (B01, #396)

`blood-observation/1` is the first P0 vertical slice of the updated
roadmap (#103): one pinned evaluated snapshot an external agent can
inspect in bounded pieces, instead of re-reading a whole scene or
guessing which state a pixel came from. It reuses the M05 evaluated
frame (#108), M11 perception evidence (#114) and the M12 protocol
(#115). `blood-project/1` stays authoritative; snapshots are session
state and are never persisted.

## Operations

| Operation | What it does |
|---|---|
| `observation.snapshot` | Pin one evaluated frame + the authored scene it came from; return identity, conventions, a bounded overview page and optionally one entity (`object`) in the same result. Branch/scene routing applies; the live scene is not mutated. |
| `observation.overview` | Page the overview (`limit` 1..128, `offset`, `truncated`, `next_offset`). |
| `observation.entity` | Read one object: authored parent/visibility/transforms beside evaluated visibility/material/counts/origin/transform/bounds/checksum, projection and center-hit. |
| `observation.point` | Resolve one crop-relative pixel to the surface hit (object/face/material/distance/point/barycentric) plus the reproject residual. Background returns `hit: null`. |
| `observation.list` | List pinned snapshots with age/TTL and estimated pinned bytes against the bounds. |
| `observation.release` | Free one handle. Later reads reject as not found. |

All six are in the typed registry, so JSON-RPC, CLI, Python and MCP
(`blood_observation_*` tools, built dynamically from
`protocol.discover`) share identical semantics. HTTP roles: reads are
reader-allowed; `observation.snapshot`/`observation.release` need
editor (they allocate/free pinned session state).

## Identity binding

Every result carries the bound identity: format, opaque handle
(`obs-<n>-<digest>`), scene slot, branch (or `null` for mainline),
project generation, project ID, revision, geometry/placement
revisions, evaluation time (seconds plus rational `time_num/time_den`),
camera (projection, eye/target/up, focal/sensor or ortho width,
near/far, stored `camera_id` when used, camera digest), resolution,
crop, samples, seed, frame digest and snapshot digest.

Conventions are returned in every result: meters, right-handed Y-up,
camera +X right / +Y up looking down local −Z, row-major pixels with
top-left origin and pixel centers at integer+0.5, crop pixels relative
to the crop origin, f64 exact center-ray method, and uncertainty as
the pixel footprint at entity depth. Overview visibility is a bounded
summary — projected evaluated bounds plus the center-ray hit
(`visible_center`, `center_occluded`, `in_crop_center_miss`,
`not_observed`, `hidden`, `deleted`) — not a per-pixel mask;
`observe.buffers`/`observe.mask` remain the per-pixel evidence.

Authored and evaluated data are separate records in every entity
read. A snapshot taken before a live edit keeps answering from the
pinned state and reports `live.stale_vs_live` with the live
generation/revision, so pinned evidence is never confused with
current state.

## Lifetime, eviction, rejection

- At most **8 pinned snapshots** and **64 MiB estimated pinned bytes**
  per session. Creating beyond either evicts the oldest snapshot and
  reports the evicted handles in the result. The byte figure is an
  estimate (derived-cache estimate + entry records), documented as
  `pinned_bytes_estimate`; the caps themselves are hard.
- Each snapshot has a TTL in session operations (`ttl_ops`, default
  256, max 4096; deterministic, no wall clock). Expired handles
  reject and are freed.
- `project.open` advances the project generation and invalidates
  handles bound to the old generation (save/reopen never resurrects
  a handle). Session journal restore likewise starts with no pinned
  snapshots.
- Explicit cross-scene or cross-branch routing on a read rejects.
  Optional `expected_revision`/`time`/`camera` expectations on reads
  reject when they differ from the bound identity — a read planned
  against a different camera or time never answers from other
  evidence.
- A mutation carrying `observation: {"handle": "obs-…"}` (or the
  identity object a snapshot returned) is validated before it
  applies: unknown, expired, cross-branch, generation-stale or
  revision-stale handles reject with nothing applied, so a repair
  never lands on IDs from an old observation.
- Errors use `-32013` (observation not found) and `-32014`
  (observation conflict) with the structured recovery contract
  (`reobserve_then_retry` / `list_then_retry`) on every adapter.

## Compact example

One request pins the state and returns the overview plus the hero
entity; the follow-up point query round-trips the projected center
pixel back to the same object on the same pinned state.

```json
{"jsonrpc":"2.0","id":3,"method":"observation.snapshot","params":{"expected_revision":2,"width":64,"height":48,"samples":4,"seed":7,"object":0}}
```

Measured on the two-box fixture in `observation_tests.blood` /
`ObservationB01` (64×48, samples 4, seed 7, hero entity included):
**78 request bytes, 3,669 response bytes** for identity +
conventions + 2-entity overview + 1 entity, with `response_bytes`
being the exact encoded result length (verified by test). No
per-pixel arrays are sent.

## Limitations

- Overview visibility is projected-bounds + center-ray only; it does
  not measure silhouette coverage or occlusion fractions (use
  `observe.mask` for that, #398 will add native previews/picking).
- Stored-camera snapshots project through the asset's pinhole
  equivalent; lens distortion and film shift are bound by
  `camera_id` but not applied to projection/picking yet.
- Pinned bytes are an estimate, not allocator accounting.
- Snapshots pin a full authored + evaluated scene copy each; the
  count/byte caps bound that, but shared immutable payloads are
  #169 work.
- No deltas or hierarchical lookup yet (#397), no surroundings or
  proportion measurement yet (#399).

