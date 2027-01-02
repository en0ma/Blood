#!/usr/bin/env python3
"""Architecture street feedback loop (public protocol only).

Assembles a storefront block + rider, then detect-repair evidence:
observation overview, mask visibility, composition, render.compare,
golden-hour render with brightness iteration. Usage:
  architecture_feedback_loop.py ENGINE OUTDIR
"""
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blood_client import BloodClient  # noqa: E402

ENGINE, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
CAM = {"projection": "perspective", "eye": [0, 3.2, 24],
       "target": [0, 3.5, 0], "up": [0, 1, 0], "focal_mm": 32,
       "sensor_width_mm": 36, "near": 0.1, "far": 300}

e = BloodClient(ENGINE)
try:
    evidence = {}
    asm = e.call("architecture.assemble", guard=True, plots=6,
                 offset=[-24, 0, -2])
    evidence["assemble"] = {k: asm[k] for k in
                            ("modules_rendered", "faces", "width_m")}
    evidence["objects"] = len(asm["objects"])
    insp = e.call("architecture.inspect", plots=6)
    evidence["inspect"] = {k: insp[k] for k in
                           ("floating", "unsupported", "clear_sidewalk_m",
                            "distinct_facades")}
    snap = e.call("observation.snapshot", guard=True, width=64, height=48)
    evidence["snapshot_keys"] = sorted(snap.keys())
    mask = e.call("observe.mask", width=128, height=72, camera=CAM,
                  object=asm["objects"][0], sky={"preset": "golden_hour"})
    evidence["facade_mask"] = mask.get("visible_fraction",
                                       mask.get("visible_pixels"))

    # Native bounded exposure probe steers street lighting toward 0.35..0.60.
    r = e.call("render.image", width=256, height=144, samples=4,
               region_stats=dict(x=0, y=0, width=256, height=144),
               camera=CAM, format="png",
               sky={"preset": "golden_hour"},
               exposure_target={"min": 0.35, "max": 0.60, "max_steps": 4, "step": 0.5})
    png = base64.b64decode(r["image_base64"])
    with open(os.path.join(OUT, "street-calibrated.png"), "wb") as fh:
        fh.write(png)
    mean, dark = r["region_stats"]["mean"], r["region_stats"]["dark_fraction"]
    probe = r["exposure_probe"]
    evidence["calibrated_ev"] = probe["calibrated_ev"]
    evidence["exposure_probe"] = probe
    evidence["render_calibrated"] = {
        "mean_luminance": round(mean, 4), "dark_fraction": round(dark, 4)}

    cmp_ = e.call("render.compare", width=64, height=36, samples=1,
                  camera=CAM, sky={"preset": "golden_hour"})
    evidence["render_compare_keys"] = sorted(cmp_.keys())
    with open(os.path.join(OUT, "architecture-evidence.json"), "w") as fh:
        json.dump(evidence, fh, indent=2)
    print(json.dumps(evidence, indent=2))
finally:
    e.close()

