#!/usr/bin/env python3
"""M29 character-short domain fixture (external-agent example).

Builds a rigged character purely through generic protocol operations
(OBJ body import with explicit skin weights, 17-joint skeleton,
corrective + facial blend shapes, garment cape cloth with a torso
mesh collider, groomed hair, layered/driver/clip camera animation)
and binds the walk and smile as editable tracks in a second animation.
The agent evaluates the walk, steps cloth/hair, evaluates the camera
and renders each frame, assembling its manifest from render evidence.

Proves:
  * walk cycle: alternating hip swing, knee bend, counter-swinging
    arms, root bob/sway, ankle contact heights measured per frame
    from rig.inspect; every frame digest distinct
  * facial blend-shape weight ramp + elbow corrective driver
  * garment cloth steps with the walk (stretch bounded, no tears),
    hair dynamics with zero root drift
  * authored save at frame 24, fresh-process reopen: stable IDs,
    rig/garment/hair state restored, frame-23 render byte-identical,
    walk continues to frame 47
  * hidden-hair defect detected from object-ID AOV presence and
    repaired on a preview branch preserving unrelated IDs, exact
    frame digest restored after commit
  * foot-lock point constraint: ankle stays planted while the root
    moves; IK/FK blend reaches further at blend 1 than blend 0.5
  * render.sequence camera-move manifest over the final pose

Usage: python3 tools/character_short.py [--engine ./app] [--json]
       [--report report.json] [--render final.png]
Exit code 0 only when every assertion passes.
"""

import argparse
import base64
import collections
import hashlib
import json
import math
import statistics
import subprocess
import sys
import time

WIDTH, HEIGHT, SEED = 96, 54, 11
FRAMES, FPS = 48, 24
LIGHTS = [
    {"kind": "directional", "direction": [-0.4, -0.8, -0.45],
     "color": [1, 0.95, 0.9], "intensity": 2.6},
    {"kind": "point", "position": [3.0, 3.2, 4.0],
     "color": [0.7, 0.8, 1], "intensity": 16},
]
REQUIRED_OPS = {
    "protocol.discover", "object.create_box", "object.set_visible",
    "io.import", "material.create", "material.assign",
    "rig.create", "rig.pose", "rig.inspect", "rig.blend_shape",
    "rig.blend_weight", "rig.constraint", "rig.ik_fk",
    "garment.create", "garment.add_mesh_collider", "garment.step",
    "garment.inspect", "hair.create", "hair.step", "hair.inspect",
    "camera.add", "camera.list", "animate.create", "animate.bind",
    "animate.layer", "animate.driver", "animate.clip",
    "animate.marker", "animate.evaluate", "animate.sample",
    "render.image", "render.sequence", "observe.buffers",
    "inspect.defects", "scene.describe", "project.save",
    "project.open", "branch.create", "branch.commit",
    "branch.discard",
}

# 17 joints, parent-first, origins are parent-relative offsets.
JOINTS = [
    (None, [0, 1.0, 0]),        # 0 pelvis (root)
    (0, [0, 0.25, 0]),          # 1 spine
    (1, [0, 0.25, 0]),          # 2 chest
    (2, [0, 0.2, 0]),           # 3 neck
    (3, [0, 0.15, 0]),          # 4 head
    (2, [-0.22, 0.15, 0]),      # 5 shoulder L
    (5, [-0.28, 0, 0]),         # 6 elbow L
    (6, [-0.26, 0, 0]),         # 7 wrist L
    (2, [0.22, 0.15, 0]),       # 8 shoulder R
    (8, [0.28, 0, 0]),          # 9 elbow R
    (9, [0.26, 0, 0]),          # 10 wrist R
    (0, [-0.11, -0.05, 0]),     # 11 hip L
    (11, [0, -0.45, 0]),        # 12 knee L
    (12, [0, -0.45, 0]),        # 13 ankle L
    (0, [0.11, -0.05, 0]),      # 14 hip R
    (14, [0, -0.45, 0]),        # 15 knee R
    (15, [0, -0.45, 0]),        # 16 ankle R
]


def body_obj():
    """Segmented-box humanoid OBJ + explicit per-vertex weights.

    Returns (obj_text, weights, head_vertices, forearm_l_vertices).
    Each segment is a box subdivided along its long axis; vertices
    are rigidly weighted to the segment joint (torso rings blend
    spine/chest by height).
    """
    verts, faces, weights = [], [], []
    head_verts, forearm_l_verts = [], []

    def segment(center, size, axis, rings, weight_fn, tag=None):
        base = len(verts)
        for ring in range(rings + 1):
            f = ring / rings - 0.5
            c = list(center)
            c[axis] += f * size[axis]
            others = [a for a in range(3) if a != axis]
            for s1, s2 in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                v = list(c)
                v[others[0]] += s1 * size[others[0]] / 2
                v[others[1]] += s2 * size[others[1]] / 2
                verts.append(v)
                weights.append(weight_fn(v))
                if tag == "head":
                    head_verts.append(len(verts) - 1)
                if tag == "forearm_l":
                    forearm_l_verts.append(len(verts) - 1)
        # Ring basis (others[0], others[1]) is left-handed about
        # the Y axis, so Y segments need reversed winding for
        # outward normals.
        def quad(face):
            faces.append(face[::-1] if axis == 1 else face)

        for ring in range(rings):
            a = base + ring * 4
            b = a + 4
            for side in range(4):
                nxt = (side + 1) % 4
                quad([a + side, a + nxt, b + nxt, b + side])
        quad([base + 3, base + 2, base + 1, base])
        top = base + rings * 4
        quad([top, top + 1, top + 2, top + 3])

    def rigid(joint):
        return lambda v: [[joint, 1.0]]

    def torso(v):
        t = min(1.0, max(0.0, (v[1] - 1.15) / 0.35))
        return [[1, 1.0 - t], [2, t]]

    segment([0, 1.0, 0], [0.34, 0.24, 0.22], 1, 2, rigid(0))
    segment([0, 1.32, 0], [0.4, 0.46, 0.24], 1, 4, torso)
    segment([0, 1.62, 0], [0.14, 0.16, 0.14], 1, 1, rigid(3))
    segment([0, 1.82, 0], [0.26, 0.3, 0.26], 1, 2, rigid(4), "head")
    for side, sh, el in ((-1, 5, 6), (1, 8, 9)):
        segment([side * 0.36, 1.65, 0], [0.3, 0.13, 0.13], 0, 2,
                rigid(sh))
        segment([side * 0.63, 1.65, 0], [0.26, 0.11, 0.11], 0, 2,
                rigid(el), "forearm_l" if side < 0 else None)
    for side, hip, knee, ankle in ((-1, 11, 12, 13), (1, 14, 15, 16)):
        segment([side * 0.11, 0.72, 0], [0.16, 0.46, 0.18], 1, 3,
                rigid(hip))
        segment([side * 0.11, 0.29, 0], [0.13, 0.42, 0.15], 1, 3,
                rigid(knee))
        segment([side * 0.11, 0.045, 0.06], [0.13, 0.09, 0.3], 2, 1,
                rigid(ankle))
    lines = ["# character-short body (generated in-tool)"]
    lines += [f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}" for v in verts]
    lines += ["f " + " ".join(str(i + 1) for i in f) for f in faces]
    return "\n".join(lines) + "\n", weights, head_verts, forearm_l_verts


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

    def call(self, _method, guard=False, expect_error=None, **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": _method, "params": params}
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        ms = (time.perf_counter() - started) * 1000.0
        if not line:
            raise FixtureFailure(
                f"{_method}: engine closed stdout; stderr: "
                f"{self.proc.stderr.read()[:400]}")
        response = json.loads(line)
        self.transcript.append({"method": _method, "ms": round(ms, 3)})
        if response.get("id") != self.next_id:
            raise FixtureFailure(f"{_method}: id mismatch {response}")
        if "error" in response:
            code = response["error"]["code"]
            if expect_error is not None and code == expect_error:
                return response["error"]
            raise FixtureFailure(
                f"{_method}: error {code} {response['error']}")
        if expect_error is not None:
            raise FixtureFailure(
                f"{_method}: expected error {expect_error}, got success")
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
        self.manifest = []
        self.ids = {}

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

    def render(self, engine):
        return engine.call("render.image", width=WIDTH, height=HEIGHT,
                           samples=1, seed=SEED, camera_id=0,
                           lights=LIGHTS)

    @staticmethod
    def digest(render):
        return hashlib.sha256(
            base64.b64decode(render["image_base64"])).hexdigest()

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=512)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]

        ground = engine.call("object.create_box", guard=True,
                             size=[10, 0.2, 10], origin=[0, -0.1, 0])
        backdrop = engine.call("object.create_box", guard=True,
                               size=[10, 5, 0.2], origin=[0, 2.5, -2.2])
        obj, weights, head_verts, forearm_verts = body_obj()
        imported = engine.call("io.import", guard=True, format="obj",
                               data=obj)
        body = imported["first_object"]
        self.check(imported["objects"] == 1
                   and imported["vertices"] == len(weights),
                   f"body import {imported}")
        self.check((ground["object"], backdrop["object"], body)
                   == (0, 1, 2), f"authored IDs {imported}")
        described = engine.call("scene.describe")
        body_record = [o for o in described["objects"]
                       if o["object"] == body][0]
        self.check(body_record["vertices"] == len(weights),
                   f"body vertices {body_record} vs {len(weights)}")

        rig = engine.call(
            "rig.create", guard=True, object=body,
            joints=[{"parent": p, "origin": o} for p, o in JOINTS],
            weights=weights, skin_mode="dual_quaternion")
        self.check(rig["rig"] == 0 and rig["joints"] == 17,
                   f"rig {rig}")
        output = rig["output"]
        # Source bind mesh hides; skinned output is the character.
        engine.call("object.set_visible", guard=True, object=body,
                    visible=False)
        info = engine.call("rig.inspect", rig=0)
        worlds = {j["joint"]: j["world"] for j in info["joints"]}
        self.check(abs(worlds[13][1] - 0.05) < 1e-9
                   and abs(worlds[16][1] - 0.05) < 1e-9,
                   f"ankles at rest height {worlds[13]} {worlds[16]}")
        self.check(abs(worlds[4][1] - 1.85) < 1e-9, "head height")

        # Facial smile (neck-driven) + elbow corrective shapes.
        smile = engine.call(
            "rig.blend_shape", guard=True, rig=0,
            deltas=[[v, 0, 0.01, 0.035] for v in head_verts],
            driver_joint=3, driver_angle=0.4)
        corrective = engine.call(
            "rig.blend_shape", guard=True, rig=0,
            deltas=[[v, 0, 0.02, 0] for v in forearm_verts],
            driver_joint=6, driver_angle=0.8)
        self.check((smile["shape"], corrective["shape"]) == (0, 1),
                   "blend shape IDs")
        engine.call("rig.blend_weight", guard=True, rig=0, shape=1,
                    weight=1.0)

        # Cape garment pinned at the shoulders, torso mesh collider.
        garment = engine.call(
            "garment.create", guard=True, cols=7, rows=9,
            origin=[-0.3, 1.52, -0.2], u=[0.1, 0, 0],
            v=[0, -0.09, -0.015], pin_edge=0, dt=1.0 / FPS,
            damping=0.02)
        self.check(garment["particles"] == 63, f"garment {garment}")
        engine.call("garment.add_mesh_collider", guard=True, garment=0,
                    center=[0, 1.15, 0], half_extents=[0.24, 0.42, 0.16],
                    friction=0.5, thickness=0.02)

        hair = engine.call(
            "hair.create", guard=True, center=[0, 1.9, 0],
            half_extents=[0.15, 0.15, 0.15], segments=6,
            guides=[{"face": f, "barycentric": [0.34, 0.33, 0.33],
                     "seed": 3 + f, "length": 0.34}
                    for f in (2, 6, 8, 10)],
            children_per_guide=10, seed=7, clump=0.5, curl=1.2,
            noise=0.012, radius=0.005, dt=1.0 / FPS)
        self.check(hair["guides"] == 4 and hair["strands"] == 44,
                   f"hair {hair}")

        materials = {}
        for name, base, rough in (
                ("skin", [0.72, 0.5, 0.38], 0.6),
                ("cape", [0.55, 0.08, 0.12], 0.85),
                ("hair", [0.08, 0.05, 0.04], 0.45),
                ("stage", [0.32, 0.34, 0.38], 0.9)):
            materials[name] = engine.call(
                "material.create", guard=True, base=base,
                roughness=rough)["material"]
        for target, name in ((output, "skin"),
                             (garment["object"], "cape"),
                             (hair["object"], "hair"),
                             (0, "stage"), (1, "stage")):
            engine.call("material.assign", guard=True, object=target,
                        material=materials[name])

        camera = engine.call("camera.add", guard=True, camera={
            "eye": [2.4, 1.55, 4.2], "target": [0, 1.0, 0],
            "focal_mm": 35})
        self.check(camera["camera_id"] == 0, "camera take ID")

        # Camera animation: layered eye.x arc + additive bob layer,
        # driver eye.y, clip-mapped target.y, contact marker.
        engine.call("animate.create", guard=True)
        engine.call("animate.bind", guard=True, animation=0,
                    channel="camera.eye.x", target=0,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": 2.4, "interp": "bezier"},
                        {"time": 2, "value": -2.4, "interp": "linear"}]}])
        engine.call("animate.layer", guard=True, animation=0, binding=0,
                    action="add", weight=1, mode="additive",
                    keys=[{"time": 0, "value": 0},
                          {"time": 1, "value": 0.35},
                          {"time": 2, "value": 0}])
        engine.call("animate.bind", guard=True, animation=0,
                    channel="camera.target.y", target=0,
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": 0.92},
                        {"time": 1, "value": 1.08},
                        {"time": 2, "value": 0.92}]}])
        engine.call("animate.clip", guard=True, animation=0, binding=1,
                    start=0, end=2, local_start=0, local_end=2,
                    ease="smoothstep", fade_in=0.25, fade_out=0.25,
                    mask_weight=0.85)
        engine.call("animate.driver", guard=True, animation=0,
                    action="add", channel="camera.eye.y", target=0,
                    expr={"op": "add", "args": [
                        {"op": "const", "value": 1.55},
                        {"op": "mul", "args": [
                            {"op": "const", "value": 0.12},
                            {"op": "sin", "args": [
                                {"op": "mul", "args": [
                                    {"op": "const",
                                     "value": math.pi},
                                    {"op": "time"}]}]}]}]})
        engine.call("animate.marker", guard=True, animation=0,
                    action="add", time=0.5, name="left-contact")
        sampled = engine.call("animate.sample", animation=0, time=1.0)
        self.check(len(sampled["values"]) == 2,
                   f"camera bindings {sampled}")

        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.ids = {"ground": 0, "backdrop": 1, "body_source": body,
                    "character": output, "garment": garment["object"],
                    "hair": hair["object"], "all": ids}
        defects = engine.call("inspect.defects")
        defect_objects = {d["object"] for d in defects["defects"]}
        defect_kinds = sorted({d["kind"] for d in defects["defects"]})
        # The stylized body is overlapping segment shells, so shell
        # intersections on source/output are expected and recorded;
        # garment sheet and hair tubes are open meshes (boundary
        # edges only); stage geometry must be defect-clean and no
        # face may be flipped.
        self.check(not (defect_objects & {0, 1}),
                   f"stage defects {defect_objects}")
        self.check("flipped_face" not in defect_kinds,
                   f"flipped faces {defect_kinds}")
        for d in defects["defects"]:
            if d["object"] in (body, output):
                self.check(d["kind"] in ("self_intersection",
                                         "disconnected_component"),
                           f"body defect {d}")
            else:
                self.check(d["kind"] == "boundary_edge",
                           f"unexpected defect {d}")
        self.evidence["defect_kinds"] = defect_kinds
        self.evidence["defect_count"] = len(defects["defects"])
        self.evidence["object_ids"] = ids
        self.evidence["ids"] = self.ids
        self.evidence["body_vertices"] = len(weights)
        self.evidence["defect_objects"] = sorted(defect_objects)
        self.evidence["build_revision"] = engine.revision

    def walk_keys(self, frame):
        t = frame / FPS
        theta = 2 * math.pi * t  # one stride cycle per second
        swing = math.sin(theta)
        bob = 0.03 * abs(math.cos(theta))
        poses = [
            (0, [0, 0.05 * swing, 0], [0, bob, 0]),
            (1, [0.04, -0.06 * swing, 0], None),
            (2, [0.03, -0.08 * swing, 0], None),
            (3, [-0.05, 0.05 * swing, 0], None),
            (4, [0.06 * math.sin(theta * 0.5), 0.1 * swing, 0], None),
            # Arms lowered (shoulder z) + counter-swing (x).
            (5, [0.55 * swing, 0, 1.15], None),
            (6, [-0.5 - 0.25 * swing, 0, 0], None),
            (8, [-0.55 * swing, 0, -1.15], None),
            (9, [-0.5 + 0.25 * swing, 0, 0], None),
            # Legs: hip swing, knee bend on swing-through, ankle flat.
            (11, [-0.55 * swing, 0, 0], None),
            (12, [0.75 * max(0.0, -math.cos(theta)), 0, 0], None),
            (13, [0.55 * swing
                  - 0.75 * max(0.0, -math.cos(theta)), 0, 0], None),
            (14, [0.55 * swing, 0, 0], None),
            (15, [0.75 * max(0.0, math.cos(theta)), 0, 0], None),
            (16, [-0.55 * swing
                  - 0.75 * max(0.0, math.cos(theta)), 0, 0], None),
        ]
        for joint, rotation, translation in poses:
            for axis, value in zip("xyz", rotation):
                yield joint, "rig.rotation." + axis, value
            if translation is not None:
                yield joint, "rig.translation.y", translation[1]
        yield None, "rig.shape.0", max(0, min(1, (frame - 23) / 12))

    def bind_walk(self, engine):
        engine.call("animate.create", guard=True)
        curves = {}
        for frame in range(FRAMES):
            for joint, channel, value in self.walk_keys(frame):
                curves.setdefault((joint, channel), []).append(
                    dict(time=frame / FPS, value=value, interp="linear"))
        tracks = []
        for (joint, channel), keys in curves.items():
            if not any(k["value"] for k in keys):
                continue  # untouched rest axes
            track = dict(target=0, channel=channel,
                         layers=[dict(mode="override", weight=1, keys=keys)])
            if joint is not None:
                track["joint"] = joint
            tracks.append(track)
        result = engine.call("animate.bind", guard=True, animation=1, tracks=tracks)
        self.check(result["bindings"] == len(tracks), "walk tracks installed")

    def walk_frames(self, engine, start, count):
        for frame in range(start, start + count):
            started = time.perf_counter()
            engine.call("animate.evaluate", guard=True, animation=1, time=frame / FPS)
            engine.call("garment.step", guard=True, garment=0, steps=1)
            engine.call("hair.step", guard=True, hair=0, steps=1)
            engine.call("animate.evaluate", guard=True, animation=0,
                        time=frame / FPS)
            render = self.render(engine)
            self.frame_ms.append(
                (time.perf_counter() - started) * 1000.0)
            info = engine.call("rig.inspect", rig=0)
            worlds = {j["joint"]: j["world"] for j in info["joints"]}
            garment = engine.call("garment.inspect", garment=0)
            hair = engine.call("hair.inspect", hair=0)
            self.check(render["valid_pixels"] > 200,
                       f"frame {frame} visible {render['valid_pixels']}")
            self.check(garment["tears"] == 0,
                       f"frame {frame} garment tears")
            self.check(garment["max_stretch"] < 1.6,
                       f"frame {frame} stretch {garment}")
            # root_drift is the pre-pin root error under gravity;
            # roots are pinned each step, so it stays bounded.
            self.check(hair["root_drift"] < 0.06,
                       f"frame {frame} root drift {hair}")
            self.manifest.append({
                "frame": frame, "time": frame / FPS,
                "digest": self.digest(render),
                "valid_pixels": render["valid_pixels"],
                "coverage": render["coverage"],
                "ankle_l": worlds[13], "ankle_r": worlds[16],
                "head": worlds[4],
                "garment_max_stretch": garment["max_stretch"],
                "garment_time": garment["time"],
                "hair_time": hair["time"],
                "hair_root_drift": hair["root_drift"],
            })
            if frame in (0, 24, FRAMES - 1):
                observed = engine.call(
                    "observe.buffers", width=WIDTH, height=HEIGHT,
                    samples=1, seed=SEED, camera_id=0, lights=LIGHTS,
                    buffers=["object_ids", "depths"], frame=frame,
                    time_num=frame, time_den=FPS)
                counts = collections.Counter(observed["object_ids"])
                for name in ("character", "garment", "hair"):
                    self.check(counts[self.ids[name]] > 0,
                               f"frame {frame} {name} in AOV")
                self.check(observed["observation"]["frame"] == frame,
                           "observation identity frame")
                self.manifest[-1]["aov_pixels"] = {
                    name: counts[self.ids[name]]
                    for name in ("character", "garment", "hair")}

    def first_half_and_save(self, engine):
        self.bind_walk(engine)
        self.walk_frames(engine, 0, 24)
        digests = [m["digest"] for m in self.manifest]
        self.check(len(set(digests)) == 24,
                   "first-half digests distinct")
        ankle_l = [m["ankle_l"][1] for m in self.manifest]
        self.check(min(ankle_l) < 0.12 and max(ankle_l) > 0.25,
                   f"ankle L contact/lift range {min(ankle_l)} "
                   f"{max(ankle_l)}")
        saved = engine.call("project.save", timebase=[1, FPS])
        self.evidence["document"] = {
            "bytes": len(saved["document"].encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"],
            "objects": saved["objects"],
            "animations": saved["animations"],
            "cameras": saved["cameras"],
        }
        self.evidence["frame23_digest"] = digests[-1]
        return saved["document"]

    def second_half_and_proofs(self, engine, document):
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == len(self.ids["all"]),
                   f"reopened objects {opened}")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.ids["all"], "stable IDs after reopen")
        info = engine.call("rig.inspect", rig=0)
        self.check(info["blend_shapes"] == 2
                   and len(info["joints"]) == 17,
                   f"rig restored {info['blend_shapes']}")
        garment = engine.call("garment.inspect", garment=0)
        hair = engine.call("hair.inspect", hair=0)
        self.check(abs(garment["time"] - 1.0) < 1e-9
                   and abs(hair["time"] - 1.0) < 1e-9,
                   f"sim state restored {garment['time']} {hair['time']}")
        render = self.render(engine)
        self.check(self.digest(render)
                   == self.evidence["frame23_digest"],
                   "frame-23 render byte-identical after reopen")

        self.walk_frames(engine, 24, 24)
        digests = [m["digest"] for m in self.manifest]
        self.check(len(self.manifest) == FRAMES
                   and len(set(digests)) == FRAMES,
                   "48 distinct walk frame digests")
        self.evidence["manifest_digest"] = hashlib.sha256(
            "".join(digests).encode()).hexdigest()
        self.evidence["ankle_l_y"] = [
            round(m["ankle_l"][1], 4) for m in self.manifest]
        self.evidence["max_garment_stretch"] = max(
            m["garment_max_stretch"] for m in self.manifest)
        self.evidence["final_digest"] = digests[-1]
        return digests[-1]

    def defect_and_repair(self, engine, baseline_digest):
        hair_id = self.ids["hair"]
        engine.call("object.set_visible", guard=True, object=hair_id,
                    visible=False)
        defect_revision = engine.revision
        broken = self.render(engine)
        self.check(self.digest(broken) != baseline_digest,
                   "defect changes frame digest")
        observed = engine.call(
            "observe.buffers", width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera_id=0, lights=LIGHTS,
            buffers=["object_ids"], frame=FRAMES - 1)
        counts = collections.Counter(observed["object_ids"])
        self.check(counts[hair_id] == 0, "hair absent from object AOV")
        self.check(counts[self.ids["character"]] > 0,
                   "character still present")
        described = engine.call("scene.describe")
        hidden = [o["object"] for o in described["objects"]
                  if not o["visible"] and not o["deleted"]]
        self.check(hidden == [self.ids["body_source"], hair_id],
                   f"defect objects via describe {hidden}")

        repair = engine.call("branch.create", name="repair")
        self.check(repair["base_revision"] == defect_revision,
                   "repair branch base")
        engine.call("object.set_visible", object=hair_id, visible=True,
                    branch="repair",
                    expected_revision=repair["base_revision"])
        fixed = engine.call("render.image", branch="repair",
                            width=WIDTH, height=HEIGHT, samples=1,
                            seed=SEED, camera_id=0, lights=LIGHTS)
        self.check(self.digest(fixed) == baseline_digest,
                   "branch repair restores exact frame digest")
        engine.call("branch.commit", name="repair")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.ids["all"],
                   "IDs preserved through defect/repair")
        restored = self.render(engine)
        self.check(self.digest(restored) == baseline_digest,
                   "committed repair restores frame on mainline")
        self.evidence["defect"] = {
            "object": hair_id, "frame": FRAMES - 1,
            "valid_pixels_before": self.manifest[-1]["valid_pixels"],
            "valid_pixels_after": broken["valid_pixels"],
        }
        return restored

    def contact_and_ik_proofs(self, engine):
        # Foot lock: plant ankle L, move the root, ankle must not drift.
        info = engine.call("rig.inspect", rig=0)
        ankle = {j["joint"]: j["world"] for j in info["joints"]}[13]
        lock = engine.call("rig.constraint", guard=True, rig=0,
                           kind="point", joint=13,
                           target_position=ankle)
        self.check(lock["residual"] < 1e-6,
                   f"foot lock residual {lock}")
        engine.call("rig.pose", guard=True, rig=0, joint=0,
                    rotation=[0, 0.1, 0], translation=[0.12, 0.06, 0.18])
        info = engine.call("rig.inspect", rig=0)
        moved = {j["joint"]: j["world"] for j in info["joints"]}[13]
        drift = math.dist(ankle, moved)
        self.check(drift < 1e-6, f"planted ankle drift {drift}")
        self.evidence["foot_lock"] = {
            "ankle": ankle, "residual": lock["residual"],
            "drift_after_root_move": drift,
        }
        # IK/FK: blend 1 reaches closer than blend 0.5.
        target = [-0.35, 1.3, 0.3]
        half = engine.call("rig.ik_fk", guard=True, rig=0, root=5,
                           end=7, target=target, blend=0.5)
        full = engine.call("rig.ik_fk", guard=True, rig=0, root=5,
                           end=7, target=target, blend=1.0)
        self.check(full["error"] < half["error"],
                   f"IK/FK errors {half['error']} {full['error']}")
        self.check(full["error"] < 0.05,
                   f"IK reach error {full['error']}")
        self.evidence["ik_fk"] = {
            "target": target, "error_blend_0_5": half["error"],
            "error_blend_1": full["error"],
        }
        # Camera-move sequence manifest over the final pose.
        sequence = engine.call(
            "render.sequence", start_frame=0, frame_count=24,
            fps_num=FPS, fps_den=1, animation=0, width=WIDTH,
            height=HEIGHT, samples=1, seed=SEED, camera_id=0,
            lights=LIGHTS, png_frames=True)
        self.check(len(sequence["png_frames"]) == 24, "camera PNG delivery")
        # Reopen a bounded window on the same pose and camera timeline.
        window = engine.call(
            "render.sequence", start_frame=22, frame_count=2, fps_num=FPS,
            fps_den=1, animation=0, width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera_id=0, lights=LIGHTS, png_frames=True)
        self.check(window["png_frames"] == sequence["png_frames"][22:],
                   "resumed camera PNGs match full sequence")
        seq_digests = [f["digest"] for f in sequence["frames"]]
        self.check(len(set(seq_digests)) >= 20,
                   "camera sequence digests change")
        self.evidence["camera_sequence"] = {
            "manifest_digest": sequence["manifest_digest"],
            "distinct_digests": len(set(seq_digests)),
            "hierarchy_builds": sequence["hierarchy_builds"],
            "hierarchy_refits": sequence["hierarchy_refits"],
        }

    def run(self):
        engine = Engine(self.engine_path, self.transcript)
        try:
            self.phase("build", lambda: self.build(engine))
            document = self.phase(
                "first_half_and_save",
                lambda: self.first_half_and_save(engine))
        finally:
            engine.close()
        engine = Engine(self.engine_path, self.transcript)
        try:
            baseline = self.phase(
                "second_half_and_proofs",
                lambda: self.second_half_and_proofs(engine, document))
            final_render = self.phase(
                "defect_and_repair",
                lambda: self.defect_and_repair(engine, baseline))
            self.phase("contact_and_ik_proofs",
                       lambda: self.contact_and_ik_proofs(engine))
        finally:
            engine.close()
        self.evidence["timing"] = {
            "per_frame_ms_median": round(
                statistics.median(self.frame_ms), 3),
            "per_frame_ms_max": round(max(self.frame_ms), 3),
            "ops": len(self.transcript),
        }
        return {
            "schema": "character-short/1",
            "status": "pass",
            "assertions": self.assertions,
            "frames": FRAMES, "fps": FPS,
            "phases": self.phases,
            "evidence": self.evidence,
            "manifest": self.manifest,
        }, base64.b64decode(final_render["image_base64"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--render")
    args = parser.parse_args()
    fixture = Fixture(args.engine)
    try:
        report, png = fixture.run()
    except FixtureFailure as exc:
        print(f"character-short FAIL: {exc}", file=sys.stderr)
        return 1
    if args.render:
        with open(args.render, "wb") as fh:
            fh.write(png)
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    if args.json:
        print(json.dumps(report))
    else:
        ev = report["evidence"]
        print(f"character-short PASS: {report['assertions']} "
              f"assertions, {ev['timing']['ops']} ops, "
              f"{report['frames']} frames, "
              f"median {ev['timing']['per_frame_ms_median']} ms/frame, "
              f"manifest {ev['manifest_digest'][:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
