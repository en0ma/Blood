"""Author and audit a two-second camera move through Blood's JSON-RPC API."""
import base64
from pathlib import Path

from sola_trial import ROOT, rpc, serve, studio_requests


def shot(end_z):
    requests = studio_requests()
    view = requests.pop()["params"]
    # Extend the tabletop to cover the opening three-quarter view.
    table = requests[36]
    assert table["method"] == "object.create_box"
    table["params"]["size"] = [0.38, 0.025, 0.26]
    camera = view.pop("camera")
    camera.update(sensor_height_mm=45, focus_distance_m=0.30)
    requests.append(rpc("camera.add", camera=camera, expected_revision=len(requests)))
    requests.append(rpc("animate.create", expected_revision=len(requests)))
    tracks = []
    for axis, start, end in [("x", -0.14, 0), ("y", 0.13, 0.073), ("z", 0.39, end_z)]:
        keys = [dict(time=t, value=v, interp="linear") for t, v in [(0, start), (2, end)]]
        tracks.append(dict(target=0, channel="camera.eye." + axis,
                           layers=[dict(weight=1, mode="override", keys=keys)]))
    requests.append(rpc("animate.bind", expected_revision=len(requests),
                        animation=0, tracks=tracks))
    view.update(width=96, height=120, camera_id=0, animation=0)
    sweep = dict(objects=[0, 2], animation=0, start_frame=0, frame_count=17,
                 fps=8, min_pixels=20, min_fraction=0.2)
    requests.append(rpc("observe.witnesses", width=96, height=120, camera_id=0, sweep=sweep))
    return requests, view


def render(folder, start=0):
    requests, view = shot(0.30)
    # Match the original stills. A camera take otherwise integrates its shutter.
    count = 17 - start
    result = serve(str(ROOT / "app"), requests[:-1] + [
        rpc("render.sequence", start_frame=start, frame_count=count,
            fps_num=8, fps_den=1, shutter_seconds=0, temporal_samples=1,
            png_frames=True, **view)])[-1]
    assert len(result["png_frames"]) == len(result["frames"]) == count
    seen = set()
    for i, (frame, encoded) in enumerate(zip(result["frames"], result["png_frames"]), start):
        assert frame["frame"] == i
        png = base64.b64decode(encoded)
        assert png not in seen, f"repeated frame {i}"
        seen.add(png)
        (folder / f"{i:02d}.png").write_bytes(png)


def audit():
    for end_z, failures in [(0.19, 14), (0.285, 1), (0.30, 0)]:
        requests, _ = shot(end_z)
        params = requests[-1]["params"]
        guarded = dict(params, sweep=dict(params["sweep"], min_margin_px=5))
        plain, safe = serve(str(ROOT / "app"), requests + [
            rpc("observe.witnesses", **guarded)])[-2:]
        assert plain["failed_object_frames"] == 0
        batch = requests[-2]["params"]
        end_revision = batch["expected_revision"] + len(batch["tracks"])
        assert safe["revision"] == plain["revision"] == end_revision
        assert safe["failed_object_frames"] == failures
        body, cap = safe["subjects"]
        if end_z == 0.19:
            assert body["ranges"] == [[9, 16, "unsafe_margin", None]]
            assert cap["ranges"] == [[11, 16, "unsafe_margin", None]]
        if not failures:
            assert body["tightest"] == dict(frame=16, edge="bottom", margin_px=7)
            assert cap["tightest"] == dict(frame=16, edge="top", margin_px=10)
        print(end_z, failures, body["tightest"], cap["tightest"])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=Path, help="Also render the revised shot as PNGs")
    parser.add_argument("--start-frame", type=int, choices=range(17), default=0,
                        help="Resume the reveal from this frame")
    args = parser.parse_args()
    audit()
    if args.frames:
        args.frames.mkdir(parents=True, exist_ok=True)
        render(args.frames, args.start_frame)
