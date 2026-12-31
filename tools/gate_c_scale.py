#!/usr/bin/env python3
"""Gate C scale/delivery consumer (#169/#170).

Independent external consumer: drives the engine only through
generic protocol ops, then verifies delivery with its own
Radiance HDR and OpenEXR decoders (no engine code). It builds a
10,000-clone shared-geometry scene, collects warm repetitions
of (a) a transform edit + cloner re-evaluation and (b) a 512px
preview render, and reports nearest-rank median/p95 against the
declared Gate C budgets (100 ms / 1000 ms). A budget miss is
reported as a miss; timings on shared hardware are evidence,
not a dedicated-hardware p95 claim, and no checkbox closes.

HDR delivery proof: the same animated scene is rendered to
Radiance .hdr and OpenEXR, decoded here, and checked for linear
range (components above 1.0), finite pixels, dimensions and
cross-format mean agreement. Animation is verified through a
render.sequence manifest whose frames must all differ.

Usage: python3 tools/gate_c_scale.py [--engine ./app]
    [--reps 30] [--clones 10000] [--json]
Exit 0 only when every deterministic assertion passes; budget
verdicts are reported in the JSON either way.
"""
import argparse
import base64
import json
import math
import struct
import subprocess
import sys
import time

CAMERA = {"projection": "perspective", "eye": [75, 60, 110],
          "target": [75, 0, 75], "up": [0, 1, 0], "focal_mm": 35,
          "sensor_width_mm": 36, "near": 0.1, "far": 500}
LIGHTS = [{"kind": "directional", "direction": [-0.5, -1, -0.3],
           "intensity": 6.0}]
BUDGETS = {"warm_edit_ms": 100.0, "preview_512_ms": 1000.0}
MIN_P95_SAMPLES = 30


class FixtureFailure(AssertionError):
    pass


def check(cond, message):
    if not cond:
        raise FixtureFailure(message)


def percentile(samples, pct):
    """Nearest-rank percentile, matching gate_c.blood."""
    ordered = sorted(samples)
    rank = math.ceil(pct / 100.0 * len(ordered))
    return ordered[max(1, min(rank, len(ordered))) - 1]


def summarize(samples, budget_ms):
    return {
        "samples": len(samples),
        "min_ms": round(min(samples), 3),
        "median_ms": round(percentile(samples, 50), 3),
        "p95_ms": round(percentile(samples, 95), 3),
        "max_ms": round(max(samples), 3),
        "budget_ms": budget_ms,
        "within_budget": percentile(samples, 95) <= budget_ms,
        "protocol_grade": len(samples) >= MIN_P95_SAMPLES,
    }


# --- Independent Radiance HDR decoder --------------------------

def decode_radiance(data):
    header, _, rest = data.partition(b"\n\n")
    check(header.startswith(b"#?"), "radiance magic")
    check(b"FORMAT=32-bit_rle_rgbe" in header, "radiance format")
    line, _, pixels = rest.partition(b"\n")
    parts = line.split()
    check(parts[0] == b"-Y" and parts[2] == b"+X", "radiance axes")
    height, width = int(parts[1]), int(parts[3])
    out = []
    pos = 0
    for _y in range(height):
        if 8 <= width <= 32767:
            check(pixels[pos:pos + 2] == b"\x02\x02", "rle marker")
            scan = pixels[pos + 2] * 256 + pixels[pos + 3]
            check(scan == width, "rle width")
            pos += 4
            channels = []
            for _c in range(4):
                values = []
                while len(values) < width:
                    count = pixels[pos]
                    pos += 1
                    if count > 128:
                        values.extend([pixels[pos]] * (count - 128))
                        pos += 1
                    else:
                        values.extend(pixels[pos:pos + count])
                        pos += count
                check(len(values) == width, "rle channel length")
                channels.append(values)
            for x in range(width):
                exp = channels[3][x]
                if exp == 0:
                    out.append((0.0, 0.0, 0.0))
                else:
                    scale = 2.0 ** (exp - 136)
                    out.append(tuple((channels[c][x] + 0.5) * scale
                                     for c in range(3)))
        else:
            for _x in range(width):
                r, g, b, exp = pixels[pos:pos + 4]
                pos += 4
                if exp == 0:
                    out.append((0.0, 0.0, 0.0))
                else:
                    scale = 2.0 ** (exp - 136)
                    out.append(((r + 0.5) * scale, (g + 0.5) * scale,
                                (b + 0.5) * scale))
    check(len(out) == width * height, "radiance pixel count")
    return width, height, out


# --- Independent OpenEXR decoder (scanline, uncompressed) -----

def decode_exr(data):
    check(data[:4] == b"v/1\x01", "exr magic")
    pos = 8
    attrs = {}
    while data[pos] != 0:
        end = data.index(b"\0", pos)
        name = data[pos:end].decode()
        pos = end + 1
        end = data.index(b"\0", pos)
        kind = data[pos:end].decode()
        pos = end + 1
        size = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        attrs[name] = (kind, data[pos:pos + size])
        pos += size
    pos += 1  # header terminator
    channels = []
    blob = attrs["channels"][1]
    cpos = 0
    while blob[cpos] != 0:
        end = blob.index(b"\0", cpos)
        name = blob[cpos:end].decode()
        cpos = end + 1
        pixel_type = struct.unpack_from("<i", blob, cpos)[0]
        cpos += 16  # type, pLinear+reserved, x/y sampling
        channels.append((name, pixel_type))
    box = struct.unpack_from("<4i", attrs["dataWindow"][1], 0)
    width = box[2] - box[0] + 1
    height = box[3] - box[1] + 1
    offsets = struct.unpack_from("<%dQ" % height, data, pos)
    pixels = [(0.0, 0.0, 0.0)] * (width * height)
    names = [name for name, _t in channels]
    for row, offset in enumerate(offsets):
        y, size = struct.unpack_from("<ii", data, offset)
        check(y == box[1] + row, "exr scanline y")
        cursor = offset + 8
        row_values = {}
        for name, pixel_type in channels:
            if pixel_type == 2:  # float
                values = struct.unpack_from("<%df" % width, data, cursor)
                cursor += 4 * width
            elif pixel_type == 1:  # half
                raw = struct.unpack_from("<%dH" % width, data, cursor)
                values = tuple(struct.unpack("<e", struct.pack("<H", v))[0]
                               for v in raw)
                cursor += 2 * width
            else:
                raise FixtureFailure(f"exr channel type {pixel_type}")
            row_values[name] = values
        check(cursor - offset - 8 == size, "exr chunk size")
        for x in range(width):
            pixels[row * width + x] = (row_values.get("R", [0] * width)[x],
                                       row_values.get("G", [0] * width)[x],
                                       row_values.get("B", [0] * width)[x])
    return width, height, pixels, names


def hdr_stats(width, height, pixels):
    check(all(math.isfinite(c) for px in pixels for c in px),
          "hdr finite")
    n = len(pixels)
    return {
        "width": width, "height": height, "pixels": n,
        "mean_rgb": [round(sum(px[c] for px in pixels) / n, 6)
                     for c in range(3)],
        "max_component": round(max(max(px) for px in pixels), 6),
        "hdr_fraction": round(
            sum(1 for px in pixels if max(px) > 1.0) / n, 6),
    }


class Engine:
    def __init__(self, path):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.ops = 0

    def call(self, method, guard=False, **params):
        self.next_id += 1
        self.ops += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": method, "params": params}
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        elapsed = (time.perf_counter() - started) * 1000.0
        check(line, f"{method}: engine closed stdout")
        response = json.loads(line)
        check("result" in response, f"{method}: {response.get('error')}")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            self.revision = result["revision"]
        return result, elapsed

    def close(self):
        result, _ = self.call("server.shutdown")
        check(self.proc.wait(timeout=30) == 0, "shutdown exit")
        check(result.get("shutdown"), "shutdown result")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--reps", type=int, default=30)
    parser.add_argument("--clones", type=int, default=10000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    check(args.reps >= 1, "reps")
    check(100 <= args.clones <= 10000 and args.clones % 100 == 0,
          "clones must factor into the 100-column grid")

    engine = Engine(args.engine)
    assertions = 0

    def ok(cond, message):
        nonlocal assertions
        assertions += 1
        check(cond, message)

    discover, _ = engine.call("protocol.discover", detail="names")
    names = {op["name"] if isinstance(op, dict) else op
             for op in discover.get("operations", [])}
    for required in ("object.create_box", "mograph.create_cloner",
                     "mograph.evaluate", "object.set_transform",
                     "render.image", "render.sequence",
                     "animate.create", "animate.bind"):
        ok(required in names, f"discover {required}")

    # 10k shared-geometry clones on a 100-column grid.
    engine.call("object.create_box", guard=True,
                size=[1, 1, 1], origin=[0, 0.5, 0])
    material, _ = engine.call(
        "material.create", guard=True, base=[0.8, 0.75, 0.7],
        roughness=0.4, emission=[2.0, 1.2, 0.6])
    engine.call("material.assign", guard=True, object=0,
                material=material.get("material", 0))
    created, build_ms = engine.call(
        "mograph.create_cloner", guard=True, source=0,
        distribution="grid", counts=[100, args.clones // 100, 1],
        step=[1.5, 0, 1.5], center=[0, 0, 0], seed=7)
    cloner = created.get("cloner", 0)
    described, _ = engine.call("scene.describe")
    objects = described.get("live_object_count",
                            described.get("object_count", 0))
    ok(objects >= args.clones, f"objects {objects} < clones")

    # Warm edit + evaluation repetitions (toggle source origin).
    warm = []
    for rep in range(args.reps):
        offset = 0.25 if rep % 2 else 0.0
        _r, edit_ms = engine.call(
            "object.set_transform", guard=True, object=0,
            transform={"x": [1, 0, 0], "y": [0, 1, 0],
                       "z": [0, 0, 1], "origin": [offset, 0.5, 0]})
        _r, eval_ms = engine.call(
            "mograph.evaluate", guard=True, cloner=cloner,
            time=rep / 24.0)
        warm.append(edit_ms + eval_ms)

    # First-useful 512px preview repetitions (production opt-in
    # lifts the 256px preview cap; 1 sample, draft env budget).
    preview = []
    for _rep in range(args.reps):
        result, ms = engine.call(
            "render.image", width=512, height=288, samples=1,
            production=True, env_samples=4, seed=7, camera=CAMERA, lights=LIGHTS,
            format="ppm")
        ok(result.get("width") == 512, "preview width")
        preview.append(ms)

    # HDR delivery on an animated scene, decoded independently.
    engine.call("animate.create", guard=True)
    engine.call("animate.bind", guard=True, animation=0,
                channel="position.y", target=0,
                layers=[{"weight": 1, "keys": [
                    {"time": 0, "value": 0.5},
                    {"time": 1, "value": 2.5}]}])
    sequence, _ = engine.call(
        "render.sequence", frame_count=8, fps_num=24, fps_den=1,
        animation=0, cloners=[cloner], width=64, height=36,
        samples=1, seed=7, camera=CAMERA, lights=LIGHTS)
    frames = sequence.get("frames", [])
    ok(len(frames) == 8, "sequence frames")
    digests = {frame.get("digest") for frame in frames}
    ok(len(digests) == 8, "sequence frames all differ")

    hdr_result, _ = engine.call(
        "render.image", width=128, height=72, samples=2, seed=7,
        camera=dict(CAMERA, eye=[12,9,16], target=[6,0,6]), lights=LIGHTS, environment=True,
        gi_bounces=2, gi_samples=8, format="hdr", curve="aces")
    exr_result, _ = engine.call(
        "render.image", width=128, height=72, samples=2, seed=7,
        camera=dict(CAMERA, eye=[12,9,16], target=[6,0,6]), lights=LIGHTS, environment=True,
        gi_bounces=2, gi_samples=8, format="exr", curve="aces")
    hdr_w, hdr_h, hdr_pixels = decode_radiance(
        base64.b64decode(hdr_result["image_base64"]))
    exr_w, exr_h, exr_pixels, exr_channels = decode_exr(
        base64.b64decode(exr_result["image_base64"]))
    ok((hdr_w, hdr_h) == (128, 72), "hdr dimensions")
    ok((exr_w, exr_h) == (128, 72), "exr dimensions")
    ok({"R", "G", "B"} <= set(exr_channels), "exr channels")
    hdr = hdr_stats(hdr_w, hdr_h, hdr_pixels)
    exr = hdr_stats(exr_w, exr_h, exr_pixels)
    ok(hdr["max_component"] > 1.0, "hdr linear range above 1")
    ok(exr["max_component"] > 1.0, "exr linear range above 1")
    for channel in range(3):
        scale = max(1.0, abs(exr["mean_rgb"][channel]))
        ok(abs(hdr["mean_rgb"][channel] - exr["mean_rgb"][channel])
           / scale < 0.05, "hdr/exr mean agreement")

    saved, _ = engine.call("project.save")
    document = saved.get("document", "")
    ok(len(document) > 0, "project save at scale")
    engine.close()

    report = {
        "schema": "gate-c-scale/1",
        "status": "pass",
        "assertions": assertions,
        "ops": engine.ops,
        "scale": {"clones": args.clones, "objects": objects,
                  "build_ms": round(build_ms, 3),
                  "project_bytes": len(document)},
        "budgets": {
            "warm_edit": summarize(warm, BUDGETS["warm_edit_ms"]),
            "preview_512": summarize(preview,
                                     BUDGETS["preview_512_ms"]),
        },
        "hdr": hdr,
        "exr": dict(exr, channels=exr_channels),
        "sequence": {"frames": len(frames),
                     "distinct_digests": len(digests)},
        "caveats": [
            "shared-hardware timings, not dedicated-hardware p95",
            "budget misses are reported, not hidden",
            "no acceptance checkbox closes on this fixture",
        ],
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"gate-c pass: {assertions} assertions, "
              f"warm p95 {report['budgets']['warm_edit']['p95_ms']}ms "
              f"(budget 100), preview p95 "
              f"{report['budgets']['preview_512']['p95_ms']}ms "
              f"(budget 1000)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FixtureFailure as error:
        print(f"gate-c FAIL: {error}", file=sys.stderr)
        sys.exit(1)
