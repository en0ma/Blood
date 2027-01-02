#!/usr/bin/env python3
"""Gate B motion-design title fixture (external-agent example).

Builds a five-second broadcast title purely through generic protocol
operations (synthetic glyf font generated in-tool + font.import +
text.create_glyphs centred per-glyph objects, cloner + time
effector, staggered position/rotation keyframes), renders 120
frames at 24 fps through the deterministic render.sequence
pipeline, and proves:

  * chunked sequence job (with cancel/resume) == one-shot manifest
  * authored save mid-sequence, fresh-process reopen, second half ==
    full sequence; scrubbed single frames == manifest entries
  * seeking (frame 119 then 0) == sequential playback digests
  * a hidden-title defect is detected from manifest + AOV evidence
    and repaired on a preview branch preserving unrelated IDs
  * wording/timing revision after reload: in-place key retime and
    per-glyph wording edit on branches change frame digests while
    authored source keys/wording stay untouched after discard
  * filled glyphs are defect-clean (inspect.defects == 0), unlike
    the v1 stroke-font title's glyph-joint intersections

Frame images are not transported; the per-frame AOV manifest
(digests, coverage, depth range, object/material presence) is the
evidence, and any frame re-renders deterministically on demand.

Usage: python3 tools/gate_b_title.py [--engine ./app] [--json]
Exit code 0 only when every assertion passes.
"""

import argparse
import base64
import struct
import collections
import hashlib
import json
import statistics
import subprocess
import sys
import time

WIDTH, HEIGHT, SAMPLES, SEED = 96, 54, 1, 7
FRAMES, FPS_NUM, FPS_DEN = 120, 24, 1
CAMERA = {"projection": "perspective", "eye": [0, 1.7, 7.5],
          "target": [0, 1.35, 0], "up": [0, 1, 0], "focal_mm": 32,
          "sensor_width_mm": 36, "near": 0.1, "far": 100}
LIGHTS = [
    {"kind": "directional", "direction": [-0.4, -0.8, -0.45],
     "color": [1, 0.95, 0.9], "intensity": 2.6},
    {"kind": "point", "position": [3.5, 3.5, 4.5],
     "color": [0.7, 0.8, 1], "intensity": 18},
]
SEQ = dict(width=WIDTH, height=HEIGHT, samples=SAMPLES, seed=SEED,
           camera=CAMERA, lights=LIGHTS, animation=0, cloners=[0],
           fps_num=FPS_NUM, fps_den=FPS_DEN)
REQUIRED_OPS = {"protocol.discover", "font.import", "font.inspect",
                "text.measure", "text.create_glyphs", "text.inspect",
                "text.set_content", "animate.edit_keys",
                "object.create_box",
                "material.preset", "material.assign",
                "mograph.create_cloner", "mograph.add_effector",
                "animate.create", "animate.bind", "animate.sample",
                "render.sequence", "observe.buffers", "render.image",
                "project.save", "project.open", "branch.create",
                "branch.commit", "branch.discard", "scene.undo",
                "object.set_visible", "scene.describe",
                "inspect.defects", "job.submit", "job.poll",
                "job.cancel", "job.resume"}


# --- Synthetic glyf font (generated in-tool, no bundled font) -----
# Block-letter outlines for the title + wording-edit letters.
# unitsPerEm=1000, cap height 700, advance 700 (space 300).
_GLYPHS = {
    ".notdef": ([[(50, 0), (550, 0), (550, 700), (50, 700)]], 700),
    " ": ([], 300),
    "A": ([[(0, 0), (300, 700), (600, 0)],
           [(220, 180), (380, 180), (300, 420)]], 700),
    "B": ([[(0, 0), (600, 0), (600, 700), (0, 700)],
           [(150, 400), (150, 580), (450, 580), (450, 400)],
           [(150, 120), (150, 300), (450, 300), (450, 120)]], 700),
    "D": ([[(0, 0), (400, 0), (600, 200), (600, 500), (400, 700), (0, 700)],
           [(150, 180), (150, 520), (350, 520), (450, 400), (450, 300),
            (350, 180)]], 700),
    "L": ([[(0, 0), (600, 0), (600, 180), (180, 180), (180, 700),
            (0, 700)]], 700),
    "O": ([[(150, 0), (450, 0), (600, 150), (600, 550), (450, 700),
            (150, 700), (0, 550), (0, 150)],
           [(200, 180), (200, 520), (400, 520), (400, 180)]], 700),
    "V": ([[(0, 700), (180, 700), (300, 180), (420, 700), (600, 700),
            (380, 0), (220, 0)]], 700),
}
_GLYPH_ORDER = [".notdef", " ", "A", "B", "D", "L", "O", "V"]
_KERN = {("L", "O"): -40, ("O", "O"): -20, ("B", "L"): -20}


def _u16(v):
    return struct.pack(">H", v & 0xFFFF)


def _i16(v):
    return struct.pack(">h", v)


def _u32(v):
    return struct.pack(">I", v & 0xFFFFFFFF)


def encode_test_font(outlines, order, kerning):
    """Minimal TrueType (glyf, cmap format 4, kern format 0)."""
    glyphs = [outlines[name] for name in order]
    # glyf + loca (long format)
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
    # cmap format 4: one segment per mapped char + terminator
    mapped = sorted((ord(name), i) for i, name in enumerate(order)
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
        (order.index(a), order.index(b), v)
        for (a, b), v in kerning.items())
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

    def sequence(self, engine, start, count, **options):
        result = engine.call("render.sequence", start_frame=start,
                             frame_count=count, **SEQ, **options)
        self.check(result["schema"] == "blood-sequence-manifest/1",
                   "manifest schema")
        self.check(result["frame_count"] == count
                   and len(result["frames"]) == count,
                   "manifest frame count")
        for i, entry in enumerate(result["frames"]):
            frame = start + i
            self.check(entry["index"] == i and entry["frame"] == frame,
                       f"frame numbering at {frame}")
            self.check(entry["time_num"] == frame * FPS_DEN
                       and entry["time_den"] == FPS_NUM,
                       f"exact rational time at frame {frame}")
            self.check(abs(entry["time"] - frame / FPS_NUM) < 1e-12,
                       f"frame time value at {frame}")
            self.check(entry["digest"].startswith("fnv1a64:")
                       and len(entry["digest"]) == 24,
                       f"digest format at frame {frame}")
            self.check(entry["valid_pixels"] > 0,
                       f"frame {frame} has visible geometry")
        return result

    def build(self, engine):
        discovered = engine.call("protocol.discover", limit=512)
        names = {op["name"] for op in discovered["operations"]}
        self.check(REQUIRED_OPS <= names,
                   f"discovery missing {REQUIRED_OPS - names}")
        self.check("render.sequence" in discovered["session"]["job_methods"],
                   "render.sequence advertised as job method")
        self.evidence["discovered_ops"] = discovered["total"]
        self.evidence["protocol_version"] = discovered["version"]

        backdrop = engine.call("object.create_box", guard=True,
                               size=[14, 7, 0.2], origin=[0, 2.2, -1.6])
        ground = engine.call("object.create_box", guard=True,
                             size=[14, 0.2, 8], origin=[0, -0.1, 2])
        imported = engine.call("font.import", guard=True,
                               data_base64=encode_test_font(_GLYPHS, _GLYPH_ORDER, _KERN))
        self.check(imported["font"] == 0 and imported["glyphs"] == 8
                   and imported["mapped"] == 7
                   and imported["kern_pairs"] == 3,
                   f"font import {imported}")
        font_info = engine.call("font.inspect", font=0)
        self.check(font_info["digest"] == imported["digest"],
                   "font digest stable")
        measured = engine.call("text.measure", font=0, text="BLOOD",
                               size=1.4)
        width = measured["width"]
        self.check(measured["glyphs"] == 5 and 3.0 < width < 6.0,
                   f"title measure {measured}")
        title = engine.call(
            "text.create_glyphs", guard=True, font=0, text="BLOOD",
            size=1.4, depth=0.22, bevel=0.03,
            origin=[-width / 2.0, 1.05, 0])
        glyph_ids = title["objects"]
        self.check(glyph_ids == [2, 3, 4, 5, 6],
                   f"glyph object IDs {glyph_ids}")
        self.check(all(f > 20 for f in title["faces"]),
                   f"glyph faces {title['faces']}")
        origins = title["origins"]
        self.check(all(origins[i][0] < origins[i + 1][0]
                       for i in range(4)),
                   f"glyph origins increase {origins}")
        for i, glyph_id in enumerate(glyph_ids):
            record = engine.call("text.inspect", object=glyph_id)
            self.check(record["text"] == "BLOOD"[i]
                       and record["glyph_index"] == i
                       and record["font"] == 0,
                       f"glyph record {i}: {record}")
        accent = engine.call("object.create_box", guard=True,
                             size=[0.22, 0.22, 0.22], origin=[0, 0.55, 0])
        self.check((backdrop["object"], ground["object"],
                    accent["object"]) == (0, 1, 7),
                   "authored object IDs")

        materials = {}
        for preset in ("rubber", "ceramic", "brushed_metal"):
            materials[preset] = engine.call(
                "material.preset", guard=True, preset=preset)["material"]
        for target in (0, 1):
            engine.call("material.assign", guard=True, object=target,
                        material=materials["rubber"])
        for target in glyph_ids:
            engine.call("material.assign", guard=True, object=target,
                        material=materials["ceramic"])
        engine.call("material.assign", guard=True, object=7,
                    material=materials["brushed_metal"])

        cloner = engine.call("mograph.create_cloner", guard=True,
                             source=7, distribution="linear", count=9,
                             step=[0.55, 0, 0], center=[-2.2, 0, 0],
                             seed=42)
        self.check(cloner["clones"] == 9, "cloner clone count")
        engine.call("mograph.add_effector", guard=True, cloner=0,
                    kind="time", strength=1, offset=[0, 0.35, 0],
                    frequency=0.5, phase=0, phase_step=0.7)

        animation = engine.call("animate.create", guard=True)
        self.check(animation["animation"] == 0, "animation ID")
        # Per-glyph staggered settle + in-place rotation; accent
        # material emission pulses. Binding order per glyph:
        # position.y, rotation.z, rotation.x (indices 3i, 3i+1, 3i+2).
        for i, glyph_id in enumerate(glyph_ids):
            base_y = origins[i][1]
            start = i * 0.12
            settle = 1.25 + start
            engine.call("animate.bind", guard=True, animation=0,
                        channel="position.y", target=glyph_id,
                        layers=[{"weight": 1, "mode": "override", "keys": [
                            {"time": 0, "value": base_y - 0.55,
                             "interp": "bezier", "out_tangent": 0},
                            {"time": settle, "value": base_y + 0.08,
                             "interp": "bezier"},
                            {"time": settle + 0.75, "value": base_y,
                             "interp": "linear"},
                            {"time": 5, "value": base_y,
                             "interp": "linear"}]}])
            tilt = -0.35 if i % 2 == 0 else 0.35
            engine.call("animate.bind", guard=True, animation=0,
                        channel="rotation.z", target=glyph_id,
                        layers=[{"weight": 1, "mode": "override", "keys": [
                            {"time": 0, "value": tilt, "interp": "bezier",
                             "out_tangent": 0},
                            {"time": settle, "value": 0,
                             "interp": "linear"},
                            {"time": 5, "value": 0, "interp": "linear"}]}])
            engine.call("animate.bind", guard=True, animation=0,
                        channel="rotation.x", target=glyph_id,
                        layers=[{"weight": 1, "mode": "override", "keys": [
                            {"time": 0, "value": 0.25, "interp": "bezier",
                             "out_tangent": 0},
                            {"time": settle, "value": 0,
                             "interp": "linear"},
                            {"time": 5, "value": 0, "interp": "linear"}]}])
        engine.call("animate.bind", guard=True, animation=0,
                    channel="material.emission.r",
                    target=materials["brushed_metal"],
                    layers=[{"weight": 1, "mode": "override", "keys": [
                        {"time": 0, "value": 0.1, "interp": "linear"},
                        {"time": 2.5, "value": 0.9, "interp": "linear"},
                        {"time": 5, "value": 0.1, "interp": "linear"}]}])
        sampled = engine.call("animate.sample", animation=0, time=0)
        values = [v["value"] for v in sampled["values"]]
        self.check(len(values) == 16, f"binding count {len(values)}")
        self.check(abs(values[1] - (-0.35)) < 1e-9
                   and abs(values[2] - 0.25) < 1e-9,
                   f"rotation keys sample at t=0: {values[:3]}")
        described = engine.call("scene.describe")
        ids = [o["object"] for o in described["objects"]]
        self.check(ids == list(range(17)), f"object IDs {ids}")
        defects = engine.call("inspect.defects")
        # Filled glyphs are watertight: the whole title scene is
        # defect-clean (v1 stroke title reported 512 joint defects).
        self.check(defects["defects"] == [],
                   f"title defects {defects['defects'][:3]}")
        self.evidence["title_defects"] = 0
        self.evidence["object_ids"] = ids
        self.evidence["glyph_ids"] = glyph_ids
        self.evidence["glyph_faces"] = title["faces"]
        self.evidence["glyph_origins"] = origins
        self.evidence["font_digest"] = imported["digest"]
        self.evidence["title_width"] = width
        self.evidence["build_revision"] = engine.revision

    def first_half_and_save(self, engine):
        # Chunked sequence job for frames 0..59 with cancel/resume;
        # per-poll timing gives measured per-frame cost.
        submit = engine.call(
            "job.submit", method="render.sequence",
            params=dict(SEQ, start_frame=0, frame_count=60),
            chunk_size=10)
        self.check(submit["cost"]["unit"] == "frames"
                   and submit["cost"]["units_total"] == 60,
                   "sequence job units")
        job = submit["job"]
        polls = 0
        while True:
            started = time.perf_counter()
            poll = engine.call("job.poll", job=job, chunks=1)
            elapsed = (time.perf_counter() - started) * 1000.0
            polls += 1
            if poll["state"] == "running":
                self.frame_ms.append(elapsed / 10.0)
                if polls == 2:
                    cancelled = engine.call("job.cancel", job=job)
                    self.check(cancelled["state"] == "cancelled"
                               and cancelled["cost"]["units_done"] == 20,
                               "cancel checkpoint at 20 frames")
                    resumed = engine.call("job.resume", job=job)
                    self.check(resumed["state"] in ("queued", "running"),
                               "resume after cancel")
                continue
            self.check(poll["state"] == "completed",
                       f"job state {poll['state']}")
            self.frame_ms.append(elapsed / 10.0)
            first_half = poll["result"]
            break
        self.check(first_half["frame_count"] == 60
                   and first_half["hierarchy_builds"] == 1,
                   "first half built hierarchy once")
        self.check(first_half["hierarchy_refits"] >= 1,
                   "first half refit hierarchy across frames")
        digests = [f["digest"] for f in first_half["frames"]]
        self.check(len(set(digests)) >= 40,
                   "title motion changes frame digests")
        self.evidence["first_half"] = {
            "manifest_digest": first_half["manifest_digest"],
            "hierarchy_builds": first_half["hierarchy_builds"],
            "hierarchy_refits": first_half["hierarchy_refits"],
            "distinct_digests": len(set(digests)),
        }

        saved = engine.call("project.save", camera=CAMERA,
                            timebase=[FPS_DEN, FPS_NUM])
        self.evidence["document"] = {
            "bytes": len(saved["document"].encode()),
            "digest": saved["digest"],
            "project_id": saved["project_id"],
            "objects": saved["objects"],
            "animations": saved["animations"],
            "cloners": saved["cloners"],
        }
        return first_half, saved["document"]

    def second_half_and_proofs(self, engine, document, first_half):
        opened = engine.call("project.open", guard=True, data=document)
        self.check(opened["objects"] == 17
                   and opened["animations"] == 1
                   and opened["cloners"] == 1, "reopened counts")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "stable IDs after mid-sequence reopen")

        started = time.perf_counter()
        second_half = self.sequence(engine, 60, 60)
        second_ms = (time.perf_counter() - started) * 1000.0
        started = time.perf_counter()
        full = self.sequence(engine, 0, FRAMES)
        full_ms = (time.perf_counter() - started) * 1000.0
        self.frame_ms.append(full_ms / FRAMES)

        joined = ([f["digest"] for f in first_half["frames"]]
                  + [f["digest"] for f in second_half["frames"]])
        full_digests = [f["digest"] for f in full["frames"]]
        self.check(joined == full_digests,
                   "save/reopen halves == full 120-frame sequence")
        self.check(full["hierarchy_builds"] == 1
                   and full["hierarchy_refits"] >= 1,
                   "full sequence hierarchy build/refit")
        self.check(full["frames"][119]["time_num"] == 119
                   and full["frames"][119]["time_den"] == 24,
                   "frame 119 exact time 119/24")
        end = self.sequence(engine, 120, 1)
        self.check(end["frames"][0]["time"] == 5.0,
                   "frame 120 is exactly t=5s")

        # Scrub/seek equivalence: single frames out of order.
        for frame in (119, 0, 90, 37):
            scrub = self.sequence(engine, frame, 1)
            self.check(scrub["frames"][0]["digest"]
                       == full_digests[frame],
                       f"scrubbed frame {frame} == sequential")
        self.evidence["full"] = {
            "manifest_digest": full["manifest_digest"],
            "total_valid_pixels": full["total_valid_pixels"],
            "hierarchy_builds": full["hierarchy_builds"],
            "hierarchy_refits": full["hierarchy_refits"],
            "distinct_digests": len(set(full_digests)),
            "second_half_ms": round(second_ms, 3),
            "full_ms": round(full_ms, 3),
            "first_digest": full_digests[0],
            "mid_digest": full_digests[60],
            "last_digest": full_digests[119],
        }
        return full

    def defect_and_repair(self, engine, full):
        frame = 60
        baseline = full["frames"][frame]
        engine.call("object.set_visible", guard=True, object=4,
                    visible=False)
        defect_revision = engine.revision
        broken = self.sequence(engine, frame, 1)["frames"][0]
        self.check(broken["digest"] != baseline["digest"],
                   "defect changes frame digest")
        # Backdrop fills the frame, so valid_pixels can stay flat;
        # presence counts are the defect signal here.
        self.check(broken["objects_present"]
                   < baseline["objects_present"],
                   "defect drops object presence")
        self.check(broken["materials_present"]
                   <= baseline["materials_present"],
                   "defect does not add materials")
        described = engine.call("scene.describe")
        hidden = [o["object"] for o in described["objects"]
                  if not o["visible"]]
        self.check(hidden == [4], f"defect object via describe {hidden}")
        observed = engine.call(
            "observe.buffers", width=WIDTH, height=HEIGHT, samples=1,
            seed=SEED, camera=CAMERA, lights=LIGHTS,
            buffers=["object_ids"])
        objects = collections.Counter(observed["object_ids"])
        self.check(objects[4] == 0, "glyph absent from object AOV")
        self.check(all(objects[i] > 0 for i in (0, 1)),
                   "backdrop/ground still present")

        repair = engine.call("branch.create", name="repair")
        self.check(repair["base_revision"] == defect_revision,
                   "repair branch base")
        engine.call("object.set_visible", object=4, visible=True,
                    branch="repair",
                    expected_revision=repair["base_revision"])
        fixed = engine.call("render.sequence", branch="repair",
                            start_frame=frame, frame_count=1, **SEQ)
        self.check(fixed["frames"][0]["digest"] == baseline["digest"],
                   "branch repair restores exact frame digest")
        engine.call("branch.commit", name="repair")
        described = engine.call("scene.describe")
        self.check([o["object"] for o in described["objects"]]
                   == self.evidence["object_ids"],
                   "IDs preserved through defect/repair")
        restored = self.sequence(engine, frame, 1)
        self.check(restored["frames"][0]["digest"] == baseline["digest"],
                   "committed repair restores frame on mainline")
        self.evidence["defect"] = {
            "object": 4, "frame": frame,
            "valid_pixels_before": baseline["valid_pixels"],
            "valid_pixels_after": broken["valid_pixels"],
            "objects_before": baseline["objects_present"],
            "objects_after": broken["objects_present"],
            "materials_before": baseline["materials_present"],
            "materials_after": broken["materials_present"],
        }

    def retime_after_reload(self, engine, full):
        # Wording/timing revision after reload, in place: retime
        # glyph B's settle keys and reword glyph D -> A on preview
        # branches; frames change, authored source stays untouched
        # after discard, mainline digests unchanged.
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        source_values = [v["value"] for v in sampled["values"]]

        retime = engine.call("branch.create", name="retime")
        edited = engine.call(
            "animate.edit_keys", branch="retime",
            expected_revision=retime["base_revision"],
            animation=0, binding=0, op="retime", dt=0.25,
            time_factor=1.0)
        retimed = engine.call(
            "render.sequence", branch="retime", start_frame=30,
            frame_count=1, **SEQ)
        self.check(retimed["frames"][0]["digest"]
                   != full["frames"][30]["digest"],
                   "in-place retime changes frame 30")
        engine.call("branch.discard", name="retime")
        sampled = engine.call("animate.sample", animation=0, time=1.25)
        self.check([v["value"] for v in sampled["values"]]
                   == source_values,
                   "authored source keys unchanged by branch retime")
        again = self.sequence(engine, 30, 1)
        self.check(again["frames"][0]["digest"]
                   == full["frames"][30]["digest"],
                   "mainline frame unchanged after retime discard")

        reword = engine.call("branch.create", name="reword")
        changed = engine.call(
            "text.set_content", branch="reword",
            expected_revision=reword["base_revision"],
            object=6, text="A")
        self.check(changed["object"] == 6, "glyph wording edit ID")
        record = engine.call("text.inspect", branch="reword", object=6)
        self.check(record["text"] == "A"
                   and record["glyph_index"] == 4,
                   f"branch glyph record {record}")
        reworded = engine.call(
            "render.sequence", branch="reword", start_frame=90,
            frame_count=1, **SEQ)
        self.check(reworded["frames"][0]["digest"]
                   != full["frames"][90]["digest"],
                   "per-glyph wording edit changes frame 90")
        engine.call("branch.discard", name="reword")
        record = engine.call("text.inspect", object=6)
        self.check(record["text"] == "D",
                   "mainline wording unchanged after reword discard")
        again = self.sequence(engine, 90, 1)
        self.check(again["frames"][0]["digest"]
                   == full["frames"][90]["digest"],
                   "mainline frame unchanged after reword discard")
        # M16 temporal motion blur on a title frame: 180-degree
        # shutter changes the digest and reports motion statistics.
        blurred = engine.call(
            "render.sequence", start_frame=12, frame_count=1,
            shutter_seconds=1.0 / 48.0, shutter_phase=0.5,
            temporal_samples=4, **SEQ)
        entry = blurred["frames"][0]
        self.check(entry["digest"] != full["frames"][12]["digest"],
                   "motion blur changes frame 12 digest")
        self.check(entry.get("motion_valid_pixels", 0) > 0
                   and entry.get("max_motion_px", 0) > 0,
                   f"motion statistics {entry}")
        self.evidence["motion_blur"] = {
            "frame": 12, "shutter_seconds": 1.0 / 48.0,
            "temporal_samples": 4,
            "motion_valid_pixels": entry["motion_valid_pixels"],
            "mean_motion_px": entry["mean_motion_px"],
            "max_motion_px": entry["max_motion_px"],
            "blurred_digest": entry["digest"],
            "still_digest": full["frames"][12]["digest"],
        }
        self.evidence["retime"] = {
            "frame": 30,
            "retimed_digest": retimed["frames"][0]["digest"],
            "authored_digest": full["frames"][30]["digest"],
            "reword_frame": 90,
            "reworded_digest": reworded["frames"][0]["digest"],
            "authored_wording_digest": full["frames"][90]["digest"],
        }

    def run(self):
        engine = Engine(self.engine_path, self.transcript)
        try:
            self.phase("build", lambda: self.build(engine))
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
                    engine, document, first_half))
            self.phase("defect_and_repair",
                       lambda: self.defect_and_repair(engine, full))
            self.phase("retime_after_reload",
                       lambda: self.retime_after_reload(engine, full))
        finally:
            engine.close()
        per_frame = self.frame_ms
        self.evidence["timing"] = {
            "width": WIDTH, "height": HEIGHT, "samples": SAMPLES,
            "frames": FRAMES, "fps": FPS_NUM / FPS_DEN,
            "per_frame_ms_median": round(statistics.median(per_frame), 3),
            "per_frame_ms_min": round(min(per_frame), 3),
            "per_frame_ms_max": round(max(per_frame), 3),
            "full_sequence_ms": self.evidence["full"]["full_ms"],
            "note": "shared-VM wall time incl. process IPC; "
                    "not a dedicated-hardware p95",
        }
        return {
            "schema": "gate-b-title/1",
            "status": "pass",
            "assertions": self.assertions,
            "ops": len(self.transcript),
            "phases": self.phases,
            "evidence": self.evidence,
            "transcript_sha256": hashlib.sha256(
                json.dumps(self.transcript, sort_keys=True)
                .encode()).hexdigest(),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    fixture = Fixture(args.engine)
    try:
        report = fixture.run()
    except FixtureFailure as failure:
        print(f"gate-b-title: FAIL: {failure}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        timing = report["evidence"]["timing"]
        print(f"gate-b-title: pass "
              f"({report['assertions']} assertions, {report['ops']} ops, "
              f"120 frames median {timing['per_frame_ms_median']} ms/frame, "
              f"full {timing['full_sequence_ms']} ms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
