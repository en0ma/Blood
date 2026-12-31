# Kite: camera visibility after cheek sculpting

This experiment extends [the contact study](contacts.md), not the artistic reference fit. The same 50 mm sculpt is applied to loose and surface-bound details; the test asserts identical head vertices. Existing reference renders: [loose front](reg-front.png), [bound front](follow-front.png), [loose oblique](reg-side.png), [bound oblique](follow-side.png). These are prior contact-study images, not new sweep renders.

## Reproduce

Run `blood build` then `python3 tools/test_agent_alpha.py ServeTransport.test_kite_visibility_sweep`. The test opens the original project, creates both variants, reopens each, and samples animation 0 at frames 0–48, 24 fps, using the six IDs in contacts.json. Camera eye X is 0 or 0.38 m; remaining camera parameters come from camera.jsonl. Resolution is 128 × 128, one sample, minimum one visible centre-ray pixel. Each variant has 588 subject-frame observations; the bound variant is repeated for determinism. The logs emit KITE_VISIBILITY_CONTROL and KITE_VISIBILITY JSON records.

## Interpretation and limitations

Compare failed sample counts per detail and camera, then inspect interval evidence and attributed blocker IDs. A failure from an oblique camera may be natural self-occlusion. This is a sampled visibility test, not a contact guarantee or a likeness metric. Zero isolated pixels may reflect subpixel geometry, clipping or other sampling limitations; do not infer burial from that alone. Numerical comparison and new diagnostic images are pending execution of the paired trial.
