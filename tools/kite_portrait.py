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


def animation():
    for line in (DATA / "reaction.jsonl").read_text().splitlines():
        request = json.loads(line)
        params = request["params"]
        channel = params.get("channel")
        for layer in params.get("layers", []):
            for key in layer["keys"]:
                if channel == "rig.rotation.y":
                    # Bring the gaze inward while retaining the horizontal glance.
                    bias = -0.155 if params["joint"] == 2 else 0.155
                    key["value"] = key["value"] * 0.59 + bias
                elif channel == "rig.shape.4" and key["time"] in (0, 2):
                    key["value"] = 0.75
                elif channel == "rig.shape.5":
                    # Reduce the lip seal to leave room for the raised corners.
                    key["value"] *= 0.35
        yield request["method"], params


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
    for method, params in animation():
        steps.append((method, dict(params, expected_revision=revision)))
        revision += 1
    steps.append(("animate.evaluate", dict(animation=0, time=0, expected_revision=revision)))
    steps.append(("project.save_file", dict(path=str(output))))
    serve(steps)
    return output


def verify(project):
    revision = json.loads(project.read_text())["payload"]["source_revision"] + 1
    steps = [open_project(project)]
    for frame in range(49):
        steps.append(("animate.evaluate", dict(animation=0, time=frame / 24,
                                               expected_revision=revision + frame)))
        steps.append(("retopo.gaps", dict(rig=0)))
    reports = serve(steps)[2::2]
    for frame, report in enumerate(reports):
        patches = report["patches"]
        if (len(patches) != 3 or report["opposed_or_degenerate"] or
                report["max_edge_stretch"] >= 2 or any(p["crossed_pairs"] for p in patches) or
                any(p["globe_clearance"] <= 0 for p in patches[:2])):
            raise ValueError(f"Rig failure at frame {frame}")
        if frame in (19, 20) and any(p["max_gap"] > 1e-8 for p in patches[:2]):
            raise ValueError(f"Incomplete blink at frame {frame}")
    return dict(frames=len(reports), peak_stretch=max(r["max_edge_stretch"] for r in reports),
                min_clearance_mm=1000 * min(p["globe_clearance"] for r in reports
                                            for p in r["patches"][:2]))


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
