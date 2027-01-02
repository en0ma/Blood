#!/usr/bin/env python3
"""Sun/sky feedback loop: render rider under legacy dim sun vs
day/golden/overcast, measure brightness, iterate exposure EV.

Public protocol only. Usage: cyclist_sky_frames.py ENGINE OUTDIR
"""
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blood_client import BloodClient  # noqa: E402

ENGINE, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
CAM = {"projection": "perspective", "eye": [0.55, 1.05, 4.2],
       "target": [0.55, 0.8, 0], "up": [0, 1, 0], "focal_mm": 50,
       "sensor_width_mm": 36, "near": 0.1, "far": 100}
W, H = 256, 171

e = BloodClient(ENGINE)
try:
    e.call("interaction.assemble", guard=True, frame=12)
    evidence = {}

    def render(name, **kw):
        r = e.call("render.image", width=W, height=H, samples=4,
                   region_stats=dict(x=0, y=0, width=W, height=H),
                   camera=CAM, format="png", **kw)
        png = base64.b64decode(r["image_base64"])
        with open(os.path.join(OUT, name + ".png"), "wb") as fh:
            fh.write(png)
        mean, dark = r["region_stats"]["mean"], r["region_stats"]["dark_fraction"]
        entry = {"mean_luminance": round(mean, 4),
                 "dark_fraction": round(dark, 4)}
        if "exposure_probe" in r:
            entry["exposure_probe"] = r["exposure_probe"]
            evidence["calibrated_ev"] = r["exposure_probe"]["calibrated_ev"]
        evidence[name] = entry
        print(name, entry)
        return mean, dark

    render("legacy-dim-sun", lights=[{"kind": "directional",
        "direction": [-0.45, 0.8, 0.5], "intensity": 3.2,
        "color": [1, 0.88, 0.72]}])
    for preset in ["day", "golden_hour", "overcast"]:
        render("sky-" + preset, sky={"preset": preset})

    # Native bounded exposure probe steers golden_hour toward 0.42..0.55.
    render("golden-calibrated",
           sky={"preset": "golden_hour"},
           exposure_target={"min": 0.42, "max": 0.55, "max_steps": 4, "step": 0.5})

    mask = e.call("observe.mask", width=128, height=86, camera=CAM,
                  object=0, sky={"preset": "golden_hour"})
    evidence["mask_visible_pixels"] = mask.get("visible_pixels")
    cmp_ = e.call("render.compare", width=64, height=43, samples=1,
                  camera=CAM, sky={"preset": "golden_hour"})
    evidence["render_compare_keys"] = sorted(cmp_.keys())
    with open(os.path.join(OUT, "sky-evidence.json"), "w") as fh:
        json.dump(evidence, fh, indent=2)
    print(json.dumps(evidence, indent=2))
finally:
    e.close()

