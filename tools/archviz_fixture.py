#!/usr/bin/env python3
"""M29 archviz interior/exterior domain fixture (#172).

External-agent harness: generic discovered protocol ops only, two engine
processes. Builds a small house (Boolean door/window openings in the
front wall, furniture, linked-instance chairs/fence, materials, sun +
sky environment + interior lights, stored physical cameras), renders
interior/exterior GI + AOVs + HDR, saves the authored project, reopens
in a fresh process, injects a defect (sofa hidden), detects it via
describe + object/material AOVs, repairs on a preview branch preserving
unrelated IDs, and verifies final AOVs/render match baseline.

Usage: python3 tools/archviz_fixture.py [--engine ./app]
    [--report archviz-report.json] [--document project.json]
    [--render exterior.png] [--hdr exterior.hdr]
Exit 0 only if every assertion passes. Timings are shared-hardware
measurements, not thresholds.
"""
import argparse
import base64
import collections
import hashlib
import json
import os
import subprocess
import sys
import time

W, H, SEED = 96, 64, 11
EXT_CAM = {"projection": "perspective", "eye": [11, 6, 13],
           "target": [0, 1.2, 0], "up": [0, 1, 0], "focal_mm": 35,
           "sensor_width_mm": 36, "near": 0.1, "far": 200}
INT_CAM = {"projection": "perspective", "eye": [-4.2, 2.3, 3.4],
           "target": [1.5, 0.9, -1.5], "up": [0, 1, 0], "focal_mm": 24,
           "sensor_width_mm": 36, "near": 0.05, "far": 100}
SUN = {"kind": "directional", "direction": [-0.45, -1, -0.35],
       "intensity": 3.5, "color": [1.0, 0.95, 0.88]}
EXT_LIGHTS = [SUN]
INT_LIGHTS = [SUN,
              {"kind": "point", "position": [0, 2.7, 0], "intensity": 14,
               "color": [1.0, 0.9, 0.78]},
              {"kind": "area", "position": [3.2, 2.6, -2.5],
               "direction": [0, -1, 0], "intensity": 6,
               "half_u": [0.8, 0, 0], "half_v": [0, 0, 0.4]}]
REQUIRED_OPS = {
    "protocol.discover", "scene.describe", "object.create_box",
    "object.inspect", "object.set_visible", "boolean.create",
    "material.create", "material.preset", "material.assign",
    "mograph.create_cloner", "camera.add", "camera.list",
    "camera.set_active", "query.raycast", "inspect.defects",
    "render.image", "observe.buffers", "project.save",
    "project.inspect", "project.open", "branch.create", "branch.list",
    "branch.commit", "branch.discard", "scene.undo", "scene.redo",
}


class FixtureFailure(AssertionError):
    pass


class Engine:
    def __init__(self, path, transcript):
        self.proc = subprocess.Popen([path, "serve"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.transcript = transcript

    def call(self, method, guard=False, expect_error=None, **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.next_id, "method": method,
             "params": params}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise FixtureFailure(f"{method}: engine closed stdout")
        response = json.loads(line)
        self.transcript.append({
            "method": method,
            "ms": round((time.perf_counter() - started) * 1000.0, 3),
            "ok": "result" in response})
        if expect_error is not None:
            code = response.get("error", {}).get("code")
            if code != expect_error:
                raise FixtureFailure(
                    f"{method}: expected error {expect_error}, got {response}")
            return response["error"]
        if "error" in response:
            raise FixtureFailure(f"{method}: {response['error']}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result \
                and "branch" not in params:
            self.revision = result["revision"]
        return result

    def close(self):
        result = self.call("server.shutdown")
        code = self.proc.wait(timeout=30)
        if code != 0 or not result.get("shutdown"):
            raise FixtureFailure(f"shutdown: code={code} {result}")


class Fixture:
    def __init__(self, engine_path):
        self.engine_path = engine_path
        self.transcript = []
        self.assertions = 0
        self.phases = {}
        self.evidence = {}
        self.ids = {}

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

    def box(self, e, name, size, origin, material=None, parent=None):
        params = {"size": size, "origin": origin}
        if parent is not None:
            params["parent"] = parent
        oid = e.call("object.create_box", guard=True, **params)["object"]
        self.ids[name] = oid
        if material is not None:
            e.call("material.assign", guard=True, object=oid,
                   material=material)
        return oid

    def build(self, e):
        discovered = e.call("protocol.discover", limit=256)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]

        def mat(**kw):
            return e.call("material.create", guard=True, **kw)["material"]

        def preset(name):
            return e.call("material.preset", guard=True,
                          preset=name)["material"]

        grass = mat(base=[0.16, 0.35, 0.12], roughness=0.95)
        plaster = mat(base=[0.88, 0.84, 0.76], roughness=0.9)
        brick = mat(base=[0.55, 0.28, 0.2], roughness=0.85)
        roof_m = mat(base=[0.25, 0.23, 0.24], roughness=0.8)
        wood = preset("wood")
        fabric = preset("fabric")
        glass = preset("glass")
        ceramic = preset("ceramic")
        emissive = preset("emissive_panel")
        metal = preset("brushed_metal")
        leaf = mat(base=[0.12, 0.4, 0.16], roughness=0.9)
        trunk = mat(base=[0.32, 0.22, 0.14], roughness=0.95)
        path_m = mat(base=[0.6, 0.58, 0.55], roughness=0.9)

        # Exterior ground + path, floor slab.
        self.box(e, "ground", [34, 0.2, 34], [0, -0.1, 0], grass)
        self.box(e, "path", [1.4, 0.06, 7], [-3, 0.03, 7.5], path_m)
        self.box(e, "slab", [10, 0.2, 8], [0, 0.1, 0], wood)
        # Walls (slab top y=0.2, wall height 3 -> centre 1.7).
        self.box(e, "back_wall", [10, 3, 0.2], [0, 1.7, -4], plaster)
        self.box(e, "left_wall", [0.2, 3, 8], [-5, 1.7, 0], brick)
        self.box(e, "right_wall", [0.2, 3, 8], [5, 1.7, 0], brick)
        # Front wall with Boolean door + window openings.
        wall = self.box(e, "front_wall_src", [10, 3, 0.2], [0, 1.7, 4])
        door_cut = self.box(e, "door_cutter", [1.1, 2.2, 0.6],
                            [-3, 1.3, 4])
        cut1 = e.call("boolean.create", guard=True, a=wall, b=door_cut,
                      mode="difference")
        self.check(cut1["faces"] > 12, "door cut adds faces")
        win_cut = self.box(e, "window_cutter", [2.6, 1.5, 0.6],
                           [2, 1.95, 4])
        cut2 = e.call("boolean.create", guard=True, a=cut1["object"],
                      b=win_cut, mode="difference")
        front = cut2["object"]
        self.ids["front_wall"] = front
        self.check(cut2["faces"] > cut1["faces"], "window cut adds faces")
        for src in (wall, door_cut, cut1["object"], win_cut):
            e.call("object.set_visible", guard=True, object=src,
                   visible=False)
        e.call("material.assign", guard=True, object=front,
               material=plaster)
        # Window glass pane + door leaf (open, offset beside doorway).
        self.box(e, "window_glass", [2.6, 1.5, 0.04], [2, 1.95, 4], glass)
        self.box(e, "door_leaf", [1.05, 2.15, 0.06], [-2.35, 1.28, 4.35],
                 wood)
        # Roof slab + beams.
        self.box(e, "roof", [11, 0.2, 9], [0, 3.3, 0], roof_m)
        for i, x in enumerate((-4, -2, 0, 2, 4)):
            self.box(e, f"beam{i}", [0.18, 0.24, 8.4], [x, 3.08, 0], wood)

        # Openings verified by raycast: through door/window vs solid wall.
        through_door = e.call("query.raycast", origin=[-3, 1.3, 10],
                              direction=[0, 0, -1])
        self.check(through_door["hit"]["object"] != front,
                   "ray through doorway misses front wall")
        through_win = e.call("query.raycast", origin=[2, 1.95, 10],
                             direction=[0, 0, -1])
        self.check(through_win["hit"]["object"] == self.ids["window_glass"],
                   "ray through window hits glass pane first")
        solid = e.call("query.raycast", origin=[-0.5, 1.7, 10],
                       direction=[0, 0, -1])
        self.check(solid["hit"]["object"] == front, "ray at solid wall hits it")
        self.evidence["openings"] = {
            "door_ray_object": through_door["hit"]["object"],
            "window_ray_object": through_win["hit"]["object"],
            "solid_ray_object": solid["hit"]["object"],
            "front_wall_faces": cut2["faces"]}

        # Interior furniture.
        self.box(e, "rug", [3.4, 0.03, 2.4], [-1.5, 0.22, -0.5], fabric)
        sofa = self.box(e, "sofa_base", [2.4, 0.45, 1.0],
                        [-1.5, 0.45, -1.6], fabric)
        self.box(e, "sofa_back", [2.4, 0.7, 0.25], [-1.5, 0.95, -2.0],
                 fabric, parent=sofa)
        self.box(e, "sofa_arm_l", [0.25, 0.35, 1.0], [-2.6, 0.8, -1.6],
                 fabric, parent=sofa)
        self.box(e, "sofa_arm_r", [0.25, 0.35, 1.0], [-0.4, 0.8, -1.6],
                 fabric, parent=sofa)
        self.box(e, "coffee_table", [1.2, 0.08, 0.6], [-1.5, 0.55, -0.4],
                 wood)
        self.box(e, "tv_stand", [2.2, 0.5, 0.45], [-1.5, 0.45, 1.6], wood)
        self.box(e, "tv", [1.9, 1.05, 0.06], [-1.5, 1.35, 1.6], emissive)
        self.box(e, "bookshelf", [0.35, 2.2, 2.4], [-4.7, 1.3, -1], wood)
        for i in range(3):
            self.box(e, f"shelf{i}", [0.3, 0.05, 2.2],
                     [-4.45, 0.7 + 0.6 * i, -1], ceramic)
        self.box(e, "counter", [3.2, 0.9, 0.7], [3.2, 0.65, -3.4], ceramic)
        self.box(e, "dining_table", [1.8, 0.08, 1.0], [2.6, 0.95, 0.8],
                 wood)
        chair = self.box(e, "chair", [0.45, 0.9, 0.45], [0, 0.65, 0],
                         fabric)
        cloner = e.call("mograph.create_cloner", guard=True, source=chair,
                        distribution="grid", counts=[2, 1, 2],
                        step=[1.4, 0, 1.5], center=[1.9, 0, 0.05])
        self.check(cloner["clones"] == 4, "chair clone count")
        e.call("object.set_visible", guard=True, object=chair,
               visible=False)
        for i, x in enumerate((-1.5, 2.6)):
            self.box(e, f"pendant{i}", [0.35, 0.12, 0.35], [x, 2.75, -0.4],
                     emissive)
        # Exterior: fence posts (linked instances) + trees.
        post = self.box(e, "fence_post", [0.12, 1.1, 0.12], [0, 0.55, 0],
                        wood)
        fence = e.call("mograph.create_cloner", guard=True, source=post,
                       distribution="linear", count=9, step=[1.5, 0, 0],
                       center=[-6, 0, 9])
        self.check(fence["clones"] == 9, "fence clone count")
        e.call("object.set_visible", guard=True, object=post,
               visible=False)
        for i, (x, z, s) in enumerate(((-8, 6, 1.0), (8, 5, 1.3),
                                       (7.5, -6, 0.9))):
            self.box(e, f"trunk{i}", [0.3 * s, 1.8 * s, 0.3 * s],
                     [x, 0.9 * s, z], trunk)
            self.box(e, f"canopy{i}", [2.2 * s, 2.0 * s, 2.2 * s],
                     [x, (1.8 + 1.0) * s, z], leaf)
        self.box(e, "planter", [2.4, 0.5, 0.6], [2, 0.25, 4.8], metal)

        # Stored physical cameras (interior wide, exterior standard).
        int_cam = e.call("camera.add", guard=True, camera={
            "eye": INT_CAM["eye"], "target": INT_CAM["target"],
            "focal_mm": 24, "aperture_fstop": 5.6, "iso": 1600,
            "focus_distance_m": 5})
        ext_cam = e.call("camera.add", guard=True, camera={
            "eye": EXT_CAM["eye"], "target": EXT_CAM["target"],
            "focal_mm": 35, "aperture_fstop": 8, "iso": 6400,
            "focus_distance_m": 16})
        listed = e.call("camera.list")
        self.check(len(listed["cameras"]) == 2, "two stored cameras")
        self.ids["int_camera"] = int_cam["camera_id"]
        self.ids["ext_camera"] = ext_cam["camera_id"]
        self.evidence["cameras"] = listed

        described = e.call("scene.describe")
        self.evidence["object_ids"] = [o["object"]
                                       for o in described["objects"]]
        self.evidence["live_objects"] = described["live_object_count"]
        defects = e.call("inspect.defects")
        self.check(defects["clean"],
                   f"baseline defects {defects['defects'][:3]}")
        return described

    def observe(self, e, camera, lights, branch=None):
        params = dict(width=W, height=H, samples=1, seed=SEED,
                      camera=camera, lights=lights, environment=True,
                      gi_bounces=3, gi_samples=8,
                      buffers=["object_ids", "material_ids",
                               "axial_depths", "coverage", "rgb",
                               "diffuse", "specular", "emission",
                               "indirect", "variance"])
        if branch:
            params["branch"] = branch
        r = e.call("observe.buffers", **params)
        self.check(len(r["object_ids"]) == W * H, "object AOV size")
        # GI component partition: diffuse+specular+emission == rgb.
        worst = 0.0
        for i in range(0, W * H, 7):
            for c in range(3):
                s = (r["diffuse"][i][c] + r["specular"][i][c]
                     + r["emission"][i][c])
                worst = max(worst, abs(s - r["rgb"][i][c]))
        self.check(worst < 1e-6, f"GI partition worst {worst}")
        objects = collections.Counter(r["object_ids"])
        materials = collections.Counter(r["material_ids"])
        return r, objects, materials, worst

    def evidence_renders(self, e):
        ext_obs, ext_obj, ext_mat, ext_worst = self.observe(
            e, EXT_CAM, EXT_LIGHTS)
        self.check(ext_obj[self.ids["front_wall"]] > 0,
                   "front wall visible exterior")
        self.check(ext_obj[self.ids["roof"]] > 0, "roof visible exterior")
        self.check(ext_obj[self.ids["ground"]] > 0, "ground visible")
        int_obs, int_obj, int_mat, int_worst = self.observe(
            e, INT_CAM, INT_LIGHTS)
        self.check(int_obj[self.ids["sofa_base"]] > 0,
                   "sofa visible interior")
        self.check(int_obj[self.ids["back_wall"]] > 0,
                   "back wall visible interior")
        # GI interior vs direct-only: indirect light must lift the room.
        direct = e.call("observe.buffers", width=W, height=H, samples=1,
                        seed=SEED, camera=INT_CAM, lights=INT_LIGHTS,
                        environment=True, buffers=["rgb"])
        gi_mean = sum(sum(px) for px in int_obs["rgb"]) / (W * H * 3)
        direct_mean = sum(sum(px) for px in direct["rgb"]) / (W * H * 3)
        self.check(gi_mean > direct_mean,
                   f"GI lifts interior {gi_mean} vs {direct_mean}")
        # Physical-camera stills (GI does not combine with physical
        # cameras yet; recorded as a gap).
        stills = {}
        for name, cam_id in (("interior", self.ids["int_camera"]),
                             ("exterior", self.ids["ext_camera"])):
            r = e.call("render.image", width=W, height=H, samples=2,
                       seed=SEED, camera_id=cam_id,
                       lights=INT_LIGHTS if name == "interior"
                       else EXT_LIGHTS, environment=True, format="png")
            png = base64.b64decode(r["image_base64"])
            self.check(png[:8] == b"\x89PNG\r\n\x1a\n", f"{name} PNG magic")
            stills[name] = {"bytes": len(png),
                            "sha256": hashlib.sha256(png).hexdigest(),
                            "coverage": r["coverage"],
                            "mean_rgb": r["mean_rgb"]}
        # HDR (Radiance RGBE, linear) + EXR exports of the GI exterior.
        hdr = e.call("render.image", width=W, height=H, samples=1,
                     seed=SEED, camera=EXT_CAM, lights=EXT_LIGHTS,
                     environment=True, gi_bounces=3, gi_samples=8,
                     format="hdr", curve="aces")
        hdr_bytes = base64.b64decode(hdr["image_base64"])
        self.check(hdr_bytes.startswith(b"#?"),
                   f"HDR magic {hdr_bytes[:16]!r}")
        exr = e.call("render.image", width=W, height=H, samples=1,
                     seed=SEED, camera=INT_CAM, lights=INT_LIGHTS,
                     environment=True, gi_bounces=3, gi_samples=8,
                     format="exr", curve="aces")
        exr_bytes = base64.b64decode(exr["image_base64"])
        self.check(exr_bytes[:4] == b"\x76\x2f\x31\x01", "EXR magic")
        self.evidence["renders"] = {
            "exterior_gi": {"valid_pixels": ext_obs["valid_pixels"],
                            "coverage": ext_obs["coverage"],
                            "partition_worst": ext_worst,
                            "object_pixels": {str(k): ext_obj[k]
                                              for k in sorted(ext_obj)}},
            "interior_gi": {"valid_pixels": int_obs["valid_pixels"],
                            "coverage": int_obs["coverage"],
                            "partition_worst": int_worst,
                            "mean_rgb_gi": gi_mean,
                            "mean_rgb_direct": direct_mean,
                            "object_pixels": {str(k): int_obj[k]
                                              for k in sorted(int_obj)}},
            "physical_stills": stills,
            "hdr": {"bytes": len(hdr_bytes),
                    "sha256": hashlib.sha256(hdr_bytes).hexdigest()},
            "exr": {"bytes": len(exr_bytes),
                    "sha256": hashlib.sha256(exr_bytes).hexdigest()},
        }
        return int_obj, int_mat, hdr_bytes

    def save(self, e):
        saved = e.call("project.save", camera=EXT_CAM, timebase=[1, 24])
        inspected = e.call("project.inspect", data=saved["document"])
        self.check(inspected["digest"] == saved["digest"],
                   "document digest agreement")
        self.evidence["document"] = {
            "bytes": len(saved["document"].encode()),
            "digest": saved["digest"], "project_id": saved["project_id"],
            "objects": saved["objects"], "materials": saved["materials"],
            "cloners": saved["cloners"]}
        return saved["document"]

    def reopen_and_repair(self, e, document, base_obj, base_mat):
        opened = e.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == self.evidence["document"]["objects"],
                   "reopened object count")
        described = e.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "stable IDs after fresh-process reopen")
        listed = e.call("camera.list")
        self.check(len(listed["cameras"]) == 2,
                   "physical cameras survive reopen")
        _, obj, mat, _ = self.observe(e, INT_CAM, INT_LIGHTS)
        self.check(obj == base_obj and mat == base_mat,
                   "interior AOV identity identical after reopen")

        sofa = self.ids["sofa_base"]
        e.call("object.set_visible", guard=True, object=sofa, visible=False)
        defect_revision = e.revision
        hidden = [o["object"] for o in e.call("scene.describe")["objects"]
                  if not o["visible"]]
        self.check(sofa in hidden, "defect detection via describe")
        _, d_obj, d_mat, _ = self.observe(e, INT_CAM, INT_LIGHTS)
        self.check(d_obj[sofa] == 0, "defect detection via AOV: sofa gone")
        self.check(d_obj[self.ids["back_wall"]] > 0,
                   "unrelated back wall still present")
        self.check(e.call("inspect.defects")["clean"],
                   "geometry clean; defect is visibility")
        self.evidence["defect"] = {
            "object": sofa, "revision": defect_revision,
            "sofa_pixels_before": base_obj[sofa],
            "sofa_pixels_after": d_obj[sofa]}

        repair = e.call("branch.create", name="repair")
        racer = e.call("branch.create", name="racer")
        e.call("object.set_visible", branch="repair",
               expected_revision=repair["base_revision"], object=sofa,
               visible=True)
        _, preview_obj, _, _ = self.observe(e, INT_CAM, INT_LIGHTS,
                                            branch="repair")
        self.check(preview_obj == base_obj,
                   "branch preview AOVs match baseline")
        e.call("object.set_visible", branch="racer",
               expected_revision=racer["base_revision"],
               object=self.ids["roof"], visible=False)
        e.call("branch.commit", name="repair")
        e.call("branch.commit", name="racer", expect_error=-32006)
        e.call("branch.discard", name="racer")
        described = e.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "unrelated IDs preserved through repair")
        e.call("scene.undo", guard=True)
        hidden = [o["object"] for o in e.call("scene.describe")["objects"]
                  if not o["visible"]]
        self.check(sofa in hidden, "undo restores defect")
        e.call("scene.redo", guard=True)
        e.call("object.set_visible", expected_revision=defect_revision,
               object=sofa, visible=False, expect_error=-32001)
        _, final_obj, final_mat, _ = self.observe(e, INT_CAM, INT_LIGHTS)
        self.check(final_obj == base_obj and final_mat == base_mat,
                   "final AOVs identical to baseline")
        self.evidence["repair"] = {"commit_revision": e.revision,
                                   "race_error": -32006,
                                   "stale_error": -32001}

    def run(self):
        first = Engine(self.engine_path, self.transcript)
        try:
            self.phase("build", lambda: self.build(first))
            baseline = self.phase("renders",
                                  lambda: self.evidence_renders(first))
            document = self.phase("save", lambda: self.save(first))
        finally:
            self.phase("exit_process_1", first.close)
        second = Engine(self.engine_path, self.transcript)
        try:
            self.phase("reopen_repair", lambda: self.reopen_and_repair(
                second, document, baseline[0], baseline[1]))
        finally:
            self.phase("exit_process_2", second.close)
        return document, baseline[2]

    def report(self, status, error=None):
        return {
            "schema": "archviz-fixture/1", "status": status,
            "error": error,
            "brief": {"domain": "archviz interior/exterior",
                      "fixture": "house, Boolean door/window openings, "
                                 "furniture + linked-instance chairs/"
                                 "fence, sun+sky+interior lights, "
                                 "stored physical cameras, GI interior/"
                                 "exterior, HDR/EXR export",
                      "render": {"width": W, "height": H, "seed": SEED,
                                 "gi_bounces": 3, "gi_samples": 8},
                      "defect": "sofa hidden after reopen"},
            "assertions": self.assertions,
            "ops_total": len(self.transcript),
            "phases": self.phases, "ids": self.ids,
            "evidence": self.evidence,
            "gaps": [
                "GI does not combine with physical cameras yet; GI "
                "evidence uses the simple camera at the same pose, "
                "physical-camera stills are direct-light only",
                "no sun/sky model op: directional sun + gradient "
                "environment flag only, no time-of-day/geo sky",
                "no IES/photometric lights, no light portals; "
                "interior GI convergence at 16 paths is evidence, "
                "not a noise-free production render",
                "box-primitive architecture only in this fixture: no "
                "pitched roof, stairs, railings, vegetation cards",
                "no independent/human visual review; timings are "
                "shared-hardware measurements, not p95 budgets",
                "glass pane is a transmissive preset box; no thin-"
                "glass caustics or portal sampling through openings",
            ]}


def main(argv=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default=os.environ.get(
        "BLOOD_ENGINE", os.path.join(root, "app")))
    parser.add_argument("--report")
    parser.add_argument("--document")
    parser.add_argument("--hdr")
    args = parser.parse_args(argv)
    fixture = Fixture(args.engine)
    document = hdr = None
    try:
        document, hdr = fixture.run()
        report, code = fixture.report("pass"), 0
    except Exception as exc:
        report, code = fixture.report("fail", error=str(exc)), 1
    if args.document and document is not None:
        with open(args.document, "w") as fh:
            fh.write(document)
    if args.hdr and hdr is not None:
        with open(args.hdr, "wb") as fh:
            fh.write(hdr)
    text = json.dumps(report, indent=2) + "\n"
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
