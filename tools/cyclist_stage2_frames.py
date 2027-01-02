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
sun. Intensity must overcome the BRDF 1/pi factor: at 3.2 the
rider rendered near-black (shirt pixel ~9,46,64) and was misread
as inverted normals. Sun 11 + camera fill + rim reads correctly.
"""
import base64
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blood_client import BloodClient  # noqa: E402

ENGINE = sys.argv[1]
OUT = sys.argv[2]
FRAMES = [int(a) for a in sys.argv[3:]] or [0, 6, 12, 18]
os.makedirs(OUT, exist_ok=True)

LIGHTS = [
    {"kind": "directional", "direction": [-0.45, 0.8, 0.5],
     "intensity": 7.5, "color": [1.0, 0.88, 0.72]},   # warm sun
    {"kind": "directional", "direction": [0.25, 0.25, 1.0],
     "intensity": 2.2, "color": [0.75, 0.85, 1.0]},    # sky fill
    {"kind": "directional", "direction": [0.8, 0.5, -0.6],
     "intensity": 3.5, "color": [1.0, 0.8, 0.6]},       # rim
]
VIEWS = {
    "side": ([0.55, 1.05, 4.2], [0.55, 0.8, 0], 50),
    "three-quarter": ([3.2, 1.9, 3.2], [0.5, 0.8, 0], 42),
    "front": ([4.4, 1.3, 0.7], [0.5, 0.85, 0], 50),
}


def render_frame(frame):
    e = BloodClient(ENGINE)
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
        b64s = {}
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
                       background=[0.55, 0.68, 0.88])
            png = base64.b64decode(r["image_base64"])
            path = os.path.join(
                OUT, f"cyclist-stage2-frame{frame:03d}-{view}.png")
            with open(path, "wb") as fh:
                fh.write(png)
            print(f"  {view}: {len(png)} bytes "
                  f"coverage={r.get('coverage')}")
            b64s[view] = r["image_base64"]
        return b64s
    finally:
        e.close()


side_images = [render_frame(fr)["side"] for fr in FRAMES]
e = BloodClient(ENGINE)
try:
    sheet = e.call("observe.review", stitch_images=side_images,
                   cols=min(len(side_images), 8), include_image=True)
    sheet_path = os.path.join(OUT, "cyclist-stage2-contact-sheet.png")
    with open(sheet_path, "wb") as fh:
        fh.write(base64.b64decode(sheet["image_base64"]))
    print("contact sheet:", sheet_path,
          f"({sheet['sheet_width']}x{sheet['sheet_height']})")
finally:
    e.close()

