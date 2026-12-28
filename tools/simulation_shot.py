#!/usr/bin/env python3
"""M29 simulation shot domain fixture (#172).

External-agent harness: generic discovered protocol ops only, two
engine processes. One combined shot on a pyro crash stage: a CCD
projectile crate topples a rigid crate stack (M08), a pinned garment
banner drapes against a moving mesh collider (M22), a seeded spark
burst bounces on a plane collider and renders as materialized
instances (M21), and a combusting smoke/fire volume rises around a
solid obstacle (M23). All four systems step in lockstep chunks to
t=1s with diagnostics; particle/smoke cache+seek determinism, a
36-frame sequence manifest (one-shot == scrubbed == chunked job with
cancel/resume), volume rendering, authored save, fresh-process
reopen with bit-identical continuation to t=1.5s (physics worlds
persist in blood-project/1), and a defect/repair branch preserving
unrelated IDs.

Usage: python3 tools/simulation_shot.py [--engine ./app]
    [--report simulation-shot-report.json] [--document project.json]
    [--render hero.png]
Exit 0 only if every assertion passes. Timings are shared-hardware
measurements, not thresholds.
"""
import argparse
import base64
import collections
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

W, H, SEED = 96, 64, 5
CAM = {"projection": "perspective", "eye": [7.5, 4.2, 9.5],
       "target": [-0.3, 1.4, 0], "up": [0, 1, 0], "focal_mm": 35,
       "sensor_width_mm": 36, "near": 0.1, "far": 100}
LIGHTS = [{"kind": "directional", "direction": [-0.4, -1, -0.3],
           "intensity": 3.0, "color": [1.0, 0.95, 0.88]},
          {"kind": "point", "position": [2, 3, 3], "intensity": 20,
           "color": [1.0, 0.8, 0.6]}]
SEQ = dict(frame_count=36, fps_num=24, fps_den=1, width=64, height=48,
           samples=1, seed=SEED, camera=CAM, lights=LIGHTS,
           environment=True, particles=[0], smoke=[0], volumes=True)
REQUIRED_OPS = {
    "protocol.discover", "scene.describe", "object.create_box",
    "object.set_visible", "material.create", "material.preset",
    "material.assign", "physics.create_world", "physics.add_body",
    "physics.step", "physics.inspect", "garment.create",
    "garment.add_mesh_collider", "garment.step", "garment.inspect",
    "sim.create_particles", "sim.add_collider",
    "sim.particle_materialize", "sim.step", "sim.inspect",
    "sim.particle_cache", "sim.particle_seek", "fluid.create_smoke",
    "fluid.add_solid", "fluid.step", "fluid.inspect", "fluid.cache",
    "fluid.seek", "camera.add", "camera.list", "inspect.defects",
    "render.image", "observe.buffers", "render.sequence",
    "job.submit", "job.poll", "job.cancel", "job.resume",
    # project.save_file/inspect_file/open_file are transport-layer
    # ops (serve), not in protocol.discover; the document exceeds
    # the 1 MiB protocol line, so the shot travels by file.
    "branch.create", "branch.commit", "branch.discard",
    "scene.undo", "scene.redo",
}
CRATES = [(-2.85, 0.4), (-2.0, 0.4), (-1.15, 0.4),
          (-2.42, 1.2), (-1.58, 1.2), (-2.0, 2.0)]


class FixtureFailure(AssertionError):
    pass


class Engine:
    def __init__(self, path, transcript):
        self.proc = subprocess.Popen([path, "serve"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.transcript = transcript

    def call(self, op, guard=False, expect_error=None, **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.next_id, "method": op,
             "params": params}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise FixtureFailure(f"{op}: engine closed stdout")
        response = json.loads(line)
        self.transcript.append({
            "method": op,
            "ms": round((time.perf_counter() - started) * 1000.0, 3),
            "ok": "result" in response})
        if expect_error is not None:
            code = response.get("error", {}).get("code")
            if code != expect_error:
                raise FixtureFailure(
                    f"{op}: expected error {expect_error}, got {response}")
            return response["error"]
        if "error" in response:
            raise FixtureFailure(f"{op}: {response['error']}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result \
                and "branch" not in params:
            # Read-only results (inspect_file) report revision 0;
            # live revisions are monotonic, so never rewind.
            self.revision = max(self.revision, result["revision"])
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
        self.tmp = tempfile.mkdtemp(prefix="blood-sim-shot-")
        self.document_path = os.path.join(self.tmp, "project.json")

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

    def box(self, e, name, size, origin, material=None):
        oid = e.call("object.create_box", guard=True, size=size,
                     origin=origin)["object"]
        self.ids[name] = oid
        if material is not None:
            e.call("material.assign", guard=True, object=oid,
                   material=material)
        return oid

    def build(self, e):
        discovered = e.call("protocol.discover", limit=512)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]

        def mat(**kw):
            return e.call("material.create", guard=True, **kw)["material"]

        def preset(name):
            return e.call("material.preset", guard=True,
                          preset=name)["material"]

        concrete = mat(base=[0.45, 0.45, 0.47], roughness=0.95)
        backdrop = mat(base=[0.2, 0.22, 0.28], roughness=0.9)
        wood = preset("wood")
        metal = preset("brushed_metal")
        fabric = preset("fabric")
        emissive = preset("emissive_panel")

        # Stage: floor slab + backdrop wall (visual), physics plane.
        self.box(e, "floor", [14, 0.2, 10], [0, -0.1, 0], concrete)
        self.box(e, "backdrop", [14, 5, 0.2], [0, 2.5, -3], backdrop)
        self.box(e, "burner", [1.2, 0.3, 1.2], [2.0, 0.15, 0], metal)
        crates = []
        for i, (x, y) in enumerate(CRATES):
            crates.append(self.box(e, f"crate{i}", [0.8, 0.8, 0.8],
                                   [x, y, 0], wood))
        projectile = self.box(e, "projectile", [0.7, 0.7, 0.7],
                              [-6, 1.4, 0], metal)

        world = e.call("physics.create_world", guard=True,
                       dt=1 / 240, substeps=4)
        self.check(world["world"] == 0, "physics world id")
        e.call("physics.add_body", guard=True, world=0, shape="plane",
               dynamic=False, friction=0.6)
        for crate in crates:
            e.call("physics.add_body", guard=True, world=0, object=crate,
                   shape="box", half_extents=[0.4, 0.4, 0.4], mass=2,
                   restitution=0.1, friction=0.6)
        e.call("physics.add_body", guard=True, world=0,
               object=projectile, shape="box",
               half_extents=[0.35, 0.35, 0.35], mass=6,
               restitution=0.2, friction=0.4, velocity=[6.5, 1.2, 0],
               ccd=True)

        # Garment banner pinned along its top edge, moving mesh
        # collider sweeping into it from behind.
        garment = e.call("garment.create", guard=True, cols=13, rows=9,
                         origin=[0.6, 3.6, -2.2], u=[0.16, 0, 0],
                         v=[0, -0.16, 0], pin_edge=0, damping=0.02)
        self.ids["banner"] = garment["object"]
        self.check(garment["particles"] == 117, "banner particle count")
        e.call("material.assign", guard=True, object=garment["object"],
               material=fabric)
        e.call("garment.add_mesh_collider", guard=True, garment=0,
               center=[1.56, 2.2, -2.45], half_extents=[1.0, 0.8, 0.15],
               velocity=[0, 0, 0.25], friction=0.4)

        # Spark burst at the impact point + steady rate, plane bounce,
        # materialized as emissive instances (source hidden).
        source = self.box(e, "spark_source", [1, 1, 1], [0, -5, 0],
                          emissive)
        e.call("sim.create_particles", guard=True, origin=[-2, 1.0, 0.6],
               direction=[0.3, 1, 0.4], speed=4.5, spread=0.45, rate=90,
               lifetime_min=0.7, lifetime_max=1.5, seed=7,
               burst_count=160, radius_start=0.045, radius_end=0.015,
               color_start=[1, 0.75, 0.25], color_end=[0.9, 0.2, 0.05],
               trail_length=4)
        e.call("sim.add_collider", guard=True, kind="particles", id=0,
               shape="plane")
        e.call("sim.particle_materialize", guard=True, id=0,
               source=source)
        e.call("object.set_visible", guard=True, object=source,
               visible=False)

        # Combusting smoke/fire over the burner, solid sphere obstacle.
        e.call("fluid.create_smoke", guard=True, nx=16, ny=24, nz=16,
               origin=[0.4, 0, -1.6], cell=0.2, vorticity=2.0,
               dissipation=0.05, cooling=0.1, burn_rate=1.5,
               heat_release=2.0, smoke_yield=0.6,
               source={"center": [2.0, 0.35, 0], "radius": 0.45,
                       "density_rate": 2.5, "temperature_rate": 3.0,
                       "fuel_rate": 1.2, "velocity": [0, 1.2, 0]},
               absorption=2.5, scatter=1.2, emission_strength=1.5)
        e.call("fluid.add_solid", guard=True, kind="smoke", id=0,
               shape="sphere", center=[2.0, 1.5, 0], radius=0.55)

        cam = e.call("camera.add", guard=True, camera={
            "eye": CAM["eye"], "target": CAM["target"], "focal_mm": 35,
            "aperture_fstop": 5.6, "iso": 3200, "focus_distance_m": 12})
        self.ids["camera"] = cam["camera_id"]
        self.check(len(e.call("camera.list")["cameras"]) == 1,
                   "stored physical camera")

        described = e.call("scene.describe")
        self.evidence["object_ids"] = [o["object"]
                                       for o in described["objects"]]
        self.evidence["live_objects"] = described["live_object_count"]
        # The open banner sheet is the only defect source (boundary
        # edges); every solid in the shot is defect-clean.
        defects = e.call("inspect.defects")
        bad = {d["object"] for d in defects["defects"]}
        self.check(bad == {self.ids["banner"]},
                   f"only banner boundary defects, got {bad}")
        self.check(all(d["kind"] == "boundary_edge"
                       for d in defects["defects"]),
                   "banner defects are boundary edges only")
        self.evidence["banner_boundary_defects"] = len(defects["defects"])

    def diagnostics(self, e):
        physics = e.call("physics.inspect", world=0)
        garment = e.call("garment.inspect", garment=0)
        particles = e.call("sim.inspect", kind="particles", id=0)
        smoke = e.call("fluid.inspect", kind="smoke", id=0)
        return physics, garment, particles, smoke

    def step_chunk(self, e):
        e.call("physics.step", guard=True, world=0, steps=60)
        e.call("garment.step", guard=True, garment=0, steps=15,
               bake=True)
        e.call("sim.step", guard=True, kind="particles", id=0, steps=15)
        e.call("fluid.step", guard=True, kind="smoke", id=0, steps=15)

    def simulate(self, e):
        timeline = []
        baked = {}
        for chunk in range(4):
            self.step_chunk(e)
            if chunk == 1:  # t=0.5 cache bake for both seekable systems
                baked["particles"] = e.call(
                    "sim.particle_cache", guard=True, id=0,
                    action="bake")["digest"]
                baked["smoke"] = e.call(
                    "fluid.cache", guard=True, kind="smoke", id=0,
                    action="bake")["digest"]
            physics, garment, particles, smoke = self.diagnostics(e)
            bodies = {b["object"]: b for b in physics["sample"]
                      if b["object"] is not None}
            timeline.append({
                "time": physics["time"],
                "projectile": bodies[self.ids["projectile"]]["position"],
                "top_crate": bodies[self.ids["crate5"]]["position"],
                "awake": physics.get("awake"),
                "contacts": physics.get("contacts"),
                "garment": {k: garment[k] for k in
                            ("time", "tears", "max_stretch",
                             "max_penetration")},
                "particles_alive": particles["diagnostic"],
                "smoke": {k: smoke[k] for k in
                          ("tick", "total_density", "max_temperature",
                           "burned_fuel", "divergence", "digest")},
                "smoke_com_y": smoke["center_of_mass"][1],
            })
        self.evidence["timeline"] = timeline
        final = timeline[-1]
        self.check(abs(final["time"] - 1.0) < 1e-9, "shot reaches t=1s")
        # Projectile travelled and the stack was disturbed.
        self.check(final["projectile"][0] > -3.5,
                   f"projectile travelled {final['projectile']}")
        top = final["top_crate"]
        moved = ((top[0] + 2.0) ** 2 + (top[1] - 2.0) ** 2) ** 0.5
        self.check(moved > 0.05, f"top crate disturbed by {moved}")
        self.check(final["garment"]["tears"] == 0, "banner intact")
        self.check(final["garment"]["max_stretch"] < 0.05,
                   "banner stretch bounded")
        self.check(final["garment"]["max_penetration"] < 0.05,
                   "banner penetration bounded")
        self.check(final["particles_alive"] > 50, "sparks alive at t=1")
        self.check(final["smoke"]["total_density"] > 0.01,
                   "smoke mass present")
        self.check(final["smoke"]["burned_fuel"] > 0,
                   "combustion burned fuel")
        self.check(final["smoke_com_y"] > timeline[0]["smoke_com_y"],
                   "smoke centre of mass rises")
        self.check(abs(final["smoke"]["divergence"]) < 0.05,
                   f"smoke divergence {final['smoke']['divergence']}")

        # Cache/seek determinism: back to the baked t=0.5 digests,
        # forward to t=1.0 digests, both exact.
        at_one_particles = e.call("sim.particle_cache", guard=True, id=0,
                                  action="bake")["digest"]
        at_one_smoke = final["smoke"]["digest"]
        seek_p = e.call("sim.particle_seek", guard=True, id=0, time=0.5)
        self.check(seek_p["digest"] == baked["particles"],
                   "particle seek to baked digest")
        seek_s = e.call("fluid.seek", guard=True, kind="smoke", id=0,
                        time=0.5)
        self.check(seek_s["digest"] == baked["smoke"],
                   "smoke seek to baked digest")
        back_p = e.call("sim.particle_seek", guard=True, id=0, time=1.0)
        self.check(back_p["digest"] == at_one_particles,
                   "particle seek forward restores t=1 digest")
        back_s = e.call("fluid.seek", guard=True, kind="smoke", id=0,
                        time=1.0)
        self.check(back_s["digest"] == at_one_smoke,
                   "smoke seek forward restores t=1 digest")
        self.evidence["seek"] = {"baked": baked,
                                 "at_one_particles": at_one_particles,
                                 "at_one_smoke": at_one_smoke}
        return at_one_particles

    def sequence(self, e):
        revision_before = e.revision
        one_shot = e.call("render.sequence", **SEQ)
        self.check(e.revision == revision_before,
                   "sequence leaves live revision untouched")
        frames = one_shot["frames"]
        self.check(len(frames) == 36, "36 sequence frames")
        digests = [f["digest"] for f in frames]
        self.check(len(set(digests)) == 36,
                   "every frame digest distinct (sims evolve)")
        scrub = e.call("render.sequence", **dict(SEQ, start_frame=18,
                                                 frame_count=18))
        self.check([f["digest"] for f in scrub["frames"]] == digests[18:],
                   "scrubbed second half equals one-shot")
        submit = e.call("job.submit", method="render.sequence",
                        params=dict(SEQ), chunk_size=9)
        job = submit["job"]
        cancelled = False
        while True:
            poll = e.call("job.poll", job=job, chunks=1)
            if poll["state"] == "running":
                if not cancelled:
                    state = e.call("job.cancel", job=job)
                    self.check(state["state"] == "cancelled",
                               "sequence job cancels")
                    e.call("job.resume", job=job)
                    cancelled = True
                continue
            self.check(poll["state"] == "completed",
                       f"sequence job completes {poll['state']}")
            result = poll["result"]
            break
        self.check(result["manifest_digest"]
                   == one_shot["manifest_digest"],
                   "chunked job manifest equals one-shot")
        self.evidence["sequence"] = {
            "frames": 36, "fps": [24, 1],
            "manifest_digest": one_shot["manifest_digest"],
            "distinct_digests": len(set(digests)),
            "first_digest": digests[0], "last_digest": digests[-1],
            "total_valid_pixels": one_shot["total_valid_pixels"]}

    def observe(self, e, branch=None):
        params = dict(width=W, height=H, samples=1, seed=SEED,
                      camera=CAM, lights=LIGHTS, environment=True,
                      buffers=["object_ids", "material_ids", "coverage",
                               "rgb"])
        if branch:
            params["branch"] = branch
        r = e.call("observe.buffers", **params)
        return r, collections.Counter(r["object_ids"])

    def renders(self, e):
        with_vol = e.call("render.image", width=W, height=H, samples=2,
                          seed=SEED, camera=CAM, lights=LIGHTS,
                          environment=True, volumes=True, format="png")
        without = e.call("render.image", width=W, height=H, samples=2,
                         seed=SEED, camera=CAM, lights=LIGHTS,
                         environment=True, volumes=False, format="png")
        png = base64.b64decode(with_vol["image_base64"])
        self.check(png[:8] == b"\x89PNG\r\n\x1a\n", "hero PNG magic")
        mean_with = sum(with_vol["mean_rgb"]) / 3
        mean_without = sum(without["mean_rgb"]) / 3
        self.check(abs(mean_with - mean_without) > 1e-4,
                   "volume compositing changes the frame")
        self.check(with_vol["valid_pixels"] == without["valid_pixels"],
                   "volumes do not change surface coverage")
        still = e.call("render.image", width=W, height=H, samples=2,
                       seed=SEED, camera_id=self.ids["camera"],
                       lights=LIGHTS, environment=True, format="png")
        self.check(still["coverage"] > 0.3, "physical camera still")
        _, objects = self.observe(e)
        for name in ("floor", "crate0", "projectile", "banner",
                     "burner"):
            self.check(objects[self.ids[name]] > 0, f"{name} visible")
        self.evidence["renders"] = {
            "hero": {"bytes": len(png),
                     "sha256": hashlib.sha256(png).hexdigest(),
                     "coverage": with_vol["coverage"],
                     "mean_rgb_volumes": mean_with,
                     "mean_rgb_no_volumes": mean_without},
            "physical_still_coverage": still["coverage"],
            "object_pixels": {name: objects[self.ids[name]] for name in
                              ("floor", "crate0", "projectile",
                               "banner", "burner")}}
        return png

    def state_snapshot(self, e):
        physics, garment, particles, smoke = self.diagnostics(e)
        return {
            "physics_time": physics["time"],
            "bodies": physics["sample"],
            "garment": {k: garment[k] for k in
                        ("time", "tears", "max_stretch",
                         "max_penetration")},
            "particles_alive": particles["diagnostic"],
            "particles_digest": e.call(
                "sim.particle_cache", guard=True, id=0,
                action="bake")["digest"],
            "smoke_digest": smoke["digest"],
            "smoke_tick": smoke["tick"],
        }

    def continue_half_second(self, e):
        for _ in range(2):
            self.step_chunk(e)
        return self.state_snapshot(e)

    def save_and_reference(self, e):
        # Particle instance pool grows while stepping; the stable-ID
        # baseline is the object set at save time.
        described = e.call("scene.describe")
        self.evidence["object_ids"] = [o["object"]
                                       for o in described["objects"]]
        self.evidence["live_objects"] = described["live_object_count"]
        saved = e.call("project.save_file", path=self.document_path)
        inspected = e.call("project.inspect_file",
                           path=self.document_path)
        self.check(inspected["digest"] == saved["digest"],
                   "document digest agreement")
        self.check(saved["bytes"] > 1048576,
                   "document exceeds 1 MiB protocol line; file "
                   "transport is load-bearing")
        self.evidence["document"] = {
            "bytes": saved["bytes"], "digest": saved["digest"],
            "project_id": saved["project_id"],
            "objects": saved["objects"]}
        reference = self.continue_half_second(e)
        _, ref_objects = self.observe(e)
        self.evidence["reference_t15"] = {
            "physics_time": reference["physics_time"],
            "particles_digest": reference["particles_digest"],
            "smoke_digest": reference["smoke_digest"],
            "particles_alive": reference["particles_alive"]}
        return self.document_path, reference, ref_objects

    def reopen_repair(self, e, document, reference, ref_objects):
        opened = e.call("project.open_file", guard=True, path=document)
        self.check(opened["objects"] == self.evidence["document"]["objects"],
                   "reopened object count")
        described = e.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "stable IDs after fresh-process reopen")
        self.check(len(e.call("camera.list")["cameras"]) == 1,
                   "physical camera survives reopen")
        physics, garment, particles, smoke = self.diagnostics(e)
        self.check(abs(physics["time"] - 1.0) < 1e-9
                   and abs(garment["time"] - 1.0) < 1e-9
                   and smoke["tick"] == 60,
                   "all systems reopen at t=1s")
        continued = self.continue_half_second(e)
        self.check(continued == reference,
                   "continuation after reopen bit-identical to "
                   "uninterrupted reference")
        _, objects = self.observe(e)
        self.check(objects == ref_objects,
                   "AOV identity identical after reopen + continuation")

        projectile = self.ids["projectile"]
        e.call("object.set_visible", guard=True, object=projectile,
               visible=False)
        defect_revision = e.revision
        _, defect_objects = self.observe(e)
        self.check(defect_objects[projectile] == 0,
                   "defect detection via AOV: projectile gone")
        self.check(defect_objects[self.ids["crate0"]] > 0,
                   "unrelated crate still present")
        self.evidence["defect"] = {
            "object": projectile, "revision": defect_revision,
            "pixels_before": ref_objects[projectile],
            "pixels_after": defect_objects[projectile]}

        repair = e.call("branch.create", name="repair")
        racer = e.call("branch.create", name="racer")
        e.call("object.set_visible", branch="repair",
               expected_revision=repair["base_revision"],
               object=projectile, visible=True)
        _, preview = self.observe(e, branch="repair")
        self.check(preview == ref_objects,
                   "branch preview AOVs match baseline")
        e.call("object.set_visible", branch="racer",
               expected_revision=racer["base_revision"],
               object=self.ids["banner"], visible=False)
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
        self.check(projectile in hidden, "undo restores defect")
        e.call("scene.redo", guard=True)
        e.call("object.set_visible", expected_revision=defect_revision,
               object=projectile, visible=False, expect_error=-32001)
        _, final_objects = self.observe(e)
        self.check(final_objects == ref_objects,
                   "final AOVs identical to baseline")
        self.evidence["repair"] = {"commit_revision": e.revision,
                                   "race_error": -32006,
                                   "stale_error": -32001}

    def run(self):
        first = Engine(self.engine_path, self.transcript)
        try:
            self.phase("build", lambda: self.build(first))
            self.phase("simulate", lambda: self.simulate(first))
            self.phase("sequence", lambda: self.sequence(first))
            hero = self.phase("renders", lambda: self.renders(first))
            saved = self.phase("save_reference",
                               lambda: self.save_and_reference(first))
        finally:
            self.phase("exit_process_1", first.close)
        second = Engine(self.engine_path, self.transcript)
        try:
            self.phase("reopen_repair", lambda: self.reopen_repair(
                second, saved[0], saved[1], saved[2]))
        finally:
            self.phase("exit_process_2", second.close)
        return saved[0], hero

    def report(self, status, error=None):
        return {
            "schema": "simulation-shot/1", "status": status,
            "error": error,
            "brief": {"domain": "simulation shot",
                      "fixture": "CCD projectile topples rigid crate "
                                 "stack, pinned garment banner vs "
                                 "moving mesh collider, seeded spark "
                                 "burst materialized as instances, "
                                 "combusting smoke/fire volume around "
                                 "a solid obstacle; lockstep to t=1s, "
                                 "36-frame sequence, save/reopen "
                                 "continuation to t=1.5s",
                      "render": {"width": W, "height": H, "seed": SEED,
                                 "sequence_frames": 36, "fps": 24},
                      "defect": "projectile hidden after reopen"},
            "assertions": self.assertions,
            "ops_total": len(self.transcript),
            "phases": self.phases, "ids": self.ids,
            "evidence": self.evidence,
            "gaps": [
                "render.sequence evaluates particles/smoke/liquid "
                "per frame but not rigid bodies or garments; the "
                "shot steps those manually in lockstep chunks and "
                "the sequence manifest covers sparks + smoke over "
                "the t=1s rigid/cloth pose",
                "no two-way coupling between systems: projectile "
                "does not ignite the smoke source, sparks do not "
                "push crates, banner does not catch the projectile; "
                "colliders are per-system authored proxies",
                "garment/physics have no seek: cache/seek "
                "determinism is proven for particles/smoke, rigid "
                "and cloth determinism via save/reopen continuation",
                "volume render is single-scatter; no light-"
                "attenuation shadow march through smoke",
                "open banner sheet reports boundary-edge defects by "
                "construction; no closed-garment pressure in shot",
                "no independent/human visual review; timings are "
                "shared-hardware measurements, not p95 budgets",
            ]}


def main(argv=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default=os.environ.get(
        "BLOOD_ENGINE", os.path.join(root, "app")))
    parser.add_argument("--report")
    parser.add_argument("--document")
    parser.add_argument("--render")
    args = parser.parse_args(argv)
    fixture = Fixture(args.engine)
    document = hero = None
    try:
        document, hero = fixture.run()
        report, code = fixture.report("pass"), 0
    except Exception as exc:
        report, code = fixture.report("fail", error=str(exc)), 1
    if args.document and document is not None:
        shutil.copyfile(document, args.document)
    if args.render and hero is not None:
        with open(args.render, "wb") as fh:
            fh.write(hero)
    text = json.dumps(report, indent=2) + "\n"
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
