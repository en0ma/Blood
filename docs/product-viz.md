# M29 domain fixture 1: product visualization

Evidence record for the first M29 creative-domain fixture (#172),
following the Gate A/B pattern. Built by an external-agent harness
through discovered generic protocol operations only — no
fixture-specific engine code.

## Run it

```sh
blood build
python3 tools/product_viz.py \
  --report product-viz-report.json \
  --document product-viz-project.json \
  --render product-viz.png --hdr product-viz.hdr
```

Exit code is 0 only if every assertion passes. The JSON report
(schema `product-viz/1`) carries the brief, phase timings/op counts,
AOV counters, document digest/size, render/HDR hashes, sequence
digests and the gap audit. `tools/test_agent_alpha.py` runs the
harness end to end; `product_viz_tests.blood` mirrors the flow at
the session layer (3 tests), and `product_viz_smoke` in `main.blood`
wires it into the reference run.

## Fixture brief

- Studio perfume bottle: cyclorama floor/wall (objects 0/1),
  pedestal (2), hero body (3) with glass neck (4), brushed-metal
  cap (5), label (6) and emissive accent stripe (7) parented to the
  body, two props (8/9). Ten materials: custom floor/wall/body/label
  plus wood, glass, brushed_metal, emissive_panel, ceramic and
  matte_plastic presets.
- Stored physical camera asset (ID 0): 50 mm, f/4, focus 3.7 m,
  ISO 100, eye (1.9, 1.75, 3.1) → target (0, 1.05, 0); DoF range
  asserted around the focus plane; framing guides queried.
- 3-point studio lights: area key, spot fill, directional rim.
- Turntable: `rotation.y` on the hero, −0.5 rad @0 s, +0.5 @2.5 s,
  −0.5 @5 s (linear); 25-frame sequence at 24 fps through the
  stored camera.
- Delivery: 96×72 ACES PNG, Radiance HDR and OpenEXR exports, plus
  a GI still (2 bounces, 4 paths; simple camera — physical-camera
  GI rejects by design).
- Defect: after reopen, the label (object 6) is hidden. The harness
  must detect it from `scene.describe` and the object/material
  AOVs, repair it on a preview branch, and commit without changing
  any unrelated ID.

## Evidence (asserted)

1. **Build.** Discovery advertises every op used (164 ops,
   protocol 0.2). Analytical turntable samples out of order match
   (−0.5, 0.5, 0, 0 rad). `inspect.defects` clean.
2. **Material separation.** All 10 objects and all 10 materials own
   AOV pixels; hero body is ~12% of frame, label 418 px, cap/hero
   mean axial depth nearer than the back wall. Baseline mean RGB
   ≈ (0.34, 0.35, 0.36) — a lit studio frame, not a black render.
3. **Sequence.** 25 distinct frame digests; scrubbed frame 12
   digest equals the sequential manifest entry.
4. **Delivery.** PNG 20,876 B, HDR 19,868 B (`#?` magic), EXR
   84,409 B (OpenEXR magic); GI still mean RGB ≈ 0.95. Repeat
   renders byte-identical.
5. **Save/reopen.** Authored document 14,376 B, digest
   `fnv1a64:3909239935e2e4c8`; fresh process reopens with stable
   object IDs 0–9, camera asset ID 0 active, animation intact,
   AOV counters and PNG identical to baseline.
6. **Defect + repair.** Label pixels 418 → 0 detected via describe
   (`hidden == [6]`) and AOVs while every unrelated object remains
   present and geometry stays defect-clean. Repair-branch preview
   restores baseline AOVs while mainline stays defective; racing
   branch commit conflicts (`-32006`). Unrelated IDs unchanged.
7. **Undo/redo/stale.** Undo restores the defect, redo the repair,
   revisions monotonic; stale-revision write rejects (`-32001`)
   without mutation. Final PNG and HDR byte-identical to baseline.

118 assertions, 87 protocol ops across two engine processes.

## Measurements (#169)

Shared VM, Blood v0.0.22, engine built from this tree; single
harness run under parallel load (treat as order-of-magnitude, not
p95): build phase ~11.2 s (dominated by the 25-frame sequence,
~8.1 s ≈ 324 ms/frame at 48×36 through the physical camera),
96×72 ACES render median-of-3 ~0.19–0.40 s across runs,
reopen+defect+repair phase ~3.4 s, median op ~2 ms. Physical-camera
sequence frames are the known hot spot; dedicated-hardware p95
budgets remain open (#169).

## Gap audit (honest)

- Fixture does not yet exercise the M15 layered closures
  (clearcoat/transmission/subsurface/anisotropy, landed #236):
  body gloss and the glass neck are preset/custom approximations
  and liquid-through-glass is unproven, so the hero is an opaque
  glossy bottle, not a refractive one.
- Box-primitive product only: no lathe/sweep bottle silhouette,
  rounded bevels, or label typography in this fixture.
- No independent/human visual quality review and no
  reference-matching/portrait reframing (#197) yet — framing is
  asserted from AOV fractions, not judged.
- GI still uses the simple camera; physical-camera GI and
  denoising are open (M16).
- Delivery assets are hash-verified in-process, not yet verified
  in a separate consumer via #170 interchange.
- Timings are shared-VM measurements, not published budgets.

No #172 acceptance checkbox closes on this fixture alone: it is
domain evidence toward the six-fixture acceptance, which also
needs independent review and the remaining five domains.
