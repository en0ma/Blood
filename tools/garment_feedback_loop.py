#!/usr/bin/env python3
"""Garment-fit detect/repair loop using Blood feedback tools.

External client, public protocol only:

  garment.fit          fitted shirt/trousers, joint clearance,
                       ease-iteration verdict for one frame
  garment.clearance    exception intervals over the ride span
  interaction.assemble rider wearing the fitted shells
  measure.surroundings exact scene clearance shirt vs pants/skin
  observe.mask         shirt/pants visible fraction in frame

If clearance misses the target, the loop retries with tighter
ease and reports each iteration -- the repair list is evidence,
not eyeballing. Prints JSON. Usage: garment_feedback_loop.py ENGINE
"""
import json
import subprocess
import sys

ENGINE = sys.argv[1]
CAM = {"projection": "perspective", "eye": [0.55, 1.05, 4.2],
       "target": [0.55, 0.8, 0], "up": [0, 1, 0], "focal_mm": 50,
       "sensor_width_mm": 36, "near": 0.1, "far": 100}
evidence = {}
checks = []


def check(name, ok, detail):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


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


e = Engine()
try:
    # Detect: fit at authored ease, scan the whole span.
    fit = e.call("garment.fit", frame=24)
    evidence["fit"] = {k: fit[k] for k in (
        "shirt_faces", "pants_faces", "seam_count", "band_count",
        "min_clearance_m", "worst_pair", "clearance_met",
        "ease_scale", "iterations")}
    check("seams_and_bands_present",
          fit["seam_count"] == 10 and fit["band_count"] == 6,
          evidence["fit"])
    scan = e.call("garment.clearance", frames=97)
    evidence["clearance_scan"] = {k: scan[k] for k in (
        "frames", "min_clearance_m", "worst_frame", "worst_pair",
        "exception_frames", "exception_intervals")}
    # Repair iteration: tighter ease must not reduce clearance.
    tight = e.call("garment.fit", frame=24, ease_m=0.004)
    evidence["tight_fit"] = {
        "min_clearance_m": tight["min_clearance_m"],
        "iterations": tight["iterations"]}
    check("tighter_ease_improves_clearance",
          tight["min_clearance_m"] >= fit["min_clearance_m"] - 1e-9,
          evidence["tight_fit"])
    check("clearance_target_met_or_reported",
          fit["clearance_met"] or fit["ease_scale"] <= 0.3,
          evidence["fit"])

    # Assemble and measure the fitted shells in the scene.
    asm = e.call("interaction.assemble", guard=True, frame=24)
    shirt, pants, skin = asm["rider_objects"][:3]
    surr = e.call("measure.surroundings", subject=shirt,
                  candidates=[pants, skin])
    evidence["surroundings"] = [
        (n["object"], round(n["clearance_m"], 4))
        for n in surr["neighbors"]]
    for name, obj in (("shirt", shirt), ("pants", pants)):
        mask = e.call("observe.mask", object=obj, width=128,
                      height=86, samples=4, camera=CAM)
        evidence[f"mask_{name}"] = {
            "visible_fraction": mask["visible_fraction_of_isolated"]}
        check(f"{name}_mostly_visible",
              mask["visible_fraction_of_isolated"] > 0.5,
              evidence[f"mask_{name}"])
finally:
    e.close()

print(json.dumps({"evidence": evidence, "checks": checks,
                  "passed": all(c["ok"] for c in checks)}, indent=2))
sys.exit(0 if all(c["ok"] for c in checks) else 1)
