# Motion-graphics spot domain fixture (M29, #172)

`tools/motion_graphics.py` is the external-agent motion-graphics
acceptance fixture. It drives the engine binary only through
discovered generic protocol operations (JSON-RPC over stdio), in two
separate processes. No fixture-specific engine code exists; every
gap found is recorded below as a capability gap, not patched around.

## Brief

- Domain: motion-graphics spot, a 2-second broadcast piece at
  24 fps, metre scale, ACES display curve.
- Hero: a spline arc swept with a square profile and twist
  (776 faces), under a deformer stack (twist + field-weighted bend,
  reordered via `deform.swap`, bypass toggled via `deform.set`).
- Title: "PULSE" as text on a straight spline, with an authored
  text record surviving save/open.
- MoGraph: 13 clones along the arc (spring effector with a sphere
  field, shader effector with a seeded noise field driving a
  material override) and an 18-clone 6x3 grid wall (delay effector
  with a linear field, time effector). Intermediate per-clone
  `field_weights` are recorded and vary across clones; every clone
  moves between t=0 and t=1.
- Camera: stored physical camera (35 mm f/2.8) animated on
  `camera.eye.x`, `camera.focal_mm` and `camera.focus_distance_m`
  channels, plus hero `rotation.y` and material emission keys;
  mid-spot samples are analytical (focal 42.5 mm, emission 0.9).
- Sequence: 25 frames with a 180-degree shutter (motion blur,
  4 temporal samples) and depth of field (2 aperture samples) at
  preview resolution.

## Evidence

- 79 assertions over 93 generic ops, two processes. Discovery is
  checked for every operation the fixture uses.
- Baseline observation (96x64): authored objects and clone
  instances own AOV pixels (clone pixels > 200), accent material
  present, hero framing bounded; repeat renders byte-identical.
- Temporal manifest (`blood-sequence-manifest/1`): 25 distinct
  digests, motion statistics on interior frames, scrubbed frame 12
  equals the sequential digest, and a shutter-0 still differs —
  motion blur/DoF measurably changes the frame.
- Authored project save (56,179 B), fresh-process reopen with
  stable object IDs (36 objects), deformer stack, cloners, title
  record and camera intact; AOVs, render and temporal digests
  identical after reopen.
- Defect loop: hero hidden after reopen, detected via
  `scene.describe` and object AOVs (hero pixels 343 -> 0, unrelated
  objects remain), repaired on a preview branch whose AOVs match
  baseline exactly, racing branch commit conflicts (-32006),
  commit, undo/redo, stale-write rejection (-32001), final render
  byte-identical to baseline.
- Known defect evidence: `inspect.defects` reports 512 stroke-font
  joint defects from the title (documented gap class; the filled
  font path in the Gate B title v2 fixture is defect-clean).
- The report (`motion-graphics/1`) records assertions, op counts,
  per-phase timings, IDs, document digest/bytes, sequence digests,
  motion statistics and the gap list. Timings are shared-hardware
  measurements (render ~190 ms median, temporal sequence
  ~189 ms/frame at 48x32 including IPC), not dedicated-hardware
  p95 budgets.

Run it with:

```sh
python3 tools/motion_graphics.py --engine ./app \
    --report motion-graphics-report.json --render hero.png
```

It also runs in the agent-alpha suite
(`tools/test_agent_alpha.py::test_motion_graphics_fixture`), and
`motion_graphics_tests.blood` covers the engine-side matrix (stack
order, cloner counters/weights, temporal scrub/still, save/reopen
defect repair).

## Gap audit

- Stroke-font title: no production typeface in this fixture; the
  filled-outline font path is proven by the title v2 fixture, and
  the 512 joint defects are the known stroke-font class. (M18)
- Clone source cube is also a visible design element; no
  hidden-source or multi-object cloner recipe in the fixture path.
  (M20)
- Temporal sequence at preview resolution; full-resolution
  temporal cost and dedicated-hardware p95 remain open. (M16/#169)
- No audio, compositing passes beyond the AOV manifest, or
  delivery-asset verification in a separate consumer. (M27/#170)
- No independent/human visual quality review or reference matching
  (#197); the motion-graphics checkbox on #172 stays open until
  that review exists.
