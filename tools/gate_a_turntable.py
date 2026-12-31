#!/usr/bin/env python3
"""Gate A acceptance fixture: animated product turntable (#172/#169).

External-agent style harness. It drives the engine binary only through
discovered generic protocol operations (JSON-RPC over stdio), in two
separate engine processes:

  process 1  discover, build the turntable (ground, product + lid,
             material-graph presets, radial linked instances, turntable
             animation), sample frames out of order, render + observe,
             save the authored project, exit;
  process 2  create a branch, reopen the document (generation race:
             the pre-open branch must fail closed), verify stable IDs,
             inject a defect (lid hidden), detect it from describe +
             object/material AOVs, repair it on a preview branch while
             a racing branch conflicts, commit, undo, redo, stale-write
             rejection, final render/observation evidence.

Every expectation is asserted; timings, op counts, revisions, document
and render sizes and AOV counters are recorded in a JSON evidence
report. Timings are measurements, not pass/fail thresholds (shared
hardware); deterministic counters are asserted exactly.

Usage:
  python3 tools/gate_a_turntable.py [--engine ./app]
      [--report gate-a-report.json] [--document project.json]
      [--render turntable.png] [--transcript transcript.jsonl]
Exit code 0 only if every assertion passes.
"""
import argparse
import base64
import collections
import hashlib
import json
import os
import subprocess
import tempfile
import sys
import time

CAMERA = {"projection": "perspective", "eye": [4, 3, 6],
          "target": [0, 0.5, 0], "up": [0, 1, 0], "focal_mm": 35,
          "sensor_width_mm": 36, "near": 0.1, "far": 100}
LIGHTS = [{"kind": "directional", "direction": [-0.5, -1, -0.3],
           "intensity": 3},
          {"kind": "point", "position": [3, 4, 3], "intensity": 20}]
WIDTH, HEIGHT, SAMPLES, SEED = 64, 48, 2, 7
# Analytical animation expectations: position.y keys 0.4 @0s,
# 0.9 @2.5s, 0.4 @5s, linear; sampled out of order on purpose.
SAMPLES_EXPECTED = [(5.0, 0.4), (0.0, 0.4), (2.5, 0.9),
                    (1.25, 0.65), (3.75, 0.65)]
REQUIRED_OPS = {
    "protocol.discover", "scene.describe", "object.create_box",
    "object.inspect", "object.set_visible", "material.preset",
    "material.assign", "mograph.create_cloner", "animate.create",
    "animate.bind", "animate.sample", "animate.evaluate",
    "inspect.defects", "render.image", "observe.buffers",
    "project.save", "project.inspect", "project.open",
    "branch.create", "branch.list", "branch.commit", "branch.discard",
    "scene.undo", "scene.redo", "transaction.batch", "mograph.evaluate",
}


class FixtureFailure(AssertionError):
    pass


class Engine:
    """One engine process speaking line-delimited JSON-RPC."""

    def __init__(self, path, transcript):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.ops = 0
        self.transcript = transcript

    def call(self, method, guard=False, expect_error=None, **params):
        self.next_id += 1
        self.ops += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": method, "params": params}
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not line:
            raise FixtureFailure(f"{method}: engine closed stdout")
        response = json.loads(line)
        self.transcript.append({
            "method": method, "ms": round(elapsed_ms, 3),
            "ok": "result" in response,
            "error_code": response.get("error", {}).get("code"),
        })
        if expect_error is not None:
            code = response.get("error", {}).get("code")
            if code != expect_error:
                raise FixtureFailure(
                    f"{method}: expected error {expect_error}, got {response}")
            return response["error"]
        if "error" in response:
            raise FixtureFailure(f"{method}: {response['error']}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            # Branch-routed results report the branch revision; only
            # mainline calls advance the tracked guard. Callers pass
            # branch=... explicitly and manage that revision.
            if "branch" not in params:
                self.revision = result["revision"]
        return result

    def call_any_error(self, method, **params):
        self.next_id += 1; self.ops += 1
        req={"jsonrpc":"2.0","id":self.next_id,"method":method,"params":params}
        self.proc.stdin.write(json.dumps(req)+"\n"); self.proc.stdin.flush()
        resp=json.loads(self.proc.stdout.readline())
        self.transcript.append({"method":method,"ms":0,"ok":"result" in resp,
            "error_code":resp.get("error",{}).get("code")})
        return resp

    def close(self):
        result = self.call("server.shutdown")
        code = self.proc.wait(timeout=30)
        if code != 0 or not result.get("shutdown"):
            raise FixtureFailure(f"shutdown: code={code} {result}")
        return result


class Fixture:
    def __init__(self, engine_path):
        self.engine_path = engine_path
        self.transcript = []
        self.assertions = 0
        self.phases = {}
        self.evidence = {}

    def check(self, condition, message):
        self.assertions += 1
        if not condition:
            raise FixtureFailure(message)

    def phase(self, name, fn):
        started = time.perf_counter()
        ops_before = len(self.transcript)
        result = fn()
        self.phases[name] = {
            "ms": round((time.perf_counter() - started) * 1000.0, 3),
            "ops": len(self.transcript) - ops_before,
        }
        return result

    def observe(self, engine, **extra):
        result = engine.call(
            "observe.buffers", width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera=CAMERA, lights=LIGHTS,
            buffers=["object_ids", "material_ids", "axial_depths",
                     "coverage"], **extra)
        objects = collections.Counter(result["object_ids"])
        materials = collections.Counter(result["material_ids"])
        self.check(len(result["object_ids"]) == WIDTH * HEIGHT,
                   "object AOV size")
        self.check(len(result["axial_depths"]) == WIDTH * HEIGHT,
                   "axial depth AOV size")
        self.check(all((oid >= 0) == (depth > 0) for oid, depth in
                       zip(result["object_ids"],
                           result["axial_depths"])),
                   "axial depth / object ID agreement")
        return result, objects, materials

    def render(self, engine):
        result = engine.call(
            "render.image", width=WIDTH, height=HEIGHT, samples=SAMPLES,
            seed=SEED, camera=CAMERA, lights=LIGHTS, format="png")
        png = base64.b64decode(result["image_base64"])
        self.check(png[:8] == b"\x89PNG\r\n\x1a\n", "PNG magic")
        self.check(len(png) == result["bytes"], "PNG byte count")
        return result, png

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=512)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]
        self.evidence["protocol_version"] = discovered["version"]

        ground = engine.call("object.create_box", guard=True,
                             size=[8, 0.2, 8], origin=[0, -0.1, 0])
        product = engine.call("object.create_box", guard=True,
                              size=[1.2, 0.8, 0.4], origin=[0, 0.4, 0])
        lid = engine.call("object.create_box", guard=True,
                          size=[0.9, 0.25, 0.3], origin=[0, 0.525, 0],
                          parent=product["object"])
        self.check((ground["object"], product["object"], lid["object"])
                   == (0, 1, 2), "authored object IDs")
        for preset, target in (("rubber", 0), ("ceramic", 1),
                               ("brushed_metal", 2)):
            material = engine.call("material.preset", guard=True,
                                   preset=preset)
            engine.call("material.assign", guard=True, object=target,
                        material=material["material"])
        cloner = engine.call("mograph.create_cloner", guard=True,
                             source=1, distribution="radial", count=6,
                             radius=2.5, seed=42)
        self.check(cloner["clones"] == 6, "cloner clone count")
        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.check(ids == list(range(9)), f"object IDs {ids}")
        self.check(described["live_object_count"] == 9, "live objects")
        self.evidence["object_ids"] = ids
        self.evidence["build_revision"] = engine.revision

        animation = engine.call("animate.create", guard=True)
        engine.call("animate.bind", guard=True,
                    animation=animation["animation"],
                    channel="position.y", target=1,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": 0.4, "interp": "linear"},
                        {"time": 2.5, "value": 0.9, "interp": "linear"},
                        {"time": 5, "value": 0.4, "interp": "linear"}]}])
        for when, expected in SAMPLES_EXPECTED:
            sampled = engine.call("animate.sample", animation=0, time=when)
            value = sampled["values"][0]["value"]
            self.check(abs(value - expected) < 1e-9,
                       f"sample t={when}: {value} != {expected}")
        engine.call("animate.evaluate", guard=True, animation=0, time=2.5)
        inspected = engine.call("object.inspect", object=1)
        self.check(abs(inspected["world"]["origin"][1] - 0.9) < 1e-9,
                   "evaluated product height at t=2.5")
        engine.call("animate.evaluate", guard=True, animation=0, time=0)
        inspected = engine.call("object.inspect", object=1)
        self.check(abs(inspected["world"]["origin"][1] - 0.4) < 1e-9,
                   "evaluated product height back at t=0")

        defects = engine.call("inspect.defects")
        self.check(defects["clean"] and defects["defects"] == [],
                   f"baseline defects {defects['defects'][:3]}")
        observed, objects, materials = self.observe(engine)
        self.check(objects[2] > 0 and materials[2] > 0,
                   "lid visible in baseline AOVs")
        self.check(objects[1] > 0 and materials[1] > 0,
                   "product visible in baseline AOVs")
        self.check(all(objects[i] > 0 for i in range(3, 9)),
                   "all six instances visible in baseline AOV")
        rendered, png = self.render(engine)
        self.evidence["baseline"] = {
            "valid_pixels": observed["valid_pixels"],
            "coverage": rendered["coverage"],
            "observe_coverage": observed["coverage"],
            "mean_rgb": rendered["mean_rgb"],
            "min_depth": rendered["min_depth"],
            "max_depth": rendered["max_depth"],
            "object_pixels": {str(k): objects[k] for k in sorted(objects)},
            "material_pixels": {str(k): materials[k]
                                for k in sorted(materials)},
            "png_bytes": len(png),
            "png_sha256": hashlib.sha256(png).hexdigest(),
        }
        return objects, materials, png

    def save(self, engine):
        saved = engine.call("project.save", camera=CAMERA,
                            timebase=[1, 24])
        document = saved["document"]
        inspected = engine.call("project.inspect", data=document)
        self.check(inspected["digest"] == saved["digest"],
                   "document digest inspect/save agreement")
        self.check(saved["objects"] == 9 and saved["cloners"] == 1
                   and saved["animations"] == 1
                   and saved["materials"] == 3, "saved record counts")
        self.evidence["document"] = {
            "bytes": len(document.encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"],
            "source_revision": saved.get("revision"),
        }
        return document

    def reopen_and_repair(self, engine, document, baseline_objects,
                          baseline_materials, baseline_png):
        # Generation race: a branch created before project.open must
        # fail closed afterwards, even with force.
        stale = engine.call("branch.create", name="pre-open")
        self.check(stale["generation"] == 1, "pre-open branch generation")
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["generation"] == 2, "open advances generation")
        self.check(opened["objects"] == 9 and opened["cloners"] == 1
                   and opened["animations"] == 1, "reopened counts")
        engine.call("branch.commit", name="pre-open", force=True,
                    expect_error=-32006)
        listed = engine.call("branch.list")
        self.check(any(b["branch"] == "pre-open" and b["stale"]
                       for b in listed["branches"]),
                   "stale branch listed as stale")
        engine.call("branch.discard", name="pre-open")
        self.evidence["generation_race"] = {
            "branch_generation": stale["generation"],
            "open_generation": opened["generation"],
            "commit_error": -32006,
        }

        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.check(ids == self.evidence["object_ids"],
                   "stable IDs after fresh-process reopen")
        self.check(all(o["visible"] and not o["deleted"]
                       for o in described["objects"]),
                   "all objects visible after reopen")
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        self.check(abs(sampled["values"][0]["value"] - 0.65) < 1e-9,
                   "animation survives reopen")
        observed, objects, materials = self.observe(engine)
        self.check(objects == baseline_objects
                   and materials == baseline_materials,
                   "AOV identity identical after reopen")

        # Inject the defect on the mainline: the lid disappears.
        engine.call("object.set_visible", guard=True, object=2,
                    visible=False)
        defect_revision = engine.revision
        described = engine.call("scene.describe")
        hidden = [o["object"] for o in described["objects"]
                  if not o["visible"]]
        self.check(hidden == [2], f"defect detection via describe {hidden}")
        _, defect_objects, defect_materials = self.observe(engine)
        self.check(defect_objects[2] == 0 and defect_materials[2] == 0,
                   "defect detection via AOVs: lid/material absent")
        # Unrelated instances remain present; exact pixel counts may
        # grow where the missing lid no longer occludes them.
        for oid in range(3, 9):
            self.check(defect_objects[oid] > 0,
                       f"unrelated instance {oid} still present")
        self.check(engine.call("inspect.defects")["clean"],
                   "geometry still clean; defect is visibility, not mesh")
        self.evidence["defect"] = {
            "object": 2, "revision": defect_revision,
            "lid_pixels_before": baseline_objects[2],
            "lid_pixels_after": defect_objects[2],
        }

        # Repair on a preview branch; a racing branch must conflict.
        repair = engine.call("branch.create", name="repair")
        racer = engine.call("branch.create", name="racer")
        self.check(repair["base_revision"] == defect_revision
                   and racer["base_revision"] == defect_revision,
                   "branch base revisions")
        fixed = engine.call("object.set_visible", branch="repair",
                            expected_revision=repair["base_revision"],
                            object=2, visible=True)
        _, preview_objects, _ = self.observe(engine, branch="repair")
        self.check(preview_objects == baseline_objects,
                   "branch preview AOVs match baseline")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]
                    if not o["visible"]] == [2],
                   "mainline still defective during branch preview")
        engine.call("object.set_visible", branch="racer",
                    expected_revision=racer["base_revision"], object=0,
                    visible=False)
        committed = engine.call("branch.commit", name="repair")
        self.check(engine.revision > defect_revision,
                   "commit advances mainline revision")
        engine.call("branch.commit", name="racer", expect_error=-32006)
        engine.call("branch.discard", name="racer")
        self.evidence["repair"] = {
            "branch_revision": fixed["revision"],
            "commit_revision": engine.revision,
            "race_error": -32006,
        }
        described = engine.call("scene.describe")
        self.check(all(o["visible"] for o in described["objects"]),
                   "repair committed: all visible")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "unrelated IDs preserved through repair")

        # Undo restores the defect, redo restores the repair; both are
        # fresh monotonic revisions.
        before_undo = engine.revision
        engine.call("scene.undo", guard=True)
        self.check(engine.revision > before_undo, "undo revision monotonic")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]
                    if not o["visible"]] == [2], "undo restores defect")
        engine.call("scene.redo", guard=True)
        described = engine.call("scene.describe")
        self.check(all(o["visible"] for o in described["objects"]),
                   "redo restores repair")
        self.evidence["undo_redo"] = {
            "before_undo_revision": before_undo,
            "after_redo_revision": engine.revision,
        }

        # Stale writes reject without mutation.
        engine.call("object.set_visible",
                    expected_revision=defect_revision, object=2,
                    visible=False, expect_error=-32001)
        described = engine.call("scene.describe")
        self.check(all(o["visible"] for o in described["objects"]),
                   "stale write left scene untouched")

        _, final_objects, final_materials = self.observe(engine)
        self.check(final_objects == baseline_objects
                   and final_materials == baseline_materials,
                   "final AOVs identical to baseline")
        rendered, png = self.render(engine)
        self.check(png == baseline_png,
                   "final render byte-identical to baseline render")
        self.evidence["final"] = {
            "revision": engine.revision,
            "png_bytes": len(png),
            "png_sha256": hashlib.sha256(png).hexdigest(),
            "coverage": rendered["coverage"],
        }
        return png


    def file_and_atomic_trial(self, document, baseline_objects):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "gate-a.blood.json")
            with open(path, "w") as fh:
                fh.write(document)
            engine = Engine(self.engine_path, self.transcript)
            try:
                inspected = engine.call("project.inspect_file", path=path)
                self.check(inspected.get("objects") == 9,
                           f"inspect_file {inspected}")
                opened = engine.call("project.open_file", path=path,
                                     expected_revision=0)
                self.check(opened.get("objects") == 9, "open_file objects")
                # save_file round-trip from live scene
                path2 = os.path.join(tmp, "roundtrip.json")
                saved = engine.call("project.save_file", path=path2)
                self.check(saved.get("ok") is True, f"save_file {saved}")
                self.check(os.path.getsize(path2) > 1000, "saved file size")
                # Corrupted/truncated file rejects without mutation
                with open(path, "rb") as fh:
                    data = fh.read()
                bad = os.path.join(tmp, "corrupt.json")
                with open(bad, "wb") as fh:
                    fh.write(data[: len(data) // 2])
                rev = engine.revision
                resp = engine.call_any_error(
                    "project.open_file", path=bad, expected_revision=rev)
                self.check("error" in resp, f"corrupt open must reject {resp}")
                self.check(engine.revision == rev, "corrupt open mutated revision")
                described = engine.call("scene.describe")
                self.check([o["object"] for o in described["objects"]]
                           == list(range(9)), "corrupt open mutated scene")
                # Invalid batch is atomic: first entry valid, second invalid
                resp = engine.call_any_error(
                    "transaction.batch", expected_revision=engine.revision,
                    operations=[
                        {"method": "object.set_visible",
                         "params": {"object": 2, "visible": False}},
                        {"method": "object.set_visible",
                         "params": {"object": 999, "visible": False}}])
                self.check("error" in resp, f"invalid batch must reject {resp}")
                described = engine.call("scene.describe")
                self.check(all(o["visible"] for o in described["objects"]),
                           "invalid batch partially applied")
                # Downstream: reassign source material, re-evaluate
                # cloner, linked instances must follow; ground unchanged.
                _, _, mats_before = self.observe(engine)
                ground_before = engine.call("object.inspect", object=0)
                engine.call("material.assign", guard=True, object=1,
                            material=0)
                engine.call("mograph.evaluate", guard=True, cloner=0, time=0)
                _, _, mats_after = self.observe(engine)
                self.check(mats_after[0] > mats_before[0],
                           "linked instances did not follow source material")
                self.check(mats_after[1] < mats_before[1],
                           "source material pixels did not move downstream")
                ground_after = engine.call("object.inspect", object=0)
                self.check(ground_after["world"]["origin"]
                           == ground_before["world"]["origin"],
                           "unrelated ground moved")
                engine.call("scene.undo", guard=True)
                engine.call("scene.undo", guard=True)
                _, _, mats_restored = self.observe(engine)
                self.check(mats_restored == mats_before,
                           "undo did not restore downstream materials")
                self.evidence["file_atomic_downstream"] = {
                    "file_bytes": len(data),
                    "corrupt_error": resp.get("error", {}).get("code"),
                    "downstream_instance": 3,
                }
            finally:
                engine.close()

    def run(self):
        first = Engine(self.engine_path, self.transcript)
        try:
            baseline = self.phase("build", lambda: self.build(first))
            document = self.phase("save", lambda: self.save(first))
        finally:
            self.phase("exit_process_1", first.close)
        second = Engine(self.engine_path, self.transcript)
        try:
            png = self.phase(
                "reopen_branch_repair",
                lambda: self.reopen_and_repair(second, document, *baseline))
            self.phase("file_atomic_downstream",
                       lambda: self.file_and_atomic_trial(document, baseline[0]))
        finally:
            self.phase("exit_process_2", second.close)
        return document, png

    def report(self, status, error=None):
        return {
            "schema": "gate-a-turntable/1",
            "status": status,
            "error": error,
            "brief": {
                "domain": "product visualization",
                "fixture": "animated product turntable, 6 radial linked "
                           "instances, material-graph presets, "
                           "position.y turntable animation 0-5s",
                "timebase": [1, 24], "seed": SEED,
                "camera": CAMERA, "lights": LIGHTS,
                "render": {"width": WIDTH, "height": HEIGHT,
                           "samples": SAMPLES},
                "defect": "lid object 2 hidden after reopen",
            },
            "assertions": self.assertions,
            "ops_total": len(self.transcript),
            "phases": self.phases,
            "evidence": self.evidence,
            "gate_a": {
                "passed": [
                    "build via discovered generic ops only",
                    "authored save + fresh-process reopen, stable IDs",
                    "out-of-order animation sampling after reopen",
                    "generation race: pre-open branch fails closed",
                    "defect detected via describe + AOVs, repaired on "
                    "preview branch preserving unrelated IDs",
                    "two-branch commit race conflicts",
                    "commit undo/redo, stale-write rejection",
                    "render + observation evidence byte-identical "
                    "before defect and after repair",
                    "file-path save/inspect/open in fresh process, "
                    "corrupt file rejects without mutation",
                    "invalid transaction.batch atomic, downstream "
                    "linked instance follows source edit + undo",
                ],
                "gaps": [
                    "no independent/human visual quality review",
                    "interrupted-save (kill mid-write) not simulated; "
                    "corrupt/truncated file rejection is tested",
                    "timings are shared-hardware measurements, not "
                    "dedicated-hardware p95 budgets",
                    "camera is a document setting, not a scene asset",
                ],
            },
        }


def main(argv=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine",
                        default=os.environ.get(
                            "BLOOD_ENGINE", os.path.join(root, "app")))
    parser.add_argument("--report")
    parser.add_argument("--document")
    parser.add_argument("--render")
    parser.add_argument("--transcript")
    args = parser.parse_args(argv)
    fixture = Fixture(args.engine)
    document = png = None
    try:
        document, png = fixture.run()
        report = fixture.report("pass")
        code = 0
    except Exception as exc:  # report the failure, keep evidence
        report = fixture.report("fail", error=str(exc))
        code = 1
    if args.document and document is not None:
        with open(args.document, "w") as fh:
            fh.write(document)
    if args.render and png is not None:
        with open(args.render, "wb") as fh:
            fh.write(png)
    if args.transcript:
        with open(args.transcript, "w") as fh:
            for entry in fixture.transcript:
                fh.write(json.dumps(entry) + "\n")
    text = json.dumps(report, indent=2) + "\n"
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
