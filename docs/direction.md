# Multi-shot direction, storyboards and editorial continuity (M42, #282)

An authored sequence above individual animations, extending
timelines (#168), cameras (#160) and finishing (#277), with
creative objectives linked from #281 (`objective_ref`). The
agent controls story, pacing and deliberate continuity breaks;
the engine owns exact editorial arithmetic and reporting, never
taste. Implementation: `direction.blood` (`m42-direction/1`),
tests in `direction_tests.blood`, protocol ops
`sequence.edit`, `sequence.preview`, `sequence.inspect`
(read-only descriptor ops, registry 252 → 255).

## The shot-list descriptor

```json
{
  "sequence_id": "product-reveal",
  "objective_ref": "intent/reveal-1",
  "fps_num": 24, "fps_den": 1,
  "shared_assets": ["product", "set"],
  "cameras": ["cam-wide", "cam-close", "cam-top"],
  "shots": [{
    "id": "wide",
    "storyboard": {"panel": "panel-wide", "digest": "board-wide",
                   "note": "establishing beat"},
    "blocking": "hero centre, slow push",
    "subjects": [{"role": "hero", "asset": "product"}],
    "overrides": {"exposure": 1.0},
    "camera_take": {"camera": "cam-wide", "take": 2},
    "source": {"start": 24, "end": 72,
               "available_start": 0, "available_end": 400},
    "handles": {"in": 12, "out": 12},
    "transition_in": {"kind": "cut", "ticks": 0, "curve": "linear"},
    "continuity": {
      "eyeline_deg": 10, "axis_side": 1, "motion": [1, 0],
      "pose": "reveal",
      "props": [{"name": "lid", "state": "closed"}],
      "scale": 1.0,
      "lighting": {"intensity": 1.0, "color_temp_k": 5600,
                   "key_deg": 30},
      "uncertainty": 0.05
    },
    "exceptions": [{"kind": "axis_crossing",
                    "rationale": "deliberate cross on the reveal"}]
  }]
}
```

Scene assets stay shared (`subjects` reference `shared_assets`);
only `overrides` are shot-local. Source ranges are half-open
`[start, end)` in ticks at the rational `fps_num/fps_den` rate;
`available_*` bounds the material handles may draw on.
`timeline_start` may be explicit; otherwise shots follow in
list order, a dissolve overlapping the previous shot by its
tick count. The descriptor digest is pinned over the normalized
asset, so the same shot list always digests identically.

## sequence.edit

Operations (1..64, applied atomically; any rejection leaves the
descriptor untouched):

- `trim` — change a shot's source window; later shots keep
  their timeline starts, so a shorter shot leaves a named gap
  (black frames) and an overlap rejects.
- `ripple_trim` — trim and shift every later shot by the delta.
- `reorder` / `move` — new editorial order; timeline starts are
  re-sequenced with dissolve overlaps. A dissolve that lands on
  the first shot must be cleared with `set_transition` to a cut.
- `insert` / `remove` / `split` — add, drop, or split a shot at
  a source tick under a fresh stable ID.
- `set_transition` — cut or dissolve (`ticks`, `curve`:
  `linear|smooth|ease_in|ease_out|hold`); later shots shift by
  the overlap delta so total duration stays exact.
- `set_override` — one shot-local override key; shared assets
  and sibling shots are never touched.

`expected_digest` guards against editing a stale read. Before
publishing, validation rejects duplicate IDs, missing
storyboard panels, missing/unknown cameras, source ranges
outside available material, handles beyond available material,
dissolves not shorter than either shot or longer than either
handle, and overlaps beyond the declared transition. Gaps are
warnings, always named. The result returns the edited asset,
per-shot timeline/source ranges, total ticks and seconds,
changed/unchanged shot IDs, invalidated ranges (changed shots
plus neighbouring transition zones — nothing else), warnings,
and an `undo` descriptor (the previous asset and digest;
republish it to undo).

## sequence.preview

Maps rational sequence time to shot time with half-open ranges:
tick `t` belongs to a shot iff `timeline_start <= t <
timeline_start + duration`. The frame map (bounded, sampled by
`sample_stride` when long) names per tick the active shots,
their source ticks, dissolve weights (curve-evaluated, summing
to 1, composited in **linear light**), the preview source kind
and digest, gap flags, and temporal-cache resets — set at
tick 0 and at every hard cut, never inside a dissolve.

`mode: "animatic"` sources every shot from its storyboard
panel; `mode: "delivery"` starts from the animatic and
`replacements` swap individual shots to `delivery` frames by
digest as they land. With `previous_asset`, changed/unchanged
shots and invalidated ranges scope re-rendering to changed
ranges plus neighbouring transitions. Pixels themselves render
through the job system (#171); this op is the exact frame map
those jobs execute.

## sequence.inspect

For every cut, findings with frame pairs (last frame of the
outgoing shot, first of the incoming), measured value,
threshold, uncertainty and a borderline flag:

- `eyeline` — heading change in degrees (default threshold 30°).
- `axis_crossing` — camera side of the action axis flips.
- `motion_direction` — normalized screen-motion dot product;
  negative is a direction reversal.
- `pose` — named pose change, reported as `changed`, not a
  violation: pose changes across cuts are normal editorial.
- `prop` — same prop, different state is a violation; a prop
  entering/leaving frame is `changed`.
- `projected_scale` — subject scale ratio (default 1.5).
- `lighting` — intensity ratio, colour-temperature shift and
  key-direction shift (defaults 1.5, 800K, 60°).

A scoped exception (`exceptions: [{kind, rationale}]` on either
shot) turns its violation into `intentional_exception`:
deliberate breaks are preserved and reported, never silently
fixed or hidden. `inject` mutates a copy (`eyeline`, `axis`,
`motion`, `prop`, `scale`, `lighting`) to prove detection.
`stages` compares storyboard/animatic/final shot order and
frame counts against the sequence; `review` records independent
pacing review and playback comparison. Missing stages or review
land in `missing_evidence` and `acceptance_ready` stays false —
measurements never replace independent review. Pacing
statistics (mean/median/min/max shot ticks, cuts per minute)
are evidence for that review, not a verdict.

## Fixtures and evidence

`direction_tests.blood` (9 tests): three-shot product reveal
(48+48+48 ticks, 6-tick smooth dissolve, 138 total, 5.75s at
24fps), character exchange with a deliberate axis crossing,
half-open boundary and dissolve-weight checks, trim vs
ripple-trim, reorder/move/insert/remove/split, override
isolation, animatic→delivery replacement with scoped
invalidation, injected eyeline/prop/motion/scale/lighting
faults, stage comparison and evidence gate, rational-fps
(30000/1001) mapping, determinism, and the rejection matrix.
Alpha: `DirectionM42` in `tools/test_agent_alpha.py`. Smoke
exit 213 in `main.blood`.

## Limitations

- Frame maps and continuity measurements, not rendered pixels:
  storyboard/animatic/delivery sources are named by digest and
  rendered through #171 jobs.
- The descriptor is not yet a persisted authored project asset
  (#116); callers store and republish it, guarded by digest.
- Continuity inputs are declared per shot (eyeline, axis side,
  motion, pose, props, scale, lighting), not measured from
  rendered frames; #196/#275 measurement feeding these fields
  automatically is future depth.
- No audio, captions or finishing colour pipeline here (#277).
- Acceptance still needs storyboard/animatic/final playback
  comparison on real renders, reorder/trim after restart with
  independent pacing review, and dedicated-hardware profiling
  (#169). No checkbox is closed by this slice.




