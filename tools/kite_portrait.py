"""Build, verify and render the editable Kite portrait with the Blood CLI."""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/trials/kite"
ENGINE = os.environ.get("BLOOD_ENGINE", str(ROOT / "app"))
STUDY = DATA / "portrait"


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


def rebuild(folder):
    for source in ROOT.glob("*.blood"):
        shutil.copyfile(source, folder / source.name)
    shutil.copyfile(DATA / "kite.blood.in", folder / "kite.blood")
    shutil.copyfile(STUDY / "main.blood.in", folder / "main.blood")
    subprocess.run(["blood", "build"], cwd=folder, check=True)
    subprocess.run(["./app"], cwd=folder, check=True)
    model = folder / "kite.json"
    output = folder / "portrait.json"
    revision = json.loads(model.read_text())["payload"]["source_revision"] + 1
    steps = [open_project(model)]
    for material in json.loads((STUDY / "materials.json").read_text()):
        steps.append(("material.update", dict(material, expected_revision=revision)))
        # Updating surface detail is a second mutation.
        revision += 2 if "detail" in material else 1
    # Both ear shells share one gradient in their local UV space.
    gradient = dict(kind="gradient", a=[0.88, 0.153, 0.024], b=[0.06, 0.015, 0.006],
                    scale=1, extra=0)
    steps.append(("material.set_graph", dict(expected_revision=revision, material=14,
                                             nodes=[dict(kind="procedural", procedural=gradient)],
                                             outputs=dict(base=0))))
    revision += 1
    tracks = json.loads((STUDY / "tracks.json").read_text())
    steps.append(("animate.create", dict(expected_revision=revision)))
    steps.append(("animate.bind", dict(tracks, expected_revision=revision + 1)))
    revision += 1 + len(tracks["tracks"])
    steps.append(("animate.evaluate", dict(animation=0, time=0, expected_revision=revision)))
    steps.append(("project.save_file", dict(path=str(output))))
    serve(steps)
    return output


def verify(project, contacts=None):
    sweep = dict(animation=0, start_frame=0, frame_count=49, fps_num=24, fps_den=1,
                 max_stretch=2, closed_frames=[19, 20], closure_tolerance=1e-8)
    if contacts is not None:
        sweep["contacts"] = contacts
    report = serve([open_project(project), ("retopo.gaps", dict(rig=0, sweep=sweep))])[-1]
    if report["patches"] != 3 or report["fitted"] != 2 or report["failures"]:
        raise ValueError(f"Portrait rig failed: {report}")
    result = dict(frames=report["frames"], peak_stretch=report["peak_stretch"],
                  min_clearance_mm=1000 * report["min_clearance"])
    if contacts is not None:
        result["min_exposure_mm"] = 1000 * report["min_exposure"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Regenerate the authored model")
    parser.add_argument("--render", action="store_true", help="Render both portrait views")
    parser.add_argument("--output", type=Path, default=Path("kite-output"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "portrait.json"
        if args.rebuild:
            rebuild(Path(tmp))
        else:
            project.write_bytes(gzip.decompress((STUDY / "portrait.json.gz").read_bytes()))
        print(json.dumps(verify(project)), flush=True)
        if args.rebuild or args.render:
            args.output.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(project, args.output / project.name)
        if args.render:
            for view in ("front", "oblique"):
                request = json.loads((STUDY / (view + ".jsonl")).read_text())
                result = serve([open_project(project), (request["method"], request["params"])])[-1]
                (args.output / (view + ".png")).write_bytes(base64.b64decode(result["image_base64"]))


if __name__ == "__main__":
    main()
