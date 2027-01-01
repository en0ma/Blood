"""Round the editable Kite portrait, then test and optionally render the result."""
import argparse
import base64
import gzip
import json
from math import exp
from pathlib import Path
import tempfile

from kite_portrait import DATA, STUDY, open_project, serve, verify


def cheek_deltas(scene):
    """Lift the cream marking, round the jaw and add volume below each eye."""
    rig = scene["rigs"][0]
    verts = rig["bind_vertices"]
    attrs = scene["objects"][rig["source"]]["attributes"]
    masks = {attr["name"]: attr["mask"] for attr in attrs}
    edits = []
    # Kite's rigid globes follow the skin. Preserve both globes and all
    # aperture rims, including the lip vertices used by the smile and seal.
    for i in range(masks["gaze_pole"].index(True)):
        if masks["aperture_rim"][i]:
            continue
        x, y, z = [1000 * t for t in verts[3*i:3*i+3]]
        a = abs(x)
        if a <= 31 or y >= 0 or z <= -22:
            continue
        # Millimetres in bind space. Fade toward the nose, temples and back.
        q = min(1, (a-31)/24)**2 * min(1, -y/19)**2 * min(1, (z+22)/40)
        bulge = q * exp(-((a-68)/30)**2 - ((y+34)/18)**2)
        lift = q * exp(-((a-68)/26)**2 - ((y+26)/19)**2)
        lower = q * exp(-((a-77)/31)**2 - ((y+44)/12)**2)
        edits.append([i, (1 if x > 0 else -1)*0.004*lower, 0.005*lift, 0.009*bulge])
    return edits


def build(source, output):
    payload = json.loads(source.read_text())["payload"]
    scene = payload["scene"]
    rig = scene["rigs"][0]
    head = rig["output"]
    shape = len(rig["shapes"])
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
    edits = cheek_deltas(scene)
    steps.append(("rig.blend_shape", dict(expected_revision=revision, rig=0, deltas=edits)))
    steps.append(("rig.blend_weight", dict(expected_revision=revision+1, rig=0,
                                           shape=shape, weight=1)))
    steps.append(("project.save_file", dict(path=str(output))))
    serve(steps)
    return len(edits)


def check_surface(path):
    revision = json.loads(path.read_text())["payload"]["source_revision"] + 1
    contacts = json.loads((DATA / "contacts.json").read_text())
    steps = [open_project(path)]
    for frame in range(49):
        steps.append(("animate.evaluate", dict(expected_revision=revision+frame,
                                               animation=0, time=frame/24)))
        steps.append(("deform.inspect", dict(object=2, contacts=contacts)))
    reports = serve(steps)[2::2]
    for frame, report in enumerate(reports):
        result = report["contacts"]
        if result["failed"] or len(result["rows"]) != len(contacts["details"]):
            raise ValueError(f"Freckle contact failure at frame {frame}")
    return min(row["exposure"] for r in reports for row in r["contacts"]["rows"])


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
    print(json.dumps(dict(verify(path), edited_vertices=changed,
                          min_exposure_mm=1000*check_surface(path))), flush=True)
    if args.render:
        render(path, args.output, "front", "front", 0)
        render(path, args.output, "oblique", "oblique", 0)
        render(path, args.output, "blink", "front", 19)


if __name__ == "__main__":
    main()
