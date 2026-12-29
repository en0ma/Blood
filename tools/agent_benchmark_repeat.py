#!/usr/bin/env python3
"""B16 identical-task repeat through bounded interfaces (#403).

Same scene, prompt, spec and eight correctness checks as the
scripted baseline in tools/agent_benchmark.py (merged #408:
34 task calls, 366,319 task bytes on main 3615238), repeated
through the interfaces that landed since:

- progressive discovery (#115): categories, then compact
  schemas for exactly the operations this task needs, instead
  of paging every full schema;
- bounded observation (#396): one observation.snapshot
  overview flags the center-occluded entity, confirmed by a
  single observe.mask, instead of describe + mask per candidate;
- measurement (#399): one measure.ratio for physical vs
  apparent proportions, instead of inspect/project/composition;
- deltas (#397): delta.pin before the edit, delta.read after
  it (and after undo/redo) proves only the target changed and
  the protected object did not, instead of inspect pairs;
- preview/pick (#398): observe.preview with the stored second
  camera plus observe.pick at the snapshot-projected center
  pixel, instead of the rejected camera_id mask probe.

Setup is byte-identical to the baseline and excluded from task
totals the same way. Known baseline failure probes (unknown
object, partial transform, mask camera_id) are not repeated:
paying again for published failures would measure the probes,
not the task. The stale-replay rejection is a correctness
check and is repeated.

No live model runs here or in CI; model, tokens and reviewer
judgment are reported unavailable, never estimated. A passing
run proves only this tested path.

Usage: python3 tools/agent_benchmark_repeat.py [--engine ./app]
       [--json] [--report report.json] [--commit <sha>]
Exit code 0 only when every correctness check passes and the
run improves on the pinned #408 baseline (same 8/8 score at
strictly fewer calls and bytes).
"""

import argparse
import base64
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_benchmark as base  # noqa: E402

CLIENT_VERSION = "scripted-bounded-repeat/1"
# Pinned merged #408 baseline (native spatial.benchmark_merged_baseline).
BASELINE = {"calls": 34, "total_bytes": 366319, "passed": 8,
            "discovery_bytes": 303770, "work_calls": 31,
            "work_bytes": 62281}
REQUIRED_OPS = [
    "protocol.discover", "object.create_box", "camera.add",
    "observation.snapshot", "observation.entity", "observe.mask",
    "measure.ratio", "delta.pin", "delta.read",
    "object.set_transform", "observe.preview", "observe.pick",
    "scene.undo", "scene.redo", "project.save", "project.open",
    "render.image",
]


class RepeatFixture(base.Fixture):
    def discovery(self, engine):
        categories = engine.call("discovery", "protocol.discover",
                                 detail="categories")
        compact = engine.call("discovery", "protocol.discover",
                              detail="compact", names=REQUIRED_OPS)
        names = {op["name"] for op in compact["operations"]}
        self.evidence["discovered_ops"] = categories["total"]
        self.evidence["protocol_version"] = categories.get("version")
        self.evidence["discovery_levels"] = ["categories", "compact"]
        missing = sorted(set(REQUIRED_OPS) - names)
        self.check("discovery_covers_task_ops", not missing,
                   {"total_ops": categories["total"],
                    "compact_returned": compact["returned"],
                    "missing": missing})

    def find_occluded(self, engine):
        snap = engine.call(
            "find_occluded", "observation.snapshot", guard=True,
            width=base.WIDTH, height=base.HEIGHT, samples=4,
            seed=base.SEED, camera_id=self.ids["camera_1"])
        self.snapshot_handle = snap["handle"]
        entities = snap["overview"]["entities"]
        self.entities = {e["object"]: e for e in entities}
        occluded = [e for e in entities
                    if e["state"] == "center_occluded"]
        if len(occluded) != 1:
            raise base.FixtureFailure(
                f"overview center_occluded: {occluded}")
        target = occluded[0]["object"]
        self.occluder = occluded[0]["center_hit_object"]
        # One mask confirms partial occlusion of the one
        # candidate the overview flagged, instead of masking
        # every candidate to find it.
        mask = engine.call("find_occluded", "observe.mask",
                           object=target, width=base.WIDTH,
                           height=base.HEIGHT, samples=4,
                           camera=base.CAMERA_1)
        self.evidence["overview_states"] = {
            str(e["object"]): e["state"] for e in entities}
        self.evidence["mask"] = {
            "state": mask["state"],
            "visible_fraction_of_isolated":
                mask["visible_fraction_of_isolated"],
            "visible_pixels": mask["visible_pixels"],
            "isolated_pixels": mask["isolated_pixels"],
        }
        self.evidence["candidates_masked"] = 1
        ok = self.check(
            "found_occluded_target",
            target == self.ids["target"]
            and mask["state"] == "partially_occluded",
            {"found": [target],
             "overview_states": self.evidence["overview_states"],
             "mask": self.evidence["mask"]})
        if not ok:
            raise base.FixtureFailure(f"occluded search found {target}")
        return target

    def proportions(self, engine, target):
        # The nearer comparison object: nearest center depth
        # among entities that are neither the target nor the
        # occluder the overview named as its center hit.
        candidates = [e for e in self.entities.values()
                      if e["object"] not in (target, self.occluder)]
        comparison = min(
            candidates,
            key=lambda e: e["projection"]["center_axial_depth_m"])
        ratio = engine.call(
            "proportions", "measure.ratio", numerator=target,
            denominator=comparison["object"], camera=base.CAMERA_1,
            width=base.WIDTH, height=base.HEIGHT)
        physical = ratio["physical_height_ratio"]
        apparent = ratio["apparent_height_ratio"]
        tol = base.SPEC["proportion_tolerance"]
        self.evidence["proportions"] = {
            "comparison_object": comparison["object"],
            "physical_ratio": physical,
            "apparent_ratio": apparent,
            "method": ratio["method"],
            "uncertainty_px": ratio["uncertainty_px"],
            "inversion": physical > 1.0 and apparent < 1.0,
        }
        self.check(
            "proportion_correct",
            comparison["object"] == self.ids["comparison"]
            and abs(physical
                    - base.SPEC["expected_physical_ratio"]) <= tol
            and abs(apparent
                    - base.SPEC["expected_apparent_ratio"]) <= tol
            and physical > 1.0 and apparent < 1.0,
            self.evidence["proportions"])

    def edit_and_protect(self, engine, target):
        entity = engine.call("edit_and_protect", "observation.entity",
                             handle=self.snapshot_handle,
                             object=target)
        transform = entity["entity"]["authored"]["world_transform"]
        origin = list(transform["origin"])
        edited_origin = [origin[0] + base.SPEC["edit_dx_m"],
                         origin[1], origin[2]]
        pinned = engine.call("edit_and_protect", "delta.pin")
        self.delta_handle = pinned["handle"]
        revision_before_edit = engine.revision
        engine.call(
            "edit_and_protect", "object.set_transform", guard=True,
            object=target,
            observation={"handle": self.snapshot_handle},
            transform={"x": transform["x"], "y": transform["y"],
                       "z": transform["z"], "origin": edited_origin})
        stale = engine.call(
            "edit_and_protect", "object.set_transform",
            expect_error=True, object=target,
            expected_revision=revision_before_edit,
            transform={"x": transform["x"], "y": transform["y"],
                       "z": transform["z"],
                       "origin": [edited_origin[0]
                                  + base.SPEC["edit_dx_m"],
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
        delta = engine.call("edit_and_protect", "delta.read",
                            handle=self.delta_handle,
                            fields=["origin"], max_bytes=4096)
        entries = delta["entries"]
        self.evidence["edit"] = {
            "object": target, "origin_before": origin,
            "origin_after": entries[0]["origin"] if entries else None,
            "delta_counts": delta["counts"],
            "changed_objects": [e["object"] for e in entries],
        }
        self.check(
            "edited_correct_target",
            [e["object"] for e in entries] == [target]
            and entries[0]["origin"] == edited_origin,
            self.evidence["edit"])
        self.check(
            "protected_unchanged",
            delta["counts"]["unchanged"] == 3
            and self.ids["protected"]
            not in self.evidence["edit"]["changed_objects"],
            {"object": self.ids["protected"],
             "delta_counts": delta["counts"]})
        return None

    def second_camera(self, engine, target):
        snap = engine.call(
            "second_camera", "observation.snapshot", guard=True,
            width=base.WIDTH, height=base.HEIGHT, samples=4,
            seed=base.SEED, camera_id=self.ids["camera_2"])
        entity = {e["object"]: e
                  for e in snap["overview"]["entities"]}[target]
        center = entity["projection"]["center_pixel"]
        preview = engine.call(
            "second_camera", "observe.preview", width=base.WIDTH,
            height=base.HEIGHT, samples=1, seed=base.SEED,
            camera_id=self.ids["camera_2"], lights=base.LIGHTS)
        image = base64.b64decode(preview["image_base64"])
        digest = hashlib.sha256(image).hexdigest()
        pick = engine.call(
            "second_camera", "observe.pick", width=base.WIDTH,
            height=base.HEIGHT, camera_id=self.ids["camera_2"],
            pixel=[center[0] - 0.5, center[1] - 0.5],
            preview=preview["preview"],
            fields=["face", "material", "normal"])
        self.evidence["second_camera"] = {
            "overview_state": entity["state"],
            "center_hit_object": entity["center_hit_object"],
            "pick_state": pick["state"],
            "pick_object": pick["object"],
            "preview_valid_pixels": preview["valid_pixels"],
            "image_bytes": len(image),
            "image_digest": digest,
        }
        self.check(
            "second_camera_verified",
            entity["state"] == "visible_center"
            and entity["center_hit_object"] == target
            and pick["state"] == "hit"
            and pick["object"] == target
            and preview["valid_pixels"] > 0,
            self.evidence["second_camera"])
        return digest

    def undo_redo(self, engine, target):
        engine.call("undo_redo", "scene.undo", guard=True)
        undone = engine.call("undo_redo", "delta.read",
                             handle=self.delta_handle,
                             fields=["origin"], max_bytes=4096)
        engine.call("undo_redo", "scene.redo", guard=True)
        redone = engine.call("undo_redo", "delta.read",
                             handle=self.delta_handle,
                             fields=["origin"], max_bytes=4096)
        entries = redone["entries"]
        self.evidence["undo_redo"] = {
            "delta_counts_after_undo": undone["counts"],
            "delta_counts_after_redo": redone["counts"],
            "origin_after_redo":
                entries[0]["origin"] if entries else None,
        }
        self.check(
            "undo_verified",
            undone["counts"]["changed"] == 0
            and undone["counts"]["unchanged"] == 4
            and [e["object"] for e in entries] == [target]
            and abs(entries[0]["origin"][0]
                    - base.SPEC["edit_dx_m"]) < 1e-9,
            self.evidence["undo_redo"])

    def reopen_fresh(self, document, target, protected_before,
                     render_digest):
        engine = base.Engine(self.engine_path, self.meter)
        try:
            opened = engine.call("save_reopen", "project.open",
                                 guard=True, data=document)
            snap = engine.call(
                "save_reopen", "observation.snapshot", guard=True,
                width=base.WIDTH, height=base.HEIGHT, samples=4,
                seed=base.SEED, camera_id=self.ids["camera_2"])
            entities = {e["object"]: e
                        for e in snap["overview"]["entities"]}
            render = engine.call(
                "save_reopen", "render.image", width=base.WIDTH,
                height=base.HEIGHT, samples=1, seed=base.SEED,
                camera_id=self.ids["camera_2"], lights=base.LIGHTS)
            digest = hashlib.sha256(
                base64.b64decode(render["image_base64"])).hexdigest()
            ids = sorted(entities)
            protected_origin = entities[self.ids["protected"]][
                "origin_m"]
            self.evidence["reopened"] = {
                "objects": opened["objects"], "ids": ids,
                "target_origin": entities[target]["origin_m"],
                "protected_origin": protected_origin,
                "cameras": snap["overview"]["cameras"],
                "render_digest_matches": digest == render_digest,
            }
            self.check(
                "reopen_verified",
                ids == sorted(self.ids[k] for k in
                              ("target", "occluder", "comparison",
                               "protected"))
                and abs(entities[target]["origin_m"][0]
                        - base.SPEC["edit_dx_m"]) < 1e-9
                and protected_origin == [-1.6, 0.25, 0.5]
                and snap["overview"]["cameras"] == 2
                and digest == render_digest,
                self.evidence["reopened"])
        finally:
            engine.close()

    def run(self):
        started = time.perf_counter()
        engine = base.Engine(self.engine_path, self.meter)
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

        phases = base.phase_totals(self.meter)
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
        task["total_bytes"] = (task["request_bytes"]
                               + task["response_bytes"])
        task["bytes_per_call"] = round(
            task["total_bytes"] / task["calls"], 3)
        task["within_call_budget"] = (
            task["calls"] <= base.TASK_CALL_BUDGET)
        task["within_byte_budget"] = (
            task["total_bytes"] <= base.TASK_BYTE_BUDGET)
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
        comparison = {
            "identical_task": True,
            "baseline": dict(BASELINE),
            "call_delta": task["calls"] - BASELINE["calls"],
            "byte_delta": task["total_bytes"]
            - BASELINE["total_bytes"],
            "call_ratio": round(task["calls"] / BASELINE["calls"], 6),
            "byte_ratio": round(
                task["total_bytes"] / BASELINE["total_bytes"], 6),
            "byte_saving_fraction": round(
                1.0 - task["total_bytes"] / BASELINE["total_bytes"], 6),
            "same_score": passed == BASELINE["passed"],
            "improved": passed >= BASELINE["passed"]
            and task["calls"] < BASELINE["calls"]
            and task["total_bytes"] < BASELINE["total_bytes"],
            "note": "identical scene/prompt/checks as merged #408 "
                    "baseline; bounded interfaces (#115/#396/#397/"
                    "#398/#399)",
        }
        self.failure(
            "limitation",
            "scripted repeat, not a model: interface cost and "
            "correctness only; apparent ratio is bounds-projected "
            "(measure.ratio) where the baseline projected segment "
            "spans, both inside the same 0.05 tolerance",
            "real external-model unfamiliar-brief run with "
            "model/prompt/attempts/tokens/reviewer still required")
        report = {
            "schema": base.SCHEMA,
            "status": "pass" if passed == len(scored) == 8
            and comparison["improved"] else "fail",
            "prompt": base.PROMPT,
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
            "inputs": {"spec": base.SPEC, "width": base.WIDTH,
                       "height": base.HEIGHT, "seed": base.SEED,
                       "camera_1": base.CAMERA_1,
                       "camera_2": base.CAMERA_2},
            "attempts": 1,
            "elapsed_ms": round(elapsed_ms, 3),
            "phases": phases,
            "task_totals": task,
            "work_totals_excluding_discovery": work,
            "budgets": {"task_calls": base.TASK_CALL_BUDGET,
                        "task_bytes": base.TASK_BYTE_BUDGET},
            "schema_bytes": discovery.get("response_bytes"),
            "image_bytes": self.evidence.get(
                "second_camera", {}).get("image_bytes"),
            "checks": self.checks,
            "score": {"passed": passed, "total": 8,
                      "fraction": passed / 8,
                      "complete": passed == 8},
            "comparison_vs_merged_baseline": comparison,
            "failures": self.failures,
            "evidence": self.evidence,
            "reviewer_judgment": None,
            "reviewer_note": "scripted repeat only; independent "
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
    fixture = RepeatFixture(args.engine, args.commit)
    try:
        report = fixture.run()
    except base.FixtureFailure as exc:
        print(f"agent-benchmark-repeat FAIL: {exc}", file=sys.stderr)
        return 1
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    if args.json:
        print(json.dumps(report))
    else:
        task = report["task_totals"]
        cmp_ = report["comparison_vs_merged_baseline"]
        print(f"agent-benchmark-repeat {report['status'].upper()}: "
              f"{report['score']['passed']}/8 checks, "
              f"{task['calls']} task calls "
              f"({cmp_['call_delta']:+d} vs baseline), "
              f"{task['total_bytes']} task bytes "
              f"({cmp_['byte_delta']:+d}, ratio "
              f"{cmp_['byte_ratio']}), "
              f"{task['expected_errors']} expected errors, "
              f"{report['elapsed_ms']} ms")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
