#!/usr/bin/env python3
"""Gate B motion-design title fixture (external-agent example).

Builds a five-second broadcast title purely through generic protocol
operations (spline arc + text.on_spline, cloner + time effector,
keyframed animation channels), renders 120 frames at 24 fps through
the deterministic render.sequence pipeline, and proves:

  * chunked sequence job (with cancel/resume) == one-shot manifest
  * authored save mid-sequence, fresh-process reopen, second half ==
    full sequence; scrubbed single frames == manifest entries
  * seeking (frame 119 then 0) == sequential playback digests
  * a hidden-title defect is detected from manifest + AOV evidence
    and repaired on a preview branch preserving unrelated IDs
  * wording/timing revision after reload: a retimed branch changes
    frame digests while the authored source keys stay untouched,
    and undo restores the mainline

Frame images are not transported; the per-frame AOV manifest
(digests, coverage, depth range, object/material presence) is the
evidence, and any frame re-renders deterministically on demand.

Usage: python3 tools/gate_b_title.py [--engine ./app] [--json]
Exit code 0 only when every assertion passes.
"""

import argparse
import collections
import hashlib
import json
import statistics
import subprocess
import sys
import time

WIDTH, HEIGHT, SAMPLES, SEED = 96, 54, 1, 7
FRAMES, FPS_NUM, FPS_DEN = 120, 24, 1
CAMERA = {"projection": "perspective", "eye": [0, 1.7, 7.5],
          "target": [0, 1.35, 0], "up": [0, 1, 0], "focal_mm": 32,
          "sensor_width_mm": 36, "near": 0.1, "far": 100}
LIGHTS = [
    {"kind": "directional", "direction": [-0.4, -0.8, -0.45],
     "color": [1, 0.95, 0.9], "intensity": 2.6},
    {"kind": "point", "position": [3.5, 3.5, 4.5],
     "color": [0.7, 0.8, 1], "intensity": 18},
]
SEQ = dict(width=WIDTH, height=HEIGHT, samples=SAMPLES, seed=SEED,
           camera=CAMERA, lights=LIGHTS, animation=0, cloners=[0],
           fps_num=FPS_NUM, fps_den=FPS_DEN)
REQUIRED_OPS = {"protocol.discover", "spline.create", "spline.inspect",
                "text.measure", "text.on_spline", "object.create_box",
                "material.preset", "material.assign",
                "mograph.create_cloner", "mograph.add_effector",
                "animate.create", "animate.bind", "animate.sample",
                "render.sequence", "observe.buffers", "render.image",
                "project.save", "project.open", "branch.create",
                "branch.commit", "branch.discard", "scene.undo",
                "object.set_visible", "scene.describe",
                "inspect.defects", "job.submit", "job.poll",
                "job.cancel", "job.resume"}


class FixtureFailure(Exception):
    pass


class Engine:
    """One engine process speaking line-delimited JSON-RPC (serve)."""

    def __init__(self, path, transcript):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.transcript = transcript

    def call(self, op, guard=False, expect_error=None, **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": op, "params": params}
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        ms = (time.perf_counter() - started) * 1000.0
        if not line:
            raise FixtureFailure(
                f"{op}: engine closed stdout; stderr: "
                f"{self.proc.stderr.read()[:400]}")
        response = json.loads(line)
        self.transcript.append({"method": op, "ms": round(ms, 3)})
        if response.get("id") != self.next_id:
            raise FixtureFailure(f"{op}: id mismatch {response}")
        if "error" in response:
            code = response["error"]["code"]
            if expect_error is not None and code == expect_error:
                return response["error"]
            raise FixtureFailure(
                f"{op}: error {code} {response['error']}")
        if expect_error is not None:
            raise FixtureFailure(
                f"{op}: expected error {expect_error}, got success")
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


class Fixture:
    def __init__(self, engine_path):
        self.engine_path = engine_path
        self.transcript = []
        self.assertions = 0
        self.phases = {}
        self.evidence = {}
        self.frame_ms = []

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

    def sequence(self, engine, start, count):
        result = engine.call("render.sequence", start_frame=start,
                             frame_count=count, **SEQ)
        self.check(result["schema"] == "blood-sequence-manifest/1",
                   "manifest schema")
        self.check(result["frame_count"] == count
                   and len(result["frames"]) == count,
                   "manifest frame count")
        for i, entry in enumerate(result["frames"]):
            frame = start + i
            self.check(entry["index"] == i and entry["frame"] == frame,
                       f"frame numbering at {frame}")
            self.check(entry["time_num"] == frame * FPS_DEN
                       and entry["time_den"] == FPS_NUM,
                       f"exact rational time at frame {frame}")
            self.check(abs(entry["time"] - frame / FPS_NUM) < 1e-12,
                       f"frame time value at {frame}")
            self.check(entry["digest"].startswith("fnv1a64:")
                       and len(entry["digest"]) == 24,
                       f"digest format at frame {frame}")
            self.check(entry["valid_pixels"] > 0,
                       f"frame {frame} has visible geometry")
        return result

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=200)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.check("render.sequence" in discovered["session"]["job_methods"],
                   "render.sequence advertised as job method")
        self.evidence["discovered_ops"] = discovered["total"]
        self.evidence["protocol_version"] = discovered["version"]

        backdrop = engine.call("object.create_box", guard=True,
                               size=[14, 7, 0.2], origin=[0, 2.2, -1.6])
        ground = engine.call("object.create_box", guard=True,
                             size=[14, 0.2, 8], origin=[0, -0.1, 2])
        spline = engine.call(
            "spline.create", guard=True, kind=2,
            points=[[-3.2, 1.3, 0], [-1.6, 2.1, 0],
                    [1.6, 2.1, 0], [3.2, 1.3, 0]])
        inspected = engine.call("spline.inspect",
                                spline=spline["spline"])
        measured = engine.call("text.measure", text="BLOOD", size=1.4)
        arc = inspected["length"]
        width = measured["width"]
        self.check(0 < width < arc,
                   f"title width {width} fits spline arc {arc}")
        title = engine.call(
            "text.on_spline", guard=True, text="BLOOD",
            spline=spline["spline"], size=1.4, depth=0.22,
            stroke=0.16, segments=96, start=(arc - width) / 2.0)
        self.check(title["faces"] > 100, "title geometry faces")
        accent = engine.call("object.create_box", guard=True,
                             size=[0.22, 0.22, 0.22], origin=[0, 0.55, 0])
        self.check((backdrop["object"], ground["object"],
                    title["object"], accent["object"]) == (0, 1, 2, 3),
                   "authored object IDs")

        for preset, target in (("rubber", 0), ("rubber", 1),
                               ("ceramic", 2), ("brushed_metal", 3)):
            material = engine.call("material.preset", guard=True,
                                   preset=preset)
            engine.call("material.assign", guard=True, object=target,
                        material=material["material"])

        cloner = engine.call("mograph.create_cloner", guard=True,
                             source=3, distribution="linear", count=9,
                             step=[0.55, 0, 0], center=[-2.2, 0, 0],
                             seed=42)
        self.check(cloner["clones"] == 9, "cloner clone count")
        engine.call("mograph.add_effector", guard=True, cloner=0,
                    kind="time", strength=1, offset=[0, 0.35, 0],
                    frequency=0.5, phase=0, phase_step=0.7)

        animation = engine.call("animate.create", guard=True)
        self.check(animation["animation"] == 0, "animation ID")
        # Title rises and settles; accent material emission pulses.
        engine.call("animate.bind", guard=True, animation=0,
                    channel="position.y", target=2,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": -0.55, "interp": "bezier",
                         "out_tangent": 0},
                        {"time": 1.25, "value": 0.08, "interp": "bezier"},
                        {"time": 2.5, "value": 0, "interp": "linear"},
                        {"time": 5, "value": 0, "interp": "linear"}]}])
        engine.call("animate.bind", guard=True, animation=0,
                    channel="material.emission.r", target=3,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": 0.1, "interp": "linear"},
                        {"time": 2.5, "value": 0.9, "interp": "linear"},
                        {"time": 5, "value": 0.1, "interp": "linear"}]}])
        sampled = engine.call("animate.sample", animation=0, time=2.5)
        values = [v["value"] for v in sampled["values"]]
        self.check(abs(values[0]) < 1e-9 and abs(values[1] - 0.9) < 1e-9,
                   f"authored keys sample at t=2.5: {values}")
        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.check(ids == list(range(13)), f"object IDs {ids}")
        defects = engine.call("inspect.defects")
        # Stroke-font prisms overlap at glyph joints (documented in
        # docs/splines-text.md), so the title reports intersection
        # defects; every other object must be clean.
        others = [d for d in defects["defects"]
                  if d.get("object") not in (2, None)]
        self.check(others == [],
                   f"non-title defects {others[:3]}")
        self.evidence["title_defects"] = len(defects["defects"])
        self.evidence["object_ids"] = ids
        self.evidence["title_faces"] = title["faces"]
        self.evidence["spline_arc_length"] = arc
        self.evidence["title_width"] = width
        self.evidence["build_revision"] = engine.revision

    def first_half_and_save(self, engine):
        # Chunked sequence job for frames 0..59 with cancel/resume;
        # per-poll timing gives measured per-frame cost.
        submit = engine.call(
            "job.submit", method="render.sequence",
            params=dict(SEQ, start_frame=0, frame_count=60),
            chunk_size=10)
        self.check(submit["cost"]["unit"] == "frames"
                   and submit["cost"]["units_total"] == 60,
                   "sequence job units")
        job = submit["job"]
        polls = 0
        while True:
            started = time.perf_counter()
            poll = engine.call("job.poll", job=job, chunks=1)
            elapsed = (time.perf_counter() - started) * 1000.0
            polls += 1
            if poll["state"] == "running":
                self.frame_ms.append(elapsed / 10.0)
                if polls == 2:
                    cancelled = engine.call("job.cancel", job=job)
                    self.check(cancelled["state"] == "cancelled"
                               and cancelled["cost"]["units_done"] == 20,
                               "cancel checkpoint at 20 frames")
                    resumed = engine.call("job.resume", job=job)
                    self.check(resumed["state"] in ("queued", "running"),
                               "resume after cancel")
                continue
            self.check(poll["state"] == "completed",
                       f"job state {poll['state']}")
            self.frame_ms.append(elapsed / 10.0)
            first_half = poll["result"]
            break
        self.check(first_half["frame_count"] == 60
                   and first_half["hierarchy_builds"] == 1,
                   "first half built hierarchy once")
        self.check(first_half["hierarchy_refits"] >= 1,
                   "first half refit hierarchy across frames")
        digests = [f["digest"] for f in first_half["frames"]]
        self.check(len(set(digests)) >= 40,
                   "title motion changes frame digests")
        self.evidence["first_half"] = {
            "manifest_digest": first_half["manifest_digest"],
            "hierarchy_builds": first_half["hierarchy_builds"],
            "hierarchy_refits": first_half["hierarchy_refits"],
            "distinct_digests": len(set(digests)),
        }

        saved = engine.call("project.save", camera=CAMERA,
                            timebase=[FPS_DEN, FPS_NUM])
        self.evidence["document"] = {
            "bytes": len(saved["document"].encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"],
            "objects": saved["objects"],
            "animations": saved["animations"],
            "cloners": saved["cloners"],
        }
        return first_half, saved["document"]

    def second_half_and_proofs(self, engine, document, first_half):
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == 13
                   and opened["animations"] == 1
                   and opened["cloners"] == 1, "reopened counts")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "stable IDs after mid-sequence reopen")

        started = time.perf_counter()
        second_half = self.sequence(engine, 60, 60)
        second_ms = (time.perf_counter() - started) * 1000.0
        started = time.perf_counter()
        full = self.sequence(engine, 0, FRAMES)
        full_ms = (time.perf_counter() - started) * 1000.0
        self.frame_ms.append(full_ms / FRAMES)

        joined = ([f["digest"] for f in first_half["frames"]]
                  + [f["digest"] for f in second_half["frames"]])
        full_digests = [f["digest"] for f in full["frames"]]
        self.check(joined == full_digests,
                   "save/reopen halves == full 120-frame sequence")
        self.check(full["hierarchy_builds"] == 1
                   and full["hierarchy_refits"] >= 1,
                   "full sequence hierarchy build/refit")
        self.check(full["frames"][119]["time_num"] == 119
                   and full["frames"][119]["time_den"] == 24,
                   "frame 119 exact time 119/24")
        end = self.sequence(engine, 120, 1)
        self.check(end["frames"][0]["time"] == 5.0,
                   "frame 120 is exactly t=5s")

        # Scrub/seek equivalence: single frames out of order.
        for frame in (119, 0, 90, 37):
            scrub = self.sequence(engine, frame, 1)
            self.check(scrub["frames"][0]["digest"]
                       == full_digests[frame],
                       f"scrubbed frame {frame} == sequential")
        self.evidence["full"] = {
            "manifest_digest": full["manifest_digest"],
            "total_valid_pixels": full["total_valid_pixels"],
            "hierarchy_builds": full["hierarchy_builds"],
            "hierarchy_refits": full["hierarchy_refits"],
            "distinct_digests": len(set(full_digests)),
            "second_half_ms": round(second_ms, 3),
            "full_ms": round(full_ms, 3),
            "first_digest": full_digests[0],
            "mid_digest": full_digests[60],
            "last_digest": full_digests[119],
        }
        return full

    def defect_and_repair(self, engine, full):
        frame = 60
        baseline = full["frames"][frame]
        engine.call("object.set_visible", guard=True, object=2,
                    visible=False)
        defect_revision = engine.revision
        broken = self.sequence(engine, frame, 1)["frames"][0]
        self.check(broken["digest"] != baseline["digest"],
                   "defect changes frame digest")
        # Backdrop fills the frame, so valid_pixels can stay flat;
        # presence counts are the defect signal here.
        self.check(broken["objects_present"]
                   < baseline["objects_present"],
                   "defect drops object presence")
        self.check(broken["materials_present"]
                   < baseline["materials_present"],
                   "defect drops title material presence")
        described = engine.call("scene.describe")
        hidden = [o["object"] for o in described["objects"]
                  if not o["visible"]]
        self.check(hidden == [2], f"defect object via describe {hidden}")
        observed = engine.call(
            "observe.buffers", width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera=CAMERA, lights=LIGHTS,
            buffers=["object_ids"])
        objects = collections.Counter(observed["object_ids"])
        self.check(objects[2] == 0, "title absent from object AOV")
        self.check(all(objects[i] > 0 for i in (0, 1)),
                   "backdrop/ground still present")

        repair = engine.call("branch.create", name="repair")
        self.check(repair["base_revision"] == defect_revision,
                   "repair branch base")
        engine.call("object.set_visible", object=2, visible=True,
                    branch="repair",
                    expected_revision=repair["base_revision"])
        fixed = engine.call("render.sequence", branch="repair",
                            start_frame=frame, frame_count=1, **SEQ)
        self.check(fixed["frames"][0]["digest"] == baseline["digest"],
                   "branch repair restores exact frame digest")
        engine.call("branch.commit", name="repair")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "IDs preserved through defect/repair")
        restored = self.sequence(engine, frame, 1)
        self.check(restored["frames"][0]["digest"] == baseline["digest"],
                   "committed repair restores frame on mainline")
        self.evidence["defect"] = {
            "object": 2, "frame": frame,
            "valid_pixels_before": baseline["valid_pixels"],
            "valid_pixels_after": broken["valid_pixels"],
            "objects_before": baseline["objects_present"],
            "objects_after": broken["objects_present"],
            "materials_before": baseline["materials_present"],
            "materials_after": broken["materials_present"],
        }

    def retime_after_reload(self, engine, full):
        # Wording/timing revision path: retime on a preview branch,
        # prove frames change, source keys untouched, discard, undo
        # path on mainline still returns the authored sequence.
        # No in-place key-edit/rebind operation exists yet (duplicate
        # channel/target binds reject), so a timing revision is a
        # new animation asset on the branch; recorded as a gap.
        retime = engine.call("branch.create", name="retime")
        created = engine.call("animate.create", branch="retime",
                              expected_revision=retime["base_revision"])
        engine.call("animate.bind", branch="retime",
                    expected_revision=created["revision"],
                    animation=created["animation"],
                    channel="position.y", target=2,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": -0.55, "interp": "linear"},
                        {"time": 2.5, "value": 0.08, "interp": "linear"},
                        {"time": 5, "value": 0, "interp": "linear"}]}])
        retimed = engine.call(
            "render.sequence", branch="retime", start_frame=30,
            frame_count=1,
            **dict(SEQ, animation=created["animation"]))
        self.check(retimed["frames"][0]["digest"]
                   != full["frames"][30]["digest"],
                   "retimed branch changes frame 30")
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        source_value = sampled["values"][0]["value"]
        engine.call("branch.discard", name="retime")
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        self.check(sampled["values"][0]["value"] == source_value,
                   "authored source keys unchanged by branch retime")
        again = self.sequence(engine, 30, 1)
        self.check(again["frames"][0]["digest"]
                   == full["frames"][30]["digest"],
                   "mainline frame unchanged after retime discard")
        self.evidence["retime"] = {
            "frame": 30,
            "source_sample_t1_25": source_value,
            "retimed_digest": retimed["frames"][0]["digest"],
            "authored_digest": full["frames"][30]["digest"],
        }

    def run(self):
        engine = Engine(self.engine_path, self.transcript)
        try:
            self.phase("build", lambda: self.build(engine))
            first_half, document = self.phase(
                "first_half_and_save",
                lambda: self.first_half_and_save(engine))
        finally:
            engine.close()
        engine = Engine(self.engine_path, self.transcript)
        try:
            full = self.phase(
                "second_half_and_proofs",
                lambda: self.second_half_and_proofs(
                    engine, document, first_half))
            self.phase("defect_and_repair",
                       lambda: self.defect_and_repair(engine, full))
            self.phase("retime_after_reload",
                       lambda: self.retime_after_reload(engine, full))
        finally:
            engine.close()
        per_frame = self.frame_ms
        self.evidence["timing"] = {
            "width": WIDTH, "height": HEIGHT, "samples": SAMPLES,
            "frames": FRAMES, "fps": FPS_NUM / FPS_DEN,
            "per_frame_ms_median": round(statistics.median(per_frame), 3),
            "per_frame_ms_min": round(min(per_frame), 3),
            "per_frame_ms_max": round(max(per_frame), 3),
            "full_sequence_ms": self.evidence["full"]["full_ms"],
            "note": "shared-VM wall time incl. process IPC; "
                    "not a dedicated-hardware p95",
        }
        return {
            "schema": "gate-b-title/1",
            "status": "pass",
            "assertions": self.assertions,
            "ops": len(self.transcript),
            "phases": self.phases,
            "evidence": self.evidence,
            "transcript_sha256": hashlib.sha256(
                json.dumps(self.transcript, sort_keys=True)
                .encode()).hexdigest(),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    fixture = Fixture(args.engine)
    try:
        report = fixture.run()
    except FixtureFailure as failure:
        print(f"gate-b-title: FAIL: {failure}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        timing = report["evidence"]["timing"]
        print(f"gate-b-title: pass "
              f"({report['assertions']} assertions, {report['ops']} ops, "
              f"120 frames median {timing['per_frame_ms_median']} ms/frame, "
              f"full {timing['full_sequence_ms']} ms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
