#!/usr/bin/env python3
"""Architecture street feedback loop (public protocol only).

Assembles a storefront block + rider, then detect-repair evidence:
observation overview, mask visibility, composition, render.compare,
golden-hour render with brightness iteration. Usage:
  architecture_feedback_loop.py ENGINE OUTDIR
"""
import base64, json, os, struct, subprocess, sys, zlib

def png_pixels(data):
    """Minimal PNG decoder (8-bit RGB/RGBA, no interlace)."""
    pos, idat, w, h, ct = 8, b"", 0, 0, 2
    while pos < len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos+8])
        chunk = data[pos+8:pos+8+ln]
        if typ == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", chunk[:10])
        elif typ == b"IDAT":
            idat += chunk
        pos += 12 + ln
    raw = zlib.decompress(idat)
    ch = {0: 1, 2: 3, 6: 4}[ct]
    stride, out, prev = w * ch, [], bytearray(w * ch)
    p = 0
    for _ in range(h):
        f, line = raw[p], bytearray(raw[p+1:p+1+stride]); p += 1 + stride
        for i in range(stride):
            a = line[i-ch] if i >= ch else 0
            b, c = prev[i], (prev[i-ch] if i >= ch else 0)
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b-c), abs(a-c), abs(a+b-2*c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out.append(bytes(line)); prev = line
    return w, h, ch, out


def mean_luminance(png):
    w, h, ch, rows = png_pixels(png)
    total, n, dark = 0.0, 0, 0
    for row in rows:
        for i in range(0, len(row), ch):
            lum = (0.2126*row[i] + 0.7152*row[i+1] + 0.0722*row[i+2]) / 255
            total += lum; n += 1; dark += lum < 0.05
    return total / n, dark / n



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
               camera=CAM, format="png",
               sky={"preset": "golden_hour", "exposure_ev": ev})
    png = base64.b64decode(r["image_base64"])
    open(os.path.join(OUT, f"street-ev{ev:+.2f}.png"), "wb").write(png)
    mean, dark = mean_luminance(png)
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
