#!/usr/bin/env python3
"""M29 motion-graphics spot fixture (#172).

External-agent harness driving only discovered generic protocol
operations in two engine processes: a 2-second broadcast spot with a
spline-swept hero ribbon under a twist+bend deformer stack, spline
and grid MoGraph cloners shaped by spring/shader/delay/time
effectors with sphere/noise/linear fields, text on a spline, a
stored physical camera animated on eye/focal/focus channels, and a
25-frame motion-blur + depth-of-field sequence manifest. Process 2
reopens the authored project in a fresh process, injects a hidden
hero defect, detects it via describe + AOVs, repairs it on a preview
branch (racing branch conflicts), and verifies undo/redo, stale
rejection and byte-identical final render/sequence digests.

Timings are shared-hardware measurements, not thresholds.

Usage: python3 tools/motion_graphics.py [--engine ./app]
    [--report r.json] [--document p.json] [--render hero.png]
Exit 0 only if every assertion passes.
"""
import argparse
import base64
import collections
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time

CAMERA = {
    "eye": [-1.2, 1.7, 5.2], "target": [0, 1.35, 0], "up": [0, 1, 0],
    "focal_mm": 35, "sensor_width_mm": 36, "sensor_height_mm": 24,
    "aperture_fstop": 2.8, "focus_distance_m": 5.4, "iso": 100,
    "shutter_angle_deg": 180, "fps": 24, "near": 0.1, "far": 100,
}
SIMPLE_CAMERA = {"projection": "perspective", "eye": [0, 1.7, 5.2],
                 "target": [0, 1.35, 0], "up": [0, 1, 0],
                 "focal_mm": 35, "sensor_width_mm": 36,
                 "near": 0.1, "far": 100}
LIGHTS = [
    {"kind": "area", "position": [3, 4, 3],
     "direction": [-0.5, -0.7, -0.5], "intensity": 2500,
     "half_u": [0.8, 0, 0], "half_v": [0, 0.8, 0]},
    {"kind": "spot", "position": [-3.5, 2.5, 3.5],
     "direction": [0.6, -0.3, -0.6], "intensity": 250,
     "inner_angle": 0.4, "outer_angle": 0.7},
    {"kind": "directional", "direction": [0.3, -0.6, 0.8],
     "intensity": 3},
]
WIDTH, HEIGHT, SEED = 96, 64, 7
ARC = [[-2.6, 0.7, 0], [-1.8, 2.2, 0], [0, 2.7, 0],
       [1.8, 2.2, 0], [2.6, 0.7, 0]]
REQUIRED_OPS = {
    "protocol.discover", "scene.describe", "object.create_box",
    "object.set_visible", "object.inspect", "material.create",
    "material.preset", "material.assign", "spline.create",
    "spline.inspect", "spline.sample", "spline.sweep",
    "text.measure", "text.on_spline", "text.inspect",
    "mograph.create_cloner", "mograph.add_effector",
    "mograph.evaluate", "mograph.inspect", "deform.add",
    "deform.set", "deform.swap", "deform.inspect", "camera.add",
    "camera.list", "camera.describe", "animate.create",
    "animate.bind", "animate.sample", "inspect.defects",
    "render.image", "render.sequence", "observe.buffers",
    "project.save", "project.inspect", "project.open",
    "branch.create", "branch.commit", "branch.discard",
    "scene.undo", "scene.redo",
}
SEQ = dict(frame_count=25, fps_num=24, fps_den=1, animation=0,
           cloners=[0, 1], width=48, height=32, samples=1, seed=SEED,
           camera_id=0, lights=LIGHTS, curve="aces",
           shutter_seconds=1.0 / 48.0, shutter_phase=0.5,
           temporal_samples=4, aperture_samples=2)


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

    def call(self, method, guard=False, expect_error=None, **params):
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
            "error_code": response.get("error", {}).get("code")})
        if expect_error is not None:
            code = response.get("error", {}).get("code")
            if code != expect_error:
                raise FixtureFailure(
                    f"{method}: expected {expect_error}, got {response}")
            return response["error"]
        if "error" in response:
            raise FixtureFailure(f"{method}: {response['error']}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            if "branch" not in params:
                self.revision = result["revision"]
        return result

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
        before = len(self.transcript)
        result = fn()
        self.phases[name] = {
            "ms": round((time.perf_counter() - started) * 1000.0, 3),
            "ops": len(self.transcript) - before}
        return result

    def observe(self, engine, **extra):
        result = engine.call(
            "observe.buffers", width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera_id=0, lights=LIGHTS, time=1.0,
            animation=0, cloners=[0, 1],
            buffers=["object_ids", "material_ids", "axial_depths",
                     "coverage", "visibility"], **extra)
        objects = collections.Counter(result["object_ids"])
        materials = collections.Counter(result["material_ids"])
        self.check(len(result["object_ids"]) == WIDTH * HEIGHT,
                   "object AOV size")
        return result, objects, materials

    def render(self, engine, **extra):
        params = dict(width=WIDTH, height=HEIGHT, samples=2, seed=SEED,
                      camera_id=0, lights=LIGHTS, format="png",
                      curve="aces", time=1.0, animation=0,
                      cloners=[0, 1])
        params.update(extra)
        result = engine.call("render.image", **params)
        data = base64.b64decode(result["image_base64"])
        self.check(len(data) == result["bytes"], "render byte count")
        return result, data

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=256)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]
        self.evidence["protocol_version"] = discovered["version"]

        # Set: backdrop + floor.
        for size, origin in (([12, 6, 0.2], [0, 1.8, -1.8]),
                             ([12, 0.2, 7], [0, -0.1, 1])):
            engine.call("object.create_box", guard=True, size=size,
                        origin=origin)
        # Hero spline arc + swept ribbon (object 2).
        spline = engine.call("spline.create", guard=True, points=ARC,
                             kind=3)
        self.check(spline["spline"] == 0, f"spline id {spline}")
        info = engine.call("spline.inspect", spline=0)
        self.check(info["points"] == 5 and info["length"] > 5.0,
                   f"spline inspect {info}")
        samples = engine.call("spline.sample", spline=0, count=9)
        pts = samples["points"]
        self.check(len(pts) == 9 and pts[4][1] > pts[0][1] + 1.0,
                   "arc samples rise to apex")
        hero = engine.call(
            "spline.sweep", guard=True, spline=0,
            profile=[[-0.09, -0.09], [0.09, -0.09], [0.09, 0.09],
                     [-0.09, 0.09]], segments=96, twist=1.2)
        self.check(hero["object"] == 2, f"hero id {hero}")
        # Title text on a straight spline (object 3).
        line = engine.call("spline.create", guard=True,
                           points=[[-1.9, 0.32, 0.5], [1.9, 0.32, 0.5]],
                           kind=0)
        self.check(line["spline"] == 1, "title spline id")
        measured = engine.call("text.measure", text="PULSE", size=0.34)
        self.check(measured["glyphs"] == 5 and measured["width"] > 0,
                   f"text measure {measured}")
        title = engine.call("text.on_spline", guard=True, text="PULSE",
                            spline=1, size=0.34, depth=0.06,
                            segments=96, start=0.9)
        self.check(title["object"] == 3, f"title id {title}")
        record = engine.call("text.inspect", object=3)
        self.check(record["text"] == "PULSE", f"text record {record}")
        # Clone source cube (object 4), centred as a design element.
        engine.call("object.create_box", guard=True,
                    size=[0.3, 0.3, 0.3], origin=[0, 1.35, 0.3])

        # Materials: set, hero, title, clones, accent override.
        mats = []
        for spec in ({"base": [0.12, 0.14, 0.2], "roughness": 0.95},
                     {"base": [0.9, 0.25, 0.1], "roughness": 0.3,
                      "emission": [0.25, 0.05, 0.0]},
                     {"base": [0.95, 0.9, 0.8], "roughness": 0.5},
                     {"base": [0.1, 0.6, 0.9], "roughness": 0.25},
                     {"base": [1.0, 0.75, 0.1], "roughness": 0.2,
                      "emission": [0.4, 0.25, 0.0]}):
            mats.append(engine.call("material.create", guard=True,
                                    **spec)["material"])
        self.check(mats == [0, 1, 2, 3, 4], f"material ids {mats}")
        for oid, mid in ((0, 0), (1, 0), (2, 1), (3, 2), (4, 3)):
            engine.call("material.assign", guard=True, object=oid,
                        material=mid)

        # Deformer stack on hero: twist + bend, swapped, bypassed.
        engine.call("deform.add", guard=True, object=2, kind="twist",
                    axis=[0, 1, 0], rate=0.6)
        engine.call("deform.add", guard=True, object=2, kind="bend",
                    axis=[0, 0, 1], direction=[1, 0, 0], rate=0.15,
                    field={"origin": [0, 1.5, 0], "axis": [0, 1, 0],
                           "radius": 2.5, "spherical": True})
        stack = engine.call("deform.inspect", object=2)["entries"]
        self.check([e["kind"] for e in stack] == ["twist", "bend"]
                   and stack[1]["has_field"], f"stack {stack}")
        engine.call("deform.swap", guard=True, object=2, a=0, b=1)
        stack = engine.call("deform.inspect", object=2)["entries"]
        self.check([e["kind"] for e in stack] == ["bend", "twist"],
                   "stack reorder")
        engine.call("deform.set", guard=True, object=2, entry=0,
                    enabled=False)
        engine.call("deform.set", guard=True, object=2, entry=0,
                    enabled=True)
        inspected = engine.call("object.inspect", object=2)
        self.evidence["hero"] = {
            "object": 2, "faces": inspected.get("faces"),
            "vertices": inspected.get("vertices"),
            "stack": [e["kind"] for e in stack]}

        # Cloner 0: 13 clones along the arc; spring + shader/noise.
        cloner = engine.call("mograph.create_cloner", guard=True,
                             source=4, distribution="spline", count=13,
                             object=0, seed=42)
        self.check(cloner["cloner"] == 0 and cloner["clones"] == 13,
                   f"spline cloner {cloner}")
        engine.call("mograph.add_effector", guard=True, cloner=0,
                    kind="spring", offset=[0, 0.45, 0],
                    rotation=[0, 0, 0.8], scale=[1.4, 1.4, 1.4],
                    color=[1.0, 0.75, 0.1], stiffness=30, damping=0.3,
                    phase=0.0, phase_step=0.06,
                    field={"kind": "sphere", "center": [0, 1.8, 0],
                           "radius": 3.2, "inner": 0.2,
                           "curve": "smooth"})
        engine.call("mograph.add_effector", guard=True, cloner=0,
                    kind="shader", offset=[0, 0, 0.35],
                    color=[0.9, 0.3, 0.9], material=4,
                    field={"kind": "noise", "seed": 9, "scale": 0.8,
                           "detail": 3, "remap_min": 0.15,
                           "remap_max": 0.9, "gamma": 1.4})
        # Cloner 1: 6x3 grid wall; delay + time effectors.
        grid = engine.call("mograph.create_cloner", guard=True,
                           source=4, distribution="grid",
                           counts=[6, 3, 1], step=[0.75, 0.75, 0],
                           center=[0, 1.5, -1.2], seed=7)
        self.check(grid["cloner"] == 1 and grid["clones"] == 18,
                   f"grid cloner {grid}")
        engine.call("mograph.add_effector", guard=True, cloner=1,
                    kind="delay", offset=[0, 0, 0.8],
                    scale=[1.25, 1.25, 1.25], delay=0.7, phase=0.1,
                    phase_step=0.05,
                    field={"kind": "linear", "center": [-2, 1.5, -1.2],
                           "direction": [1, 0, 0], "radius": 4.5})
        engine.call("mograph.add_effector", guard=True, cloner=1,
                    kind="time", offset=[0, 0.18, 0],
                    rotation=[0.5, 0, 0], frequency=0.75,
                    phase_step=0.55)
        for cid, count in ((0, 13), (1, 18)):
            at0 = engine.call("mograph.inspect", cloner=cid, time=0)
            at1 = engine.call("mograph.inspect", cloner=cid, time=1)
            self.check(at0["clones"] == count
                       and at0["counters"]["effectors"] == 2
                       and at0["counters"]["field_samples"] > 0,
                       f"cloner {cid} counters {at0['counters']}")
            weights = [c["field_weights"] for c in at1["sample"]]
            self.check(all(len(w) == 2 for w in weights),
                       "intermediate field weights recorded")
            flat = [w[0] for w in weights]
            self.check(max(flat) - min(flat) > 0.05,
                       f"field weight variation cloner {cid}: {flat}")
            moved = sum(1 for a, b in zip(at0["sample"],
                                          at1["sample"])
                        if a["origin"] != b["origin"])
            self.check(moved >= count // 2,
                       f"cloner {cid} animates: {moved}/{count} moved")
            self.evidence[f"cloner{cid}"] = {
                "clones": count, "counters": at1["counters"],
                "field_weight_range": [round(min(flat), 4),
                                       round(max(flat), 4)],
                "moved_0_to_1s": moved,
                "instances": [c["instance"] for c in at1["sample"]]}
        accent = [c for c in engine.call(
            "mograph.inspect", cloner=0, time=1)["sample"]
            if c["material"] == 4]
        self.check(len(accent) > 0,
                   "noise-field material override reaches clones")

        # Stored camera + animated eye/focal/focus, hero, emission.
        camera = engine.call("camera.add", guard=True, camera=CAMERA)
        self.check(camera["camera_id"] == 0, f"camera {camera}")
        optics = engine.call("camera.describe", camera=CAMERA)
        self.check(abs(optics["equivalent_focal_mm"] - 35) < 1e-9,
                   "35mm equivalent focal")
        engine.call("animate.create", guard=True)
        binds = [
            ("camera.eye.x", 0, [(-1.2, 0), (1.2, 2)]),
            ("camera.focal_mm", 0, [(35, 0), (50, 2)]),
            ("camera.focus_distance_m", 0, [(5.4, 0), (4.6, 2)]),
            ("rotation.y", 2, [(-0.25, 0), (0.25, 2)]),
            ("material.emission.r", 1, [(0.25, 0), (0.9, 1),
                                        (0.25, 2)]),
        ]
        for channel, target, keys in binds:
            engine.call("animate.bind", guard=True, animation=0,
                        channel=channel, target=target,
                        layers=[{"weight": 1, "mode": "override",
                                 "keys": [{"time": t, "value": v,
                                           "interp": "linear"}
                                          for v, t in keys]}])
        mid = engine.call("animate.sample", animation=0, time=1)
        values = [v["value"] for v in mid["values"]]
        self.check(len(values) == 5
                   and abs(values[0]) < 1e-9
                   and abs(values[1] - 42.5) < 1e-9
                   and abs(values[4] - 0.9) < 1e-9,
                   f"mid-spot samples {values}")

        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.evidence["object_ids"] = ids
        self.evidence["object_count"] = len(ids)
        defects = engine.call("inspect.defects")
        self.evidence["defect_count"] = len(defects["defects"])
        self.evidence["defects_clean"] = defects["clean"]

        observed, objects, materials = self.observe(engine)
        for oid in (0, 1, 2, 3, 4):
            self.check(objects[oid] > 0, f"object {oid} visible")
        clone_pixels = sum(objects[i] for i in ids if i > 4)
        self.check(clone_pixels > 200,
                   f"clone instances own AOV pixels: {clone_pixels}")
        self.check(materials[4] > 0, "accent material in AOV")
        hero_fraction = objects[2] / float(WIDTH * HEIGHT)
        self.check(0.005 < hero_fraction < 0.6,
                   f"hero framing {hero_fraction}")
        rendered, png = self.render(engine)
        self.check(png[:8] == b"\x89PNG\r\n\x1a\n", "PNG magic")
        self.check(all(c > 0 for c in rendered["mean_rgb"]),
                   "mean RGB positive")
        render_ms = []
        for _ in range(3):
            started = time.perf_counter()
            _r, again = self.render(engine)
            render_ms.append((time.perf_counter() - started) * 1000)
            self.check(again == png, "repeat render byte-identical")

        # Motion-blur + DoF sequence, scrub equivalence.
        started = time.perf_counter()
        sequence = engine.call("render.sequence", start_frame=0, **SEQ)
        sequence_ms = (time.perf_counter() - started) * 1000
        self.check(sequence["schema"] == "blood-sequence-manifest/1",
                   "manifest schema")
        frames = sequence["frames"]
        digests = [f["digest"] for f in frames]
        self.check(len(digests) == 25 and len(set(digests)) == 25,
                   "25 distinct temporal digests")
        self.check(all(f.get("motion_valid_pixels", 0) > 0
                       and f.get("max_motion_px", 0) > 0
                       for f in frames[1:-1]),
                   "motion statistics on interior frames")
        scrub = engine.call("render.sequence", start_frame=12,
                            **{**SEQ, "frame_count": 1})
        self.check(scrub["frames"][0]["digest"] == digests[12],
                   "scrubbed temporal frame == sequential")
        still = engine.call("render.sequence", start_frame=12,
                            **{**SEQ, "frame_count": 1,
                               "shutter_seconds": 0,
                               "temporal_samples": 1,
                               "aperture_samples": 1})
        self.check(still["frames"][0]["digest"] != digests[12],
                   "motion blur/DoF changes the frame")
        self.evidence["baseline"] = {
            "valid_pixels": observed["valid_pixels"],
            "hero_fraction": round(hero_fraction, 4),
            "clone_pixels": clone_pixels,
            "mean_rgb": rendered["mean_rgb"],
            "png_bytes": len(png),
            "png_sha256": hashlib.sha256(png).hexdigest(),
            "sequence_digests": digests,
            "motion_px_max": max(f["max_motion_px"] for f in frames),
            "motion_px_mean_mid": frames[12].get("mean_motion_px"),
        }
        self.evidence["profiling"] = {
            "render_ms_median_of_3": round(
                statistics.median(render_ms), 3),
            "sequence_25f_temporal_ms": round(sequence_ms, 3),
            "sequence_ms_per_frame": round(sequence_ms / 25.0, 3),
            "note": "shared VM, includes IPC; not dedicated p95"}
        return objects, materials, png, digests

    def save(self, engine):
        saved = engine.call("project.save", camera=SIMPLE_CAMERA,
                            timebase=[1, 24])
        document = saved["document"]
        inspected = engine.call("project.inspect", data=document)
        self.check(inspected["digest"] == saved["digest"],
                   "document digest agreement")
        self.check(saved["objects"] == self.evidence["object_count"]
                   and saved["animations"] == 1, "saved counts")
        self.evidence["document"] = {
            "bytes": len(document.encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"]}
        return document

    def reopen_and_repair(self, engine, document, baseline_objects,
                          baseline_materials, baseline_png,
                          baseline_digests):
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == self.evidence["object_count"]
                   and opened["animations"] == 1, "reopened counts")
        self.check(engine.call("camera.list")["active_camera_id"] == 0,
                   "camera survives reopen")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"], "stable IDs")
        stack = engine.call("deform.inspect", object=2)["entries"]
        self.check([e["kind"] for e in stack] == ["bend", "twist"],
                   "deformer stack survives reopen")
        for cid, count in ((0, 13), (1, 18)):
            info = engine.call("mograph.inspect", cloner=cid, time=1)
            self.check(info["clones"] == count
                       and info["counters"]["effectors"] == 2,
                       f"cloner {cid} survives reopen")
        self.check(engine.call("text.inspect", object=3)["text"]
                   == "PULSE", "title survives reopen")
        _o, objects, materials = self.observe(engine)
        self.check(objects == baseline_objects
                   and materials == baseline_materials,
                   "AOV identity identical after reopen")
        _r, png = self.render(engine)
        self.check(png == baseline_png, "render identical after reopen")
        seq = engine.call("render.sequence", start_frame=10,
                          **{**SEQ, "frame_count": 5})
        self.check([f["digest"] for f in seq["frames"]]
                   == baseline_digests[10:15],
                   "temporal digests identical after reopen")

        # Defect: hero ribbon hidden.
        engine.call("object.set_visible", guard=True, object=2,
                    visible=False)
        defect_revision = engine.revision
        hidden = [o["object"] for o in
                  engine.call("scene.describe")["objects"]
                  if not o["visible"]]
        self.check(hidden == [2], f"defect via describe {hidden}")
        _o, defect_objects, _m = self.observe(engine)
        self.check(defect_objects[2] == 0, "defect via AOV")
        for oid in (0, 1, 3, 4):
            self.check(defect_objects[oid] > 0,
                       f"unrelated object {oid} present")
        self.evidence["defect"] = {
            "object": 2, "revision": defect_revision,
            "hero_pixels_before": baseline_objects[2],
            "hero_pixels_after": defect_objects[2]}

        repair = engine.call("branch.create", name="repair")
        racer = engine.call("branch.create", name="racer")
        engine.call("object.set_visible", branch="repair",
                    expected_revision=repair["base_revision"],
                    object=2, visible=True)
        _o, preview, _m = self.observe(engine, branch="repair")
        self.check(preview == baseline_objects,
                   "branch preview AOVs match baseline")
        engine.call("object.set_visible", branch="racer",
                    expected_revision=racer["base_revision"],
                    object=0, visible=False)
        engine.call("branch.commit", name="repair")
        engine.call("branch.commit", name="racer", expect_error=-32006)
        engine.call("branch.discard", name="racer")
        described = engine.call("scene.describe")
        self.check(all(o["visible"] for o in described["objects"])
                   and [o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "repair committed, IDs preserved")
        engine.call("scene.undo", guard=True)
        hidden = [o["object"] for o in
                  engine.call("scene.describe")["objects"]
                  if not o["visible"]]
        self.check(hidden == [2], "undo restores defect")
        engine.call("scene.redo", guard=True)
        engine.call("object.set_visible",
                    expected_revision=defect_revision, object=2,
                    visible=False, expect_error=-32001)
        _o, final_objects, final_materials = self.observe(engine)
        self.check(final_objects == baseline_objects
                   and final_materials == baseline_materials,
                   "final AOVs identical")
        _r, png = self.render(engine)
        self.check(png == baseline_png, "final render byte-identical")
        seq = engine.call("render.sequence", start_frame=12,
                          **{**SEQ, "frame_count": 1})
        self.check(seq["frames"][0]["digest"] == baseline_digests[12],
                   "final temporal frame identical")
        self.evidence["final"] = {
            "revision": engine.revision,
            "png_sha256": hashlib.sha256(png).hexdigest()}
        return png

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
                "reopen_defect_repair",
                lambda: self.reopen_and_repair(second, document,
                                               *baseline))
        finally:
            self.phase("exit_process_2", second.close)
        op_ms = [t["ms"] for t in self.transcript]
        self.evidence["profiling"]["ops_total"] = len(op_ms)
        self.evidence["profiling"]["op_ms_median"] = round(
            statistics.median(op_ms), 3)
        self.evidence["profiling"]["op_ms_max"] = round(max(op_ms), 3)
        return document, png

    def report(self, status, error=None):
        return {
            "schema": "motion-graphics/1",
            "status": status,
            "error": error,
            "brief": {
                "domain": "motion-graphics spot",
                "fixture": "2s spot: spline-swept hero ribbon with "
                           "twist+bend stack, 13 spline clones "
                           "(spring/sphere + shader/noise) and 18 "
                           "grid clones (delay/linear + time), "
                           "text on spline, stored 35mm f/2.8 "
                           "camera animated on eye/focal/focus, "
                           "25-frame motion-blur + DoF sequence",
                "timebase": [1, 24], "seed": SEED,
                "render": {"width": WIDTH, "height": HEIGHT,
                           "curve": "aces"},
                "defect": "hero object 2 hidden after reopen"},
            "assertions": self.assertions,
            "ops_total": len(self.transcript),
            "phases": self.phases,
            "evidence": self.evidence,
            "assessment": {
                "passed": [
                    "build via discovered generic ops only",
                    "spline sweep hero + deformer stack reorder/"
                    "bypass, surviving authored reopen",
                    "spline + grid cloners, four effector kinds, "
                    "sphere/noise/linear fields with recorded "
                    "intermediate weights and material override",
                    "text on spline with authored record",
                    "camera eye/focal/focus animation channels",
                    "25-frame temporal sequence: distinct digests, "
                    "motion statistics, scrub == sequential, "
                    "blur/DoF changes frame",
                    "authored save + fresh-process reopen, stable "
                    "IDs, identical AOVs/render/digests",
                    "defect detected via describe + AOVs, repaired "
                    "on preview branch preserving unrelated IDs; "
                    "race conflicts; undo/redo; stale rejection"],
                "gaps": [
                    "stroke-font title (no production typeface in "
                    "fixture; filled-font path proven by title v2)",
                    "no independent/human visual quality review or "
                    "reference matching (#197) yet",
                    "clone source cube is also a visible design "
                    "element; no hidden-source/multi-object cloner",
                    "temporal sequence at preview resolution; "
                    "full-res temporal cost and dedicated-hardware "
                    "p95 open (#169)",
                    "no audio, compositing passes beyond AOV "
                    "manifest, or delivery-asset verification "
                    "in a separate consumer (#170)"]},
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
    except Exception as exc:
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
