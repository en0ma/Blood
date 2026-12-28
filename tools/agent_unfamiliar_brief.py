#!/usr/bin/env python3
"""B16 unfamiliar-brief run (#403, second measurement).

Separate from the scripted baseline in tools/agent_benchmark.py:
a different scene (gallery totem behind a screen, nearer plinth,
decoys), different cameras, resolution and edit, delivered to the
client only as a saved blood-project/1 document plus the brief
below, through the public protocol. The client selects objects
from observations (mask state, inspected heights), never from
setup IDs; ground truth is held by the harness only to verify.

Honesty boundary: the client is still a deterministic script, not
a live model. Model, tokens and reviewer judgment are reported
null, never estimated, and no live model runs in CI. This proves
the public interface carries an unseen scene/brief shape at a
measured cost; it does not prove model creative judgment (L4/L6/L7
stay open in #403).

Native Blood owns the oracles (benchmark_unfamiliar_task_spec,
benchmark_merged_baseline, benchmark_compare in
agent_benchmark.blood). This file is transport/report assembly.

Usage: python3 tools/agent_unfamiliar_brief.py [--engine ./app]
       [--json] [--report report.json] [--commit <sha>]
Exit code 0 only at 8/8.
"""

import argparse
import base64
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent_benchmark import Engine, FixtureFailure, phase_totals

SCHEMA = "blood-agent-unfamiliar-brief/1"
CLIENT_VERSION = "scripted-unfamiliar/1"
PROMPT = (
    "Gallery revision: a 2.4 m totem stands partly behind a "
    "screen; a 1.0 m plinth stands nearer the first camera. "
    "Find the partially occluded totem, compare its apparent and "
    "physical proportions against the plinth, move only the "
    "totem +0.4 m in x, verify from the second camera, undo and "
    "redo, then save and reopen. Every other object must not "
    "change."
)
# Mirror of spatial.benchmark_unfamiliar_task_spec().
SPEC = {
    "target_height_m": 2.4, "target_depth_m": 10.0,
    "comparison_height_m": 1.0, "comparison_depth_m": 3.0,
    "edit_dx_m": 0.4, "proportion_tolerance": 0.05,
    "expected_physical_ratio": 2.4, "expected_apparent_ratio": 0.72,
}
# Mirror of spatial.benchmark_merged_baseline() (PR #408).
BASELINE = {
    "source": "PR #408, main 309b0e7, measured on 3615238",
    "calls": 34, "total_bytes": 366319, "discovery_bytes": 303770,
    "work_calls": 31, "work_bytes": 62281, "passed": 8, "total": 8,
}
WIDTH, HEIGHT, SEED = 96, 72, 11
CAMERA_1 = {"eye": [0, 1.1, 10], "target": [0.2, 1.0, 0],
            "focal_mm": 32}
CAMERA_2 = {"eye": [-6, 3.0, 6], "target": [0.2, 1.0, 0],
            "focal_mm": 32}
LIGHTS = [{"kind": "directional", "direction": [0.4, -0.8, -0.3],
           "color": [1, 0.92, 0.82], "intensity": 2.2}]
REQUIRED_OPS = {
    "protocol.discover", "project.open", "scene.describe",
    "object.inspect", "object.set_transform", "observe.mask",
    "perspective.project", "composition.inspect", "camera.list",
    "render.image", "scene.undo", "scene.redo", "project.save",
}


def compare(baseline, calls, total_bytes, passed):
    """Mirror of spatial.benchmark_compare()."""
    byte_ratio = total_bytes / baseline["total_bytes"]
    return {
        "baseline": baseline,
        "call_delta": calls - baseline["calls"],
        "byte_delta": total_bytes - baseline["total_bytes"],
        "call_ratio": round(calls / baseline["calls"], 6),
        "byte_ratio": round(byte_ratio, 6),
        "byte_saving_fraction": round(1.0 - byte_ratio, 6),
        "same_score": passed == baseline["passed"],
        "cheaper": total_bytes < baseline["total_bytes"],
        "improved": passed >= baseline["passed"]
        and total_bytes < baseline["total_bytes"],
        "note": "different scene/brief; comparison is cost at "
                "equal checks, not identical-task improvement",
    }


class Brief:
    def __init__(self, engine_path, commit):
        self.engine_path = engine_path
        self.commit = commit
        self.meter = []
        self.checks = []
        self.failures = []
        self.evidence = {}
        self.truth = {}

    def check(self, name, condition, evidence):
        self.checks.append({"name": name, "passed": bool(condition),
                            "evidence": evidence})
        return bool(condition)

    def failure(self, kind, detail, recovery=None):
        entry = {"kind": kind, "detail": detail}
        if recovery:
            entry["recovery"] = recovery
        self.failures.append(entry)

    # Harness-only setup: builds the unseen scene and hands the
    # client a saved document. Setup calls are metered separately
    # and excluded from task totals, as in the baseline.
    def setup_document(self):
        engine = Engine(self.engine_path, self.meter)
        try:
            def box(size, origin):
                return engine.call("setup", "object.create_box",
                                   guard=True, size=size,
                                   origin=origin)["object"]
            self.truth["target"] = box([0.7, 2.4, 0.5], [0.3, 1.2, 0])
            self.truth["screen"] = box([0.5, 2.4, 0.3], [0.0, 1.2, 3.0])
            self.truth["comparison"] = box([0.5, 1.0, 0.5],
                                           [0.95, 0.5, 7.0])
            self.truth["protected"] = box([0.8, 0.8, 0.8],
                                          [-2.2, 0.4, 1.0])
            self.truth["decoy_a"] = box([0.4, 1.5, 0.4],
                                        [-4.4, 0.75, 0.0])
            self.truth["decoy_b"] = box([0.6, 0.6, 0.6],
                                        [4.8, 0.3, -3.0])
            self.truth["decoy_c"] = box([0.35, 1.9, 0.35],
                                        [5.5, 0.95, 2.0])
            self.truth["camera_1"] = engine.call(
                "setup", "camera.add", guard=True,
                camera=CAMERA_1)["camera_id"]
            self.truth["camera_2"] = engine.call(
                "setup", "camera.add", guard=True,
                camera=CAMERA_2)["camera_id"]
            saved = engine.call("setup", "project.save")
            return saved["document"]
        finally:
            engine.close()

    def discovery(self, engine):
        names, offset, total = set(), 0, None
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

    def open_and_find(self, engine, document):
        opened = engine.call("open", "project.open", guard=True,
                             data=document)
        described = engine.call("find_occluded", "scene.describe")
        live = [o["object"] for o in described["objects"]
                if o["visible"] and not o["deleted"]]
        states = {}
        for oid in live:
            mask = engine.call("find_occluded", "observe.mask",
                               object=oid, width=WIDTH, height=HEIGHT,
                               samples=4, camera=CAMERA_1)
            states[oid] = {"state": mask["state"],
                           "visible_fraction_of_isolated":
                               mask["visible_fraction_of_isolated"]}
        found = [oid for oid, s in states.items()
                 if s["state"] == "partially_occluded"]
        self.evidence["opened"] = {"objects": opened["objects"],
                                   "candidates": len(live)}
        self.evidence["mask_states"] = {str(k): v for k, v in
                                        states.items()}
        ok = self.check("found_occluded_target",
                        found == [self.truth["target"]],
                        {"found": found})
        if not ok:
            raise FixtureFailure(f"occluded search found {found}")
        return found[0], live

    def proportions(self, engine, target, live):
        # Identify the plinth from observations: visible, not the
        # totem, inspected height closest to the brief's 1.0 m.
        heights = {}
        for oid in live:
            info = engine.call("proportions", "object.inspect",
                               object=oid)
            heights[oid] = info
        def height(oid):
            b = heights[oid]["bounds"]
            return b["max"][1] - b["min"][1]
        candidates = [oid for oid in live if oid != target]
        comparison = min(
            candidates,
            key=lambda oid: abs(height(oid)
                                - SPEC["comparison_height_m"]))
        segments = []
        for oid in (target, comparison):
            b = heights[oid]["bounds"]
            cx = (b["min"][0] + b["max"][0]) / 2
            cz = (b["min"][2] + b["max"][2]) / 2
            segments.append([[cx, b["min"][1], cz],
                             [cx, b["max"][1], cz]])
        projected = engine.call("proportions", "perspective.project",
                                camera=CAMERA_1, width=WIDTH,
                                height=HEIGHT, segments=segments)
        cameras = engine.call("proportions", "camera.list")
        cam1 = cameras["cameras"][0]["camera_id"]
        composition = engine.call(
            "proportions", "composition.inspect",
            subjects=[target, comparison], width=WIDTH,
            height=HEIGHT, camera_id=cam1)
        physical = height(target) / height(comparison)
        spans = [s["span_px"] for s in projected["segments"]]
        apparent = spans[0] / spans[1]
        tol = SPEC["proportion_tolerance"]
        self.evidence["proportions"] = {
            "comparison_object": comparison,
            "physical_ratio": physical, "apparent_ratio": apparent,
            "span_px": spans, "inversion": physical > 1 > apparent,
            "composition_format": composition.get("format"),
        }
        self.check(
            "proportion_correct",
            comparison == self.truth["comparison"]
            and abs(physical - SPEC["expected_physical_ratio"]) <= tol
            and abs(apparent - SPEC["expected_apparent_ratio"]) <= tol
            and physical > 1.0 and apparent < 1.0,
            self.evidence["proportions"])
        return heights

    def edit_and_protect(self, engine, target, live, before):
        origin = list(before[target]["world"]["origin"])
        edited = [origin[0] + SPEC["edit_dx_m"], origin[1], origin[2]]
        revision_before = engine.revision
        engine.call("edit_and_protect", "object.set_transform",
                    guard=True, object=target,
                    transform={"x": before[target]["world"]["x"],
                               "y": before[target]["world"]["y"],
                               "z": before[target]["world"]["z"],
                               "origin": edited})
        stale = engine.call(
            "edit_and_protect", "object.set_transform",
            expect_error=True, object=target,
            expected_revision=revision_before,
            transform={"x": before[target]["world"]["x"],
                       "y": before[target]["world"]["y"],
                       "z": before[target]["world"]["z"],
                       "origin": [edited[0] + SPEC["edit_dx_m"],
                                  origin[1], origin[2]]})
        self.failure("expected_error",
                     f"stale edit replay -> code {stale['code']} "
                     f"({stale.get('data', {}).get('kind', '')})",
                     "re-read revision and rebase; nothing applied")
        self.check("stale_pick_rejected",
                   stale.get("data", {}).get("kind")
                   == "stale_revision",
                   {"code": stale["code"]})
        after = {}
        for oid in live:
            after[oid] = engine.call("edit_and_protect",
                                     "object.inspect", object=oid)
        self.evidence["edit"] = {
            "object": target, "origin_before": origin,
            "origin_after": after[target]["world"]["origin"]}
        self.check("edited_correct_target",
                   after[target]["world"]["origin"] == edited,
                   self.evidence["edit"])
        unchanged = all(
            before[oid][key] == after[oid][key]
            for oid in live if oid != target
            for key in ("world", "bounds", "visible", "deleted",
                        "faces", "vertices"))
        self.check("protected_unchanged", unchanged,
                   {"objects_checked": len(live) - 1})
        return origin, edited

    def second_camera(self, engine, target):
        cameras = engine.call("second_camera", "camera.list")
        cam2 = cameras["cameras"][1]["camera_id"]
        error = engine.call("second_camera", "observe.mask",
                            expect_error=True, object=target,
                            width=WIDTH, height=HEIGHT, samples=4,
                            camera_id=cam2)
        self.failure("limitation",
                     "observe.mask camera_id -> code "
                     f"{error['code']}",
                     "resend plain camera; stored takes rejected")
        mask = engine.call("second_camera", "observe.mask",
                           object=target, width=WIDTH, height=HEIGHT,
                           samples=4, camera=CAMERA_2)
        render = engine.call("second_camera", "render.image",
                             width=WIDTH, height=HEIGHT, samples=1,
                             seed=SEED, camera_id=cam2, lights=LIGHTS)
        image = base64.b64decode(render["image_base64"])
        digest = hashlib.sha256(image).hexdigest()
        self.evidence["second_camera"] = {
            "mask_state": mask["state"],
            "occluded_pixels": mask["occluded_pixels"],
            "render_valid_pixels": render["valid_pixels"],
            "image_bytes": len(image), "image_digest": digest}
        self.check("second_camera_verified",
                   mask["state"] == "visible"
                   and mask["occluded_pixels"] == 0
                   and render["valid_pixels"] > 0,
                   self.evidence["second_camera"])
        return digest

    def undo_redo(self, engine, target, origin, edited):
        engine.call("undo_redo", "scene.undo", guard=True)
        undone = engine.call("undo_redo", "object.inspect",
                             object=target)
        engine.call("undo_redo", "scene.redo", guard=True)
        redone = engine.call("undo_redo", "object.inspect",
                             object=target)
        self.evidence["undo_redo"] = {
            "origin_after_undo": undone["world"]["origin"],
            "origin_after_redo": redone["world"]["origin"]}
        self.check("undo_verified",
                   undone["world"]["origin"] == origin
                   and redone["world"]["origin"] == edited,
                   self.evidence["undo_redo"])

    def save_and_reopen(self, engine, target, live, edited, digest):
        saved = engine.call("save_reopen", "project.save")
        document = saved["document"]
        self.evidence["saved"] = {
            "format": saved["format"], "objects": saved["objects"],
            "document_bytes": len(document.encode())}
        engine.close()
        fresh = Engine(self.engine_path, self.meter)
        try:
            opened = fresh.call("save_reopen", "project.open",
                                guard=True, data=document)
            described = fresh.call("save_reopen", "scene.describe")
            info = fresh.call("save_reopen", "object.inspect",
                              object=target)
            cameras = fresh.call("save_reopen", "camera.list")
            cam2 = cameras["cameras"][1]["camera_id"]
            render = fresh.call("save_reopen", "render.image",
                                width=WIDTH, height=HEIGHT, samples=1,
                                seed=SEED, camera_id=cam2,
                                lights=LIGHTS)
            reopened_digest = hashlib.sha256(
                base64.b64decode(render["image_base64"])).hexdigest()
            ids = [o["object"] for o in described["objects"]]
            self.evidence["reopened"] = {
                "objects": opened["objects"], "ids": ids,
                "target_origin": info["world"]["origin"],
                "cameras": len(cameras["cameras"]),
                "render_digest_matches": reopened_digest == digest}
            self.check("reopen_verified",
                       ids == sorted(live)
                       and info["world"]["origin"] == edited
                       and len(cameras["cameras"]) == 2
                       and reopened_digest == digest,
                       self.evidence["reopened"])
        finally:
            fresh.close()

    def run(self):
        started = time.perf_counter()
        document = self.setup_document()
        engine = Engine(self.engine_path, self.meter)
        try:
            self.discovery(engine)
            target, live = self.open_and_find(engine, document)
            before = self.proportions(engine, target, live)
            origin, edited = self.edit_and_protect(
                engine, target, live, before)
            digest = self.second_camera(engine, target)
            self.undo_redo(engine, target, origin, edited)
            self.save_and_reopen(engine, target, live, edited, digest)
        except Exception:
            try:
                engine.close()
            except Exception:
                pass
            raise
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        phases = phase_totals(self.meter)
        task_phases = [n for n in phases if n != "setup"]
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
        task["total_bytes"] = task["request_bytes"] + task["response_bytes"]
        task["bytes_per_call"] = round(
            task["total_bytes"] / task["calls"], 3)
        work_phases = [n for n in task_phases if n != "discovery"]
        work = {"calls": sum(phases[n]["calls"] for n in work_phases),
                "total_bytes": sum(phases[n]["total_bytes"]
                                   for n in work_phases)}
        scored = [c for c in self.checks
                  if c["name"] != "discovery_covers_task_ops"]
        passed = sum(1 for c in scored if c["passed"])
        for check in self.checks:
            if not check["passed"]:
                self.failure("correctness",
                             f"check failed: {check['name']}")
        self.failure(
            "limitation",
            "deterministic scripted client on an unseen scene, not "
            "a live model; model/tokens/reviewer unavailable",
            "record a real external-model run separately (#403)")
        return {
            "schema": SCHEMA,
            "status": "pass" if passed == len(scored) == 8 else "fail",
            "prompt": PROMPT,
            "prompt_sha256": hashlib.sha256(
                PROMPT.encode()).hexdigest(),
            "client": {"kind": "scripted", "version": CLIENT_VERSION,
                       "model": None, "model_version": None,
                       "tokens": None,
                       "note": "no live model in CI; token cost "
                               "unavailable, never estimated"},
            "engine": {"commit": self.commit,
                       "protocol_version":
                           self.evidence.get("protocol_version"),
                       "discovered_ops":
                           self.evidence.get("discovered_ops")},
            "inputs": {"spec": SPEC, "width": WIDTH, "height": HEIGHT,
                       "seed": SEED, "camera_1": CAMERA_1,
                       "camera_2": CAMERA_2,
                       "input_document_bytes": len(document.encode())},
            "attempts": 1,
            "elapsed_ms": round(elapsed_ms, 3),
            "phases": phases,
            "task_totals": task,
            "work_totals_excluding_discovery": work,
            "schema_bytes": phases.get("discovery", {}).get(
                "response_bytes"),
            "image_bytes": self.evidence.get(
                "second_camera", {}).get("image_bytes"),
            "checks": self.checks,
            "score": {"passed": passed, "total": 8,
                      "fraction": passed / 8,
                      "complete": passed == 8},
            "comparison_vs_merged_baseline": compare(
                BASELINE, task["calls"], task["total_bytes"], passed),
            "failures": self.failures,
            "evidence": self.evidence,
            "reviewer_judgment": None,
            "reviewer_note": "independent visual review not performed",
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--commit",
                        default=os.environ.get("BLOOD_COMMIT"))
    args = parser.parse_args()
    brief = Brief(args.engine, args.commit)
    try:
        report = brief.run()
    except FixtureFailure as exc:
        print(f"agent-unfamiliar-brief FAIL: {exc}", file=sys.stderr)
        return 1
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    if args.json:
        print(json.dumps(report))
    else:
        task = report["task_totals"]
        cmp_ = report["comparison_vs_merged_baseline"]
        print(f"agent-unfamiliar-brief {report['status'].upper()}: "
              f"{report['score']['passed']}/8 checks, "
              f"{task['calls']} task calls, {task['total_bytes']} "
              f"task bytes (baseline delta {cmp_['byte_delta']} "
              f"bytes, ratio {cmp_['byte_ratio']}), "
              f"{task['expected_errors']} expected errors, "
              f"{report['elapsed_ms']} ms")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
