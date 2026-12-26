#!/usr/bin/env python3
"""M29 domain fixture 1: product visualization (#172).

External-agent style harness driving only discovered generic protocol
operations (JSON-RPC over stdio) in two engine processes:

  process 1  discover; build a studio product scene (cyclorama floor/
             wall, pedestal, hero bottle body/neck/cap/label/accent
             stripe, two props) with preset + custom materials, a
             stored physical camera asset and 3-point studio lights;
             turntable rotation animation + 25-frame sequence manifest
             with scrub equivalence; render (ACES PNG), observe AOVs
             (material separation), HDR + EXR export, GI still; save
             the authored project; exit.
  process 2  fresh-process reopen (stable object/material/camera IDs,
             byte-identical render/AOVs), inject a defect (label
             hidden), detect it from describe + object/material AOVs,
             repair on a preview branch while a racing branch
             conflicts, commit, undo/redo, stale-write rejection,
             final render + HDR byte-identical to baseline.

Timings are shared-hardware measurements recorded in the report, not
pass/fail thresholds; deterministic counters/digests are asserted.

Usage:
  python3 tools/product_viz.py [--engine ./app] [--report r.json]
      [--document project.json] [--render hero.png] [--hdr hero.hdr]
Exit code 0 only if every assertion passes.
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

PHYSICAL_CAMERA = {
    "eye": [1.9, 1.75, 3.1], "target": [0, 1.05, 0], "up": [0, 1, 0],
    "focal_mm": 50, "sensor_width_mm": 36, "sensor_height_mm": 24,
    "aperture_fstop": 4, "focus_distance_m": 3.7, "iso": 100,
    "shutter_angle_deg": 180, "fps": 24, "near": 0.1, "far": 100,
}
SIMPLE_CAMERA = {"projection": "perspective", "eye": [1.9, 1.75, 3.1],
                 "target": [0, 1.05, 0], "up": [0, 1, 0],
                 "focal_mm": 50, "sensor_width_mm": 36,
                 "near": 0.1, "far": 100}
# 3-point studio: area key, spot fill, directional rim.
LIGHTS = [
    {"kind": "area", "position": [3, 4, 3], "direction": [-0.5, -0.7, -0.5],
     "intensity": 2500, "half_u": [0.8, 0, 0], "half_v": [0, 0.8, 0]},
    {"kind": "spot", "position": [-3.5, 2.5, 3.5],
     "direction": [0.6, -0.3, -0.6], "intensity": 250,
     "inner_angle": 0.4, "outer_angle": 0.7},
    {"kind": "directional", "direction": [0.3, -0.6, 0.8],
     "intensity": 3},
]
WIDTH, HEIGHT, SAMPLES, SEED = 96, 72, 2, 11
# (size, origin, parent or None, material spec)
OBJECTS = [
    ([7, 0.2, 7], [0, -0.1, 0], None, ("custom", {"base": [0.75, 0.72, 0.68], "roughness": 0.9})),
    ([7, 4, 0.2], [0, 2, -1.6], None,
     ("custom", {"base": [0.55, 0.6, 0.7], "roughness": 0.95})),
    ([1.6, 0.5, 1.6], [0, 0.25, 0], None, ("preset", "wood")),
    ([0.7, 1.1, 0.45], [0, 1.05, 0], None,
     ("custom", {"base": [0.02, 0.25, 0.3], "roughness": 0.12,
                 "metallic": 0.1})),
    ([0.24, 0.2, 0.24], [0, 0.65, 0], 3, ("preset", "glass")),
    ([0.34, 0.22, 0.34], [0, 0.85, 0], 3, ("preset", "brushed_metal")),
    ([0.5, 0.6, 0.02], [0, -0.05, 0.235], 3,
     ("custom", {"base": [0.9, 0.85, 0.7], "roughness": 0.6})),
    ([0.5, 0.06, 0.02], [0, 0.38, 0.235], 3, ("preset", "emissive_panel")),
    ([0.5, 0.4, 0.5], [-1.4, 0.2, 0.2], None, ("preset", "ceramic")),
    ([0.3, 0.3, 0.3], [0.55, 0.65, 0.45], None, ("preset", "matte_plastic")),
]
HERO, LABEL = 3, 6
# Turntable: rotation.y -0.5 @0s, +0.5 @2.5s, -0.5 @5s, linear.
SAMPLES_EXPECTED = [(5.0, -0.5), (0.0, -0.5), (2.5, 0.5),
                    (1.25, 0.0), (3.75, 0.0)]
REQUIRED_OPS = {
    "protocol.discover", "scene.describe", "object.create_box",
    "object.inspect", "object.set_visible", "material.preset",
    "material.create", "material.assign", "material.inspect",
    "camera.add", "camera.list", "camera.describe", "camera.guides",
    "animate.create", "animate.bind", "animate.sample",
    "inspect.defects", "render.image", "render.sequence",
    "observe.buffers", "project.save", "project.inspect",
    "project.open", "branch.create", "branch.commit",
    "branch.discard", "scene.undo", "scene.redo",
}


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
            seed=SEED, camera_id=0, lights=LIGHTS,
            buffers=["object_ids", "material_ids", "axial_depths",
                     "coverage", "visibility"], **extra)
        objects = collections.Counter(result["object_ids"])
        materials = collections.Counter(result["material_ids"])
        self.check(len(result["object_ids"]) == WIDTH * HEIGHT,
                   "object AOV size")
        self.check(all((oid >= 0) == (depth > 0) for oid, depth in
                       zip(result["object_ids"],
                           result["axial_depths"])),
                   "axial depth / object ID agreement")
        return result, objects, materials

    def render(self, engine, fmt="png", **extra):
        params = dict(width=WIDTH, height=HEIGHT, samples=SAMPLES,
                      seed=SEED, camera_id=0, lights=LIGHTS,
                      format=fmt, curve="aces")
        params.update(extra)
        result = engine.call("render.image", **params)
        data = base64.b64decode(result["image_base64"])
        self.check(len(data) == result["bytes"], f"{fmt} byte count")
        return result, data

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=256)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]
        self.evidence["protocol_version"] = discovered["version"]

        for index, (size, origin, parent, _mat) in enumerate(OBJECTS):
            params = {"size": size, "origin": origin}
            if parent is not None:
                params["parent"] = parent
            created = engine.call("object.create_box", guard=True, **params)
            self.check(created["object"] == index,
                       f"object id {index}: {created}")
        for index, (_s, _o, _p, (kind, spec)) in enumerate(OBJECTS):
            if kind == "preset":
                material = engine.call("material.preset", guard=True,
                                       preset=spec)
            else:
                material = engine.call("material.create", guard=True, **spec)
            self.check(material["material"] == index,
                       f"material id {index}: {material}")
            engine.call("material.assign", guard=True, object=index,
                        material=index)
        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.check(ids == list(range(len(OBJECTS))), f"object IDs {ids}")
        self.evidence["object_ids"] = ids

        camera = engine.call("camera.add", guard=True,
                             camera=PHYSICAL_CAMERA)
        self.check(camera["camera_id"] == 0, f"camera id {camera}")
        listed = engine.call("camera.list")
        self.check(listed["active_camera_id"] == 0
                   and len(listed["cameras"]) == 1, "camera list")
        optics = engine.call("camera.describe", camera=PHYSICAL_CAMERA)
        self.check(abs(optics["equivalent_focal_mm"] - 50) < 1e-9,
                   "50mm equivalent focal")
        self.check(0 < optics["dof_near_m"] < 3.7 < optics["dof_far_m"],
                   "focus plane inside DoF range")
        guides = engine.call("camera.guides", width=WIDTH, height=HEIGHT)
        self.check("thirds" in json.dumps(guides) or guides,
                   "framing guides returned")
        self.evidence["camera"] = {
            "id": 0, "focal_mm": 50,
            "fov_horizontal_rad": optics["fov_horizontal_rad"],
            "dof_near_m": optics["dof_near_m"],
            "dof_far_m": optics["dof_far_m"],
        }

        animation = engine.call("animate.create", guard=True)
        engine.call("animate.bind", guard=True,
                    animation=animation["animation"],
                    channel="rotation.y", target=HERO,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": -0.5, "interp": "linear"},
                        {"time": 2.5, "value": 0.5, "interp": "linear"},
                        {"time": 5, "value": -0.5, "interp": "linear"}]}])
        for when, expected in SAMPLES_EXPECTED:
            sampled = engine.call("animate.sample", animation=0, time=when)
            value = sampled["values"][0]["value"]
            self.check(abs(value - expected) < 1e-9,
                       f"sample t={when}: {value} != {expected}")
        defects = engine.call("inspect.defects")
        self.check(defects["clean"] and defects["defects"] == [],
                   f"baseline defects {defects['defects'][:3]}")

        # Material separation: every authored material must own pixels.
        observed, objects, materials = self.observe(engine)
        for index in range(len(OBJECTS)):
            self.check(objects[index] > 0, f"object {index} visible")
            self.check(materials[index] > 0,
                       f"material {index} separated in AOV")
        hero_fraction = objects[HERO] / float(WIDTH * HEIGHT)
        self.check(0.02 < hero_fraction < 0.6,
                   f"hero framing fraction {hero_fraction}")
        self.check(objects[LABEL] > 20, "label legible area in AOV")
        depths = {}
        for oid, depth in zip(observed["object_ids"],
                              observed["axial_depths"]):
            if oid >= 0:
                depths.setdefault(oid, []).append(depth)
        mean_depth = {k: sum(v) / len(v) for k, v in depths.items()}
        self.check(mean_depth[5] < mean_depth[1],
                   "cap nearer than back wall")
        self.check(mean_depth[HERO] < mean_depth[1],
                   "hero nearer than back wall")

        rendered, png = self.render(engine)
        self.check(png[:8] == b"\x89PNG\r\n\x1a\n", "PNG magic")
        self.check(all(c > 0 for c in rendered["mean_rgb"]),
                   "render mean RGB positive")
        # Render timing: 3 repeats, identical bytes, median recorded.
        render_ms = []
        for _ in range(3):
            started = time.perf_counter()
            _r, again = self.render(engine)
            render_ms.append((time.perf_counter() - started) * 1000.0)
            self.check(again == png, "repeat render byte-identical")
        hdr_result, hdr = self.render(engine, fmt="hdr")
        self.check(hdr[:2] == b"#?", "Radiance HDR magic")
        _e, exr = self.render(engine, fmt="exr")
        self.check(exr[:4] == b"\x76\x2f\x31\x01", "OpenEXR magic")
        # GI still (physical-camera GI rejects by design; simple camera).
        gi = engine.call("render.image", width=64, height=48, samples=1,
                         seed=SEED, camera=SIMPLE_CAMERA, lights=LIGHTS,
                         format="png", curve="aces",
                         gi_bounces=2, gi_samples=4)
        self.check(all(c > 0 for c in gi["mean_rgb"]), "GI mean positive")

        # Turntable sequence: 25 frames @24fps, scrub equivalence.
        seq_params = dict(frame_count=25, fps_num=24, fps_den=1,
                          animation=0, width=48, height=36, samples=1,
                          seed=SEED, camera_id=0, lights=LIGHTS)
        started = time.perf_counter()
        sequence = engine.call("render.sequence", start_frame=0,
                               **seq_params)
        sequence_ms = (time.perf_counter() - started) * 1000.0
        self.check(sequence["schema"] == "blood-sequence-manifest/1",
                   "manifest schema")
        digests = [f["digest"] for f in sequence["frames"]]
        self.check(len(digests) == 25 and len(set(digests)) == 25,
                   "25 distinct turntable digests")
        scrub = engine.call("render.sequence", start_frame=12,
                            **{**seq_params, "frame_count": 1})
        self.check(scrub["frames"][0]["digest"] == digests[12],
                   "scrubbed frame 12 == sequential digest")

        self.evidence["baseline"] = {
            "valid_pixels": observed["valid_pixels"],
            "coverage": rendered["coverage"],
            "mean_rgb": rendered["mean_rgb"],
            "hero_fraction": round(hero_fraction, 4),
            "object_pixels": {str(k): objects[k] for k in sorted(objects)},
            "material_pixels": {str(k): materials[k]
                                for k in sorted(materials)},
            "png_bytes": len(png),
            "png_sha256": hashlib.sha256(png).hexdigest(),
            "hdr_bytes": len(hdr),
            "hdr_sha256": hashlib.sha256(hdr).hexdigest(),
            "exr_bytes": len(exr),
            "gi_mean_rgb": gi["mean_rgb"],
            "sequence_digests": digests,
        }
        self.evidence["profiling"] = {
            "render_ms_median_of_3": round(statistics.median(render_ms), 3),
            "render_ms_all": [round(m, 3) for m in render_ms],
            "sequence_25f_ms": round(sequence_ms, 3),
            "sequence_ms_per_frame": round(sequence_ms / 25.0, 3),
            "note": "shared VM, includes IPC; not dedicated p95",
        }
        return objects, materials, png, hdr

    def save(self, engine):
        saved = engine.call("project.save", camera=SIMPLE_CAMERA,
                            timebase=[1, 24])
        document = saved["document"]
        inspected = engine.call("project.inspect", data=document)
        self.check(inspected["digest"] == saved["digest"],
                   "document digest inspect/save agreement")
        self.check(saved["objects"] == len(OBJECTS)
                   and saved["materials"] == len(OBJECTS)
                   and saved["animations"] == 1, "saved record counts")
        self.evidence["document"] = {
            "bytes": len(document.encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"],
        }
        return document

    def reopen_and_repair(self, engine, document, baseline_objects,
                          baseline_materials, baseline_png, baseline_hdr):
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == len(OBJECTS)
                   and opened["animations"] == 1, "reopened counts")
        listed = engine.call("camera.list")
        self.check(listed["active_camera_id"] == 0
                   and len(listed["cameras"]) == 1,
                   "camera asset survives reopen with stable ID")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "stable IDs after fresh-process reopen")
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        self.check(abs(sampled["values"][0]["value"]) < 1e-9,
                   "turntable animation survives reopen")
        _o, objects, materials = self.observe(engine)
        self.check(objects == baseline_objects
                   and materials == baseline_materials,
                   "AOV identity identical after reopen")
        _r, png = self.render(engine)
        self.check(png == baseline_png, "render identical after reopen")

        # Defect: the label disappears.
        engine.call("object.set_visible", guard=True, object=LABEL,
                    visible=False)
        defect_revision = engine.revision
        described = engine.call("scene.describe")
        hidden = [o["object"] for o in described["objects"]
                  if not o["visible"]]
        self.check(hidden == [LABEL], f"defect via describe {hidden}")
        _o, defect_objects, defect_materials = self.observe(engine)
        self.check(defect_objects[LABEL] == 0
                   and defect_materials[LABEL] == 0,
                   "defect via AOVs: label/material absent")
        for oid in range(len(OBJECTS)):
            if oid != LABEL:
                self.check(defect_objects[oid] > 0,
                           f"unrelated object {oid} still present")
        self.check(engine.call("inspect.defects")["clean"],
                   "geometry clean; defect is visibility")
        self.evidence["defect"] = {
            "object": LABEL, "revision": defect_revision,
            "label_pixels_before": baseline_objects[LABEL],
            "label_pixels_after": defect_objects[LABEL],
        }

        repair = engine.call("branch.create", name="repair")
        racer = engine.call("branch.create", name="racer")
        fixed = engine.call("object.set_visible", branch="repair",
                            expected_revision=repair["base_revision"],
                            object=LABEL, visible=True)
        _o, preview_objects, _m = self.observe(engine, branch="repair")
        self.check(preview_objects == baseline_objects,
                   "branch preview AOVs match baseline")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]
                    if not o["visible"]] == [LABEL],
                   "mainline still defective during preview")
        engine.call("object.set_visible", branch="racer",
                    expected_revision=racer["base_revision"], object=0,
                    visible=False)
        engine.call("branch.commit", name="repair")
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

        before_undo = engine.revision
        engine.call("scene.undo", guard=True)
        self.check(engine.revision > before_undo, "undo monotonic")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]
                    if not o["visible"]] == [LABEL],
                   "undo restores defect")
        engine.call("scene.redo", guard=True)
        described = engine.call("scene.describe")
        self.check(all(o["visible"] for o in described["objects"]),
                   "redo restores repair")
        engine.call("object.set_visible",
                    expected_revision=defect_revision, object=LABEL,
                    visible=False, expect_error=-32001)
        described = engine.call("scene.describe")
        self.check(all(o["visible"] for o in described["objects"]),
                   "stale write left scene untouched")

        _o, final_objects, final_materials = self.observe(engine)
        self.check(final_objects == baseline_objects
                   and final_materials == baseline_materials,
                   "final AOVs identical to baseline")
        _r, png = self.render(engine)
        self.check(png == baseline_png,
                   "final render byte-identical to baseline")
        _h, hdr = self.render(engine, fmt="hdr")
        self.check(hdr == baseline_hdr,
                   "final HDR byte-identical to baseline")
        self.evidence["final"] = {
            "revision": engine.revision,
            "png_sha256": hashlib.sha256(png).hexdigest(),
            "hdr_sha256": hashlib.sha256(hdr).hexdigest(),
        }
        return png, hdr

    def run(self):
        first = Engine(self.engine_path, self.transcript)
        try:
            baseline = self.phase("build", lambda: self.build(first))
            document = self.phase("save", lambda: self.save(first))
        finally:
            self.phase("exit_process_1", first.close)
        second = Engine(self.engine_path, self.transcript)
        try:
            png, hdr = self.phase(
                "reopen_defect_repair",
                lambda: self.reopen_and_repair(second, document, *baseline))
        finally:
            self.phase("exit_process_2", second.close)
        op_ms = [t["ms"] for t in self.transcript]
        self.evidence["profiling"]["ops_total"] = len(op_ms)
        self.evidence["profiling"]["op_ms_median"] = round(
            statistics.median(op_ms), 3)
        self.evidence["profiling"]["op_ms_max"] = round(max(op_ms), 3)
        return document, png, hdr

    def report(self, status, error=None):
        return {
            "schema": "product-viz/1",
            "status": status,
            "error": error,
            "brief": {
                "domain": "product visualization",
                "fixture": "studio perfume bottle: cyclorama, pedestal, "
                           "hero body/neck/cap/label/accent, two props, "
                           "preset+custom materials, stored 50mm f/4 "
                           "physical camera, area/spot/directional "
                           "3-point lights, rotation.y turntable "
                           "-0.5..0.5 rad over 5s, 25-frame sequence",
                "timebase": [1, 24], "seed": SEED,
                "render": {"width": WIDTH, "height": HEIGHT,
                           "samples": SAMPLES, "curve": "aces"},
                "defect": "label object 6 hidden after reopen",
            },
            "assertions": self.assertions,
            "ops_total": len(self.transcript),
            "phases": self.phases,
            "evidence": self.evidence,
            "assessment": {
                "passed": [
                    "build via discovered generic ops only",
                    "material separation: all 10 materials own AOV pixels",
                    "stored physical camera asset, stable ID after reopen",
                    "turntable sequence 25 distinct digests, scrub == sequential",
                    "ACES PNG + Radiance HDR + OpenEXR export, GI still",
                    "authored save + fresh-process reopen, stable IDs",
                    "defect detected via describe + AOVs, repaired on "
                    "preview branch preserving unrelated IDs",
                    "two-branch commit race conflicts; undo/redo; "
                    "stale-write rejection",
                    "final PNG and HDR byte-identical to baseline",
                ],
                "gaps": [
                    "fixture does not yet exercise M15 layered "
                    "closures (clearcoat/transmission/subsurface): "
                    "body gloss and glass neck are preset/custom "
                    "approximations, liquid-through-glass unproven",
                    "box-primitive product only: no lathe/sweep bottle "
                    "silhouette or rounded bevels in this fixture",
                    "no independent/human visual quality review or "
                    "reference-matching (#197) yet",
                    "GI still uses simple camera (physical-camera GI "
                    "rejects by design); no denoising",
                    "timings are shared-VM measurements, not "
                    "dedicated-hardware p95 budgets (#169)",
                    "no delivery-asset verification in a separate "
                    "consumer via #170 yet",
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
    parser.add_argument("--hdr")
    parser.add_argument("--transcript")
    args = parser.parse_args(argv)
    fixture = Fixture(args.engine)
    document = png = hdr = None
    try:
        document, png, hdr = fixture.run()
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
    if args.hdr and hdr is not None:
        with open(args.hdr, "wb") as fh:
            fh.write(hdr)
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
