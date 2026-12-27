# Loopable environments (M35, #202)

Periodic phase, stylized water and atmospheric effects that close
exactly over a loop, with seam inspection that measures the wrap
instead of hiding it. Analytic periodic effects only — no fluid
simulation is involved, so closure is exact arithmetic, not a
solver tolerance.

## Asset

A loop asset is a stateless descriptor pinned by digest:

```json
{
  "duration_num": 5, "duration_den": 1,
  "fps_num": 24, "fps_den": 1,
  "phase_offset_ticks": 0,
  "channels": [
    {"name": "swell", "kind": "water", "cycles": 2, "seed": 7},
    {"name": "gust", "kind": "wind", "cycles": 1, "seed": 3,
     "continuity": "velocity"},
    {"name": "embers", "kind": "embers", "cycles": 3, "seed": 5}
  ],
  "water": {
    "components": [
      {"direction": [1, 0.3], "wavelength": 4, "amplitude": 0.12,
       "cycles": 2, "seed": 7}
    ],
    "depth": 1.4, "absorption": 0.8,
    "shoreline_distance": 0.15, "foam_width": 0.5,
    "reflection": 0.8
  },
  "particles": {"count": 64, "seed": 9, "lifetime_fraction": 0.25,
                "preroll": 0.4, "rise": 1.0, "drift": 0.3},
  "wind": {"seed": 3, "cycles": 1}
}
```

Duration and frame rate are rationals; frames per loop must be an
exact integer (5 s at 24 fps is 120 frames). A rate that does not
divide the duration into whole frames rejects instead of rounding.

## Operations

- `loop.bind` — validate and normalize the asset. Reports per
  channel whether its cycle count closes, its continuity
  requirement (`value`, `velocity` for value+derivative, `triangle`
  for value-only with a derivative flip at the wrap), period
  compatibility with the exact tick at which an incompatible period
  realigns, water/particle/wind closure, and a pinned asset digest.
  Nonclosing channels and incompatible periods are named, never
  rounded into place.
- `loop.preview` — evaluate at absolute ticks. Phase is the tick
  modulo the period, so seeking is deterministic in any order and
  after restart; negative ticks wrap forward. Effects are
  independently selectable (`channels`, `water`, `wind`,
  `particles`, `atmosphere`):
  - water: height from integer-cycle wave components, analytic
    derivative normal, Beer–Lambert depth tint, shoreline foam
    modulated by crest, Fresnel-shaped adjustable reflection —
    highlights and ripples share the loop timebase;
  - wind: coherent seeded field with integer temporal cycles,
    plus wrapped cloud/instance drift;
  - particles: stable spawn IDs, lifetime wrap with pre-roll so
    frame 0 is already mid-flight, alpha fade at lifetime ends;
  - atmosphere: fog, shafts, embers and glow, each behind its own
    mask.
  Each frame carries a digest over the evaluated values.
- `loop.inspect` — seam evidence. Per channel and per effect it
  compares virtual frame N to frame 0 (`endpoint_delta`) and
  measures the N−1 → 0 transition (`seam_step`, `seam_ratio`)
  against adjacent transitions. It also reports three consecutive
  loop digests (absolute ticks frame, frame+N, frame+2N), shutter
  sub-sample phases across the wrap on frame 0, and
  optionally:
  - `cache`: overlap blending for a nonperiodic simulation cache
    (`values` covering period + overlap), with jump before/after
    and max deviation diagnostics; a stale `digest` rejects;
  - `retime`: retime one channel by a rational ratio; unaffected
    channels report stability digests, the retimed channel is
    re-checked for closure;
  - `inject_seam`: fault injection (offset at frame 0 only) for
    seam-detection evidence.

## Failure handling

Nonclosing channels and incompatible periods are reported by name.
Stale caches reject by digest. Resource overruns (channels, wave
components, particles, points, ticks, cache values) reject instead
of truncating. Nothing duplicates an endpoint, reverses playback,
or hides a jump with a global dissolve: the overlap blend is
explicit, bounded to the declared overlap, and its deviation is
measured.

## Limitations

- Analytic effects only; coupling to the fluid/particle simulators
  (#164/#166) is through the shared phase and cache blending, not
  live simulation state.
- Water is a heightfield with derivative normals — no refraction
  solve, caustics, or shoreline geometry interaction; foam and tint
  are masks from declared shoreline distance/depth.
- Wind is a seeded analytic field, not a simulated flow; foliage
  response is the caller's instance-attribute mapping.
- The asset is a descriptor, not yet a persisted authored project
  asset; pin it by the bind digest.
- Acceptance still needs independent playback review of three
  consecutive loops and dedicated-hardware timing (#169); no
  acceptance checkbox closes on this slice alone.
