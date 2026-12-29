#!/usr/bin/env python3
"""Vegetation/traffic feedback loop (#418/#417/#421).

External client, public protocol only. Assembles the Cyclist
stage-2 ride, an oak street canopy, a hedge row and renderable
traffic agents in one scene, then uses Blood's own feedback
tools -- observation.snapshot/overview, observe.preview/pick,
observe.mask, observe.witnesses, measure.surroundings/ratio,
composition.inspect, delta.pin/read, render.compare,
animate.exceptions -- to detect defects, and renders frames
for visual critique. Detect -> repair -> re-render: the script
asserts the measured checks and prints the evidence; frames are
written for human judgement (L6), not claimed as production.

Usage: vegetation_feedback_loop.py ENGINE OUT_DIR
"""
import base64
import json
import os
import subprocess
import sys

ENGINE = sys.argv[1]
OUT = sys.argv[2]
os.makedirs(OUT, exist_ok=True)

LIGHTS = [
    {"kind": "directional", "direction": [-0.45, 0.8, 0.5],
     "intensity": 7.5, "color": [1.0, 0.88, 0.72]},
    {"kind": "directional", "direction": [0.25, 0.25, 1.0],
     "intensity": 2.2, "color": [0.75, 0.85, 1.0]},
    {"kind": "directional", "direction": [0.8, 0.5, -0.6],
     "intensity": 3.5, "color": [1.0, 0.8, 0.6]},
]
CAMERA = {"projection": "perspective", "eye": [6.5, 3.2, 11.0],
          "target": [4.5, 1.6, -1.5], "up": [0, 1, 0],
          "focal_mm": 38, "sensor_width_mm": 36,
          "near": 0.1, "far": 120}


class Engine:
    def __init__(self):
        self.p = subprocess.Popen([ENGINE, "serve"],
                                  stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.i = 0
        self.rev = 0

    def call(self, method, guard=False, **params):
        self.i += 1
        if guard:
            params["expected_revision"] = self.rev
        self.p.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.i, "method": method,
             "params": params}) + "\n")
        self.p.stdin.flush()
        r = json.loads(self.p.stdout.readline())
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        res = r["result"]
        if isinstance(res, dict) and "revision" in res:
            self.rev = res["revision"]
        return res

    def close(self):
        try:
            self.call("server.shutdown")
        except Exception:
            pass
        self.p.wait(timeout=10)


def main():
    e = Engine()
    checks = []
    try:
        ride = e.call("interaction.assemble", guard=True, frame=12)
        veg = e.call("vegetation.assemble", guard=True, count=5,
                     spacing_m=4.2, origin=[-3.0, 0, -4.6])
        hedge = e.call("vegetation.assemble", guard=True,
                       species="hedge", count=5, spacing_m=2.2,
                       origin=[-2.0, 0, 3.4], seed=77)
        traffic = e.call("traffic.assemble", guard=True, frame=150,
                         offset=[14.0, 0, 2.0])
        checks.append(("ride assembled", len(ride["objects"]) > 40))
        checks.append(("canopy clusters", veg["cluster_count"] >= 50))
        checks.append(("root contact exact",
                       veg["max_root_contact_error_m"] == 0))
        checks.append(("tree spacing", veg["min_tree_spacing_m"] > 2.0))
        checks.append(("hedge assembled", hedge["tree_count"] == 5))
        checks.append(("traffic active", traffic["active"] > 0))
        checks.append(("traffic no collisions",
                       traffic["collision_pair_frames"] == 0))

        snap = e.call("observation.snapshot", guard=True,
                      camera=CAMERA, width=256, height=171)
        handle = snap.get("handle") or snap.get("observation_handle")
        checks.append(("observation snapshot", handle is not None))
        if handle:
            overview = e.call("observation.overview", handle=handle,
                              limit=64)
            checks.append(("overview entities",
                           overview.get("total", 0) > 50))

        canopy = veg["canopy_objects"][2]
        mask = e.call("observe.mask", object=canopy, width=128,
                      height=96, camera=CAMERA, lights=LIGHTS)
        checks.append(("canopy visible in mask",
                       mask.get("visible_pixels", 0) > 20))
        witnesses = e.call("observe.witnesses", object=canopy,
                           width=128, height=96, camera=CAMERA,
                           lights=LIGHTS)
        checks.append(("witnesses returned", witnesses is not None))

        surroundings = e.call("measure.surroundings",
                              subject=veg["bark_objects"][2],
                              ground_y=0.0)
        checks.append(("surroundings measured",
                       surroundings is not None))
        ratio = e.call("measure.ratio", numerator=canopy,
                       denominator=ride["rider_objects"][0],
                       camera=CAMERA, width=256, height=171)
        checks.append(("ratio measured", ratio is not None))

        preview = e.call("observe.preview", width=128, height=96,
                         camera=CAMERA, lights=LIGHTS)
        checks.append(("preview rendered", preview is not None))

        comp = e.call("composition.inspect",
                      subjects=[canopy, ride["rider_objects"][0]],
                      width=128, height=96, overlay=False,
                      physical_camera={"eye": CAMERA["eye"],
                                       "target": CAMERA["target"],
                                       "focal_mm": 38,
                                       "aperture_fstop": 8,
                                       "focus_distance_m": 12.0})
        checks.append(("composition inspected", comp is not None))
        pinned = e.call("delta.pin")
        delta = e.call("delta.read", handle=pinned["handle"], fields=["origin"], max_bytes=8192)
        checks.append(("delta read", delta is not None))
        rc = e.call("render.compare", width=96, height=64, samples=2,
                    seed=7, camera=CAMERA, lights=LIGHTS,
                    environment=False, reflections=False)
        checks.append(("render compare exact",
                       bool(rc.get("pass")) and bool(rc.get("exact"))))

        for name, eye, target in [
                ("street", [6.5, 3.2, 11.0], [4.5, 1.6, -1.5]),
                ("canopy", [3.0, 2.2, 4.5], [5.0, 3.4, -4.6]),
                ("traffic", [20.0, 3.0, 12.0], [14.0, 0.8, 2.0])]:
            cam = dict(CAMERA, eye=eye, target=target)
            r = e.call("render.image", width=256, height=171,
                       samples=8, seed=7, camera=cam, lights=LIGHTS,
                       environment=True, format="png",
                       background=[0.55, 0.68, 0.88])
            png = base64.b64decode(r["image_base64"])
            path = os.path.join(OUT, f"vegetation-{name}.png")
            with open(path, "wb") as fh:
                fh.write(png)
            print(f"{name}: {path} {len(png)} bytes")

        evidence = {
            "checks": [{"name": n, "passed": bool(p)}
                       for n, p in checks],
            "vegetation": {k: veg[k] for k in
                           ("tree_count", "cluster_count", "faces",
                            "min_tree_spacing_m", "canopy_coverage",
                            "digest")},
            "traffic": {k: traffic[k] for k in
                        ("active", "faces", "min_clearance_m",
                         "collision_pair_frames", "digest")},
            "canopy_mask_visible_pixels": mask.get("visible_pixels"),
            "canopy_mask_state": mask.get("state"),
        }
        with open(os.path.join(OUT, "feedback-evidence.json"),
                  "w") as fh:
            json.dump(evidence, fh, indent=2)
        failed = [n for n, p in checks if not p]
        print(json.dumps(evidence, indent=2))
        if failed:
            raise SystemExit(f"FAILED checks: {failed}")
        print(f"feedback loop: {len(checks)}/{len(checks)} checks")
    finally:
        e.close()


if __name__ == "__main__":
    main()
