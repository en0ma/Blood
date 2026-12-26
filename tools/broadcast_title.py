#!/usr/bin/env python3
"""M29 broadcast/title design fixture (external-agent example).

Builds a broadcast lower-third package purely through generic
protocol operations: synthetic glyf font generated in-tool +
font.import, filled per-glyph name (text.create_glyphs), filled
role line (text.create), strap/accent/rule boxes, a spline-swept
ribbon + filled text-on-spline "LIVE" bug, custom + preset
materials, and a stored physical camera. Proves:

  * broadcast framing: camera.guides action/title/graphics safe
    rectangles, thirds and 2.39 crop at 1920x1080 are exact, and
    camera.project places strap, name, role and bug corners
    inside title-safe (strap below the lower third line, bug
    above the upper third line)
  * 48-frame 24 fps title sequence (strap slide-in, staggered
    glyph settle, role slide, accent emission pulse, camera
    focal push): chunked job with cancel/resume == one-shot,
    authored save mid-sequence + fresh-process reopen halves ==
    full manifest, scrubbed frames == sequential digests
  * hidden-role defect detected from describe + object AOV +
    frame digest, repaired on a preview branch preserving
    unrelated IDs, racing commit conflicts, undo/redo, stale
    write rejected, final PNG/HDR byte-identical to baseline
  * role wording revision (HOST -> GUEST) on a branch changes
    the frame; mainline wording/digest unchanged after discard

Usage: python3 tools/broadcast_title.py [--engine ./app] [--json]
       [--report PATH] [--render PNG] [--hdr HDR]
Exit code 0 only when every assertion passes.
"""

import argparse
import base64
import collections
import hashlib
import json
import statistics
import struct
import subprocess
import sys
import time

WIDTH, HEIGHT, SAMPLES, SEED = 128, 72, 1, 17
FRAMES, FPS = 48, 24
CAMERA = {"eye": [0, 0, 8], "target": [0, 0, 0], "up": [0, 1, 0],
          "focal_mm": 35, "sensor_width_mm": 36,
          "sensor_height_mm": 20.25, "aperture_fstop": 8,
          "focus_distance_m": 8, "iso": 100, "near": 0.1, "far": 100}
LIGHTS = [
    {"kind": "directional", "direction": [-0.3, -0.5, -0.8],
     "color": [1, 0.97, 0.92], "intensity": 2.4},
    {"kind": "point", "position": [3, 2.5, 5],
     "color": [0.75, 0.85, 1], "intensity": 14},
]
SEQ = dict(width=WIDTH, height=HEIGHT, samples=SAMPLES, seed=SEED,
           camera_id=0, lights=LIGHTS, animation=0,
           fps_num=FPS, fps_den=1, shutter_seconds=0)
NAME = "MARA VOSS"
ROLE = "HOST"
# Authored layout (meters, z=0 plane): strap x[-3.4,0.6],
# y[-1.925,-0.975]; bug plate centre (2.9,1.45) size 1.5x0.55.
STRAP = {"size": [4.0, 0.95, 0.08], "origin": [-1.4, -1.45, 0]}
REQUIRED_OPS = {"protocol.discover", "font.import", "font.inspect",
                "text.measure", "text.create", "text.create_glyphs",
                "text.on_spline", "text.inspect", "text.set_content",
                "spline.create", "spline.inspect", "spline.sample",
                "spline.sweep", "object.create_box",
                "material.create", "material.preset", "material.assign",
                "camera.add", "camera.list", "camera.describe",
                "camera.guides", "camera.project",
                "animate.create", "animate.bind", "animate.sample",
                "render.sequence", "observe.buffers", "render.image",
                "project.save", "project.open", "branch.create",
                "branch.commit", "branch.discard", "scene.undo",
                "scene.redo", "object.set_visible", "scene.describe",
                "inspect.defects", "job.submit", "job.poll",
                "job.cancel", "job.resume"}


# --- Synthetic glyf font (generated in-tool, no bundled font) -----
# Block-letter outlines for the package wording + revision letters.
# unitsPerEm=1000, cap height 700, advance 700 (space 300).
_GLYPHS = {
    ".notdef": ([[(50, 0), (550, 0), (550, 700), (50, 700)]], 700),
    " ": ([], 300),
    "A": ([[(0, 0), (300, 700), (600, 0)],
           [(220, 180), (380, 180), (300, 420)]], 700),
    "E": ([[(0, 0), (0, 700), (600, 700), (600, 540), (180, 540),
            (180, 430), (500, 430), (500, 280), (180, 280),
            (180, 160), (600, 160), (600, 0)]], 700),
    "G": ([[(600, 700), (0, 700), (0, 0), (600, 0), (600, 320),
            (330, 320), (330, 190), (430, 190), (430, 150),
            (170, 150), (170, 550), (600, 550)]], 700),
    "H": ([[(0, 0), (0, 700), (180, 700), (180, 430), (420, 430),
            (420, 700), (600, 700), (600, 0), (420, 0), (420, 250),
            (180, 250), (180, 0)]], 700),
    "I": ([[(0, 700), (600, 700), (600, 540), (390, 540), (390, 160),
            (600, 160), (600, 0), (0, 0), (0, 160), (210, 160),
            (210, 540), (0, 540)]], 700),
    "L": ([[(0, 0), (600, 0), (600, 180), (180, 180), (180, 700),
            (0, 700)]], 700),
    "M": ([[(0, 0), (0, 700), (150, 700), (300, 450), (450, 700),
            (600, 700), (600, 0), (450, 0), (450, 400), (300, 200),
            (150, 400), (150, 0)]], 700),
    "O": ([[(150, 0), (450, 0), (600, 150), (600, 550), (450, 700),
            (150, 700), (0, 550), (0, 150)],
           [(200, 180), (200, 520), (400, 520), (400, 180)]], 700),
    "R": ([[(0, 0), (0, 700), (450, 700), (600, 550), (600, 350),
            (450, 300), (600, 0), (420, 0), (300, 280), (150, 280),
            (150, 0)],
           [(150, 430), (150, 560), (420, 560), (450, 500),
            (420, 430)]], 700),
    "S": ([[(0, 0), (600, 0), (600, 440), (180, 440), (180, 520),
            (600, 520), (600, 700), (0, 700), (0, 260), (420, 260),
            (420, 180), (0, 180)]], 700),
    "T": ([[(0, 700), (600, 700), (600, 520), (390, 520), (390, 0),
            (210, 0), (210, 520), (0, 520)]], 700),
    "U": ([[(0, 700), (180, 700), (180, 150), (420, 150), (420, 700),
            (600, 700), (600, 0), (0, 0)]], 700),
    "V": ([[(0, 700), (180, 700), (300, 180), (420, 700), (600, 700),
            (380, 0), (220, 0)]], 700),
}
_GLYPH_ORDER = [".notdef", " "] + sorted(
    name for name in _GLYPHS if len(name) == 1 and name != " ")
_KERN = {("V", "O"): -40, ("A", "R"): -20, ("L", "I"): -20}


def _u16(v):
    return struct.pack(">H", v & 0xFFFF)


def _i16(v):
    return struct.pack(">h", v)


def _u32(v):
    return struct.pack(">I", v & 0xFFFFFFFF)


def synthetic_font_base64():
    """Minimal TrueType (glyf, cmap format 4, kern format 0)."""
    glyphs = [_GLYPHS[name] for name in _GLYPH_ORDER]
    glyf = b""
    loca = []
    for contours, _advance in glyphs:
        loca.append(len(glyf))
        if not contours:
            continue
        points = [pt for contour in contours for pt in contour]
        xs = [pt[0] for pt in points]
        ys = [pt[1] for pt in points]
        ends = []
        total = 0
        for contour in contours:
            total += len(contour)
            ends.append(total - 1)
        blob = _i16(len(contours)) + _i16(min(xs)) + _i16(min(ys))
        blob += _i16(max(xs)) + _i16(max(ys))
        for end in ends:
            blob += _u16(end)
        blob += _u16(0)  # instructions
        blob += bytes([0x01] * len(points))  # on-curve, int16 deltas
        prev = 0
        for x in xs:
            blob += _i16(x - prev)
            prev = x
        prev = 0
        for y in ys:
            blob += _i16(y - prev)
            prev = y
        if len(blob) % 2:
            blob += b"\0"
        glyf += blob
    loca.append(len(glyf))
    loca_blob = b"".join(_u32(off) for off in loca)
    mapped = sorted((ord(name), i) for i, name in enumerate(_GLYPH_ORDER)
                    if len(name) == 1)
    segs = [(cp, cp, gid - cp) for cp, gid in mapped]
    segs.append((0xFFFF, 0xFFFF, 1))
    seg_count = len(segs)
    cmap4 = _u16(4) + _u16(16 + 8 * seg_count) + _u16(0)
    cmap4 += _u16(seg_count * 2) + _u16(0) + _u16(0) + _u16(0)
    cmap4 += b"".join(_u16(end) for _s, end, _d in segs)
    cmap4 += _u16(0)
    cmap4 += b"".join(_u16(start) for start, _e, _d in segs)
    cmap4 += b"".join(_i16(delta) for _s, _e, delta in segs)
    cmap4 += b"".join(_u16(0) for _ in segs)
    cmap = _u16(0) + _u16(1) + _u16(3) + _u16(1) + _u32(12) + cmap4
    head = bytearray(54)
    struct.pack_into(">I", head, 12, 0x5F0F3CF5)
    struct.pack_into(">H", head, 18, 1000)  # unitsPerEm
    struct.pack_into(">h", head, 50, 1)  # loca long format
    hhea = bytearray(36)
    struct.pack_into(">h", hhea, 4, 800)
    struct.pack_into(">h", hhea, 6, -200)
    struct.pack_into(">H", hhea, 34, len(glyphs))
    hmtx = b"".join(_u16(adv) + _i16(0) for _c, adv in glyphs)
    maxp = _u32(0x00010000) + _u16(len(glyphs)) + bytes(26)
    kern_pairs = sorted(
        (_GLYPH_ORDER.index(a), _GLYPH_ORDER.index(b), v)
        for (a, b), v in _KERN.items())
    kern_sub = _u16(0) + _u16(14 + 6 * len(kern_pairs)) + _u16(0x0001)
    kern_sub += _u16(len(kern_pairs)) + _u16(0) + _u16(0) + _u16(0)
    for left, right, value in kern_pairs:
        kern_sub += _u16(left) + _u16(right) + _i16(value)
    kern = _u16(0) + _u16(1) + kern_sub
    tables = [(b"cmap", cmap), (b"glyf", glyf), (b"head", bytes(head)),
              (b"hhea", bytes(hhea)), (b"hmtx", hmtx),
              (b"kern", kern), (b"loca", loca_blob), (b"maxp", maxp)]
    offset = 12 + 16 * len(tables)
    directory = b""
    body = b""
    for tag, blob in tables:
        if offset % 4:
            pad = 4 - offset % 4
            body += b"\0" * pad
            offset += pad
        directory += tag + _u32(0) + _u32(offset) + _u32(len(blob))
        body += blob
        offset += len(blob)
    header = _u32(0x00010000) + _u16(len(tables)) + _u16(0) * 3
    return base64.b64encode(header + directory + body).decode()


class FixtureFailure(Exception):
    pass


class Engine:
    """One engine process speaking line-delimited JSON-RPC (serve)."""

    def __init__(self, path, transcript):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.transcript = transcript

    def call(self, _method, guard=False, expect_error=None, **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": _method, "params": params}
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        ms = (time.perf_counter() - started) * 1000.0
        if not line:
            raise FixtureFailure(
                f"{_method}: engine closed stdout; stderr: "
                f"{self.proc.stderr.read()[:400]}")
        response = json.loads(line)
        self.transcript.append({"method": _method, "ms": round(ms, 3)})
        if response.get("id") != self.next_id:
            raise FixtureFailure(f"{_method}: id mismatch {response}")
        if "error" in response:
            code = response["error"]["code"]
            if expect_error is not None and code == expect_error:
                return response["error"]
            raise FixtureFailure(
                f"{_method}: error {code} {response['error']}")
        if expect_error is not None:
            raise FixtureFailure(
                f"{_method}: expected error {expect_error}, got success")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            self.revision = result["revision"]
        return result

    def close(self):
        try:
            self.proc.stdin.close()
            code = self.proc.wait(timeout=30)
        except Exception:
            self.proc.kill()
            code = self.proc.wait()
        if code != 0:
            raise FixtureFailure(f"engine exit code {code}")


class Fixture:
    def __init__(self, engine_path):
        self.engine_path = engine_path
        self.transcript = []
        self.assertions = 0
        self.phases = {}
        self.evidence = {}
        self.frame_ms = []
        self.render_ms = []

    def check(self, condition, message):
        self.assertions += 1
        if not condition:
            raise FixtureFailure(message)

    def phase(self, name, fn):
        started = time.perf_counter()
        ops_before = len(self.transcript)
        result = fn()
        self.phases[name] = {
            "ms": round((time.perf_counter() - started) * 1000.0, 3),
            "ops": len(self.transcript) - ops_before,
        }
        return result

    def sequence(self, engine, start, count, **extra):
        result = engine.call("render.sequence", start_frame=start,
                             frame_count=count, **dict(SEQ, **extra))
        self.check(result["schema"] == "blood-sequence-manifest/1",
                   "manifest schema")
        self.check(result["frame_count"] == count
                   and len(result["frames"]) == count,
                   "manifest frame count")
        for i, entry in enumerate(result["frames"]):
            frame = start + i
            self.check(entry["index"] == i and entry["frame"] == frame,
                       f"frame numbering at {frame}")
            self.check(entry["time_num"] == frame
                       and entry["time_den"] == FPS,
                       f"exact rational time at frame {frame}")
            self.check(abs(entry["time"] - frame / FPS) < 1e-12,
                       f"frame time value at {frame}")
            self.check(entry["digest"].startswith("fnv1a64:")
                       and len(entry["digest"]) == 24,
                       f"digest format at frame {frame}")
            self.check(entry["valid_pixels"] > 0,
                       f"frame {frame} has visible geometry")
        return result

    def render(self, engine, fmt="png"):
        started = time.perf_counter()
        result = engine.call("render.image", width=WIDTH, height=HEIGHT,
                             samples=2, seed=SEED, camera_id=0,
                             lights=LIGHTS, format=fmt, curve="aces")
        self.render_ms.append(
            (time.perf_counter() - started) * 1000.0)
        data = base64.b64decode(result["image_base64"])
        self.check(len(data) == result["bytes"] and len(data) > 500,
                   f"{fmt} payload {len(data)}")
        if fmt == "png":
            self.check(data[:8] == b"\x89PNG\r\n\x1a\n", "PNG magic")
        if fmt == "hdr":
            self.check(data[:2] == b"#?", "HDR magic")
        return result, data

    def aov_count(self, engine, object_id, **extra):
        observed = engine.call(
            "observe.buffers", width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera_id=0, lights=LIGHTS,
            buffers=["object_ids", "material_ids"], **extra)
        objects = collections.Counter(observed["object_ids"])
        materials = collections.Counter(observed["material_ids"])
        return objects[object_id], materials, observed

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=256)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.evidence["discovered_ops"] = discovered["total"]
        self.evidence["protocol_version"] = discovered["version"]

        # Broadcast framing guides at delivery resolution.
        guides = engine.call("camera.guides", camera=CAMERA,
                             width=1920, height=1080, aspect=2.39)
        for key, fraction in (("action_safe", 0.93),
                              ("title_safe", 0.90),
                              ("graphics_safe", 0.95)):
            rect = guides[key]
            self.check(abs(rect["x"] - 1920 * (1 - fraction) / 2) < 1e-6
                       and abs(rect["y"]
                               - 1080 * (1 - fraction) / 2) < 1e-6
                       and abs(rect["width"] - 1920 * fraction) < 1e-6
                       and abs(rect["height"] - 1080 * fraction) < 1e-6,
                       f"{key} rect {rect}")
        self.check(guides["thirds"] == [640, 1280, 360, 720],
                   f"thirds {guides['thirds']}")
        crop = guides["crop"]
        self.check(abs(crop["width"] - 1920) < 1e-6
                   and abs(crop["height"] - 1920 / 2.39) < 1e-6
                   and abs(crop["y"]
                           - (1080 - 1920 / 2.39) / 2) < 1e-6,
                   f"2.39 crop {crop}")
        self.evidence["guides"] = guides

        backdrop = engine.call("object.create_box", guard=True,
                               size=[12, 6.75, 0.2], origin=[0, 0, -1.2])
        strap = engine.call("object.create_box", guard=True, **STRAP)
        accent = engine.call("object.create_box", guard=True,
                             size=[0.08, 0.95, 0.1],
                             origin=[-3.32, -1.45, 0.02])
        rule = engine.call("object.create_box", guard=True,
                           size=[4.0, 0.045, 0.1],
                           origin=[-1.4, -0.95, 0.02])
        bug_plate = engine.call("object.create_box", guard=True,
                                size=[1.5, 0.55, 0.08],
                                origin=[2.9, 1.45, 0])
        self.check([backdrop["object"], strap["object"],
                    accent["object"], rule["object"],
                    bug_plate["object"]] == [0, 1, 2, 3, 4],
                   "package box IDs")

        imported = engine.call("font.import", guard=True,
                               data_base64=synthetic_font_base64())
        self.check(imported["font"] == 0
                   and imported["glyphs"] == len(_GLYPH_ORDER)
                   and imported["mapped"] == len(_GLYPH_ORDER) - 1
                   and imported["kern_pairs"] == 3,
                   f"font import {imported}")
        font_info = engine.call("font.inspect", font=0)
        self.check(font_info["digest"] == imported["digest"],
                   "font digest stable")
        measured = engine.call("text.measure", font=0, text=NAME,
                               size=0.42)
        name_width = measured["width"]
        self.check(measured["glyphs"] == 8 and 2.0 < name_width < 3.4,
                   f"name measure {measured}")
        name = engine.call("text.create_glyphs", guard=True, font=0,
                           text=NAME, size=0.42, depth=0.05, bevel=0.003,
                           origin=[-3.15, -1.28, 0.08])
        glyph_ids = name["objects"]
        self.check(glyph_ids == list(range(5, 13)),
                   f"name glyph IDs {glyph_ids}")
        self.check(all(f > 20 for f in name["faces"]),
                   f"name glyph faces {name['faces']}")
        letters = [c for c in NAME if c != " "]
        for i, glyph_id in enumerate(glyph_ids):
            record = engine.call("text.inspect", object=glyph_id)
            self.check(record["text"] == letters[i]
                       and record["font"] == 0,
                       f"name glyph record {i}: {record}")
        role_measured = engine.call("text.measure", font=0, text=ROLE,
                                    size=0.22)
        role = engine.call("text.create", guard=True, font=0, text=ROLE,
                           size=0.22, depth=0.04, bevel=0.002,
                           origin=[-3.15, -1.78, 0.08])
        self.check(role["object"] == 13, f"role ID {role}")
        record = engine.call("text.inspect", object=13)
        self.check(record["text"] == ROLE and record["font"] == 0,
                   f"role record {record}")

        # Spline bug: arc ribbon sweep + filled LIVE on the arc.
        spline = engine.call(
            "spline.create", guard=True, kind=3,
            points=[[2.25, 1.18, 0.1], [2.55, 1.02, 0.1],
                    [2.9, 0.98, 0.1], [3.25, 1.02, 0.1],
                    [3.55, 1.18, 0.1]])
        self.check(spline["spline"] == 0, f"spline ID {spline}")
        inspected = engine.call("spline.inspect", spline=0)
        self.check(inspected["points"] == 5
                   and 1.2 < inspected["length"] < 1.8,
                   f"spline inspect {inspected}")
        samples = engine.call("spline.sample", spline=0, count=9)
        points = samples["points"]
        self.check(len(points) == 9
                   and points[0][0] < points[4][0] < points[8][0],
                   f"spline samples {points}")
        ribbon = engine.call(
            "spline.sweep", guard=True, spline=0,
            profile=[[-0.03, -0.03], [0.03, -0.03], [0.03, 0.03],
                     [-0.03, 0.03]], segments=48)
        self.check(ribbon["object"] == 14, f"ribbon ID {ribbon}")
        live = engine.call("text.on_spline", guard=True, font=0,
                           text="LIVE", spline=0, size=0.26, depth=0.04,
                           segments=64, start=0.18)
        self.check(live["object"] == 15, f"live ID {live}")
        record = engine.call("text.inspect", object=15)
        self.check(record["text"] == "LIVE" and record["font"] == 0,
                   f"live record {record}")

        materials = {}
        custom = {
            "backdrop": {"base": [0.03, 0.06, 0.14], "roughness": 0.95},
            "strap": {"base": [0.02, 0.02, 0.03], "roughness": 0.55},
            "accent": {"base": [0.9, 0.35, 0.05], "roughness": 0.4,
                       "emission": [0.55, 0.16, 0.02]},
            "bug": {"base": [0.65, 0.04, 0.05], "roughness": 0.45,
                    "emission": [0.18, 0.01, 0.01]},
            "role": {"base": [0.85, 0.88, 0.92], "roughness": 0.6},
        }
        for key, params in custom.items():
            materials[key] = engine.call(
                "material.create", guard=True, **params)["material"]
        for preset in ("brushed_metal", "ceramic", "emissive_panel"):
            materials[preset] = engine.call(
                "material.preset", guard=True, preset=preset)["material"]
        assign = {0: "backdrop", 1: "strap", 2: "accent",
                  3: "brushed_metal", 4: "bug", 13: "role",
                  14: "emissive_panel", 15: "ceramic"}
        for glyph_id in glyph_ids:
            assign[glyph_id] = "ceramic"
        for target in sorted(assign):
            engine.call("material.assign", guard=True, object=target,
                        material=materials[assign[target]])

        camera = engine.call("camera.add", guard=True, camera=CAMERA)
        self.check(camera["camera_id"] == 0, f"camera {camera}")
        described_cam = engine.call("camera.describe", camera=CAMERA)
        self.check(abs(described_cam["aperture_diameter_mm"] - 35 / 8) < 1e-9,
                   f"camera optics {described_cam}")

        # Safe-area proof: projected package corners inside
        # title-safe at 1920x1080; strap in lower third, bug in
        # upper third (v grows downward).
        title_safe = guides["title_safe"]
        corners = {
            "strap_tl": [-3.4, -0.975, 0.04],
            "strap_br": [0.6, -1.925, 0.04],
            "name_tl": [-3.15, -0.86, 0.1],
            "name_br": [-3.15 + name_width, -1.28, 0.1],
            "role_br": [-3.15 + role_measured["width"], -1.78, 0.1],
            "bug_tl": [2.15, 1.725, 0.04],
            "bug_br": [3.65, 1.175, 0.04],
        }
        projected = {}
        for key, point in corners.items():
            p = engine.call("camera.project", camera=CAMERA,
                            point=point, width=1920, height=1080)
            projected[key] = {"u": p["u"], "v": p["v"]}
            self.check(p["in_frame"]
                       and title_safe["x"] <= p["u"]
                       <= title_safe["x"] + title_safe["width"]
                       and title_safe["y"] <= p["v"]
                       <= title_safe["y"] + title_safe["height"],
                       f"{key} inside title-safe: {p}")
        self.check(projected["strap_tl"]["v"] > guides["thirds"][3],
                   "strap below lower-third line")
        self.check(projected["bug_br"]["v"] < guides["thirds"][2],
                   "bug above upper-third line")
        self.evidence["projected_corners"] = projected

        animation = engine.call("animate.create", guard=True)
        self.check(animation["animation"] == 0, "animation ID")

        def bind(channel, target, keys):
            engine.call("animate.bind", guard=True, animation=0,
                        channel=channel, target=target,
                        layers=[{"weight": 1, "mode": "override",
                                 "keys": keys}])

        def slide(final_x, start=0.0, end=0.5):
            return [{"time": start, "value": final_x - 1.6,
                     "interp": "bezier", "out_tangent": 0},
                    {"time": end, "value": final_x, "interp": "linear"},
                    {"time": 2, "value": final_x, "interp": "linear"}]

        bind("position.x", 1, slide(-1.4))
        bind("position.x", 2, slide(-3.32))
        bind("position.x", 3, slide(-1.4))
        origins = name["origins"]
        for i, glyph_id in enumerate(glyph_ids):
            base_y = origins[i][1]
            settle = 0.45 + i * 0.07
            bind("position.y", glyph_id, [
                {"time": 0, "value": base_y - 0.3, "interp": "bezier",
                 "out_tangent": 0},
                {"time": settle, "value": base_y + 0.03,
                 "interp": "bezier"},
                {"time": settle + 0.4, "value": base_y,
                 "interp": "linear"},
                {"time": 2, "value": base_y, "interp": "linear"}])
            bind("rotation.z", glyph_id, [
                {"time": 0, "value": -0.18 if i % 2 == 0 else 0.18,
                 "interp": "bezier", "out_tangent": 0},
                {"time": settle, "value": 0, "interp": "linear"},
                {"time": 2, "value": 0, "interp": "linear"}])
        bind("position.x", 13, [
            {"time": 0, "value": -4.6, "interp": "bezier",
             "out_tangent": 0},
            {"time": 0.35, "value": -4.6, "interp": "bezier"},
            {"time": 0.9, "value": -3.15, "interp": "linear"},
            {"time": 2, "value": -3.15, "interp": "linear"}])
        bind("material.emission.r", materials["accent"], [
            {"time": 0, "value": 0.2, "interp": "linear"},
            {"time": 1, "value": 0.9, "interp": "linear"},
            {"time": 2, "value": 0.2, "interp": "linear"}])
        bind("position.y", 4, [
            {"time": 0, "value": 1.45, "interp": "bezier"},
            {"time": 1, "value": 1.52, "interp": "bezier"},
            {"time": 2, "value": 1.45, "interp": "linear"}])
        bind("camera.focal_mm", 0, [
            {"time": 0, "value": 35, "interp": "linear"},
            {"time": 2, "value": 38, "interp": "linear"}])
        sampled = engine.call("animate.sample", animation=0, time=0)
        values = [v["value"] for v in sampled["values"]]
        self.check(len(values) == 23, f"binding count {len(values)}")
        self.check(abs(values[0] - (-3.0)) < 1e-9
                   and abs(values[-1] - 35) < 1e-9,
                   f"slide/focal keys at t=0: {values[0]}, {values[-1]}")

        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.check(ids == list(range(16)), f"object IDs {ids}")
        defects = engine.call("inspect.defects")
        # Per-glyph name objects are watertight; the only findings
        # are disconnected components inside the multi-glyph role
        # and LIVE text objects (one shell per letter, by design).
        unexpected = [d for d in defects["defects"]
                      if not (d["kind"] == "disconnected_component"
                              and d["object"] in (13, 15))]
        self.check(unexpected == [],
                   f"package defects {unexpected[:3]}")
        self.evidence["defect_findings"] = len(defects["defects"])
        role_pixels, material_counts, _obs = self.aov_count(engine, 13)
        self.check(role_pixels > 10, f"role AOV pixels {role_pixels}")
        for target in (1, 2, 4, 5, 14, 15):
            pixels, _m, _o = self.aov_count(engine, target)
            self.check(pixels > 0, f"object {target} AOV pixels")
        self.check(len([m for m, c in material_counts.items()
                        if c > 0]) >= 6,
                   f"material separation {dict(material_counts)}")
        _r, baseline_png = self.render(engine)
        _r, baseline_hdr = self.render(engine, fmt="hdr")
        self.evidence.update({
            "object_ids": ids, "glyph_ids": glyph_ids,
            "role_object": 13, "live_object": 15,
            "font_digest": imported["digest"],
            "name_width": name_width,
            "role_width": role_measured["width"],
            "spline_length": inspected["length"],
            "role_pixels": role_pixels,
            "baseline": {
                "png_sha256": hashlib.sha256(baseline_png).hexdigest(),
                "hdr_sha256": hashlib.sha256(baseline_hdr).hexdigest(),
                "png_bytes": len(baseline_png),
                "hdr_bytes": len(baseline_hdr),
            },
            "build_revision": engine.revision,
        })
        return baseline_png, baseline_hdr

    def first_half_and_save(self, engine):
        submit = engine.call(
            "job.submit", method="render.sequence",
            params=dict(SEQ, start_frame=0, frame_count=24),
            chunk_size=8)
        self.check(submit["cost"]["unit"] == "frames"
                   and submit["cost"]["units_total"] == 24,
                   "sequence job units")
        job = submit["job"]
        polls = 0
        while True:
            started = time.perf_counter()
            poll = engine.call("job.poll", job=job, chunks=1)
            elapsed = (time.perf_counter() - started) * 1000.0
            polls += 1
            self.frame_ms.append(elapsed / 8.0)
            if poll["state"] == "running":
                if polls == 1:
                    cancelled = engine.call("job.cancel", job=job)
                    self.check(cancelled["state"] == "cancelled"
                               and cancelled["cost"]["units_done"] == 8,
                               "cancel checkpoint at 8 frames")
                    resumed = engine.call("job.resume", job=job)
                    self.check(resumed["state"] in ("queued", "running"),
                               "resume after cancel")
                continue
            self.check(poll["state"] == "completed",
                       f"job state {poll['state']}")
            first_half = poll["result"]
            break
        digests = [f["digest"] for f in first_half["frames"]]
        self.check(len(set(digests)) >= 20,
                   "title motion changes frame digests")
        saved = engine.call("project.save", camera={
            "projection": "perspective", "eye": CAMERA["eye"],
            "target": CAMERA["target"], "up": CAMERA["up"],
            "focal_mm": 35, "sensor_width_mm": 36,
            "near": 0.1, "far": 100}, timebase=[1, FPS])
        self.evidence["document"] = {
            "bytes": len(saved["document"].encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"],
            "objects": saved["objects"],
            "animations": saved["animations"],
        }
        self.evidence["first_half"] = {
            "manifest_digest": first_half["manifest_digest"],
            "distinct_digests": len(set(digests)),
        }
        return first_half, saved["document"]

    def second_half_and_proofs(self, engine, document, first_half,
                               baseline_png):
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == 16
                   and opened["animations"] == 1, "reopened counts")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "stable IDs after mid-sequence reopen")
        cameras = engine.call("camera.list")
        self.check(cameras["active_camera_id"] == 0,
                   f"camera survives reopen {cameras}")
        record = engine.call("text.inspect", object=13)
        self.check(record["text"] == ROLE, "role wording after reopen")
        _r, png = self.render(engine)
        self.check(png == baseline_png,
                   "render identical after reopen")

        started = time.perf_counter()
        second_half = self.sequence(engine, 24, 24)
        second_ms = (time.perf_counter() - started) * 1000.0
        started = time.perf_counter()
        full = self.sequence(engine, 0, FRAMES)
        full_ms = (time.perf_counter() - started) * 1000.0
        self.frame_ms.append(full_ms / FRAMES)
        joined = ([f["digest"] for f in first_half["frames"]]
                  + [f["digest"] for f in second_half["frames"]])
        full_digests = [f["digest"] for f in full["frames"]]
        self.check(joined == full_digests,
                   "save/reopen halves == full 48-frame sequence")
        self.check(len(set(full_digests)) >= 40,
                   "sequence digests mostly distinct")
        end = self.sequence(engine, FRAMES, 1)
        self.check(end["frames"][0]["time"] == 2.0,
                   "frame 48 is exactly t=2s")
        for frame in (47, 0, 36, 11):
            scrub = self.sequence(engine, frame, 1)
            self.check(scrub["frames"][0]["digest"]
                       == full_digests[frame],
                       f"scrubbed frame {frame} == sequential")
        self.evidence["full"] = {
            "manifest_digest": full["manifest_digest"],
            "total_valid_pixels": full["total_valid_pixels"],
            "distinct_digests": len(set(full_digests)),
            "second_half_ms": round(second_ms, 3),
            "full_ms": round(full_ms, 3),
            "first_digest": full_digests[0],
            "mid_digest": full_digests[24],
            "last_digest": full_digests[47],
        }
        return full

    def defect_and_repair(self, engine, full, baseline_png,
                          baseline_hdr):
        frame = 36
        baseline = full["frames"][frame]
        engine.call("object.set_visible", guard=True, object=13,
                    visible=False)
        defect_revision = engine.revision
        broken = self.sequence(engine, frame, 1)["frames"][0]
        self.check(broken["digest"] != baseline["digest"],
                   "defect changes frame digest")
        described = engine.call("scene.describe")
        hidden = [o["object"] for o in described["objects"]
                  if not o["visible"]]
        self.check(hidden == [13], f"defect object via describe {hidden}")
        role_pixels, _m, _o = self.aov_count(engine, 13)
        self.check(role_pixels == 0, "role absent from object AOV")
        strap_pixels, _m, _o = self.aov_count(engine, 1)
        self.check(strap_pixels > 0, "strap still present")

        repair = engine.call("branch.create", name="repair")
        self.check(repair["base_revision"] == defect_revision,
                   "repair branch base")
        racer = engine.call("branch.create", name="racer")
        engine.call("object.set_visible", object=13, visible=True,
                    branch="repair",
                    expected_revision=repair["base_revision"])
        fixed = engine.call("render.sequence", branch="repair",
                            start_frame=frame, frame_count=1, **SEQ)
        self.check(fixed["frames"][0]["digest"] == baseline["digest"],
                   "branch repair restores exact frame digest")
        engine.call("object.set_visible", object=1, visible=False,
                    branch="racer",
                    expected_revision=racer["base_revision"])
        engine.call("branch.commit", name="repair")
        conflict = engine.call("branch.commit", name="racer",
                               expect_error=-32006)
        self.check(conflict["code"] == -32006, "racing commit conflict")
        engine.call("branch.discard", name="racer")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"]
                   and all(o["visible"] for o in described["objects"]),
                   "IDs preserved through defect/repair")
        engine.call("scene.undo", guard=True)
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]
                    if not o["visible"]] == [13],
                   "undo returns to defect state")
        engine.call("scene.redo", guard=True)
        stale = engine.call("object.set_visible",
                            expected_revision=defect_revision,
                            object=13, visible=False,
                            expect_error=-32001)
        self.check(stale["code"] == -32001, "stale write rejected")
        restored = self.sequence(engine, frame, 1)
        self.check(restored["frames"][0]["digest"] == baseline["digest"],
                   "committed repair restores frame on mainline")
        _r, png = self.render(engine)
        _r, hdr = self.render(engine, fmt="hdr")
        self.check(png == baseline_png and hdr == baseline_hdr,
                   "final PNG/HDR byte-identical to baseline")
        self.evidence["defect"] = {
            "object": 13, "frame": frame,
            "role_pixels_before": self.evidence["role_pixels"],
            "role_pixels_after": 0,
            "objects_before": baseline["objects_present"],
            "objects_after": broken["objects_present"],
        }
        self.evidence["final"] = {
            "png_sha256": hashlib.sha256(png).hexdigest(),
            "hdr_sha256": hashlib.sha256(hdr).hexdigest(),
        }
        return png, hdr

    def reword_after_reload(self, engine, full):
        reword = engine.call("branch.create", name="reword")
        changed = engine.call(
            "text.set_content", branch="reword",
            expected_revision=reword["base_revision"],
            object=13, text="GUEST")
        self.check(changed["object"] == 13, "role wording edit ID")
        record = engine.call("text.inspect", branch="reword", object=13)
        self.check(record["text"] == "GUEST",
                   f"branch role record {record}")
        reworded = engine.call("render.sequence", branch="reword",
                               start_frame=36, frame_count=1, **SEQ)
        self.check(reworded["frames"][0]["digest"]
                   != full["frames"][36]["digest"],
                   "role wording edit changes frame 36")
        engine.call("branch.discard", name="reword")
        record = engine.call("text.inspect", object=13)
        self.check(record["text"] == ROLE,
                   "mainline wording unchanged after reword discard")
        again = self.sequence(engine, 36, 1)
        self.check(again["frames"][0]["digest"]
                   == full["frames"][36]["digest"],
                   "mainline frame unchanged after reword discard")
        # Motion blur on the slide-in: 180-degree shutter at frame 6.
        blurred = engine.call(
            "render.sequence", start_frame=6, frame_count=1,
            **dict(SEQ, shutter_seconds=1.0 / 48.0, shutter_phase=0.5,
                   temporal_samples=4))
        entry = blurred["frames"][0]
        self.check(entry["digest"] != full["frames"][6]["digest"],
                   "motion blur changes frame 6 digest")
        self.check(entry.get("motion_valid_pixels", 0) > 0
                   and entry.get("max_motion_px", 0) > 0,
                   f"motion statistics {entry}")
        self.evidence["reword"] = {
            "frame": 36,
            "reworded_digest": reworded["frames"][0]["digest"],
            "authored_digest": full["frames"][36]["digest"],
        }
        self.evidence["motion_blur"] = {
            "frame": 6, "shutter_seconds": 1.0 / 48.0,
            "temporal_samples": 4,
            "motion_valid_pixels": entry["motion_valid_pixels"],
            "mean_motion_px": entry["mean_motion_px"],
            "max_motion_px": entry["max_motion_px"],
            "blurred_digest": entry["digest"],
            "still_digest": full["frames"][6]["digest"],
        }

    def run(self):
        engine = Engine(self.engine_path, self.transcript)
        try:
            baseline_png, baseline_hdr = self.phase(
                "build", lambda: self.build(engine))
            first_half, document = self.phase(
                "first_half_and_save",
                lambda: self.first_half_and_save(engine))
        finally:
            engine.close()
        engine = Engine(self.engine_path, self.transcript)
        try:
            full = self.phase(
                "second_half_and_proofs",
                lambda: self.second_half_and_proofs(
                    engine, document, first_half, baseline_png))
            png, hdr = self.phase(
                "defect_and_repair",
                lambda: self.defect_and_repair(
                    engine, full, baseline_png, baseline_hdr))
            self.phase("reword_after_reload",
                       lambda: self.reword_after_reload(engine, full))
        finally:
            engine.close()
        self.evidence["timing"] = {
            "width": WIDTH, "height": HEIGHT, "samples": SAMPLES,
            "frames": FRAMES, "fps": FPS,
            "per_frame_ms_median": round(
                statistics.median(self.frame_ms), 3),
            "render_ms_median": round(
                statistics.median(self.render_ms), 3),
            "full_sequence_ms": self.evidence["full"]["full_ms"],
            "note": "shared-VM wall time incl. process IPC; "
                    "not a dedicated-hardware p95",
        }
        return {
            "schema": "broadcast-title/1",
            "status": "pass",
            "assertions": self.assertions,
            "ops": len(self.transcript),
            "phases": self.phases,
            "evidence": self.evidence,
            "transcript_sha256": hashlib.sha256(
                json.dumps(self.transcript, sort_keys=True)
                .encode()).hexdigest(),
        }, png, hdr


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--render")
    parser.add_argument("--hdr")
    args = parser.parse_args(argv)
    fixture = Fixture(args.engine)
    png = hdr = None
    try:
        report, png, hdr = fixture.run()
    except FixtureFailure as failure:
        print(f"broadcast-title: FAIL: {failure}", file=sys.stderr)
        return 1
    if args.render and png is not None:
        with open(args.render, "wb") as fh:
            fh.write(png)
    if args.hdr and hdr is not None:
        with open(args.hdr, "wb") as fh:
            fh.write(hdr)
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        timing = report["evidence"]["timing"]
        print(f"broadcast-title: pass "
              f"({report['assertions']} assertions, {report['ops']} ops, "
              f"48 frames median {timing['per_frame_ms_median']} ms/frame, "
              f"full {timing['full_sequence_ms']} ms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
