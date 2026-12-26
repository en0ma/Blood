# Simulation shot domain fixture (M29, #172)

`tools/simulation_shot.py` is the external-agent simulation-shot
acceptance fixture. It drives the engine binary only through
discovered generic protocol operations (JSON-RPC over stdio), in two
separate processes. No fixture-specific engine code exists; every gap
found is recorded below as a capability gap, not patched around. The
one engine gap the fixture exposed — physics worlds were not
persisted by `blood-project/1`, so a shot containing rigid dynamics
could not be saved at all — is closed in this slice (see below).

## Brief

- Domain: simulation shot, one combined stage at metre scale.
- Rigid dynamics: a six-crate pyramid (box bodies, mass 2, friction
  0.6) on a plane body, struck by a CCD projectile crate (mass 6,
  velocity 6.5/1.2/0) in a 240 Hz world with 4 substeps. By t=1.0 s
  the projectile has travelled from x=-6 to x=-2.53 and the top crate
  has been knocked from x=-2.0 to x=-1.51.
- Cloth: a 13x9 pinned banner garment (117 particles, 192 faces)
  pushed by a moving box mesh collider; zero tears, max stretch
  ~0.002, max penetration ~0.012 at t=1.0 s.
- Particles: burst (160) + rate (90/s) spark emitter at the impact
  point with plane collision, trails and materialized instances
  (174 alive at t=1.0 s, peak 213).
- Smoke/fire: 16x24x16 MAC grid with combustion (burned fuel 0.023
  by t=1.0 s), a solid sphere obstacle, total density 0.105,
  centre of mass rising 0.39 -> 0.59, divergence ~4e-6.
- All four systems step in lockstep 0.25 s chunks to t=1.0 s, then
  continue to t=1.5 s for the save/reopen continuation proof.
- Camera: stored physical camera (35 mm) surviving authored
  save/open; hero still 96x64 with volume compositing.

## Evidence

- Cache/seek determinism: particle and smoke caches baked at
  t=0.5 s; after stepping to t=1.0 s, seek back to 0.5 reproduces
  the baked digests exactly, and seek forward to 1.0 reproduces the
  t=1.0 digests.
- Sequence: 36 frames at 24 fps, 64x48, particles+smoke+volumes.
  One-shot, scrubbed (frames 18-35) and chunked job (cancel+resume)
  manifests agree digest-for-digest; 36 distinct frame digests;
  manifest `fnv1a64:49359382b494345c`.
- Volume render: hero frame mean RGB 0.0638 with volumes vs 0.0617
  without, identical coverage 0.728; object/material/depth AOVs
  contain floor, crate, projectile, banner and burner.
- Authored save/reopen: the document is 2,388,773 bytes — over the
  1 MiB protocol line limit, so it travels by file transport
  (`project.save_file`/`inspect_file`/`open_file`). Fresh-process
  reopen preserves all 225 object IDs and the stored camera; every
  system resumes at t=1.0 s and continuing to t=1.5 s reproduces
  the reference state exactly (full rigid-body sample, garment
  diagnostics, particle digest, smoke digest) with identical AOV
  counters.
- Defect loop: projectile hidden after reopen, detected via object
  AOVs (13 pixels -> 0, unrelated crate remains), repaired on a
  preview branch whose AOVs match baseline exactly, racing branch
  commit conflicts (-32006), commit, undo/redo, stale-write
  rejection (-32001), final AOVs identical to baseline.
- `inspect.defects` reports only the banner's 40 boundary edges —
  an open cloth sheet is non-manifold by construction; every other
  object is defect-clean.
- The report (`simulation-shot/1`) records assertions (51), op
  counts (159), per-phase timings, IDs, the lockstep timeline,
  document digest/bytes, sequence manifest, render evidence and
  the gap list. Timings are shared-hardware measurements (sequence
  phase ~16 s of the ~23 s run), not dedicated-hardware p95 budgets.

Run it with:

```sh
python3 tools/simulation_shot.py --engine ./app \
    --report simulation-report.json --render hero.png
```

It also runs in the agent-alpha suite
(`tools/test_agent_alpha.py::test_simulation_shot_fixture`), and
`simulation_shot_tests.blood` covers the engine-side matrix
(physics persistence continuation, combined lockstep diagnostics,
seek digests, sequence/scrub equality, volume compositing).

## Physics persistence (engine change in this slice)

`blood-project/1` now persists physics worlds: a `physics_world`
record per world (dt, gravity, substeps, iterations, tick count,
last-step diagnostics, and full body state — binding, collider,
pose, velocities, mass/inertia, material, damping, CCD, sleep and
accumulated force/torque). The field is omitted when a scene has no
worlds, so physics-free documents are byte-identical to before.
Decode validates every body (`DynBody.valid`, object binding in
range) and rejects the staged open atomically on any invalid record.
Continuation after reopen is bit-identical, pinned by
`simulation_shot_tests.blood` and by the fixture's t=1.5 s proof.

## Gap audit

- ~~`render.sequence` evaluates particles, smoke and liquid per
  frame but not rigid bodies or garments~~ — closed by the M29
  wrap-up slice: `physics`/`garments` sequence params step rigid
  worlds and garments to each frame (forward-only, frame-interval
  increments; one-shot/chunked/scrubbed manifests agree) in the
  still, temporal and GI paths. Remaining: no subframe solver
  motion blur (temporal frames evaluate solvers at frame center)
  and no solver seek. See `docs/creative-domain-audit.md`.
- No two-way coupling between systems: crates do not push the
  banner, the banner does not deflect sparks, smoke does not lift
  cloth. Each solver sees only its own colliders. (M08/M21/M22/M23)
- Garments and physics worlds have no cache/seek; determinism for
  them is proven by authored save/reopen continuation instead of
  time travel. (M08/M22)
- Volume rendering is single-scatter Beer-Lambert; no multiple
  scattering, and the smoke grid is dense (16x24x16 here), not
  sparse/tiled. (M16/M23)
- The document exceeds the 1 MiB protocol line at this shot size
  (particle trails/caches + smoke fields + garment state), so
  file transport is load-bearing; inline `project.save` cannot
  carry a production simulation shot. (M12/M28)
- Open cloth sheets always report boundary-edge defects; there is
  no authored "open surface is intentional" marker for
  `inspect.defects`. (M11/M22)
- No independent/human visual quality review of the renders, and no
  dedicated-hardware p95 profile (#169); the simulation checkbox on
  #172 stays open until that review exists.
