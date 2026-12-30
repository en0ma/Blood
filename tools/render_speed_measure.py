#!/usr/bin/env python3
"""Measure fixed vs adaptive still render through public protocol.

Usage: render_speed_measure.py [engine-binary] [width height samples]
Builds a box scene, renders fixed and adaptive+denoise at the
requested size, prints wall time and sample savings. Default
768x432x8. No GPU is used or claimed.
"""
import json, subprocess, sys, time

engine = sys.argv[1] if len(sys.argv) > 1 else "./app"
w = int(sys.argv[2]) if len(sys.argv) > 2 else 768
h = int(sys.argv[3]) if len(sys.argv) > 3 else 432
samples = int(sys.argv[4]) if len(sys.argv) > 4 else 8

def run(lines):
    start = time.time()
    proc = subprocess.run([engine, "serve"], input="\n".join(json.dumps(x) for x in lines) + "\n",
                          capture_output=True, text=True)
    elapsed = time.time() - start
    out = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
    return elapsed, out

base = [{"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
         "params": {"expected_revision": 0, "size": [2, 2, 2], "origin": [0, 0, -5]}}]
common = {"production": True, "width": w, "height": h, "samples": samples,
          "seed": 7, "format": "ppm",
          "lights": [{"kind": "directional", "direction": [0.3, 0.4, 1], "intensity": 7.5}]}
for label, extra in [("fixed", {}),
                     ("adaptive+denoise", {"adaptive_samples": True, "adaptive_threshold": 0.05, "denoise": True})]:
    params = dict(common); params.update(extra)
    elapsed, out = run(base + [{"jsonrpc": "2.0", "id": 2, "method": "render.image", "params": params}])
    result = out[-1].get("result", out[-1])
    print(label, f"{w}x{h}x{samples}", f"{elapsed:.2f}s",
          "samples_used", result.get("adaptive_samples_used"),
          "saved", result.get("adaptive_saved_fraction"),
          "mean_rgb", result.get("mean_rgb"))
