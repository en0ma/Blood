# Kite: camera visibility after cheek sculpting

This experiment extends [the contact study](contacts.md), not the artistic reference fit. The same 50 mm sculpt is applied to loose and surface-bound details; the test asserts identical head vertices. Existing reference renders: [loose front](reg-front.png), [bound front](follow-front.png), [loose oblique](reg-side.png), [bound oblique](follow-side.png). These are prior contact-study images, not new sweep renders.

## Reproduce

Run `blood build` then `python3 tools/test_agent_alpha.py ServeTransport.test_kite_visibility_sweep`. The test opens the original project, creates both variants, reopens each, and samples animation 0 at frames 0–48, 24 fps, using the six IDs in contacts.json. Camera eye X is 0 or 0.38 m; remaining camera parameters come from camera.jsonl. Resolution is 128 × 128, one sample, minimum one visible centre-ray pixel. Each variant has 588 subject-frame observations; the bound variant is repeated for determinism. The logs emit KITE_VISIBILITY_CONTROL and KITE_VISIBILITY JSON records.

## Interpretation and limitations

Compare failed sample counts per detail and camera, then inspect interval evidence and attributed blocker IDs. A failure from an oblique camera may be natural self-occlusion. This is a sampled visibility test, not a contact guarantee or a likeness metric. Zero isolated pixels may reflect subpixel geometry, clipping or other sampling limitations; do not infer burial from that alone. New diagnostic images remain pending.


## Measured paired trial

Validated at commit `bb6a13e` on Linux amd64, Blood 0.0.22, Clang 21.1.8. Native check, lint, build and tests passed (231.585 seconds combined); reference rendering and all seven expected output files passed. The targeted paired transport test passed in 892.872 seconds.

Failed samples out of 49 per detail (camera order: front, oblique):

| Detail | Loose front | Bound front | Loose oblique | Bound oblique |
|---|---:|---:|---:|---:|
| 9 | 49 | 0 | 49 | 0 |
| 10 | 49 | 0 | 49 | 0 |
| 11 | 49 | 0 | 49 | 45 |
| 20 | 0 | 0 | 0 | 0 |
| 21 | 0 | 0 | 0 | 0 |
| 22 | 0 | 0 | 0 | 0 |
| Total (294 per camera) | 147 | 0 | 147 | 45 |

Across both cameras, failures decrease from 294/588 to 45/588. Attachment restores front visibility but does not guarantee oblique visibility: detail 11 still fails 45 samples. The loose front report attributes detail 11 to head object 2, with a witness at pixel (41,81) and a ray-depth gap of 0.00606644 m. These are sampled results at the declared resolution, not continuous visibility guarantees. Full external suite was not rerun in this sandbox; new sweep images remain outstanding.
