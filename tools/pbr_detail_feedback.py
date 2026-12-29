#!/usr/bin/env python3
"""PBR detail detect-repair loop using Blood feedback tools.

External client, public protocol only. Assembles the posed rider,
then proves the surfaces are not flat clay with the engine's own
tools instead of eyeballing pixels alone:

  interaction.assemble     rider + street, material IDs reported
  material.inspect         every material carries authored detail
  render.image (PPM)       close-up pixel variance per region
  material.update          clear detail -> variance must drop
  render.compare           accelerated vs reference exactness
  quality.bind/compare     evidence gate + fault injection

Each check records evidence and a pass/fail verdict; failures are
the repair list for the next iteration. Prints JSON.

Usage: pbr_detail_feedback.py ENGINE [OUT_DIR]
"""
import base64
import json
import math
import os
import subprocess
import sys

ENGINE = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else None
if OUT:
    os.makedirs(OUT, exist_ok=True)

LIGHTS = [
    {"kind": "directional", "direction": [-0.45, 0.8, 0.5],
     "intensity": 7.5, "color": [1.0, 0.88, 0.72]},
    {"kind": "directional", "direction": [0.25, 0.25, 1.0],
     "intensity": 2.2, "color": [0.75, 0.85, 1.0]},
    {"kind": "directional", "direction": [0.8, 0.5, -0.6],
     "intensity": 3.5, "color": [1.0, 0.8, 0.6]},
]
# Close-ups: shirt torso, head/skin, road surface, frame paint.
VIEWS = {
    "shirt": ([0.45, 1.15, 1.15], [0.45, 1.05, 0], 50),
    "head": ([1.05, 1.55, 0.85], [0.62, 1.42, 0], 50),
    "road": ([0.55, 0.85, 1.5], [0.55, 0.0, -0.4], 50),
    "full": ([0.55, 1.05, 4.2], [0.55, 0.8, 0], 50),
}
EXPECTED_KINDS = ["fabric", "fabric", "skin", "fabric", "hair",
                  "paint", "rubber", "metal", "asphalt", "foliage",
                  "paint", "concrete", "concrete", "foliage", "paint"]
evidence = {}
checks = []


def check(name, ok, detail):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    return ok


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


def parse_ppm(data):
    # P6 binary PPM: header tokens then raw RGB.
    tokens = []
    i = 0
    while len(tokens) < 4:
        while i < len(data) and chr(data[i]) in " \t\r\n":
            i += 1
        if data[i:i + 1] == b"#":
            while i < len(data) and data[i] != 10:
                i += 1
            continue
        j = i
        while j < len(data) and chr(data[j]) not in " \t\r\n":
            j += 1
        tokens.append(data[i:j].decode())
        i = j
    i += 1  # single whitespace after maxval
    assert tokens[0] == "P6", tokens
    w, h, maxval = int(tokens[1]), int(tokens[2]), int(tokens[3])
    assert maxval == 255
    px = data[i:i + w * h * 3]
    assert len(px) == w * h * 3, (len(px), w, h)
    return w, h, px


def region_stats(w, h, px):
    """Centre-crop luminance mean/std and neighbour-gradient energy:
    flat clay has near-zero gradient away from silhouettes."""
    x0, x1 = w // 4, 3 * w // 4
    y0, y1 = h // 4, 3 * h // 4
    lum = []
    for y in range(y0, y1):
        row = []
        for x in range(x0, x1):
            o = (y * w + x) * 3
            row.append((0.2126 * px[o] + 0.7152 * px[o + 1]
                        + 0.0722 * px[o + 2]) / 255.0)
        lum.append(row)
    flat = [v for row in lum for v in row]
    mean = sum(flat) / len(flat)
    var = sum((v - mean) ** 2 for v in flat) / len(flat)
    grad = []
    for y in range(len(lum)):
        for x in range(1, len(lum[0])):
            grad.append(abs(lum[y][x] - lum[y][x - 1]))
    grad.sort()
    return {"mean": round(mean, 4), "std": round(math.sqrt(var), 4),
            "grad_p50": round(grad[len(grad) // 2], 4),
            "grad_p90": round(grad[int(len(grad) * 0.9)], 4)}


def render(e, name, eye, target, focal):
    r = e.call("render.image", width=256, height=171, samples=8,
               seed=7,
               camera={"projection": "perspective", "eye": eye,
                       "target": target, "up": [0, 1, 0],
                       "focal_mm": focal, "sensor_width_mm": 36,
                       "near": 0.1, "far": 100},
               lights=LIGHTS, environment=True, format="ppm",
               background=[0.55, 0.68, 0.88])
    data = base64.b64decode(r["image_base64"])
    if OUT:
        with open(os.path.join(OUT, f"pbr-{name}.ppm"), "wb") as fh:
            fh.write(data)
    w, h, px = parse_ppm(data)
    return region_stats(w, h, px), data


e = Engine()
try:
    asm = e.call("interaction.assemble", guard=True, frame=12)
    materials = asm["materials"]
    evidence["assembly"] = {"objects": len(asm["objects"]),
                            "materials": materials,
                            "faces": asm["faces"]}
    kinds = []
    for mid in materials:
        info = e.call("material.inspect", material=mid)
        kinds.append(info["detail"]["kind"])
    evidence["detail_kinds"] = kinds
    check("every_material_detailed", kinds == EXPECTED_KINDS,
          {"kinds": kinds})

    detailed = {}
    for name, (eye, target, focal) in VIEWS.items():
        stats, _ = render(e, f"{name}-detailed", eye, target, focal)
        detailed[name] = stats
    evidence["detailed"] = detailed

    # Clear every detail: the same views must get flatter. This is
    # the A/B that proves detail, not lighting, breaks the clay.
    for mid in materials:
        e.call("material.update", guard=True, material=mid,
               detail={"kind": "none"})
    flat = {}
    for name, (eye, target, focal) in VIEWS.items():
        stats, _ = render(e, f"{name}-flat", eye, target, focal)
        flat[name] = stats
    evidence["flat"] = flat
    for name in ("shirt", "road", "full"):
        check(f"{name}_detail_adds_texture",
              detailed[name]["grad_p90"] > flat[name]["grad_p90"] * 1.15
              or detailed[name]["std"] > flat[name]["std"] * 1.10,
              {"detailed": detailed[name], "flat": flat[name]})

    rc = e.call("render.compare", width=96, height=64, samples=2,
                seed=7,
                camera={"projection": "perspective",
                        "eye": VIEWS["full"][0],
                        "target": VIEWS["full"][1], "up": [0, 1, 0],
                        "focal_mm": 50, "sensor_width_mm": 36,
                        "near": 0.1, "far": 100},
                lights=LIGHTS, environment=False, reflections=False)
    evidence["render_compare"] = {"pass": rc["pass"],
                                  "exact": rc["exact"]}
    check("render_compare_exact", rc["pass"] and rc["exact"],
          evidence["render_compare"])
finally:
    e.close()

# Quality gate: identical frames pass, injected faults fail.
e = Engine()
try:
    fixture = {"name": "pbr-fixture", "domain": "character",
               "brief_version": "brief/1", "seed": 7,
               "engine_build": "blood", "renderer": "path/2",
               "camera": "side", "resolution": [256, 171],
               "frames": 4, "passes": ["linear", "preview", "id"],
               "assets": [{"name": "rider", "permission": "owned"}],
               "expected_digest": "exp-pbr"}

    def qframe(i, level):
        return {"index": i, "digest": f"f{i}",
                "luminance": [level] * 4, "id_mask": [1, 1, 2, 2],
                "normals": [0, 0, 1] * 4, "assets": ["rider"],
                "timestamp": i}

    frames = {"frames": [qframe(i, 0.3 + 0.02 * i) for i in range(4)]}
    e.call("quality.bind",
           asset={"commit": "pbr-detail", "fixtures": [fixture]})
    same = e.call("quality.compare", fixture="pbr-fixture",
                  baseline=frames, candidate=frames)
    injected = e.call("quality.compare", baseline=frames,
                      candidate=frames,
                      inject=["incorrect_normals", "flicker",
                              "color_mismatch"])
    evidence["quality"] = {
        "identical_passed": same["passed"],
        "injected_passed": injected["passed"],
        "injected_failed": [c["name"] for c in injected["checks"]
                            if c["status"] == "fail"]}
    check("quality_gate_discriminates",
          same["passed"] and not injected["passed"],
          evidence["quality"])
finally:
    e.close()

failed = [c for c in checks if not c["ok"]]
print(json.dumps({"checks": checks, "evidence": evidence,
                  "passed": len(checks) - len(failed),
                  "failed": [c["name"] for c in failed]},
                 indent=1, default=str))
sys.exit(1 if failed else 0)
