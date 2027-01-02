#!/usr/bin/env python3
"""Architecture street feedback loop (public protocol only).

Assembles a storefront block + rider, then detect-repair evidence:
observation overview, mask visibility, composition, render.compare,
golden-hour render with brightness iteration. Usage:
  architecture_feedback_loop.py ENGINE OUTDIR
"""
import base64, json, os, subprocess, sys

ENGINE, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
CAM = {"projection": "perspective", "eye": [0, 3.2, 24],
       "target": [0, 3.5, 0], "up": [0, 1, 0], "focal_mm": 32,
       "sensor_width_mm": 36, "near": 0.1, "far": 300}


class Engine:
    def __init__(self):
        self.p = subprocess.Popen([ENGINE, "serve"],
                                  stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.i = self.rev = 0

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


e = Engine()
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
ev = 0.0
for step in range(4):
    r = e.call("render.image", width=256, height=144, samples=4,
               region_stats=dict(x=0, y=0, width=256, height=144),
               camera=CAM, format="png",
               sky={"preset": "golden_hour", "exposure_ev": ev})
    png = base64.b64decode(r["image_base64"])
    open(os.path.join(OUT, f"street-ev{ev:+.2f}.png"), "wb").write(png)
    mean, dark = r["region_stats"]["mean"], r["region_stats"]["dark_fraction"]
    evidence[f"render_ev{ev:+.2f}"] = {
        "mean_luminance": round(mean, 4), "dark_fraction": round(dark, 4)}
    if 0.35 <= mean <= 0.60:
        evidence["calibrated_ev"] = ev
        break
    ev += 0.5 if mean < 0.35 else -0.5
cmp_ = e.call("render.compare", width=64, height=36, samples=1,
              camera=CAM, sky={"preset": "golden_hour"})
evidence["render_compare_keys"] = sorted(cmp_.keys())
json.dump(evidence, open(os.path.join(OUT, "architecture-evidence.json"),
                         "w"), indent=2)
print(json.dumps(evidence, indent=2))
