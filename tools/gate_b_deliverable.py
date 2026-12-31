#!/usr/bin/env python3
"""Gate B 5-second title deliverable (external-agent example).

The gate_b_title fixture proves the sequence pipeline; this tool
produces the reviewable deliverable Gate B asks for: the full
120-frame / 24 fps title manifest reviewed frame by frame
(blank, flicker, coverage-collapse, presence-drop and clipping
QA mirroring native blood-sequence-review/1 thresholds),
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
# Native SequenceReviewSpec.default() thresholds.
MIN_COVERAGE = 0.05
MAX_LUMA_JUMP = 0.18
MAX_COVERAGE_DROP = 0.25
# Declared for this title: cloner accents occlude each other
# (presence 13<->14); a drop of 2+ would be a glyph vanishing.
MAX_PRESENCE_DROP = 1
MAX_MEAN_LUMA = 1.0


def review(frames):
    """Mirror of native sequence_review() over manifest dicts."""
    flagged = []
    worst_jump, worst_frame = 0.0, frames[0]["frame"]
    prev = None
    counts = {"blank": 0, "flicker": 0, "coverage_drop": 0,
              "presence_drop": 0, "clipped": 0}
    for entry in frames:
        r, g, b = entry["mean_rgb"]
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        flags = []
        if entry["coverage"] < MIN_COVERAGE:
            flags.append("blank")
            counts["blank"] += 1
        if luma > MAX_MEAN_LUMA:
            flags.append("clipped")
            counts["clipped"] += 1
        if prev is not None:
            jump = abs(luma - prev[0])
            if jump > worst_jump:
                worst_jump, worst_frame = jump, entry["frame"]
            if jump > MAX_LUMA_JUMP:
                flags.append("flicker")
                counts["flicker"] += 1
            if prev[1] - entry["coverage"] > MAX_COVERAGE_DROP:
                flags.append("coverage_drop")
                counts["coverage_drop"] += 1
            if prev[2] - entry["objects_present"] > MAX_PRESENCE_DROP:
                flags.append("presence_drop")
                counts["presence_drop"] += 1
        if flags:
            flagged.append({"frame": entry["frame"], "flags": flags,
                            "luma": round(luma, 6),
                            "coverage": entry["coverage"],
                            "objects_present":
                                entry["objects_present"]})
        prev = (luma, entry["coverage"], entry["objects_present"])
    return {
        "schema": "blood-sequence-review/1",
        "frames_reviewed": len(frames),
        "clean": not flagged,
        "flagged": flagged,
        "counts": counts,
        "worst_luma_jump": round(worst_jump, 6),
        "worst_flicker_frame": worst_frame,
        "min_coverage": min(f["coverage"] for f in frames),
        "max_coverage": max(f["coverage"] for f in frames),
    }


def parse_ppm(data):
    # Scan header tokens; exactly one whitespace byte follows
    # maxval, and pixel data may itself start with whitespace.
    tokens, pos = [], 0
    while len(tokens) < 4:
        while pos < len(data) and chr(data[pos]).isspace():
            pos += 1
        start = pos
        while pos < len(data) and not chr(data[pos]).isspace():
            pos += 1
        tokens.append(data[start:pos])
    pos += 1
    assert tokens[0] == b"P6", "PPM magic"
    width, height, maxval = (int(tokens[1]), int(tokens[2]),
                             int(tokens[3]))
    assert maxval == 255
    pixels = data[pos:]
    assert len(pixels) >= width * height * 3
    return width, height, pixels[:width * height * 3]


def contact_sheet(tiles, cols=4):
    width, height, _ = tiles[0]
    rows = (len(tiles) + cols - 1) // cols
    sheet_w, sheet_h = width * cols, height * rows
    sheet = bytearray(sheet_w * sheet_h * 3)
    for index, (w, h, pixels) in enumerate(tiles):
        assert (w, h) == (width, height)
        ox, oy = (index % cols) * width, (index // cols) * height
        for y in range(height):
            src = y * width * 3
            dst = ((oy + y) * sheet_w + ox) * 3
            sheet[dst:dst + width * 3] = pixels[src:src + width * 3]
    header = f"P6\n{sheet_w} {sheet_h}\n255\n".encode()
    return header + bytes(sheet)


def run(engine_path, out_dir):
    fixture = gb.Fixture(engine_path)
    os.makedirs(out_dir, exist_ok=True)
    engine = gb.Engine(engine_path, fixture.transcript)
    try:
        fixture.build(engine)
        manifest = fixture.sequence(engine, 0, gb.FRAMES)
        qa = review(manifest["frames"])
        fixture.check(qa["frames_reviewed"] == 120,
                      "all 120 frames reviewed")
        fixture.check(qa["counts"]["blank"] == 0,
                      f"no blank frames {qa['flagged'][:3]}")
        fixture.check(qa["counts"]["presence_drop"] == 0,
                      "no glyph/accent vanishes mid-title")
        tiles = []
        for frame in REVIEW_FRAMES:
            t = frame / gb.FPS_NUM
            engine.call("animate.evaluate", guard=True,
                        animation=0, time=t)
            engine.call("mograph.evaluate", guard=True,
                        cloner=0, time=t)
            result = engine.call(
                "render.image", width=192, height=108, samples=2,
                seed=gb.SEED, camera=gb.CAMERA, lights=gb.LIGHTS,
                format="ppm", curve="aces", exposure=6.0)
            data = base64.b64decode(result["image_base64"])
            tiles.append(parse_ppm(data))
            with open(os.path.join(
                    out_dir, f"frame-{frame:03d}.ppm"), "wb") as fh:
                fh.write(data)
        sheet = contact_sheet(tiles)
        with open(os.path.join(out_dir, "contact-sheet.ppm"),
                  "wb") as fh:
            fh.write(sheet)
        final = engine.call(
            "render.image", width=256, height=144, samples=4,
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
        variant = fixture.sequence(engine, 0, gb.FRAMES)
        variant_qa = review(variant["frames"])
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
