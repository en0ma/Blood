#!/usr/bin/env python3
"""Production typeface fixture path (M18 #161).

Imports a user-supplied production typeface (never bundled with the
repo) through generic protocol operations and proves the title path:
font.import (glyf/CFF/CFF2, collection face selection) ->
font.inspect -> font.shape (GSUB ligatures) -> text.measure ->
text.create_glyphs per-glyph title -> render/observe evidence ->
authored save -> fresh-process reopen with stable IDs -> hidden
glyph defect detected from AOVs and repaired on a preview branch
preserving unrelated IDs.

Usage:
  python3 tools/production_typeface.py --font /path/to/Typeface.otf \
      [--face-index N] [--text BLOOD] [--engine ./app] [--json]

The font file is read locally and sent base64 to the engine process;
nothing is copied into the repository. Exit 0 only when every
assertion passes.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMERA = {"projection": "perspective", "eye": [0, 0.6, 6],
          "target": [0, 0.35, 0], "up": [0, 1, 0], "focal_mm": 35,
          "sensor_width_mm": 36, "near": 0.1, "far": 100}
LIGHTS = [{"kind": "directional", "direction": [-0.4, -0.8, -0.45],
           "color": [1, 0.95, 0.9], "intensity": 2.6}]


class FixtureFailure(Exception):
    pass


class Engine:
    def __init__(self, path):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.ops = 0

    def call(self, method, guard=False, expect_error=None, **params):
        self.next_id += 1
        self.ops += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": method, "params": params}
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise FixtureFailure(f"{method}: engine closed stdout")
        response = json.loads(line)
        if expect_error is not None:
            code = response.get("error", {}).get("code")
            if code != expect_error:
                raise FixtureFailure(
                    f"{method}: expected error {expect_error}, got {response}")
            return response
        if "result" not in response:
            raise FixtureFailure(f"{method} failed: {response}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            self.revision = result["revision"]
        return result

    def close(self):
        try:
            self.call("server.shutdown")
        except Exception:
            pass
        self.proc.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font", required=True,
                        help="path to a user-supplied TTF/OTF/TTC file")
    parser.add_argument("--face-index", type=int, default=0)
    parser.add_argument("--text", default="BLOOD")
    parser.add_argument("--engine",
                        default=os.environ.get(
                            "BLOOD_ENGINE", os.path.join(ROOT, "app")))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    with open(args.font, "rb") as handle:
        font_bytes = handle.read()
    if len(font_bytes) > 4 * 1024 * 1024:
        raise FixtureFailure("font exceeds the 4 MiB import bound")

    assertions = 0

    def check(condition, label):
        nonlocal assertions
        assertions += 1
        if not condition:
            raise FixtureFailure(label)

    engine = Engine(args.engine)
    try:
        discovered = engine.call("protocol.discover", limit=512)
        ops = {op["name"] for op in discovered["operations"]}
        for required in ("font.import", "font.inspect", "font.shape",
                         "font.set_variation", "text.measure",
                         "text.create_glyphs", "render.image",
                         "observe.buffers", "project.save",
                         "project.open", "branch.create",
                         "branch.commit", "object.set_visible",
                         "scene.describe"):
            check(required in ops, f"missing operation {required}")

        imported = engine.call(
            "font.import", guard=True,
            data_base64=base64.b64encode(font_bytes).decode(),
            face_index=args.face_index)
        font = imported["font"]
        check(imported["outline"] in ("glyf", "cff", "cff2"),
              "outline kind reported")
        check(imported["face_index"] == args.face_index,
              "face index honoured")
        check(imported["glyphs"] > 0, "glyphs present")

        inspected = engine.call("font.inspect", font=font)
        check(inspected["digest"] == imported["digest"],
              "inspect digest matches import")

        shaped = engine.call("font.shape", font=font, text=args.text)
        check(len(shaped["shaped"]) >= 1, "shaping produced glyphs")
        check(all(pair["glyph"] < imported["glyphs"]
                  for pair in shaped["shaped"]),
              "shaped glyph IDs in range")

        if imported["axes"]:
            coords = [axis["default"] for axis in imported["axes"]]
            varied = engine.call("font.set_variation", guard=True,
                                 font=font, coords=coords)
            check(varied["variation"] == coords,
                  "variation coordinates round-trip")

        measured = engine.call("text.measure", font=font,
                               text=args.text, size=1.0)
        check(measured["width"] > 0, "measured width positive")
        placed = [pair for pair in shaped["shaped"]
                  if pair["codepoint"] != 32]
        check(measured["glyphs"] == len(placed),
              "measure glyph count matches shaping")

        created = engine.call(
            "text.create_glyphs", guard=True, font=font,
            text=args.text, size=1.0, depth=0.1,
            origin=[-measured["width"] / 2.0, 0, 0])
        objects = created["objects"]
        check(len(objects) == len(placed),
              "one object per shaped glyph")

        observed = engine.call(
            "observe.buffers", width=96, height=54, samples=1,
            seed=7, camera=CAMERA, lights=LIGHTS)
        baseline_ids = observed["object_ids"]
        visible = sum(1 for value in baseline_ids if value >= 0)
        check(visible > 0, "title visible in observation AOV")

        rendered = engine.call(
            "render.image", width=96, height=54, samples=1, seed=7,
            camera=CAMERA, lights=LIGHTS, format="png")
        check(rendered.get("image_base64"), "PNG render produced")

        # File transport: production fonts make documents larger
        # than the 1 MiB protocol line.
        handle, document_path = tempfile.mkstemp(suffix=".blood")
        os.close(handle)
        os.unlink(document_path)
        saved = engine.call("project.save_file", path=document_path,
                            camera=CAMERA, timebase=[1, 24])
        document_bytes = os.path.getsize(document_path)
        check(document_bytes > 0, "authored document saved")
        evidence = {
            "family": imported["family"],
            "outline": imported["outline"],
            "face_index": imported["face_index"],
            "collection_faces": imported["collection_faces"],
            "glyphs": imported["glyphs"],
            "ligatures": imported["ligatures"],
            "axes": [axis["tag"] for axis in imported["axes"]],
            "color_bases": imported["color_bases"],
            "shaped": shaped["shaped"],
            "width": measured["width"],
            "objects": objects,
            "visible_pixels": visible,
            "document_bytes": document_bytes,
        }
        ops_first = engine.ops
    finally:
        engine.close()

    # Fresh process: reopen, stable IDs, defect + branch repair.
    engine = Engine(args.engine)
    try:
        opened = engine.call("project.open_file", guard=True,
                             path=document_path)
        check(opened["revision"] > 0, "reopen advances revision")
        described = engine.call("scene.describe")
        check(described["object_count"] == len(objects),
              "object count preserved after reopen")
        observed = engine.call(
            "observe.buffers", width=96, height=54, samples=1,
            seed=7, camera=CAMERA, lights=LIGHTS)
        check(observed["object_ids"] == baseline_ids,
              "observation identical after reopen")

        engine.call("object.set_visible", guard=True,
                    object=objects[0], visible=False)
        defect = engine.call(
            "observe.buffers", width=96, height=54, samples=1,
            seed=7, camera=CAMERA, lights=LIGHTS)
        check(defect["object_ids"] != baseline_ids,
              "hidden glyph defect visible in AOVs")
        repair = engine.call("branch.create", name="repair")
        engine.call("object.set_visible", branch="repair",
                    expected_revision=repair["base_revision"],
                    object=objects[0], visible=True)
        repaired = engine.call(
            "observe.buffers", branch="repair", width=96, height=54,
            samples=1, seed=7, camera=CAMERA, lights=LIGHTS)
        check(repaired["object_ids"] == baseline_ids,
              "branch repair restores baseline AOVs")
        engine.call("branch.commit", name="repair")
        evidence["ops"] = ops_first + engine.ops
    finally:
        engine.close()
        if os.path.exists(document_path):
            os.unlink(document_path)

    report = {"format": "production-typeface/1", "status": "pass",
              "assertions": assertions, "evidence": evidence}
    if args.json:
        print(json.dumps(report))
    else:
        print(f"production typeface: pass ({assertions} assertions, "
              f"{evidence['family'] or 'unnamed'} "
              f"{evidence['outline']}, {len(objects)} glyph objects)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FixtureFailure as failure:
        print(f"production typeface: FAIL: {failure}", file=sys.stderr)
        sys.exit(1)
