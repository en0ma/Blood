#!/usr/bin/env python3
"""Sun/sky feedback loop: render rider under legacy dim sun vs
day/golden/overcast, measure brightness, iterate exposure EV.

Public protocol only. Usage: cyclist_sky_frames.py ENGINE OUTDIR
"""
import base64, json, os, subprocess, sys

ENGINE, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
CAM = {"projection": "perspective", "eye": [0.55, 1.05, 4.2],
       "target": [0.55, 0.8, 0], "up": [0, 1, 0], "focal_mm": 50,
       "sensor_width_mm": 36, "near": 0.1, "far": 100}
W, H = 256, 171


class Engine:
    def __init__(self):
        self.p = subprocess.Popen([ENGINE, "serve"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.i = self.rev = 0
    def call(self, method, guard=False, **params):
        self.i += 1
        if guard: params["expected_revision"] = self.rev
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.i,
            "method": method, "params": params}) + "\n"); self.p.stdin.flush()
        r = json.loads(self.p.stdout.readline())
        if "error" in r: raise RuntimeError(f"{method}: {r['error']}")
        res = r["result"]
        if isinstance(res, dict) and "revision" in res: self.rev = res["revision"]
        return res


e = Engine()
e.call("interaction.assemble", guard=True, frame=12)
evidence = {}

def render(name, **kw):
    r = e.call("render.image", width=W, height=H, samples=4,
               region_stats=dict(x=0, y=0, width=W, height=H),
               camera=CAM, format="png", **kw)
    png = base64.b64decode(r["image_base64"])
    open(os.path.join(OUT, name + ".png"), "wb").write(png)
    mean, dark = r["region_stats"]["mean"], r["region_stats"]["dark_fraction"]
    evidence[name] = {"mean_luminance": round(mean, 4),
                      "dark_fraction": round(dark, 4)}
    print(name, evidence[name])
    return mean, dark

render("legacy-dim-sun", lights=[{"kind": "directional",
    "direction": [-0.45, 0.8, 0.5], "intensity": 3.2,
    "color": [1, 0.88, 0.72]}])
for preset in ["day", "golden_hour", "overcast"]:
    render("sky-" + preset, sky={"preset": preset})

# Feedback: iterate golden exposure EV toward mean 0.42..0.55.
ev = 0.0
for step in range(4):
    mean, dark = render(f"golden-ev{ev:+.2f}",
                        sky={"preset": "golden_hour", "exposure_ev": ev})
    if 0.42 <= mean <= 0.55:
        evidence["calibrated_ev"] = ev; break
    ev += 0.5 if mean < 0.42 else -0.5

mask = e.call("observe.mask", width=128, height=86, camera=CAM,
              object=0, sky={"preset": "golden_hour"})
evidence["mask_visible_pixels"] = mask.get("visible_pixels")
cmp_ = e.call("render.compare", width=64, height=43, samples=1,
              camera=CAM, sky={"preset": "golden_hour"})
evidence["render_compare_keys"] = sorted(cmp_.keys())
json.dump(evidence, open(os.path.join(OUT, "sky-evidence.json"), "w"),
          indent=2)
print(json.dumps(evidence, indent=2))
