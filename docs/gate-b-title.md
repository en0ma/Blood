# Gate B title fixture — motion-design sequence evidence (#172/#168)

Gate B asks for a five-second broadcast title (120 frames) built by an
external agent through generic operations, with wording/timing
revision after reload and review of all 120 frames. This slice lands
the frame-sequence pipeline and a runnable external fixture; it does
not close any #172/#168 checkbox — independent/human visual review of
the title, in-place key editing, and the 480-frame #168 acceptance
remain open (gaps below).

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

## Fixture (`tools/gate_b_title.py`)

External-agent example, generic ops only, two engine processes:

1. Build: backdrop/ground, cubic spline arc, `text.on_spline` title
   "BLOOD" (372 faces, stroke font), linear cloner (9 accents) with
   time effector, material presets, keyframed `position.y` title
   settle (bezier) + `material.emission.r` pulse. 13 objects.
2. Frames 0–59 as a chunked sequence job (10-frame chunks,
   cancel at 20, resume), then authored `project.save`
   (28,363-byte document) and process exit.
3. Fresh process: `project.open` mid-sequence, frames 60–119,
   full 120 one-shot; halves concatenate to the full manifest
   digest-for-digest; scrubbed frames 119/0/90/37 match sequential;
   frame 120 is exactly t=5s.
4. Defect: title hidden at frame 60 — digest changes, object
   presence 9→8, material presence 4→3, title absent from object
   AOV; repaired on a preview branch, exact frame digest restored,
   unrelated IDs preserved through commit.
5. Retime after reload: new animation asset on a branch changes
   frame 30; authored source keys and mainline frame unchanged
   after discard. (No in-place key-edit/rebind op exists yet;
   duplicate channel/target binds reject — see gaps.)

Result: pass, 1000 assertions, 61 protocol ops. All 120 frame
digests distinct; manifest digest `fnv1a64:4e55da3a1e57b829`;
hierarchy 1 build + 119 refits across the full sequence.

## Measurements (shared VM, incl. IPC; not dedicated-hardware p95)

| Workload | Measured |
| --- | --- |
| Preview size | 96×54, 1 sample, seed 7 |
| Per-frame median | ~43 ms (min ~41, max ~77 across chunk polls) |
| Full 120 frames one-shot | ~5.2 s |
| Second half (60 frames, post-reopen) | ~3.9 s |
| Whole fixture | ~13 s wall |

Per-frame cost is dominated by title/clone geometry shading at
preview size, not hierarchy rebuilds (1 build + 119 refits). These
are shared-hardware actuals for regression tracking, not budgets.

## Gate B assessment and gaps

Passed as foundation: deterministic 120-frame/5s sequence, chunked
job equivalence, mid-sequence authored save/reopen, seek ==
sequential, defect detect/repair preserving IDs, retime-after-reload
path, per-frame manifest evidence for all 120 frames.

Still open before Gate B/#172/#168 can close:

- Independent/human visual review of all 120 frames (manifest
  digests prove determinism, not title quality; stroke font is not
  a production typeface — no font-file loading yet).
- Wording/timing revision after reload is now a first-class edit
  (`animate.edit_keys`/`animate.rebind`/`animate.layer`/
  `text.set_content`, M25 #168); the fixture above still exercises
  the older new-asset retime path and has not been re-run against
  the in-place ops.
- #168 full acceptance: 480-frame layered clips/constraints/
  drivers, bake tolerance, curve-editor depth.
- Motion blur / depth of field on sequence frames (camera depth is
  M17), file-path save/open, dedicated-hardware p95 budgets.
- Title stroke-prism joints report intersection defects
  (512 on this fixture); glyph union is future text depth.
