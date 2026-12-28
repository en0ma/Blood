# M14 production acceptance — district plus character (#117)

Integration evidence across M01–M13, in two layers that check each
other:

- **Native** (`production.blood`, protocol `production.run`,
  read-only): a seeded district — roads, junctions, sidewalks,
  plots, houses, utilities and windows as real scene geometry in an
  isolated scene (the caller's scene is unchanged). Road
  connectivity is derived from geometric bounds adjacency, not
  creation order. One expected window is omitted; detection
  raycasts every expected aperture from the street and reports the
  aperture whose ray reaches the house wall instead of a window —
  the defect entity is never disclosed to the detection step.
  Repair adds exactly that window and proves every pre-existing
  object kept its ID and world origin. The same run checks
  character scale (10 m humanoid giant, 1.8 m biped human, 0.9 m
  quadruped), animated channel sampling out of order, a four-angle
  turntable render digest, and publishes a per-milestone M01–M13
  evidence matrix (kernel / scene / protocol / persistence) with an
  explicit gap per row. Bounds: `blocks` 1..3 (four houses and
  eight windows per block), `defect_window` below the expected
  window count; out-of-range input is rejected, not guessed.
- **External** (`tools/production_fixture.py`): an external-agent
  runner that uses only discovered generic protocol operations over
  stdio, in two engine processes. Process 1 builds a one-block
  district, derives connectivity from described bounds, detects and
  repairs the missing window, adds character proxies with rig
  templates, animates and samples a channel out of order, renders,
  cross-checks `production.run`, and saves the authored project.
  Process 2 reopens the document in a fresh process and verifies
  stable IDs, all windows present, equivalent animation sampling
  and render coverage. It writes a JSON run manifest (seed, defect
  location, operation transcript with timings, invariants, digests,
  gaps); timings are measurements on shared hardware, not
  thresholds.

```sh
python3 tools/production_fixture.py --engine ./app --seed 7 \
    --defect-window 5 --report report.json --document project.json
```

## What this does not prove

- No acceptance checkbox closes on this slice. Independent human
  visual review of district/character frames, dedicated-hardware
  p95, and a matched Cinema 4D comparison remain open.
- The district is box-mass fixture geometry and the characters are
  template-scale proxies, not production archviz or skinned
  performances.
- M08/M12/M13 acceptance-depth slices were built but not on
  main when this matrix was published; their rows say so rather
  than claiming protocol/persistence evidence that is not merged.
- M14 closure still requires the original district and character
  evidence alongside this replay, per #117; #103 and #172 are not
  replaced by this checkpoint.
