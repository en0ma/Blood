#!/usr/bin/env python3
"""Gate B 5-second title deliverable (external-agent example).

The gate_b_title fixture proves the sequence pipeline; this tool
produces the reviewable deliverable Gate B asks for: the full
120-frame / 24 fps title manifest reviewed frame by frame
(blank, flicker, coverage-collapse, presence-drop and clipping
QA using native blood-sequence-review/1 thresholds),
rendered review frames tiled into a contact sheet, a final
frame, and an unseen-brief repeat (reworded title, same generic
ops) reviewed the same way. Human visual review remains the
acceptance gate -- this tool makes that review possible and
records the measured QA beside the pictures.

Usage: python3 tools/gate_b_deliverable.py [--engine ./app]
       [--out DIR] [--json]
Exit code 0 only when every assertion passes.
"""

import argparse
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_b_title as gb

REVIEW_FRAMES = [0, 12, 24, 36, 48, 60, 72, 84, 96, 108, 114, 119]
# One accent can occlude another. A larger drop warrants inspection.
REVIEW = {"max_presence_drop": 1}


def run(engine_path, out_dir):
    fixture = gb.Fixture(engine_path)
    os.makedirs(out_dir, exist_ok=True)
    engine = gb.Engine(engine_path, fixture.transcript)
    try:
        fixture.build(engine)
        manifest = fixture.sequence(engine, 0, gb.FRAMES, review=REVIEW)
        qa = manifest["review"]
        fixture.check(qa["frames_reviewed"] == 120,
                      "all 120 frames reviewed")
        fixture.check(qa["counts"]["blank"] == 0,
                      f"no blank frames {qa['flagged'][:3]}")
        fixture.check(qa["counts"]["presence_drop"] == 0,
                      "no glyph/accent vanishes mid-title")
        review = engine.call(
            "observe.review", times=[frame / gb.FPS_NUM for frame in REVIEW_FRAMES],
            cols=4, animation=0, cloners=[0], include_cells=True,
            width=192, height=108, samples=2, seed=gb.SEED,
            camera=gb.CAMERA, lights=gb.LIGHTS, format="ppm",
            curve="aces", exposure=6.0)
        fixture.check(len(review["cell_images"]) == len(REVIEW_FRAMES),
                      "all selected frames delivered")
        for frame, encoded in zip(REVIEW_FRAMES, review["cell_images"]):
            with open(os.path.join(
                    out_dir, f"frame-{frame:03d}.ppm"), "wb") as fh:
                fh.write(base64.b64decode(encoded))
        with open(os.path.join(out_dir, "contact-sheet.ppm"), "wb") as fh:
            fh.write(base64.b64decode(review["image_base64"]))
        final = engine.call(
            "render.image", animation=0, cloners=[0], time=REVIEW_FRAMES[-1] / gb.FPS_NUM,
            width=256, height=144, samples=4,
            seed=gb.SEED, camera=gb.CAMERA, lights=gb.LIGHTS,
            format="png", curve="aces", exposure=6.0)
        png = base64.b64decode(final["image_base64"])
        fixture.check(png[:8] == b"\x89PNG\r\n\x1a\n", "final PNG")
        with open(os.path.join(out_dir, "final-frame.png"),
                  "wb") as fh:
            fh.write(png)
        # Unseen-brief repeat: reword BLOOD -> LOVA + hide the
        # fifth glyph, same generic ops, review all 120 again.
        for glyph_id, letter in zip(fixture.evidence["glyph_ids"],
                                    "LOVA"):
            engine.call("text.set_content", guard=True,
                        object=glyph_id, text=letter)
        engine.call("object.set_visible", guard=True,
                    object=fixture.evidence["glyph_ids"][4],
                    visible=False)
        variant = fixture.sequence(engine, 0, gb.FRAMES, review=REVIEW)
        variant_qa = variant["review"]
        fixture.check(
            variant["manifest_digest"]
            != manifest["manifest_digest"],
            "unseen-brief wording changes the sequence")
        fixture.check(variant_qa["frames_reviewed"] == 120,
                      "unseen brief reviewed all 120 frames")
        fixture.check(variant_qa["counts"]["blank"] == 0,
                      "unseen brief has no blank frames")
    finally:
        engine.close()
    evidence = {
        "schema": "gate-b-deliverable/1",
        "status": "pass",
        "assertions": fixture.assertions,
        "ops": len(fixture.transcript),
        "title": "BLOOD",
        "frames": gb.FRAMES,
        "fps": gb.FPS_NUM / gb.FPS_DEN,
        "duration_seconds": gb.FRAMES / gb.FPS_NUM,
        "manifest_digest": manifest["manifest_digest"],
        "distinct_digests": len({f["digest"]
                                  for f in manifest["frames"]}),
        "review": qa,
        "review_frames": REVIEW_FRAMES,
        "contact_sheet": "contact-sheet.ppm",
        "final_frame": "final-frame.png",
        "unseen_brief": {
            "title": "LOVA",
            "manifest_digest": variant["manifest_digest"],
            "review": variant_qa,
        },
        "human_visual_review": "pending -- contact sheet and "
                               "final frame are the review "
                               "artifact; QA numbers do not "
                               "replace looking at them",
    }
    with open(os.path.join(out_dir, "evidence.json"), "w") as fh:
        json.dump(evidence, fh, indent=2, sort_keys=True)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--out", default="gate-b-deliverable")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        evidence = run(args.engine, args.out)
    except gb.FixtureFailure as failure:
        print(f"gate-b-deliverable: FAIL: {failure}",
              file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(evidence, indent=2, sort_keys=True))
    else:
        qa = evidence["review"]
        print(f"gate-b-deliverable: pass "
              f"({evidence['assertions']} assertions, "
              f"120 frames reviewed, clean={qa['clean']}, "
              f"flagged={len(qa['flagged'])}, "
              f"sheet in {args.out}/)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
