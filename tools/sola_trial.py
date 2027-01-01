"""Replay the SOLA material trial and verify fresh-process edits over JSON-RPC."""
import argparse
import base64
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "docs/trials/sola"


def rpc(method, **params):
    return dict(jsonrpc="2.0", id=0, method=method, params=params)


def serve(engine, requests):
    for i, request in enumerate(requests):
        request["id"] = i
    stream = "".join(json.dumps(request) + "\n" for request in requests)
    result = subprocess.run([engine, "serve"], input=stream, text=True,
                            capture_output=True, check=True, timeout=300)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(rows) == len(requests)
    for i, row in enumerate(rows):
        assert row["id"] == i and "result" in row, str(row)[:500]
    return [row["result"] for row in rows]


def studio_requests():
    requests = [json.loads(line) for line in (TRIAL / "studio.jsonl").read_text().splitlines()]
    requests.insert(-1, json.loads((TRIAL / "amber.jsonl").read_text()))
    return requests


def verify(engine, project, revision_image):
    requests = studio_requests()
    view = requests.pop()
    original, saved = serve(engine, requests + [view, rpc("project.save_file", path=str(project))])[-2:]
    assert saved["ok"], saved
    load = rpc("project.open_file", path=str(project), expected_revision=0)
    opened, frame = serve(engine, [load, view])
    assert opened["ok"], opened
    expected = base64.b64decode(original["image_base64"])
    assert expected == (TRIAL / "amber.png").read_bytes()
    assert base64.b64decode(frame["image_base64"]) == expected
    change = rpc("material.update", material=4, base=[0.055, 0.35, 0.32],
                 expected_revision=opened["revision"])
    _, edit, revised = serve(engine, [load, change, view])
    assert edit["revision"] == opened["revision"] + 1
    image = base64.b64decode(revised["image_base64"])
    assert image != expected
    if revision_image:
        revision_image.write_bytes(image)
    print("Reopened render matched. Label material 4 changed in one revision.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default=str(ROOT / "app"))
    parser.add_argument("--project", type=Path)
    parser.add_argument("--revision-image", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        verify(args.engine, args.project or Path(folder) / "sola.json", args.revision_image)
