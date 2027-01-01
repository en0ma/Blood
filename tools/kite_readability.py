"""Replay the Kite material comparison at selected poses using the public protocol."""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/trials/kite"
ENGINE = os.environ.get("BLOOD_ENGINE", str(ROOT / "app"))


def read(name):
    return json.loads((DATA / name).read_text())


def serve(steps):
    requests = [dict(jsonrpc="2.0", id=i, method=op, params=params)
                for i, (op, params) in enumerate(steps)]
    proc = subprocess.run([ENGINE, "serve"], text=True, stdout=subprocess.PIPE,
                          input="".join(json.dumps(r) + "\n" for r in requests), check=True)
    replies = proc.stdout.splitlines()
    if len(replies) != len(requests):
        raise RuntimeError(f"Expected {len(requests)} replies, received {len(replies)}")
    results = []
    for request, line in zip(requests, replies):
        reply = json.loads(line)
        if reply.get("id") != request["id"] or "result" not in reply:
            raise RuntimeError(f"{request['method']} failed: {reply}")
        results.append(reply["result"])
    return results


def open_project(path):
    return "project.open_file", dict(path=str(path), expected_revision=0)


def build_bound_project(folder):
    original, bound = folder / "original.json", folder / "bound.json"
    original.write_bytes(gzip.decompress((DATA / "kite.json.gz").read_bytes()))
    sculpt = read("region.json")
    for view, offset in zip(sculpt["views"], (0, 512)):
        png = (DATA / f"cheeks-{offset}.png").read_bytes()
        view["png_base64"] = base64.b64encode(png).decode()
    steps = [open_project(original)]
    revision = sculpt["expected_revision"]
    contacts = read("contacts.json")
    for obj in contacts["details"]:
        steps.append(("deform.add", dict(object=obj, kind="surface", target=2,
                                         rate=1, expected_revision=revision)))
        revision += 1
    steps.append(("rig.sculpt_commit", dict(sculpt, expected_revision=revision, contacts=contacts)))
    steps.append(("project.save_file", dict(path=str(bound))))
    serve(steps)
    return bound, revision + 2


def measure(path, revision, frames, darker):
    take = read("visibility.json")
    view = read("camera.jsonl")["params"]
    view["camera"]["eye"][0] = 0
    view.update(width=512, height=512, exposure=1,
                readability=dict(read("readability.json"), report_only=True))
    steps = [open_project(path)]
    if darker:
        steps.append(("material.update", dict(expected_revision=revision, material=22,
                                              base=[0.1512, 0.02548, 0.0042])))
        revision += 1
    start = len(steps)
    for frame in frames:
        steps.append(("animate.evaluate", dict(expected_revision=revision,
                                              animation=take["animation"], time=frame/take["fps"])))
        steps.append(("render.image", view))
        revision += 1
    return [r["readability"]["subjects"] for r in serve(steps)[start+1::2]]


def compare(frames, original, darker):
    limits = read("readability.json")
    samples = []
    for frame, before, after in zip(frames, original, darker, strict=True):
        for obj, a, b in zip(limits["objects"], before, after, strict=True):
            if a["object"] != obj or b["object"] != obj:
                raise ValueError(f"Unexpected subject at frame {frame}, expected {obj}")
            if (a["pixels"], a["edge_pairs"]) != (b["pixels"], b["edge_pairs"]):
                raise ValueError(f"Coverage changed at frame {frame} for object {obj}")
            samples.append(dict(frame=frame, object=obj, pixels=a["pixels"],
                                edge_pairs=a["edge_pairs"], original=a["strong_pairs"],
                                darker=b["strong_pairs"], original_status=a["status"],
                                darker_status=b["status"]))
    summary = {}
    for variant in ("original", "darker"):
        failures = [s for s in samples if s[variant + "_status"] != "ok"]
        summary[variant] = dict(failed_object_frames=len(failures),
                                failed_frames=sorted({s["frame"] for s in failures}))
    return dict(limits=limits, summary=summary, samples=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="*", type=int, metavar="FRAME",
                        help="Unique frame numbers from 0 to 48 (default 0 14 19 32 48)")
    frames = parser.parse_args().frames or [0, 14, 19, 32, 48]
    if len(set(frames)) != len(frames) or any(f not in range(49) for f in frames):
        parser.error("Choose distinct frames from 0 to 48")
    with tempfile.TemporaryDirectory() as tmp:
        path, revision = build_bound_project(Path(tmp))
        original = measure(path, revision, frames, False)
        darker = measure(path, revision, frames, True)
        print(json.dumps(compare(frames, original, darker), indent=2))


if __name__ == "__main__":
    main()
