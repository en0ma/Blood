#!/usr/bin/env python3
"""B16 external-agent usability baseline (#403).

One scripted task through the public protocol only, measuring what
the current tools cost an external agent before bounded
observations (#396), native previews/picking (#398), surroundings
measurement (#399) and deltas (#397) land. The same task is then
repeated against those interfaces and compared on identical
correctness checks.

Task: find the partially occluded object, compare apparent and
physical proportions (the taller object projects smaller), edit
only that object, reject a stale replay, verify from a second
camera, undo/redo, save and reopen in a fresh process, with an
unrelated protected object unchanged throughout.

Division of labour (#403): native Blood owns the numeric oracles,
canonical task spec, scoring and cost accounting
(agent_benchmark.blood, agent_benchmark_tests.blood). This file is
transport and report assembly only: subprocess JSON-RPC, exact
request/response byte counts, fresh-process replay. It does not
recompute engine geometry to decide correctness; expected values
below mirror the native spec and are pinned by native tests.

No live model runs here or in CI. The client is a deterministic
script; model, tokens and reviewer judgment are reported as
unavailable, and failures/limitations are published in the report
rather than hidden. A passing run proves only this tested path.

Usage: python3 tools/agent_benchmark.py [--engine ./app] [--json]
       [--report report.json] [--commit <sha>]
Exit code 0 only when every correctness check passes.
"""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time

SCHEMA = "blood-agent-benchmark/1"
CLIENT_VERSION = "scripted-baseline/1"
PROMPT = (
    "Find the partially occluded object. Compare its apparent and "
    "physical proportions against the nearer comparison object. "
    "Move only the occluded object +0.25 m in x. Verify from a "
    "second camera, undo and redo, then save and reopen. The "
    "protected object must not change."
)
# Mirror of spatial.benchmark_task_spec() (agent_benchmark.blood).
SPEC = {
    "target_height_m": 1.8,
    "target_depth_m": 8.0,
    "comparison_height_m": 0.9,
    "comparison_depth_m": 3.2,
    "edit_dx_m": 0.25,
    "proportion_tolerance": 0.05,
    "expected_physical_ratio": 2.0,
    "expected_apparent_ratio": 0.8,
}
WIDTH, HEIGHT, SEED = 64, 48, 7
CAMERA_1 = {"eye": [0, 1.0, 8], "target": [0, 0.9, 0], "focal_mm": 35}
CAMERA_2 = {"eye": [5, 2.2, 5], "target": [0, 0.9, 0], "focal_mm": 35}
LIGHTS = [{"kind": "directional", "direction": [-0.4, -0.8, -0.45],
           "color": [1, 0.95, 0.9], "intensity": 2.5}]
REQUIRED_OPS = {
    "protocol.discover", "scene.describe", "object.create_box",
    "object.inspect", "object.set_transform", "observe.mask",
    "perspective.project", "composition.inspect", "camera.add",
    "camera.list", "render.image", "scene.undo", "scene.redo",
    "project.save", "project.open",
}
# Published before measuring so later interfaces are compared
# against the same bar. Discovery schema bytes are reported
# separately because they dominate the byte total today.
TASK_CALL_BUDGET = 48
TASK_BYTE_BUDGET = 400000


class FixtureFailure(Exception):
    pass


class Engine:
    """One engine process; measures exact wire bytes per call."""

    def __init__(self, path, meter):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.meter = meter

    def call(self, phase, method, guard=False, expect_error=False,
             **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": method, "params": params}
        line = json.dumps(request, separators=(",", ":")) + "\n"
        started = time.perf_counter()
        self.proc.stdin.write(line)
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not raw:
            raise FixtureFailure(
                f"{method}: engine closed stdout; stderr: "
                f"{self.proc.stderr.read()[:400]}")
        response = json.loads(raw)
        record = {
            "phase": phase, "method": method,
            "request_bytes": len(line.encode()),
            "response_bytes": len(raw.encode()),
            "elapsed_ms": round(elapsed_ms, 3),
            "error": "error" in response,
            "expected_error": bool(expect_error and "error" in response),
        }
        self.meter.append(record)
        if response.get("id") != self.next_id:
            raise FixtureFailure(f"{method}: id mismatch {response}")
        if "error" in response:
            if expect_error:
                return response["error"]
            raise FixtureFailure(
                f"{method}: unexpected error {response['error']}")
        if expect_error:
            raise FixtureFailure(
                f"{method}: expected an error, got success")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            self.revision = result["revision"]
        return result

    def close(self):
        try:
            self.proc.stdin.close()
            code = self.proc.wait(timeout=30)
        except Exception:
            self.proc.kill()
            code = self.proc.wait()
        if code != 0:
            raise FixtureFailure(f"engine exit code {code}")


def phase_totals(meter):
    phases = {}
    for record in meter:
        bucket = phases.setdefault(record["phase"], {
            "calls": 0, "request_bytes": 0, "response_bytes": 0,
            "elapsed_ms": 0.0, "errors": 0, "expected_errors": 0})
        bucket["calls"] += 1
        bucket["request_bytes"] += record["request_bytes"]
        bucket["response_bytes"] += record["response_bytes"]
        bucket["elapsed_ms"] += record["elapsed_ms"]
        bucket["errors"] += 1 if record["error"] else 0
        bucket["expected_errors"] += 1 if record["expected_error"] else 0
    for bucket in phases.values():
        bucket["total_bytes"] = (bucket["request_bytes"]
                                  + bucket["response_bytes"])
        bucket["elapsed_ms"] = round(bucket["elapsed_ms"], 3)
    return phases


class Fixture:
    def __init__(self, engine_path, commit):
        self.engine_path = engine_path
        self.commit = commit
        self.meter = []
        self.checks = []
        self.failures = []
        self.evidence = {}
        self.ids = {}

    def check(self, name, condition, evidence):
        self.checks.append({"name": name, "passed": bool(condition),
                            "evidence": evidence})
        return bool(condition)

    def failure(self, kind, detail, recovery=None):
        entry = {"kind": kind, "detail": detail}
        if recovery:
            entry["recovery"] = recovery
        self.failures.append(entry)

    # -- phases -------------------------------------------------
    def discovery(self, engine):
        names = set()
        offset = 0
        total = None
        while total is None or offset < total:
            page = engine.call("discovery", "protocol.discover",
                               offset=offset, limit=100)
            total = page["total"]
            names.update(op["name"] for op in page["operations"])
            offset += len(page["operations"])
            if not page["operations"]:
                break
        self.evidence["discovered_ops"] = total
        self.evidence["protocol_version"] = page.get("version")
        missing = sorted(REQUIRED_OPS - names)
        self.check("discovery_covers_task_ops", not missing,
                   {"total_ops": total, "missing": missing})

    def setup(self, engine):
        # Ground truth held by the harness. The agent logic below
        # selects the target from mask state, not from these IDs;
        # IDs are used only to verify it chose correctly.
        target = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.6, SPEC["target_height_m"], 0.4],
            origin=[0, SPEC["target_height_m"] / 2, 0])["object"]
        occluder = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.5, 1.8, 0.3], origin=[-0.25, 0.9, 2.0])["object"]
        comparison = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.45, SPEC["comparison_height_m"], 0.35],
            origin=[1.1, SPEC["comparison_height_m"] / 2,
                    SPEC["target_depth_m"]
                    - SPEC["comparison_depth_m"]])["object"]
        protected = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.5, 0.5, 0.5], origin=[-1.6, 0.25, 0.5])["object"]
        cam1 = engine.call("setup", "camera.add", guard=True,
                           camera=CAMERA_1)["camera_id"]
        cam2 = engine.call("setup", "camera.add", guard=True,
                           camera=CAMERA_2)["camera_id"]
        self.ids = {"target": target, "occluder": occluder,
                    "comparison": comparison, "protected": protected,
                    "camera_1": cam1, "camera_2": cam2}

    def find_occluded(self, engine):
        described = engine.call("find_occluded", "scene.describe")
        live = [o["object"] for o in described["objects"]
                if o["visible"] and not o["deleted"]]
        # Baseline cost: no bounded overview exists yet (#396), so
        # the agent masks every candidate one call at a time.
        states = {}
        for object_id in live:
            mask = engine.call("find_occluded", "observe.mask",
                               object=object_id, width=WIDTH,
                               height=HEIGHT, samples=4,
                               camera=CAMERA_1)
            states[object_id] = {
                "state": mask["state"],
                "visible_fraction_of_isolated":
                    mask["visible_fraction_of_isolated"],
                "visible_pixels": mask["visible_pixels"],
                "isolated_pixels": mask["isolated_pixels"],
            }
        found = [oid for oid, s in states.items()
                 if s["state"] == "partially_occluded"]
        self.evidence["mask_states"] = {
            str(k): v for k, v in states.items()}
        self.evidence["candidates_masked"] = len(live)
        ok = self.check(
            "found_occluded_target",
            found == [self.ids["target"]],
            {"found": found, "states": self.evidence["mask_states"]})
        if not ok:
            raise FixtureFailure(f"occluded search found {found}")
        # Published failure probe: an unknown object must error,
        # and the agent pays a full call to learn it.
        error = engine.call("find_occluded", "observe.mask",
                            expect_error=True, object=999999,
                            width=WIDTH, height=HEIGHT, samples=4,
                            camera=CAMERA_1)
        self.failure(
            "expected_error",
            f"observe.mask unknown object -> code {error['code']}",
            "agent must enumerate candidates from scene.describe; "
            "no bounded overview or pick exists yet (#396/#398)")
        return found[0]

    def proportions(self, engine, target):
        bounds = {}
        for name in ("target", "comparison"):
            info = engine.call("proportions", "object.inspect",
                               object=self.ids[name])
            bounds[name] = info["bounds"]
        segments = []
        for name in ("target", "comparison"):
            b = bounds[name]
            cx = (b["min"][0] + b["max"][0]) / 2
            cz = (b["min"][2] + b["max"][2]) / 2
            segments.append([[cx, b["min"][1], cz],
                             [cx, b["max"][1], cz]])
        projected = engine.call(
            "proportions", "perspective.project", camera=CAMERA_1,
            width=WIDTH, height=HEIGHT, segments=segments)
        composition = engine.call(
            "proportions", "composition.inspect",
            subjects=[self.ids["target"], self.ids["comparison"]],
            width=WIDTH, height=HEIGHT, camera_id=self.ids["camera_1"])
        physical = ((bounds["target"]["max"][1]
                     - bounds["target"]["min"][1])
                    / (bounds["comparison"]["max"][1]
                       - bounds["comparison"]["min"][1]))
        spans = [s["span_px"] for s in projected["segments"]]
        apparent = spans[0] / spans[1]
        tol = SPEC["proportion_tolerance"]
        self.evidence["proportions"] = {
            "physical_ratio": physical,
            "apparent_ratio": apparent,
            "span_px": spans,
            "composition_format": composition.get("format"),
            "inversion": physical > 1.0 and apparent < 1.0,
        }
        self.check(
            "proportion_correct",
            abs(physical - SPEC["expected_physical_ratio"]) <= tol
            and abs(apparent - SPEC["expected_apparent_ratio"]) <= tol
            and physical > 1.0 and apparent < 1.0,
            self.evidence["proportions"])

    def edit_and_protect(self, engine, target):
        protected_before = engine.call(
            "edit_and_protect", "object.inspect",
            object=self.ids["protected"])
        target_before = engine.call(
            "edit_and_protect", "object.inspect", object=target)
        origin = list(target_before["world"]["origin"])
        edited_origin = [origin[0] + SPEC["edit_dx_m"],
                         origin[1], origin[2]]
        # Published failure probe: a partial transform is rejected;
        # the agent must resend the full basis (extra bytes).
        error = engine.call(
            "edit_and_protect", "object.set_transform",
            expect_error=True, guard=True, object=target,
            transform={"origin": edited_origin})
        self.failure(
            "expected_error",
            "object.set_transform with origin only -> code "
            f"{error['code']}: "
            f"{error.get('data', {}).get('reason', '')}",
            "resend full x/y/z/origin basis from object.inspect")
        revision_before_edit = engine.revision
        engine.call(
            "edit_and_protect", "object.set_transform", guard=True,
            object=target,
            transform={"x": target_before["world"]["x"],
                       "y": target_before["world"]["y"],
                       "z": target_before["world"]["z"],
                       "origin": edited_origin})
        # Stale replay of the same pick must be rejected atomically.
        stale = engine.call(
            "edit_and_protect", "object.set_transform",
            expect_error=True, object=target,
            expected_revision=revision_before_edit,
            transform={"x": target_before["world"]["x"],
                       "y": target_before["world"]["y"],
                       "z": target_before["world"]["z"],
                       "origin": [edited_origin[0] + SPEC["edit_dx_m"],
                                  origin[1], origin[2]]})
        self.failure(
            "expected_error",
            f"stale edit replay -> code {stale['code']} "
            f"({stale.get('data', {}).get('kind', '')})",
            "re-read revision and rebase; nothing was applied")
        self.check(
            "stale_pick_rejected",
            stale.get("data", {}).get("kind") == "stale_revision",
            {"code": stale["code"],
             "recovery": stale.get("data", {}).get("recovery")})
        target_after = engine.call(
            "edit_and_protect", "object.inspect", object=target)
        protected_after = engine.call(
            "edit_and_protect", "object.inspect",
            object=self.ids["protected"])
        self.evidence["edit"] = {
            "object": target, "origin_before": origin,
            "origin_after": target_after["world"]["origin"]}
        self.check(
            "edited_correct_target",
            target_after["world"]["origin"] == edited_origin,
            self.evidence["edit"])
        unchanged = all(
            protected_before[key] == protected_after[key]
            for key in ("world", "bounds", "visible", "deleted",
                        "faces", "vertices"))
        self.check("protected_unchanged", unchanged,
                   {"object": self.ids["protected"],
                    "world_origin":
                        protected_after["world"]["origin"]})
        return protected_before

    def second_camera(self, engine, target):
        # Published failure: observe.mask refuses a stored camera
        # ID; the agent must resend the plain camera description.
        error = engine.call(
            "second_camera", "observe.mask", expect_error=True,
            object=target, width=WIDTH, height=HEIGHT, samples=4,
            camera_id=self.ids["camera_2"])
        self.failure(
            "limitation",
            "observe.mask camera_id -> code "
            f"{error['code']}: "
            f"{error.get('data', {}).get('reason', '')}",
            "resend plain camera eye/target/focal_mm; stored "
            "camera takes are not accepted by observe.mask")
        mask = engine.call(
            "second_camera", "observe.mask", object=target,
            width=WIDTH, height=HEIGHT, samples=4, camera=CAMERA_2)
        render = engine.call(
            "second_camera", "render.image", width=WIDTH,
            height=HEIGHT, samples=1, seed=SEED,
            camera_id=self.ids["camera_2"], lights=LIGHTS)
        image = base64.b64decode(render["image_base64"])
        digest = hashlib.sha256(image).hexdigest()
        self.evidence["second_camera"] = {
            "mask_state": mask["state"],
            "occluded_pixels": mask["occluded_pixels"],
            "render_valid_pixels": render["valid_pixels"],
            "image_bytes": len(image),
            "image_digest": digest,
        }
        self.check(
            "second_camera_verified",
            mask["state"] == "visible"
            and mask["occluded_pixels"] == 0
            and render["valid_pixels"] > 0,
            self.evidence["second_camera"])
        return digest

    def undo_redo(self, engine, target):
        engine.call("undo_redo", "scene.undo", guard=True)
        undone = engine.call("undo_redo", "object.inspect",
                             object=target)
        engine.call("undo_redo", "scene.redo", guard=True)
        redone = engine.call("undo_redo", "object.inspect",
                             object=target)
        self.evidence["undo_redo"] = {
            "origin_after_undo": undone["world"]["origin"],
            "origin_after_redo": redone["world"]["origin"],
        }
        self.check(
            "undo_verified",
            abs(undone["world"]["origin"][0]) < 1e-9
            and abs(redone["world"]["origin"][0]
                    - SPEC["edit_dx_m"]) < 1e-9,
            self.evidence["undo_redo"])

    def save_reopen(self, engine, target, protected_before,
                    render_digest):
        saved = engine.call("save_reopen", "project.save")
        document = saved["document"]
        self.evidence["saved"] = {
            "format": saved["format"], "objects": saved["objects"],
            "cameras": saved["cameras"],
            "document_bytes": len(document.encode()),
            "digest": saved["digest"],
        }
        return document

    def reopen_fresh(self, document, target, protected_before,
                     render_digest):
        engine = Engine(self.engine_path, self.meter)
        try:
            opened = engine.call("save_reopen", "project.open",
                                 guard=True, data=document)
            described = engine.call("save_reopen", "scene.describe")
            info = engine.call("save_reopen", "object.inspect",
                               object=target)
            protected = engine.call(
                "save_reopen", "object.inspect",
                object=self.ids["protected"])
            cameras = engine.call("save_reopen", "camera.list")
            render = engine.call(
                "save_reopen", "render.image", width=WIDTH,
                height=HEIGHT, samples=1, seed=SEED,
                camera_id=self.ids["camera_2"], lights=LIGHTS)
            digest = hashlib.sha256(
                base64.b64decode(render["image_base64"])).hexdigest()
            ids = [o["object"] for o in described["objects"]]
            self.evidence["reopened"] = {
                "objects": opened["objects"], "ids": ids,
                "target_origin": info["world"]["origin"],
                "cameras": len(cameras["cameras"]),
                "render_digest_matches": digest == render_digest,
            }
            self.check(
                "reopen_verified",
                ids == sorted(self.ids[k] for k in
                              ("target", "occluder", "comparison",
                               "protected"))
                and abs(info["world"]["origin"][0]
                        - SPEC["edit_dx_m"]) < 1e-9
                and protected["world"] == protected_before["world"]
                and len(cameras["cameras"]) == 2
                and digest == render_digest,
                self.evidence["reopened"])
        finally:
            engine.close()

    def run(self):
        started = time.perf_counter()
        engine = Engine(self.engine_path, self.meter)
        try:
            self.discovery(engine)
            self.setup(engine)
            target = self.find_occluded(engine)
            self.proportions(engine, target)
            protected_before = self.edit_and_protect(engine, target)
            render_digest = self.second_camera(engine, target)
            self.undo_redo(engine, target)
            document = self.save_reopen(
                engine, target, protected_before, render_digest)
        finally:
            engine.close()
        self.reopen_fresh(document, target, protected_before,
                          render_digest)
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        phases = phase_totals(self.meter)
        task_phases = [name for name in phases if name != "setup"]
        task = {
            "calls": sum(phases[n]["calls"] for n in task_phases),
            "request_bytes": sum(phases[n]["request_bytes"]
                                 for n in task_phases),
            "response_bytes": sum(phases[n]["response_bytes"]
                                  for n in task_phases),
            "errors": sum(phases[n]["errors"] for n in task_phases),
            "expected_errors": sum(phases[n]["expected_errors"]
                                   for n in task_phases),
        }
        task["total_bytes"] = (task["request_bytes"]
                               + task["response_bytes"])
        task["bytes_per_call"] = round(
            task["total_bytes"] / task["calls"], 3)
        task["within_call_budget"] = task["calls"] <= TASK_CALL_BUDGET
        task["within_byte_budget"] = (
            task["total_bytes"] <= TASK_BYTE_BUDGET)
        discovery = phases.get("discovery", {})
        work_phases = [n for n in task_phases if n != "discovery"]
        work = {
            "calls": sum(phases[n]["calls"] for n in work_phases),
            "total_bytes": sum(phases[n]["total_bytes"]
                               for n in work_phases),
        }
        work["bytes_per_call"] = round(
            work["total_bytes"] / work["calls"], 3)
        scored = [c for c in self.checks
                  if c["name"] != "discovery_covers_task_ops"]
        passed = sum(1 for c in scored if c["passed"])
        for check in self.checks:
            if not check["passed"]:
                self.failure("correctness",
                             f"check failed: {check['name']}")
        self.failure(
            "limitation",
            "no bounded scene overview, delta, native preview or "
            "pixel pick in the baseline interface; discovery "
            "schemas and per-candidate masks dominate the cost "
            "(#396/#397/#398/#399 repeat this task)",
            "compare identical checks after those interfaces land")
        report = {
            "schema": SCHEMA,
            "status": "pass" if passed == len(scored) == 8 else "fail",
            "prompt": PROMPT,
            "client": {
                "kind": "scripted",
                "version": CLIENT_VERSION,
                "model": None,
                "model_version": None,
                "tokens": None,
                "note": "deterministic scripted client; no live "
                        "model in CI, token cost unavailable",
            },
            "engine": {
                "commit": self.commit,
                "protocol_version": self.evidence.get(
                    "protocol_version"),
                "discovered_ops": self.evidence.get("discovered_ops"),
            },
            "inputs": {"spec": SPEC, "width": WIDTH, "height": HEIGHT,
                       "seed": SEED, "camera_1": CAMERA_1,
                       "camera_2": CAMERA_2},
            "attempts": 1,
            "elapsed_ms": round(elapsed_ms, 3),
            "phases": phases,
            "task_totals": task,
            "work_totals_excluding_discovery": work,
            "budgets": {"task_calls": TASK_CALL_BUDGET,
                        "task_bytes": TASK_BYTE_BUDGET},
            "schema_bytes": discovery.get("response_bytes"),
            "image_bytes": self.evidence.get(
                "second_camera", {}).get("image_bytes"),
            "checks": self.checks,
            "score": {"passed": passed, "total": 8,
                      "fraction": passed / 8,
                      "complete": passed == 8},
            "failures": self.failures,
            "evidence": self.evidence,
            "reviewer_judgment": None,
            "reviewer_note": "scripted baseline only; independent "
                             "visual review not performed",
        }
        return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--commit",
                        default=os.environ.get("BLOOD_COMMIT"))
    args = parser.parse_args()
    fixture = Fixture(args.engine, args.commit)
    try:
        report = fixture.run()
    except FixtureFailure as exc:
        print(f"agent-benchmark FAIL: {exc}", file=sys.stderr)
        return 1
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    if args.json:
        print(json.dumps(report))
    else:
        task = report["task_totals"]
        print(f"agent-benchmark {report['status'].upper()}: "
              f"{report['score']['passed']}/8 checks, "
              f"{task['calls']} task calls, "
              f"{task['total_bytes']} task bytes "
              f"({task['bytes_per_call']}/call), "
              f"{task['expected_errors']} expected errors, "
              f"{report['elapsed_ms']} ms")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
