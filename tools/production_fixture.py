#!/usr/bin/env python3
"""M14 production acceptance fixture (#117): district + character.

External-agent runner. It drives the engine binary only through
discovered generic protocol operations (JSON-RPC over stdio), in two
separate engine processes:

  process 1  discover; build a one-block district (roads, junctions,
             sidewalks, plots, houses, utilities, windows) with one
             window omitted; derive road connectivity from described
             object bounds; detect the missing window by raycasting
             every expected aperture (the defect entity is never
             disclosed to the detection step); repair it and prove
             unrelated IDs/origins are unchanged; add giant/human/
             quadruped character proxies with rig templates; animate
             a turntable channel and sample it out of order; render;
             run production.run for the native matrix; save the
             authored project and exit;
  process 2  reopen the document in a fresh process, verify stable
             IDs, re-detect that every window is present, sample the
             animation again and render equivalent evidence.

A JSON run manifest records seed, defect location, operation
transcript (methods, timings, ok/error), invariants, digests and
gaps. Timings are measurements, not thresholds (shared hardware).

Usage:
  python3 tools/production_fixture.py [--engine ./app]
      [--seed 7] [--defect-window 5] [--report report.json]
      [--document project.json] [--main-commit SHA]
Exit code 0 only if every assertion passes.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time

REQUIRED_OPS = {
    "protocol.discover", "production.run", "scene.describe",
    "object.create_box", "object.inspect", "query.raycast",
    "rig.template", "animate.create", "animate.bind",
    "animate.sample", "animate.evaluate", "render.image",
    "project.save", "project.inspect", "project.open",
}
CAMERA = {"projection": "perspective", "eye": [16, 12, 20],
          "target": [0, 1, 0], "up": [0, 1, 0], "focal_mm": 35,
          "sensor_width_mm": 36, "near": 0.1, "far": 200}
LIGHTS = [{"kind": "directional", "direction": [-0.5, -1, -0.3],
           "intensity": 3}]


class FixtureFailure(AssertionError):
    pass


class Engine:
    def __init__(self, path, transcript):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.transcript = transcript

    def call(self, method, guard=False, **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": method, "params": params}
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        elapsed = (time.perf_counter() - started) * 1000.0
        if not line:
            raise FixtureFailure(f"{method}: engine closed stdout")
        response = json.loads(line)
        self.transcript.append({
            "method": method, "ms": round(elapsed, 3),
            "ok": "result" in response,
            "error_code": response.get("error", {}).get("code"),
        })
        if "error" in response:
            raise FixtureFailure(f"{method}: {response['error']}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            self.revision = result["revision"]
        return result

    def close(self):
        result = self.call("server.shutdown")
        code = self.proc.wait(timeout=30)
        if code != 0 or not result.get("shutdown"):
            raise FixtureFailure(f"shutdown: code={code} {result}")


class Fixture:
    def __init__(self, seed, defect_window, main_commit):
        self.seed = seed
        self.defect_window = defect_window
        self.assertions = 0
        self.transcript = []
        self.evidence = {"seed": seed, "defect_window": defect_window,
                         "main_commit": main_commit}

    def check(self, condition, message):
        self.assertions += 1
        if not condition:
            raise FixtureFailure(message)

    def box(self, engine, kind, elements, size, origin):
        result = engine.call("object.create_box", guard=True,
                             size=size, origin=origin)
        elements.append({"kind": kind, "object": result["object"],
                         "size": size, "origin": origin})
        return result["object"]

    def build_district(self, engine):
        elements = []
        # Roads + junctions on the block boundary (pitch 24).
        for line in (-12, 12):
            self.box(engine, "road", elements, [28, 0.1, 4], [0, 0.05, line])
            self.box(engine, "road", elements, [4, 0.1, 28], [line, 0.05, 0])
            for cross in (-12, 12):
                self.box(engine, "junction", elements,
                         [4.4, 0.12, 4.4], [line, 0.06, cross])
        self.box(engine, "sidewalk", elements, [18, 0.16, 1.6], [0, 0.08, -9])
        self.box(engine, "sidewalk", elements, [18, 0.16, 1.6], [0, 0.08, 9])
        self.box(engine, "utility", elements, [0.4, 3, 0.4], [-9, 1.5, 0])
        self.box(engine, "utility", elements, [0.4, 3, 0.4], [9, 1.5, 0])
        windows = []  # expected apertures, defect included
        house_ids = []
        for h in range(4):
            hx = -4.5 if h % 2 == 0 else 4.5
            hz = -4.5 if h < 2 else 4.5
            facing = -1 if h < 2 else 1
            self.box(engine, "plot", elements, [8, 0.08, 8], [hx, 0.04, hz])
            height = 3.0 + ((self.seed + h) % 3) * 0.5
            house = self.box(engine, "house", elements,
                             [6, height, 5], [hx, height / 2, hz])
            house_ids.append(house)
            for w in range(2):
                center = [hx + (-1.5 if w == 0 else 1.5), 1.8,
                          hz + facing * 2.55]
                windows.append({"center": center, "facing": facing,
                                "house": house, "object": None})
                if len(windows) - 1 != self.defect_window:
                    windows[-1]["object"] = self.box(
                        engine, "window", elements,
                        [1.2, 1.4, 0.1], center)
        return elements, windows, house_ids

    def connectivity(self, engine, elements):
        # Derive adjacency from described bounds, not creation order.
        described = engine.call("scene.describe")
        bounds = {}
        for obj in described["objects"]:
            inspected = engine.call("object.inspect",
                                    object=obj["object"])
            bounds[obj["object"]] = inspected.get("bounds")
        nodes = [e["object"] for e in elements
                 if e["kind"] in ("road", "junction")]
        self.check(all(bounds.get(n) for n in nodes),
                   "road/junction bounds described")
        def touch(a, b):
            return all(a["min"][i] <= b["max"][i] + 0.001 and
                       b["min"][i] <= a["max"][i] + 0.001
                       for i in range(3))
        seen, components = set(), 0
        for start in nodes:
            if start in seen:
                continue
            components += 1
            stack = [start]
            seen.add(start)
            while stack:
                current = stack.pop()
                for other in nodes:
                    if other not in seen and touch(bounds[current],
                                                  bounds[other]):
                        seen.add(other)
                        stack.append(other)
        return components, described

    def detect_missing(self, engine, windows):
        missing = []
        for index, window in enumerate(windows):
            center, facing = window["center"], window["facing"]
            hit = engine.call(
                "query.raycast",
                origin=[center[0], center[1], center[2] + facing * 6],
                direction=[0, 0, -facing])["hit"]
            self.check(hit is not None, f"aperture {index} ray hits")
            if window["object"] is None or hit["object"] != window["object"]:
                # Ray reached something that is not this window: the
                # house wall behind a missing aperture.
                if hit["object"] == window["house"]:
                    missing.append(index)
                else:
                    self.check(window["object"] is not None and
                               hit["object"] == window["object"],
                               f"aperture {index} hit {hit['object']}")
        return missing

    def run(self, engine_path):
        engine = Engine(engine_path, self.transcript)
        discovered = engine.call("protocol.discover", limit=512)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]

        elements, windows, _houses = self.build_district(engine)
        components, described = self.connectivity(engine, elements)
        self.check(components == 1, f"road components {components}")
        before = {o["object"]: engine.call(
            "object.inspect", object=o["object"])["world"]["origin"]
            for o in described["objects"]}
        self.evidence["district"] = {
            "elements": len(elements), "components": components,
            "object_ids": sorted(before)}

        missing = self.detect_missing(engine, windows)
        self.check(missing == [self.defect_window],
                   f"detected missing {missing}")
        # Repair exactly the detected aperture.
        window = windows[missing[0]]
        repaired = self.box(engine, "window", elements,
                            [1.2, 1.4, 0.1], window["center"])
        window["object"] = repaired
        self.check(self.detect_missing(engine, windows) == [],
                   "all windows present after repair")
        after = engine.call("scene.describe")
        after_by_id = {o["object"]: o for o in after["objects"]}
        for object_id, origin in before.items():
            self.check(object_id in after_by_id,
                       f"unrelated ID {object_id} preserved")
            inspected = engine.call("object.inspect", object=object_id)
            self.check(inspected["world"]["origin"] == origin,
                       f"unrelated origin {object_id} preserved")
        self.evidence["defect"] = {"window": missing[0],
                                   "repaired_object": repaired}

        # Character scale proxies with rig templates.
        characters = []
        for name, template, height, x in (
                ("giant", "humanoid", 10.0, -16),
                ("human", "biped", 1.8, 16),
                ("quadruped", "quadruped", 0.9, 18)):
            proxy = self.box(engine, "character", elements,
                             [0.5, height, 0.5], [x, height / 2, 16])
            rig = engine.call("rig.template", guard=True, object=proxy,
                              template=template, height=height)
            self.check(rig["joints"] > 10, f"{name} joints {rig}")
            characters.append({"name": name, "height": height,
                               "object": proxy, "joints": rig["joints"]})
        self.evidence["characters"] = characters

        # Turntable channel on the human proxy, sampled out of order.
        animation = engine.call("animate.create", guard=True)
        engine.call("animate.bind", guard=True,
                    animation=animation["animation"],
                    channel="position.y", target=characters[1]["object"],
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": 0.9, "interp": "linear"},
                        {"time": 2.5, "value": 1.4, "interp": "linear"},
                        {"time": 5, "value": 0.9, "interp": "linear"}]}])
        samples = {}
        for when, expected in ((5.0, 0.9), (0.0, 0.9), (2.5, 1.4),
                               (1.25, 1.15), (3.75, 1.15)):
            sampled = engine.call("animate.sample", animation=0, time=when)
            value = sampled["values"][0]["value"]
            self.check(abs(value - expected) < 1e-9,
                       f"sample t={when}: {value} != {expected}")
            samples[str(when)] = value
        self.evidence["animation_samples"] = samples

        native = engine.call("production.run", seed=self.seed, blocks=2,
                             defect_window=3)
        self.check(native["passed"] and native["connected"] and
                   native["repaired"] and native["unrelated_preserved"],
                   f"native production.run {native.get('passed')}")
        self.check(len(native["matrix"]) == 13, "matrix rows")
        self.evidence["native"] = {
            "manifest_digest": native["manifest_digest"],
            "turntable_digest": native["turntable_digest"],
            "matrix_complete_rows": native["matrix_complete_rows"],
            "gaps": native["gaps"]}

        rendered = engine.call("render.image", width=64, height=48,
                               samples=2, seed=self.seed, camera=CAMERA,
                               lights=LIGHTS)
        self.check(rendered["coverage"] > 0, "render coverage")
        self.evidence["render"] = {
            "coverage": rendered["coverage"],
            "valid_pixels": rendered.get("valid_pixels")}

        saved = engine.call("project.save", camera=CAMERA,
                            timebase=[1, 24])
        document = saved["document"]
        inspected = engine.call("project.inspect", data=document)
        self.check(inspected["digest"] == saved["digest"],
                   "document digest agreement")
        final_described = engine.call("scene.describe")
        ids_before = sorted(o["object"]
                            for o in final_described["objects"])
        engine.close()

        # Fresh process: reopen, stable IDs, windows all present.
        engine = Engine(engine_path, self.transcript)
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == saved["objects"],
                   "reopened object count")
        described = engine.call("scene.describe")
        ids_after = sorted(o["object"] for o in described["objects"])
        self.check(ids_after == sorted(ids_before),
                   f"stable IDs {ids_after} vs {sorted(ids_before)}")
        self.check(self.detect_missing(engine, windows) == [],
                   "windows present after reopen")
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        self.check(abs(sampled["values"][0]["value"] - 1.15) < 1e-9,
                   "animation sample after reopen")
        rendered = engine.call("render.image", width=64, height=48,
                               samples=2, seed=self.seed, camera=CAMERA,
                               lights=LIGHTS)
        self.check(rendered["coverage"] > 0, "render after reopen")
        engine.close()
        self.evidence["reopen"] = {"objects": opened["objects"],
                                   "ids": ids_after}
        return document


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--defect-window", type=int, default=5)
    parser.add_argument("--report")
    parser.add_argument("--document")
    parser.add_argument("--main-commit", default="")
    args = parser.parse_args()
    if not 0 <= args.defect_window < 8:
        print("defect-window must be 0..7", file=sys.stderr)
        return 2
    fixture = Fixture(args.seed, args.defect_window, args.main_commit)
    started = time.perf_counter()
    try:
        document = fixture.run(args.engine)
    except FixtureFailure as error:
        print(f"production fixture FAILED: {error}", file=sys.stderr)
        return 1
    report = {
        "schema": "blood-production-fixture/1",
        "status": "pass",
        "assertions": fixture.assertions,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
        "evidence": fixture.evidence,
        "transcript": fixture.transcript,
        "document_sha256": hashlib.sha256(document.encode()).hexdigest(),
        "gaps": [
            "independent human visual review open",
            "dedicated-hardware p95 and matched Cinema 4D comparison open",
            "box-mass district/character proxies, not production assets",
        ],
    }
    if args.document:
        with open(args.document, "w") as handle:
            handle.write(document)
    if args.report:
        with open(args.report, "w") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
    print(json.dumps({"status": "pass",
                      "assertions": fixture.assertions,
                      "ops": len(fixture.transcript)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
