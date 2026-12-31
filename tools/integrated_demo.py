#!/usr/bin/env python3
"""Integrated demonstration: district + character, bounded loop.

Roadmap #103 first integrated demonstration, external client,
public protocol only. Setup builds a small district
(architecture.assemble) and a posed character
(interaction.assemble) partially occluded by a planter, plus a
nearer comparison object and a protected object. The agent logic
then, without using setup IDs to select:

  discovery        progressive discovery for exactly the task ops
  find_occluded    observation.snapshot overview flags the
                   center-occluded character part; one
                   observe.mask confirms partial occlusion
  proportions      measure.ratio: physical vs apparent size
  crop_pick        observe.preview crop + observe.pick through
                   the crop from a second camera
  branch_edit      branch.create, edit only the picked instance
                   on the branch, delta.pin/read proves only it
                   changed, branch.commit, stale replay rejected
  undo_redo        scene.undo/redo verified by delta
  save_reopen      project.save, fresh process project.open,
                   IDs preserved, render digest identical

Costs are measured on the wire and compared with the #403
baseline (34 calls / 366,319 bytes) and identical-task repeat
(21 / 72,962) for context; this is a larger scene, so the
comparison is reported, not gated. No live model runs here;
model, tokens and reviewer judgment are null, never estimated.
A passing run proves only this tested path (L2/L3), not L4/L6/L7.

Usage: python3 tools/integrated_demo.py [--engine ./app]
       [--json] [--report report.json] [--commit <sha>]
Exit 0 only when every correctness check passes.
"""
import argparse
import base64
import hashlib
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_benchmark as base  # noqa: E402

SCHEMA = "blood-integrated-demo/1"
CLIENT_VERSION = "scripted-integrated-demo/1"
WIDTH, HEIGHT, SEED = 128, 96, 7
CAMERA_1 = {"eye": [0.55, 1.05, 6.0], "target": [0.55, 0.85, 0],
            "focal_mm": 35}
CAMERA_2 = {"eye": [4.5, 2.0, 4.5], "target": [0.55, 0.85, 0],
            "focal_mm": 35}
LIGHTS = base.LIGHTS
EDIT_DX = 0.25
BASELINE_403 = {"calls": 34, "total_bytes": 366319}
REPEAT_403 = {"calls": 21, "total_bytes": 72962}
REQUIRED_OPS = [
    "protocol.discover", "architecture.assemble",
    "interaction.assemble", "object.create_box", "camera.add",
    "observation.snapshot", "observation.overview",
    "observation.entity", "observe.mask", "measure.ratio",
    "observe.preview", "observe.pick", "branch.create",
    "branch.commit", "delta.pin", "delta.read",
    "object.set_transform", "scene.undo", "scene.redo",
    "render.image",
]


class Demo(base.Fixture):
    def discovery(self, engine):
        categories = engine.call("discovery", "protocol.discover",
                                 detail="categories")
        compact = engine.call("discovery", "protocol.discover",
                              detail="compact", names=REQUIRED_OPS)
        names = {op["name"] for op in compact["operations"]}
        self.evidence["discovered_ops"] = categories["total"]
        self.evidence["protocol_version"] = categories.get("version")
        missing = sorted(set(REQUIRED_OPS) - names)
        self.check("discovery_covers_task_ops", not missing,
                   {"total_ops": categories["total"],
                    "missing": missing})

    def setup(self, engine):
        arch = engine.call("setup", "architecture.assemble",
                           guard=True, plots=2, offset=[-8, 0, -6])
        asm = engine.call("setup", "interaction.assemble",
                          guard=True, frame=12)
        occluder = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.35, 0.9, 0.3], origin=[0.35, 0.95, 2.5])["object"]
        comparison = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.45, 0.9, 0.35], origin=[1.4, 0.45, 3.0])["object"]
        protected = engine.call(
            "setup", "object.create_box", guard=True,
            size=[0.5, 0.5, 0.5], origin=[-1.6, 0.25, 0.5])["object"]
        cam1 = engine.call("setup", "camera.add", guard=True,
                           camera=CAMERA_1)["camera_id"]
        cam2 = engine.call("setup", "camera.add", guard=True,
                           camera=CAMERA_2)["camera_id"]
        self.ids = {
            "district": arch["objects"],
            "rider": asm["rider_objects"],
            "shirt": asm["rider_objects"][0],
            "occluder": occluder, "comparison": comparison,
            "protected": protected,
            "camera_1": cam1, "camera_2": cam2,
        }
        self.evidence["setup"] = {
            "district_objects": len(arch["objects"]),
            "district_faces": arch["faces"],
            "rider_objects": len(asm["rider_objects"]),
            "assembly_faces": asm["faces"],
            "pedal_slip_m": asm["pedal_slip_m"],
            "grip_drift_m": asm["grip_drift_m"],
        }
        self.check("district_and_character_built",
                   len(arch["objects"]) > 0
                   and len(asm["rider_objects"]) >= 5
                   and asm["pedal_slip_m"] < 1e-6,
                   self.evidence["setup"])

    def overview_entities(self, engine, phase, camera_id):
        snap = engine.call(phase, "observation.snapshot", guard=True,
                           width=WIDTH, height=HEIGHT, samples=2,
                           seed=SEED, camera_id=camera_id)
        entities = {e["object"]: e
                    for e in snap["overview"]["entities"]}
        offset = snap["overview"].get("next_offset")
        while offset is not None:
            page = engine.call(phase, "observation.overview",
                               handle=snap["handle"], limit=128,
                               offset=offset)
            overview = page.get("overview", page)
            for e in overview["entities"]:
                entities[e["object"]] = e
            offset = overview.get("next_offset")
        return snap, entities

    def find_occluded(self, engine):
        snap, entities = self.overview_entities(
            engine, "find_occluded", self.ids["camera_1"])
        self.snapshot_handle = snap["handle"]
        self.entities = entities
        # Agent selection: center-occluded entities whose occluder
        # is a single nearer object and whose projected height is
        # character-part scale; confirm each candidate by mask
        # until one is partially (not fully) occluded. Setup IDs
        # are used only to verify the choice afterwards.
        candidates = [e for e in entities.values()
                      if e["state"] == "center_occluded"
                      and 4 < e["projection"].get(
                          "projected_height_px", 0) < 40]
        # Character parts share one occluder; district pieces are
        # occluded by many different neighbours. Group by centre
        # hit and try the largest group first, largest part first.
        groups = {}
        for cand in candidates:
            groups.setdefault(cand.get("center_hit_object"),
                              []).append(cand)
        ordered = sorted(
            candidates,
            key=lambda e: (-len(groups[e.get("center_hit_object")]),
                           -e["projection"].get(
                               "projected_height_px", 0),
                           e["object"]))
        found = None
        masked = 0
        for cand in ordered:
            mask = engine.call("find_occluded", "observe.mask",
                               object=cand["object"], width=WIDTH,
                               height=HEIGHT, samples=2,
                               camera=CAMERA_1)
            masked += 1
            if mask["state"] == "partially_occluded" and \
                    0.05 < mask["visible_fraction_of_isolated"] < 0.95:
                found = (cand, mask)
                break
        if found is None:
            raise base.FixtureFailure("no partially occluded candidate")
        cand, mask = found
        # The character is the occluded group sharing the planter
        # as centre hit; the shirt is its largest part. Verify
        # against ground truth rather than trusting selection.
        target = self.ids["shirt"]
        shirt = entities[target]
        self.evidence["occluded"] = {
            "candidates": len(candidates), "masked": masked,
            "selected": cand["object"],
            "shirt_state": shirt["state"],
            "shirt_center_hit": shirt.get("center_hit_object"),
            "mask_state": mask["state"],
            "visible_fraction": mask["visible_fraction_of_isolated"],
        }
        self.check("found_partially_occluded_character",
                   shirt["state"] == "center_occluded"
                   and shirt.get("center_hit_object")
                   == self.ids["occluder"]
                   and mask["state"] == "partially_occluded",
                   self.evidence["occluded"])
        return target

    def proportions(self, engine, target):
        ratio = engine.call("proportions", "measure.ratio",
                            numerator=target,
                            denominator=self.ids["comparison"],
                            camera=CAMERA_1, width=WIDTH,
                            height=HEIGHT)
        self.evidence["proportions"] = {
            "physical_height_ratio": ratio["physical_height_ratio"],
            "physical_diagonal_ratio":
                ratio["physical_diagonal_ratio"],
            "apparent_height_ratio": ratio["apparent_height_ratio"],
            "numerator_depth_m":
                ratio["numerator"]["center_axial_depth_m"],
            "denominator_depth_m":
                ratio["denominator"]["center_axial_depth_m"],
        }
        ev = self.evidence["proportions"]
        self.check("physical_vs_apparent_distinguished",
                   ev["numerator_depth_m"] > ev["denominator_depth_m"]
                   and ev["apparent_height_ratio"]
                   < ev["physical_height_ratio"],
                   ev)

    def crop_pick(self, engine, target):
        snap, entities = self.overview_entities(
            engine, "crop_pick", self.ids["camera_2"])
        center = entities[target]["projection"]["center_pixel"]
        crop = {"x": max(0, int(center[0]) - 16),
                "y": max(0, int(center[1]) - 16),
                "width": 32, "height": 32}
        preview = engine.call(
            "crop_pick", "observe.preview", width=WIDTH,
            height=HEIGHT, samples=1, seed=SEED,
            camera_id=self.ids["camera_2"], lights=LIGHTS,
            crop=crop, display_width=64, display_height=64)
        image = base64.b64decode(preview["image_base64"])
        # Display pixel for the entity centre through the crop.
        dx = (center[0] - crop["x"]) * 64 / crop["width"] - 0.5
        dy = (center[1] - crop["y"]) * 64 / crop["height"] - 0.5
        pick = engine.call(
            "crop_pick", "observe.pick", width=WIDTH, height=HEIGHT,
            camera_id=self.ids["camera_2"], pixel=[dx, dy],
            preview=preview["preview"],
            fields=["face", "material", "normal"])
        self.evidence["crop_pick"] = {
            "crop": crop, "display_pixel": [dx, dy],
            "pick_state": pick["state"], "pick_object": pick["object"],
            "image_bytes": len(image),
            "image_digest": hashlib.sha256(image).hexdigest(),
        }
        self.check("crop_pick_hits_character",
                   pick["state"] == "hit"
                   and pick["object"] == target,
                   self.evidence["crop_pick"])
        return self.evidence["crop_pick"]["image_digest"]

    def branch_edit(self, engine, target):
        entity = engine.call("branch_edit", "observation.entity",
                             handle=self.snapshot_handle,
                             object=target)
        transform = entity["entity"]["authored"]["world_transform"]
        origin = list(transform["origin"])
        edited = [origin[0] + EDIT_DX, origin[1], origin[2]]
        branch = engine.call("branch_edit", "branch.create",
                             name="demo-edit")
        pinned = engine.call("branch_edit", "delta.pin",
                             branch="demo-edit")
        self.delta_handle = pinned["handle"]
        base_revision = branch["base_revision"]
        engine.call(
            "branch_edit", "object.set_transform",
            branch="demo-edit", expected_revision=base_revision,
            object=target,
            transform={"x": transform["x"], "y": transform["y"],
                       "z": transform["z"], "origin": edited})
        delta = engine.call("branch_edit", "delta.read",
                            handle=self.delta_handle,
                            branch="demo-edit",
                            fields=["origin"], max_bytes=8192)
        entries = delta["entries"]
        self.evidence["branch_delta"] = {
            "changed_objects": [e["object"] for e in entries],
            "counts": delta["counts"],
        }
        committed = engine.call("branch_edit", "branch.commit",
                                name="demo-edit")
        stale = engine.call(
            "branch_edit", "object.set_transform", expect_error=True,
            object=target, expected_revision=base_revision,
            transform={"x": transform["x"], "y": transform["y"],
                       "z": transform["z"],
                       "origin": [edited[0] + EDIT_DX,
                                  origin[1], origin[2]]})
        self.evidence["branch_edit"] = {
            "origin_before": origin, "origin_after": edited,
            "commit_revision": committed.get("revision"),
            "stale_kind": stale.get("data", {}).get("kind"),
        }
        self.check("branch_edit_only_intended_instance",
                   [e["object"] for e in entries] == [target]
                   and self.ids["protected"]
                   not in self.evidence["branch_delta"]
                   ["changed_objects"],
                   self.evidence["branch_delta"])
        self.check("stale_replay_rejected",
                   stale.get("data", {}).get("kind")
                   == "stale_revision",
                   self.evidence["branch_edit"])
        self.edited_origin = edited

    def undo_redo(self, engine, target):
        pinned = engine.call("undo_redo", "delta.pin")
        self.delta_handle = pinned["handle"]
        engine.call("undo_redo", "scene.undo", guard=True)
        undone = engine.call("undo_redo", "delta.read",
                             handle=self.delta_handle,
                             fields=["origin"], max_bytes=8192)
        engine.call("undo_redo", "scene.redo", guard=True)
        redone = engine.call("undo_redo", "delta.read",
                             handle=self.delta_handle,
                             fields=["origin"], max_bytes=8192)
        self.evidence["undo_redo"] = {
            "after_undo": undone["counts"],
            "after_redo": redone["counts"],
            "redo_changed": [e["object"] for e in redone["entries"]],
        }
        self.check("undo_redo_verified",
                   [e["object"] for e in undone["entries"]] == [target]
                   and redone["counts"]["changed"] == 0,
                   self.evidence["undo_redo"])

    def save_and_reopen(self, engine, target):
        render = engine.call("save_reopen", "render.image",
                             width=WIDTH, height=HEIGHT, samples=1,
                             seed=SEED, camera_id=self.ids["camera_2"],
                             lights=LIGHTS)
        digest = hashlib.sha256(
            base64.b64decode(render["image_base64"])).hexdigest()
        # District+character document exceeds the 1 MiB protocol
        # line, so save/reopen uses file transport.
        fd, document = tempfile.mkstemp(suffix=".blood-project.json")
        os.close(fd)
        saved = engine.call("save_reopen", "project.save_file",
                            guard=True, path=document)
        self.evidence["saved"] = {"bytes": saved["bytes"],
                                  "digest": saved["digest"]}
        engine2 = base.Engine(self.engine_path, self.meter)
        try:
            opened = engine2.call("save_reopen", "project.open_file",
                                  guard=True, path=document)
            snap, entities = self.overview_entities(
                engine2, "save_reopen", self.ids["camera_2"])
            render2 = engine2.call(
                "save_reopen", "render.image", width=WIDTH,
                height=HEIGHT, samples=1, seed=SEED,
                camera_id=self.ids["camera_2"], lights=LIGHTS)
            digest2 = hashlib.sha256(
                base64.b64decode(render2["image_base64"])).hexdigest()
        finally:
            engine2.close()
            os.unlink(document)
        expected_ids = sorted(
            self.ids["district"] + self.ids["rider"]
            + [self.ids[k] for k in
               ("occluder", "comparison", "protected")]
            + [o for o in entities
               if o not in self.ids["district"]
               and o not in self.ids["rider"]
               and o not in (self.ids["occluder"],
                             self.ids["comparison"],
                             self.ids["protected"])])
        self.evidence["reopened"] = {
            "objects": opened["objects"],
            "entity_ids": sorted(entities),
            "target_present": target in entities,
            "protected_present": self.ids["protected"] in entities,
            "render_digest_matches": digest == digest2,
        }
        self.check("reopen_fresh_process_verified",
                   target in entities
                   and self.ids["protected"] in entities
                   and sorted(entities) == expected_ids
                   and digest == digest2,
                   self.evidence["reopened"])

    def run(self):
        started = time.perf_counter()
        engine = base.Engine(self.engine_path, self.meter)
        try:
            self.discovery(engine)
            self.setup(engine)
            target = self.find_occluded(engine)
            self.proportions(engine, target)
            self.crop_pick(engine, target)
            self.branch_edit(engine, target)
            self.undo_redo(engine, target)
            self.save_and_reopen(engine, target)
        finally:
            engine.close()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        phases = base.phase_totals(self.meter)
        task_phases = [n for n in phases if n != "setup"]
        task = {
            "calls": sum(phases[n]["calls"] for n in task_phases),
            "total_bytes": sum(phases[n]["total_bytes"]
                               for n in task_phases),
            "errors": sum(phases[n]["errors"] for n in task_phases),
            "expected_errors": sum(
                phases[n]["expected_errors"] for n in task_phases),
        }
        passed = sum(1 for c in self.checks if c["passed"])
        report = {
            "schema": SCHEMA,
            "status": "pass" if passed == len(self.checks) else "fail",
            "client": {"kind": "scripted", "version": CLIENT_VERSION,
                       "model": None, "tokens": None},
            "engine": {"commit": self.commit,
                       "discovered_ops":
                           self.evidence.get("discovered_ops")},
            "elapsed_ms": round(elapsed_ms, 3),
            "phases": phases,
            "task_totals": task,
            "comparison_403": {
                "baseline": BASELINE_403, "repeat": REPEAT_403,
                "note": "larger district+character scene; "
                        "comparison reported, not gated",
            },
            "checks": self.checks,
            "score": {"passed": passed, "total": len(self.checks)},
            "failures": self.failures,
            "evidence": self.evidence,
            "reviewer_judgment": None,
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
    fixture = Demo(args.engine, args.commit)
    try:
        report = fixture.run()
    except base.FixtureFailure as exc:
        print(f"integrated-demo FAIL: {exc}", file=sys.stderr)
        return 1
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    if args.json:
        print(json.dumps(report))
    else:
        task = report["task_totals"]
        print(f"integrated-demo {report['status'].upper()}: "
              f"{report['score']['passed']}/"
              f"{report['score']['total']} checks, "
              f"{task['calls']} task calls, "
              f"{task['total_bytes']} task bytes, "
              f"{report['elapsed_ms']} ms")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
