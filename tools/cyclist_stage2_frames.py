#!/usr/bin/env python3
"""Render Cyclist stage-2 visible assembly frames (issue #421).

External client, public protocol only: for each frame, start a
fresh engine process, `interaction.assemble` the solved ride
frame (posed rider + editable bicycle + road), then
`render.image` side / three-quarter / front PNGs. Writes a
contact sheet when PIL is available.

Usage: cyclist_stage2_frames.py ENGINE OUT_DIR [FRAME ...]
Default frames: 0 6 12 18 (quarter crank turns at 24 fps, 5 m/s).

Directional light `direction` is toward the source: upward for a
sun. A downward direction puts the sun below the horizon and top
faces render black (the stage-1 proxy render's lighting defect).
"""
import base64
import json
import os
import subprocess
import sys

ENGINE = sys.argv[1]
OUT = sys.argv[2]
FRAMES = [int(a) for a in sys.argv[3:]] or [0, 6, 12, 18]
os.makedirs(OUT, exist_ok=True)

LIGHTS = [{"kind": "directional", "direction": [-0.4, 0.85, 0.45],
           "intensity": 3.2, "color": [1.0, 0.9, 0.75]}]
VIEWS = {
    "side": ([0.55, 1.05, 4.2], [0.55, 0.8, 0], 50),
    "three-quarter": ([3.2, 1.9, 3.2], [0.5, 0.8, 0], 42),
    "front": ([4.4, 1.3, 0.7], [0.5, 0.85, 0], 50),
}


class Engine:
    def __init__(self):
        self.p = subprocess.Popen([ENGINE, "serve"], stdin=subprocess.PIPE,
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


def render_frame(frame):
    e = Engine()
    try:
        posed = e.call("interaction.posed", frame=frame)
        assembled = e.call("interaction.assemble", guard=True, frame=frame)
        print(f"frame {frame}: distance={assembled['distance_m']:.2f} "
              f"wheel={assembled['wheel_angle_rad']:.3f} "
              f"crank={assembled['crank_angle_rad']:.3f} "
              f"slip={assembled['pedal_slip_m']:.2e} "
              f"grip={assembled['grip_drift_m']:.2e} "
              f"objects={len(assembled['objects'])} "
              f"faces={assembled['faces']} "
              f"bounds_y=[{assembled['bounds_min'][1]:.2f},"
              f"{assembled['bounds_max'][1]:.2f}] "
              f"digest={assembled['digest']}")
        assert posed["rider_faces"] > 800
        paths = {}
        for view, (eye, target, focal) in VIEWS.items():
            if view != "side" and frame != FRAMES[len(FRAMES) // 2]:
                continue
            r = e.call("render.image", width=256, height=171, samples=8,
                       seed=7,
                       camera={"projection": "perspective", "eye": eye,
                               "target": target, "up": [0, 1, 0],
                               "focal_mm": focal, "sensor_width_mm": 36,
                               "near": 0.1, "far": 100},
                       lights=LIGHTS, environment=True, format="png",
                       background=[0.45, 0.62, 0.85])
            png = base64.b64decode(r["image_base64"])
            path = os.path.join(
                OUT, f"cyclist-stage2-frame{frame:03d}-{view}.png")
            with open(path, "wb") as fh:
                fh.write(png)
            print(f"  {view}: {len(png)} bytes "
                  f"coverage={r.get('coverage')}")
            paths[view] = path
        return paths
    finally:
        e.close()


all_paths = {}
for fr in FRAMES:
    all_paths[fr] = render_frame(fr)

try:
    from PIL import Image
    sides = [Image.open(all_paths[fr]["side"]) for fr in FRAMES]
    sheet = Image.new("RGB", (sides[0].width * len(sides), sides[0].height))
    for i, img in enumerate(sides):
        sheet.paste(img, (i * img.width, 0))
    sheet_path = os.path.join(OUT, "cyclist-stage2-contact-sheet.png")
    sheet.save(sheet_path)
    print("contact sheet:", sheet_path)
except ImportError:
    print("PIL unavailable; contact sheet skipped")
