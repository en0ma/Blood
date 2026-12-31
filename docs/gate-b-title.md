# Gate B title fixture — motion-design sequence evidence (#172/#168)

Gate B asks for a five-second broadcast title (120 frames) built by an
external agent through generic operations, with wording/timing
revision after reload and review of all 120 frames. This slice lands
the frame-sequence pipeline and a runnable external fixture; it does
not close any #172/#168 checkbox — independent/human visual review
of the title and the 480-frame #168 acceptance remain open
(gaps below).

## Sequence pipeline

- `sequence.blood`: `SequenceSpec` with an exact rational timebase
  (`fps_num/fps_den`, e.g. 24/1 or 24000/1001). Frame times are the
  rational `(start_frame + index) * fps_den / fps_num`, rounded to
  f64 exactly once, so sequential, chunked, scrubbed, and
  save/reopen-split renders evaluate identical times.
- Per frame the pinned scene evaluates the animation and cloners at
  the frame time (absolute evaluation, never integrated), then
  renders through the cached TLAS: built once, placement-refit per
  frame, guarded by the geometry revision so a stale tree never
  shades a frame. `Scene.render_image_prepared` matches one-shot
  `render_image` output on the same state (pinned in tests).
- Per-frame AOV manifest (`blood-sequence-manifest/1`): exact
  rational + float time, FNV-1a64 digest over canonical quantized
  AOVs (object/face/material IDs, depth, normals, RGB, lit/shadowed,
  coverage), valid pixels, coverage, mean RGB, depth range,
  object/material presence, lit/shadowed counts, hierarchy
  build/refit counters. Frame images are not retained or
  transported; any frame re-renders deterministically on demand.
- Protocol: `render.sequence` (read-only; live scene and revision
  untouched) and the same request as a cooperative job method
  chunked by frames (cancel/resume checkpoints; chunked manifest
  identical to one-shot). Protocol bounds: 240 frames,
  `frame_count * width * height * samples <= 4,194,304`; engine
  bounds: 1920 frames, 33,554,432 frame-pixels-samples, one-hour
  duration cap.

## Fixture (`tools/gate_b_title.py`, v2)

External-agent example, generic ops only, two engine processes.
V2 replaces the v1 stroke-font spline title (512 glyph-joint
intersection defects, retime via new animation asset) with filled
per-glyph objects and in-place revision:

1. Build: backdrop/ground, synthetic glyf font generated in-tool
   (block-letter outlines, no bundled font) via `font.import`,
   `text.create_glyphs` title "BLOOD" — five centred glyph objects
   (pose origin at layout origin + glyph centre, authored glyph
   record each), linear cloner (9 accents) with time effector,
   material presets, per-glyph staggered `position.y` settle +
   `rotation.z`/`rotation.x` in-place keys (16 bindings with the
   emission pulse). 17 objects, `inspect.defects` == 0.
2. Frames 0–59 as a chunked sequence job (10-frame chunks,
   cancel at 20, resume), then authored `project.save`
   (30,694-byte document incl. font asset + glyph records) and
   process exit.
3. Fresh process: `project.open` mid-sequence, frames 60–119,
   full 120 one-shot; halves concatenate to the full manifest
   digest-for-digest; scrubbed frames 119/0/90/37 match sequential;
   frame 120 is exactly t=5s.
4. Defect: glyph O hidden at frame 60 — digest changes, object
   presence 13→12, glyph absent from object AOV; repaired on a
   preview branch, exact frame digest restored, unrelated IDs
   preserved through commit.
5. Revision after reload, in place: `animate.edit_keys` retime of
   glyph B's settle binding on a branch changes frame 30;
   `text.set_content` rewords glyph D→A on a branch (same object
   ID, glyph index preserved) and changes frame 90; authored
   source keys/wording and mainline digests unchanged after
   discard. M16 motion blur proof: frame 12 re-rendered with a
   180-degree shutter (1/48s, 4 temporal samples) changes digest
   and reports motion statistics (5184 valid pixels, max
   0.256 px); the full 120-frame manifest stays still-shutter for
   fixture cost (temporal full sequence measured ~40 s one-shot
   at 4 samples on this VM).

Result: pass, 1024 assertions, 90 protocol ops. All 120 frame
digests distinct; manifest digest `fnv1a64:beead841a0d129f7`;
hierarchy 1 build + 119 refits across the full sequence.

Engine support landed with v2: `text.create_glyphs` protocol op,
centred glyph meshes with authored glyph records serialized in
`blood-project/1` (whole-text records byte-identical), per-glyph
wording edit, and `rotation.x/y/z` animation channels 15–17
(absolute Euler R = Rz·Ry·Rx, scale-preserving, idempotent;
`gate_b_title_tests.blood` matrix).

## Measurements (shared VM, incl. IPC; not dedicated-hardware p95)

| Workload | Measured |
| --- | --- |
| Preview size | 96×54, 1 sample, seed 7 |
| Per-frame median | ~50 ms (min ~37, max ~80 across chunk polls) |
| Full 120 frames one-shot | ~7.4 s |
| Second half (60 frames, post-reopen) | ~4.0 s |
| Whole fixture | ~16 s wall |

Per-frame cost is dominated by title/clone geometry shading at
preview size, not hierarchy rebuilds (1 build + 119 refits); v2's
filled glyphs + bevels cost more than v1's stroke prisms. These
are shared-hardware actuals for regression tracking, not budgets.

## Gate B assessment and gaps

Passed: deterministic 120-frame/5s sequence with filled
per-glyph title, chunked-job equivalence, mid-sequence authored
save/reopen (font + glyph records + rotation bindings), seek ==
sequential, defect detect/repair preserving IDs, in-place
retime/reword after reload, defect-clean glyphs, per-frame
manifest evidence for all 120 frames.

Still open before Gate B/#172/#168 can close:

- Independent/human visual review of all 120 frames (manifest
  digests prove determinism, not title quality; the fixture font
  is synthetic block letters, not a production typeface — real
  user fonts import through the same `font.import` path).
- #168 full acceptance: 480-frame layered clips/constraints/
  drivers, bake tolerance, curve-editor depth.
- Depth of field on sequence frames and full-sequence temporal
  rendering cost, dedicated-hardware p95 budgets.
- Per-glyph wording edits do not reflow neighbours (advance
  changes stay local to the edited glyph object).

## Deliverable + sequence review QA

`tools/gate_b_deliverable.py` produces the reviewable artifact:
full 120-frame manifest, per-frame QA review of all 120 frames,
12 rendered review frames tiled into a contact sheet, a final
frame, and an unseen-brief repeat (title reworded BLOOD -> LOVA
through generic ops) reviewed the same way. Evidence JSON
records manifest digests, QA counts and flagged frames beside
the pictures.

Native `sequence_review.blood` (`blood-sequence-review/1`) is
the general form: agent-declared thresholds over any
`FrameManifest` sequence flag blank/low-coverage frames, luma
flicker jumps, coverage collapses, object-presence drops (a
glyph vanishing mid-title) and clipped mean luma, with worst
flicker frame and coverage range. No beauty score, nothing
auto-fixed; intentional flashes/cuts declare wider thresholds.
The deliverable tool mirrors the native default thresholds over
protocol manifest entries. Human visual review of the contact
sheet remains the Gate B acceptance gate -- QA numbers prove
no blank/vanishing frames, not title quality.
