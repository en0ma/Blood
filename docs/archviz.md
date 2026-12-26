# Archviz interior/exterior domain fixture (M29, #172)

`tools/archviz_fixture.py` is the external-agent archviz acceptance
fixture. It drives the engine binary only through discovered generic
protocol operations (JSON-RPC over stdio), in two separate processes.
No fixture-specific engine code exists; every gap found is recorded
below as a capability gap, not patched around.

## Brief

- Domain: archviz interior/exterior, one small house at metre scale.
- Geometry: ground/path/floor slab, plaster + brick walls, flat roof
  with beams. The front wall's door and window openings are Boolean
  differences (`boolean.create`), verified analytically by raycast:
  the door ray reaches the back wall, the window ray hits the glass
  pane first, a solid-wall ray hits the front wall, and a ray just
  outside the door edge still hits the wall (`archviz_tests.blood`).
- Interior: rug, sofa (parented parts), coffee table, TV stand +
  emissive TV, bookshelf with shelves, kitchen counter, dining table
  with four linked-instance chairs (grid cloner), emissive pendants.
- Exterior: linked-instance fence posts (linear cloner), three trees,
  planter, path.
- Materials: custom PBR (grass, plaster, brick, roof, leaf, trunk,
  path) plus presets (wood, fabric, glass, ceramic, emissive panel,
  brushed metal).
- Lighting: directional sun + gradient sky environment, interior
  point + area lights.
- Cameras: two stored physical cameras (`camera.add`): interior
  24 mm f/5.6, exterior 35 mm f/8, surviving authored save/open.

## Evidence

- Interior and exterior GI observation (`observe.buffers`,
  `gi_bounces: 3`, `gi_samples: 8`, 96x64, seed 11): object/material
  ID, axial-depth, coverage, RGB and diffuse/specular/emission/
  indirect/variance AOVs. The component partition
  diffuse+specular+emission == rgb is asserted per pixel.
- Interior GI mean radiance exceeds the direct-only mean (indirect
  light lifts the room); both numbers are in the JSON report.
- Physical-camera stills (interior/exterior PNG) via `camera_id`.
- Linear HDR (Radiance RGBE) exterior and EXR interior exports of the
  GI renders, ACES curve, magic bytes asserted.
- Authored project save, fresh-process reopen with stable object IDs
  and identical interior AOVs; cameras listed after reopen.
- Defect loop: sofa hidden after reopen, detected via `scene.describe`
  and object AOVs (sofa pixels drop to zero, unrelated objects remain),
  repaired on a preview branch whose AOVs match baseline exactly,
  racing branch commit conflicts (-32006), commit, undo/redo,
  stale-write rejection (-32001), final AOVs identical to baseline.
- `inspect.defects` clean at baseline and during the defect (the
  defect is visibility, not geometry).
- The report (`archviz-fixture/1`) records assertions, op counts,
  per-phase timings, IDs, document digest/bytes, render coverage,
  object-pixel counts, HDR/EXR digests and the gap list. Timings are
  shared-hardware measurements, not dedicated-hardware p95 budgets.

Run it with:

```sh
python3 tools/archviz_fixture.py --engine ./app \
    --report archviz-report.json --hdr exterior.hdr
```

It also runs in the agent-alpha suite
(`tools/test_agent_alpha.py::test_archviz_fixture`), and
`archviz_tests.blood` covers the engine-side matrix (openings, GI
partition/lift, HDR/EXR magic, camera save/open).

The fixture also caught an engine bug: GI + HDR/EXR renders emitted
the `color_space` result field twice (once from the GI section, once
from the format section), which the strict in-repo JSON parser
rejects. Fixed in `protocol.blood` (format section only adds it when
GI is absent) and pinned by `archviz_tests.blood`.

## Gap audit

- GI does not combine with physical cameras yet: GI evidence uses the
  simple camera at the same pose; physical-camera stills are
  direct-light only. (M16/M17)
- No sun/sky model operation: directional sun plus the gradient
  environment flag only; no time-of-day, geographic sky, or HDRI
  import in the fixture path. (M16)
- No IES/photometric lights and no light portals; interior GI at
  8 paths/pixel is convergence evidence, not a noise-free production
  render, and there is no denoiser in the loop yet. (M16)
- Glass is a transmissive preset box: no thin-glass caustics, no
  portal sampling through the window opening. (M15/M16)
- Box-primitive architecture only in this fixture: no pitched roof,
  stairs, railings, or vegetation cards; those are modeling/spline
  work, not fixture hacks. (M02/M18/M19)
- No independent/human visual quality review of the renders, and no
  dedicated-hardware p95 profile (#169); the archviz checkbox on
  #172 stays open until that review exists.
