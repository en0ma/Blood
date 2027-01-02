"""Round the editable Kite portrait, then test and optionally render the result."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import tempfile

from kite_portrait import DATA, STUDY, open_project, serve, verify


def build(source, output):
    payload = json.loads(source.read_text())["payload"]
    scene = payload["scene"]
    rig = scene["rigs"][0]
    head = rig["output"]
    revision = payload["source_revision"] + 1
    steps = [open_project(source)]
    # Bind against the refined rest surface before applying the shape.
    steps.append(("surface.smooth", dict(expected_revision=revision, objects=[head],
                                         level=1, angle_deg=85)))
    revision += 3  # subdivision, smoothing angle, smooth shading
    for obj in json.loads((DATA / "contacts.json").read_text())["details"]:
        steps.append(("deform.add", dict(expected_revision=revision, object=obj,
                                         kind="surface", target=head, rate=1)))
        revision += 1
    brush = json.loads((STUDY / "brush.json").read_text())
    brush["expected_revision"] = revision
    steps.extend([("rig.sculpt_preview", brush), ("rig.sculpt_commit", brush),
                  ("project.save_file", dict(path=str(output)))])
    preview, commit, _ = serve(steps)[-3:]
    assert preview["within_limit"] and preview["affected"] == commit["affected"]
    return commit["affected"]


def render(path, folder, name, view, frame):
    request = json.loads((STUDY / (view + ".jsonl")).read_text())
    steps = [open_project(path)]
    if frame:
        revision = json.loads(path.read_text())["payload"]["source_revision"] + 1
        steps.append(("animate.evaluate", dict(expected_revision=revision,
                                               animation=0, time=frame/24)))
    steps.append(("render.image", request["params"]))
    result = serve(steps)[-1]
    (folder / (name + ".png")).write_bytes(base64.b64decode(result["image_base64"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("kite-surface"))
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output.resolve() / "surface.json"
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "portrait.json"
        source.write_bytes(gzip.decompress((STUDY / "portrait.json.gz").read_bytes()))
        changed = build(source, path)
    contacts = json.loads((DATA / "contacts.json").read_text())
    print(json.dumps(dict(verify(path, contacts), edited_vertices=changed)), flush=True)
    if args.render:
        render(path, args.output, "front", "front", 0)
        render(path, args.output, "oblique", "oblique", 0)
        render(path, args.output, "blink", "front", 19)


if __name__ == "__main__":
    main()
