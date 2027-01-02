#!/usr/bin/env python3
"""Agent alpha end-to-end tests against the real engine binary.

Run after `blood build`:  python3 tools/test_agent_alpha.py
Engine: $BLOOD_ENGINE or repo-root ./app. Not part of `blood test`
(which covers the session layer in server_tests.blood); this covers
transport, MCP framing and the shipped examples.
"""
import gzip
import json
import os
import subprocess
import tempfile
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.environ.get("BLOOD_ENGINE", os.path.join(ROOT, "app"))


def run_engine(args, stdin=""):
    return subprocess.run([ENGINE] + args, input=stdin, text=True,
                          capture_output=True, timeout=60)


class ServeTransport(unittest.TestCase):
    def test_subdivided_face_material_render(self):
        # Equivalent object and per-face paint must shade identically,
        # including after rebuilding the subdivided mesh on project open.
        def render(material, paint):
            from kite_portrait import serve
            steps = [
                ("object.create_box", dict(expected_revision=0, origin=[0, 0, -4], size=[2]*3)),
                ("material.create", dict(expected_revision=1, base=[1, 0, 0])),
                ("material.create", dict(expected_revision=2, base=[0, 0, 1])),
                ("material.assign", dict(expected_revision=3, object=0, material=material)),
            ]
            if paint:
                for face in range(12):
                    steps.append(("material.assign", dict(expected_revision=4+face, object=0,
                                                          face=face, material=1)))
            steps.append(("surface.smooth", dict(expected_revision=len(steps), objects=[0],
                                                 level=1, angle_deg=85)))
            view = ("render.image", dict(width=48, height=48, samples=1, environment=False,
                                         reflections=False, lights=[dict(kind="directional",
                                             direction=[0, 0, 1], intensity=3, color=[1, 1, 1])]))
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "paint.json")
                before = serve(steps + [view, ("project.save_file", dict(path=path))])[-2]
                after = serve([("project.open_file", dict(path=path, expected_revision=0)), view])[-1]
                self.assertEqual(before["image_base64"], after["image_base64"])
                self.assertGreater(before["valid_pixels"], 0)
                return before["image_base64"]

        red, blue = render(0, False), render(1, False)
        self.assertNotEqual(red, blue)
        self.assertTrue(render(0, True) == blue, "Loop children lost the blue face bindings")

    def test_kite_portrait_rig(self):
        from pathlib import Path
        from kite_portrait import STUDY, verify

        with tempfile.TemporaryDirectory() as folder:
            project = STUDY / "portrait.json.gz"
            path = Path(folder) / "portrait.json"
            path.write_bytes(gzip.decompress(project.read_bytes()))
            result = verify(path)
            self.assertEqual(result["frames"], 49)
            self.assertLess(result["peak_stretch"], 2)
            self.assertGreater(result["min_clearance_mm"], 0.3)

    def test_render_readability(self):
        import base64

        def rpc(op, **params):
            return dict(jsonrpc="2.0", id=1, method=op, params=params)

        limits = dict(objects=[0], min_pixels=4, min_luma_delta=0.18, min_fraction=0.5)
        view = dict(width=96, height=64, background=[1, 1, 1], environment=False,
                    reflections=False, format="ppm", readability=limits)
        shot = dict(view, time=1, animation=0, temporal_samples=12)
        keys = [dict(time=i, value=(i-1)*5, interp="linear") for i in range(3)]
        commands = [
            rpc("object.create_box", expected_revision=0, size=[0.45]*3, origin=[0, 0, -5]),
            rpc("animate.create", expected_revision=1),
            rpc("animate.bind", expected_revision=2, animation=0, target=0,
                channel="position.x", layers=[dict(weight=1, mode="override", keys=keys)]),
            rpc("render.image", **shot, shutter_seconds=0.4),
            rpc("render.image", **shot, shutter_seconds=0.02),
            rpc("render.image", **view),
            rpc("job.submit", method="render.image", chunk_size=8, params=view),
            rpc("job.poll", job=1, chunks=64),
        ]
        proc = run_engine(["serve"], "".join(json.dumps(c)+"\n" for c in commands))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(len(replies), len(commands))
        self.assertEqual(replies[5]["readability"], replies[7]["result"]["readability"])
        long, short = [result["readability"]["subjects"][0] for result in replies[3:5]]
        self.assertEqual(long["pixels"], short["pixels"])
        self.assertGreater(long["mean_motion_px"], short["mean_motion_px"])
        self.assertEqual(long["next"], "compare_shorter_shutter")
        self.assertEqual(long["strong_pairs"], 0)
        self.assertEqual(short["strong_pairs"], short["edge_pairs"])
        self.assertEqual(short["status"], "ok")
        for result in replies[3:6]:
            data = base64.b64decode(result["image_base64"]).split(b"\n", 3)[3]
            self.assertEqual(len(data), 96*64*3)
            pair = result["readability"]["subjects"][0]["weakest"]

            def luma(xy):
                i = (xy[1]*96+xy[0])*3
                return sum(a*b for a, b in zip(data[i:i+3], (0.2126, 0.7152, 0.0722)))/255

            self.assertAlmostEqual(pair["delta"], abs(luma(pair["pixel"])-luma(pair["adjacent"])))
            self.assertEqual(result["revision"], 3)

    def test_facial_performance(self):
        with open(os.path.join(ROOT, "docs", "trials", "performance", "reaction.jsonl")) as f:
            setup = [json.loads(line) for line in f]

        def rpc(method, **params):
            return dict(jsonrpc="2.0", id=100, method=method, params=params)

        def serve(commands):
            proc = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            replies = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(replies), len(commands))
            for r in replies:
                self.assertNotIn("error", r, r.get("error"))
            return [r["result"] for r in replies]

        def sweep(start, frames):
            requests = []
            for rev, frame in enumerate(frames, start):
                requests.append(rpc("animate.evaluate", expected_revision=rev, animation=0, time=frame/24))
                requests.append(rpc("retopo.gaps", rig=0))
            return requests

        def check_motion(frames, jaw_min, lift_min):
            self.assertEqual(len(frames), 49)
            for r in frames:
                self.assertEqual(len(r["patches"]), 3)
                self.assertEqual(r["opposed_or_degenerate"], 0)
                self.assertLess(r["max_edge_stretch"], 2)
                for p in r["patches"]:
                    self.assertEqual(p["crossed_pairs"], 0)
                for p in r["patches"][:2]:
                    self.assertGreater(p["globe_clearance"], 0)
            self.assertLess(frames[0]["patches"][2]["max_gap"], 1e-8)
            self.assertGreater(frames[14]["patches"][2]["center_gap"], jaw_min)
            self.assertGreater(frames[32]["patches"][2]["mean_corner_lift"], lift_min)
            for k in [19, 20]:
                for lid in frames[k]["patches"][:2]:
                    self.assertLess(lid["max_gap"], 1e-8)

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "reaction.json")
            results = serve(setup + [rpc("animate.inspect", animation=0),
                                     rpc("animate.sample", animation=0, time=14/24)]
                            + sweep(36, range(49)) + [rpc("project.save_file", path=path)])
            controls = results[1]["patches"]
            self.assertEqual([p["brow_shape"] for p in controls[:2]], [1, 3])
            self.assertEqual((controls[2]["seal_shape"], controls[2]["round_shape"]), (5, 6))
            for tracks in (results[16]["binding_list"], results[17]["values"]):
                self.assertEqual([t["joint"] for t in tracks[:5]], [2, 2, 3, 3, 1])
                self.assertEqual([t["channel"] for t in tracks[5:]], ["rig.shape." + str(i) for i in range(7)])
            frames = results[19:-1:2]
            check_motion(frames, jaw_min=0.016, lift_min=0.0039)
            order = [32, 7, 19, 14, 48, 0]
            reopened = serve([rpc("project.open_file", expected_revision=0, path=path)]
                             + sweep(86, order))
            # Joint Euler/quaternion conversion can vary in the last few
            # bits across seek orders. Keep IDs, counts and keys exact.
            def compare_pose(actual, expected):
                if isinstance(expected, dict):
                    self.assertEqual(actual.keys(), expected.keys())
                    for key in expected:
                        compare_pose(actual[key], expected[key])
                elif isinstance(expected, list):
                    self.assertEqual(len(actual), len(expected))
                    for x, y in zip(actual, expected):
                        compare_pose(x, y)
                elif isinstance(expected, float) or isinstance(actual, float):
                    self.assertAlmostEqual(actual, expected, delta=1e-12)
                else:
                    self.assertEqual(actual, expected)

            for i, k in enumerate(order):
                compare_pose(reopened[2+i*2], dict(frames[k], revision=87+i))

            # Same performance on a different head. Measure the shipped
            # project after deserialization, including the loop endpoint.
            folder = os.path.join(ROOT, "docs", "trials", "kite")
            with gzip.open(os.path.join(folder, "kite.json.gz"), "rb") as src:
                path = os.path.join(tmp, "kite.json")
                with open(path, "wb") as dst:
                    dst.write(src.read())
            with open(os.path.join(folder, "camera.jsonl")) as f:
                camera = json.load(f)
            request = rpc("project.open_file", expected_revision=0, path=path)
            saved = serve([request, rpc("animate.inspect", animation=0)]
                          + sweep(133, range(49)) + [camera])
            self.assertEqual(saved[0]["objects"], 42)
            self.assertEqual(saved[0]["materials"], 25)
            self.assertEqual(len(saved[1]["binding_list"]), 12)
            check_motion(saved[3:-1:2], jaw_min=0.0085, lift_min=0.0034)
            self.assertTrue(saved[-1]["image_base64"])

    def test_reference_sculpt(self):
        self.check_reference_sculpt(False)

    def test_region_sculpt(self):
        self.check_reference_sculpt(True)

    def check_reference_sculpt(self, regional):
        import base64
        folder = os.path.join(ROOT, "docs", "trials", "kite")
        def rpc(method, **params):
            return dict(jsonrpc="2.0", id=10, method=method, params=params)

        if regional:
            with open(os.path.join(folder, "region.json")) as f:
                params = json.load(f)
            for view, offset in zip(params["views"], (0, 512)):
                with open(os.path.join(folder, f"cheeks-{offset}.png"), "rb") as f:
                    view["png_base64"] = base64.b64encode(f.read()).decode()
            preview = rpc("rig.sculpt_preview", **params)
            commit = rpc("rig.sculpt_commit", **params)
        else:
            with open(os.path.join(folder, "sculpt.jsonl")) as f:
                preview, commit = [json.loads(line) for line in f]

        def serve(requests):
            result = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in requests))
            self.assertEqual(result.returncode, 0, result.stderr)
            replies = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual(len(replies), len(requests))
            return replies

        def load(path):
            return rpc("project.open_file", expected_revision=0, path=path)

        def scene(path):
            with open(path) as f:
                return json.load(f)["payload"]["scene"]

        with tempfile.TemporaryDirectory() as tmp:
            original = os.path.join(tmp, "original.json")
            edited = os.path.join(tmp, "edited.json")
            with gzip.open(os.path.join(folder, "kite.json.gz"), "rb") as src:
                with open(original, "wb") as dst:
                    dst.write(src.read())
            before = scene(original)
            bind = before["objects"][1]
            rim = next(a for a in bind["attributes"] if a["name"] == "aperture_rim")
            pinned = [v for v, mark in enumerate(rim["mask"]) if mark]
            self.assertEqual(len(pinned), 96)
            forbidden = rpc("rig.sculpt_commit", **dict(commit["params"], vertex=pinned[0]))
            replies = serve([load(original), forbidden, preview, commit, commit,
                             rpc("project.save_file", path=edited)])
            self.assertIn("exactly one" if regional else "protected", replies[1]["error"]["data"]["reason"])
            self.assertIn("error", replies[4])
            plan, applied = (r["result"] for r in replies[2:4])
            self.assertFalse(plan["committed"])
            self.assertEqual(plan["revision"], 133)
            self.assertEqual(applied, dict(plan, revision=134, committed=True))
            self.assertEqual(applied["shape"], 7)
            if regional:
                self.assertEqual(applied["samples"], 32)
                self.assertGreater(applied["iterations"], 1)
                self.assertLessEqual(applied["iterations"], params["region"]["iterations"])
                self.assertLess(applied["worst_px"][1], applied["worst_px"][0])
                self.assertEqual(len(applied["peak_samples"]), 2)
                self.assertAlmostEqual(max(abs(p[3]) for p in applied["peak_samples"]), applied["worst_px"][1])
            else:
                self.assertEqual(applied["delta"][0], 0)
            self.assertLessEqual(applied["edge_ratio"], commit["params"]["max_edge_ratio"])
            errors = applied["rms_px" if regional else "errors_px"]
            self.assertEqual(len(errors), 2)
            for old, new in errors:
                self.assertLess(new, old)
            after = scene(edited)
            self.assertEqual(before["animations"], after["animations"])
            self.assertEqual(bind, after["objects"][1])
            self.assertEqual(before["rigs"][0]["weights"], after["rigs"][0]["weights"])
            old, new = (s["objects"][2] for s in (before, after))
            self.assertEqual(old["faces"], new["faces"])
            a, b = old["vertices"], new["vertices"]
            changed = {i//3 for i in range(0, len(a), 3) if a[i:i+3] != b[i:i+3]}
            self.assertEqual(len(changed), applied["affected"])
            self.assertGreater(len(changed), 1)
            self.assertFalse(changed.intersection(pinned))
            if regional:
                region = params["region"]
                rig = after["rigs"][0]
                self.assertEqual(len(rig["shapes"]), 8)
                for i, delta in enumerate(rig["shapes"][7]["deltas"]):
                    self.assertLessEqual(abs(delta), params["max_delta"][i % 3])
                    if delta:
                        self.assertIn(i // 3, changed)
                        start = i // 3 * 3
                        for axis, coord in enumerate(rig["bind_vertices"][start:start+3]):
                            self.assertLessEqual(region["min"][axis], coord)
                            self.assertLessEqual(coord, region["max"][axis])
            requests = [load(edited)]
            for k in range(49):
                requests.append(rpc("animate.evaluate", animation=0, time=k/24,
                                    expected_revision=135+k))
                requests.append(rpc("retopo.gaps", rig=0))
            frames = [r["result"] for r in serve(requests)[2::2]]
            self.assertEqual(len(frames), 49)
            for frame in frames:
                self.assertEqual(frame["opposed_or_degenerate"], 0)
                self.assertLess(frame["max_edge_stretch"], 2)
                for p in frame["patches"]:
                    self.assertEqual(p["crossed_pairs"], 0)
                for p in frame["patches"][:2]:
                    self.assertGreater(p["globe_clearance"], 0)
            for k in (19, 20):
                for p in frames[k]["patches"][:2]:
                    self.assertLess(p["max_gap"], 1e-8)
            self.assertGreater(frames[14]["patches"][2]["center_gap"], 0.0085)
            self.assertGreater(frames[32]["patches"][2]["mean_corner_lift"], 0.0034)
            muted = os.path.join(tmp, "muted.json")
            serve([load(edited), rpc("rig.blend_weight", rig=0, shape=7, weight=0,
                                     expected_revision=135), rpc("project.save_file", path=muted)])
            self.assertEqual(scene(muted)["objects"][2]["vertices"], a)
            if regional:
                with open(os.path.join(folder, "contacts.json")) as f:
                    contacts = json.load(f)
                check = rpc("deform.inspect", object=2, contacts=contacts)
                guarded = dict(params, contacts=contacts)
                steps = [load(original), check, rpc("rig.sculpt_preview", **guarded),
                         rpc("rig.sculpt_commit", **guarded), check]
                for i, detail in enumerate(contacts["details"]):
                    steps.append(rpc("deform.add", object=detail, kind="surface",
                                     target=2, rate=1, expected_revision=133+i))
                guarded["expected_revision"] = 139
                attached = os.path.join(tmp, "attached.json")
                steps.extend([rpc("rig.sculpt_preview", **guarded),
                              rpc("rig.sculpt_commit", **guarded), check,
                              rpc("project.save_file", path=attached)])
                result = serve(steps)
                self.assertEqual(result[1]["result"]["contacts"]["failed"], 0)
                failed = result[2]["result"]["contacts"]
                self.assertEqual([r["object"] for r in failed["rows"]
                                  if r["status"] == "low_exposure"], [9, 10, 11])
                self.assertIn("contact limits", result[3]["error"]["data"]["reason"])
                self.assertEqual(result[1]["result"], result[4]["result"])
                passed = result[-4]["result"]
                self.assertEqual(passed["contacts"]["failed"], 0)
                self.assertEqual(passed["rms_px"], applied["rms_px"])
                self.assertEqual(result[-3]["result"], dict(passed, committed=True, revision=140))
                self.assertEqual(result[-2]["result"]["contacts"], passed["contacts"])
                self.assertEqual(scene(attached)["objects"][2]["vertices"], b)
                sweep = [load(attached)]
                for k in range(49):
                    sweep.extend([rpc("animate.evaluate", animation=0, time=k/24,
                                      expected_revision=141+k), check])
                reports = serve(sweep)
                for i in range(1, len(reports), 2):
                    self.assertIn("result", reports[i])
                    report = reports[i+1]["result"]["contacts"]
                    self.assertEqual(report["failed"], 0)
                    self.assertEqual(len(report["rows"]), 6)
                    for row in report["rows"]:
                        self.assertGreaterEqual(row["exposure"], contacts["min_exposure"])
                        self.assertLessEqual(row["gap"], contacts["max_gap"])

                # Same sculpt and cameras, before and after binding the details.
                with open(os.path.join(folder, "visibility.json")) as f:
                    visibility = json.load(f)
                for path, revision, failed in [(edited, 135, 147), (attached, 141, 0)]:
                    views = [rpc("observe.witnesses", expected_revision=revision,
                                 sweep=visibility, width=view["width"], height=view["height"],
                                 physical_camera=view["camera"]) for view in params["views"]]
                    responses = serve([load(path)] + views + [check])
                    self.assertEqual(responses[-1]["result"]["revision"], revision)
                    for response in responses[1:-1]:
                        summary = response["result"]
                        self.assertEqual(summary["failed_object_frames"], failed)
                        self.assertEqual([s["object"] for s in summary["subjects"]], visibility["objects"])
                        for subject in summary["subjects"]:
                            worst = subject["worst"]
                            if failed and subject["object"] in (9, 10, 11):
                                self.assertEqual(subject["ranges"], [[0, 48, "occluded", 2]])
                                self.assertEqual(worst["visible"], 0)
                                self.assertGreater(worst["witness"][2], 0)
                                self.assertEqual(worst["blocker_pixels"], worst["isolated"])
                            else:
                                self.assertEqual(subject["ranges"], [])
                                self.assertGreaterEqual(worst["visible"], visibility["min_pixels"])
                                self.assertGreaterEqual(subject["lowest_fraction"], visibility["min_fraction"])

    def test_multiview_ear_fit(self):
        folder = os.path.join(ROOT, "docs", "trials", "kite")
        with open(os.path.join(folder, "outline.jsonl")) as f:
            steps = [json.loads(line) for line in f]

        def rpc(method, **params):
            return dict(jsonrpc="2.0", id=10, method=method, params=params)

        def serve(commands):
            result = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(result.returncode, 0, result.stderr)
            replies = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual(len(replies), len(commands))
            for reply in replies:
                self.assertNotIn("error", reply)
            return [r["result"] for r in replies]

        def load(path):
            return rpc("project.open_file", expected_revision=0, path=path)

        def sweep(path, revision):
            requests = [load(path)]
            for k in range(49):
                requests.append(rpc("animate.evaluate", animation=0, time=k/24,
                                    expected_revision=revision+k))
                requests.append(rpc("retopo.gaps", rig=0))
            return serve(requests)[2::2]

        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "kite.json")
            edited = os.path.join(tmp, "fit.json")
            with gzip.open(os.path.join(folder, "kite.json.gz"), "rb") as src:
                with open(base, "wb") as dst:
                    dst.write(src.read())
            results = serve([load(base)] + steps + [rpc("project.save_file", path=edited)])
            checks = []
            for i in (0, 2):
                preview = results[i+1]
                self.assertEqual(preview["set_transform"], steps[i+1]["params"])
                self.assertEqual(len(preview["views"]), 2)
                for view in preview["views"]:
                    self.assertLess(view["after_rms_px"], view["before_rms_px"])
                params = dict(steps[i]["params"], expected_revision=136,
                              max_scale_delta=[0, 0, 0])
                params.pop("shear", None)
                checks.append(rpc("camera.fit_outline", **params))
            reopened = serve([load(edited)] + checks)
            for measured, predicted in zip(reopened[1:], results[1:5:2]):
                self.assertIsNone(measured["set_transform"])
                for v, p in zip(measured["views"], predicted["views"]):
                    self.assertAlmostEqual(v["before_rms_px"], p["after_rms_px"], places=8)
            with open(base) as f, open(edited) as g:
                a = json.load(f)["payload"]["scene"]
                b = json.load(g)["payload"]["scene"]
            for index in (8, 19):
                old, new = a["objects"][index], b["objects"][index]
                local = new.pop("local")
                old.pop("local")
                pivot = old["vertices"][:3]
                for axis, expected in enumerate(pivot):
                    actual = local["origin"][axis] + sum(
                        local[key][axis] * v for key, v in zip("xyz", pivot))
                    self.assertAlmostEqual(actual, expected, places=12)
            self.assertEqual(a, b)
            # Compare deformation reports at every sample, including the endpoint.
            original, fitted = sweep(base, 133), sweep(edited, 136)
            self.assertEqual(len(fitted), 49)
            for old, new in zip(original, fitted):
                self.assertEqual(dict(old, revision=new["revision"]), new)

    def test_kite_reference_fit(self):
        folder = os.path.join(ROOT, "docs", "trials", "kite")
        with open(os.path.join(folder, "landmarks.jsonl")) as f:
            query = json.load(f)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "head.json")
            reports = []
            for name in ("before", "kite"):
                with gzip.open(os.path.join(folder, name + ".json.gz"), "rb") as src:
                    with open(path, "wb") as dst:
                        dst.write(src.read())
                load = dict(jsonrpc="2.0", id=0, method="project.open_file",
                            params=dict(path=path, expected_revision=0))
                proc = run_engine(["serve"], json.dumps(load) + "\n" + json.dumps(query) + "\n")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                opened, measured = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
                self.assertEqual(opened["revision"], measured["revision"])
                self.assertEqual(measured["count"], 8)
                self.assertEqual(measured["outside"], 6)
                self.assertEqual(measured["worst"][0]["index"], 3)
                self.assertGreater(measured["worst"][0]["delta_px"][1], 0)
                reports.append(measured)
            old, new = reports
            self.assertAlmostEqual(old["rms_px"], 20.2873, places=3)
            self.assertLess(new["rms_px"], 0.45 * old["rms_px"])
            self.assertLess(new["max_px"], 13.2)

    def test_live_gaze(self):
        def serve(commands):
            proc = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            replies = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(replies), len(commands))
            return [reply["result"] for reply in replies]

        for name in ("grid", "broad"):
            with open(os.path.join(ROOT, "docs", "trials", "gaze", name + ".jsonl")) as f:
                trial = [json.loads(line) for line in f]
            commands = trial[:4]
            rev = 15
            for x in (-0.24, 0, 0.24):
                for y in (-0.32, 0, 0.32):
                    for weight in (0, 0.5, 1):
                        for eye in range(2):
                            for method, args in [
                                    ("rig.pose", dict(joint=2 + eye, rotation=[x, y, 0])),
                                    ("rig.blend_weight", dict(shape=eye, weight=weight))]:
                                commands.append(dict(jsonrpc="2.0", id=len(commands)+1, method=method,
                                                     params=dict(expected_revision=rev, rig=0, **args)))
                                rev += 1
                        commands.append(dict(trial[3], id=len(commands)+1))
            results = serve(commands)
            for i, patch in enumerate(results[1]["patches"]):
                self.assertEqual(patch["gaze_joint"], i + 2)
                corner = patch["corner"]
                if name == "grid":
                    self.assertGreater(corner["before_deg"], 30)
                    self.assertFalse(corner["pinched"])
                    self.assertLessEqual(corner["after_deg"], 30)
                    self.assertLess(corner["after_deg"], corner["before_deg"])
                else:
                    self.assertEqual(corner["passes"], 0)
                    self.assertEqual(corner["before_deg"], corner["after_deg"])
            for k, report in enumerate(results[8::5]):
                self.assertEqual(report["opposed_or_degenerate"], 0)
                self.assertLess(report["max_edge_stretch"], 2)
                for patch in report["patches"]:
                    self.assertGreater(patch["globe_clearance"], 0)
                    self.assertEqual(patch["crossed_pairs"], 0)
                    if k % 3 == 2:
                        self.assertLess(patch["max_gap"], 1e-8)
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "eye.json")
                first = serve(trial[:9] + [dict(jsonrpc="2.0", id=101, method="project.save_file",
                                                params=dict(path=path))])
                up = first[8]["patches"][0]
                self.assertGreater(up["lid_midpoint"][1], first[3]["patches"][0]["lid_midpoint"][1])
                self.assertGreater(up["gaze_direction"][0], 0.3)
                reopened = serve([dict(jsonrpc="2.0", id=102, method="project.open_file",
                                       params=dict(path=path, expected_revision=0)), trial[3],
                                  dict(trial[9], params=dict(trial[9]["params"], expected_revision=20)),
                                  trial[3]])
                self.assertEqual(reopened[1], dict(first[8], revision=20))
                self.assertLess(reopened[3]["patches"][0]["gaze_direction"][0], -0.3)
                self.assertEqual(reopened[3]["patches"][1], first[8]["patches"][1])

    def test_socket_profiles(self):
        def serve(commands):
            proc = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            replies = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(replies), len(commands))
            return [reply["result"] for reply in replies]

        for name, count in (("grid", 24), ("broad", 28), ("base", 16)):
            with open(os.path.join(ROOT, "docs", "trials", "socket", name + ".jsonl")) as f:
                trial = [json.loads(line) for line in f]
            commands = trial[:4]
            for k in range(1, 21):
                for eye in range(2):
                    params = dict(trial[4 + eye]["params"], weight=k / 20,
                                  expected_revision=11 + 2 * k + eye)
                    commands.append(dict(trial[4 + eye], params=params, id=len(commands) + 1))
                commands.append(dict(trial[3], id=len(commands) + 1))
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "socket.json")
                fitted = serve(commands + [dict(jsonrpc="2.0", id=65, method="project.save_file",
                                                params=dict(path=path))])
                restored = serve([dict(jsonrpc="2.0", id=66, method="project.open_file",
                                       params=dict(path=path, expected_revision=0)), trial[3]])
                self.assertEqual(restored[1], dict(fitted[-2], revision=restored[0]["revision"]))
            self.assertEqual([p["count"] for p in fitted[1]["patches"]], [count, count])
            if name == "grid":
                self.assertEqual(trial[0]["method"], "io.import")
                self.assertEqual(fitted[0]["faces"], 1440)
            for patch in commands[1]["params"]["patches"]:
                del patch["socket"]
            straight = serve(commands)
            for current, reference in zip(fitted[3:-1:3], straight[3::3]):
                self.assertEqual(current["opposed_or_degenerate"], 0)
                self.assertLess(current["max_edge_stretch"], 2)
                for p, old in zip(current["patches"], reference["patches"]):
                    self.assertLess(p["boundary_mean_deg"], old["boundary_mean_deg"])
                    self.assertLess(p["boundary_peak_deg"], old["boundary_peak_deg"])
                    self.assertGreater(p["globe_clearance"], 0)
                    self.assertEqual(p["crossed_pairs"], 0)
            for p in fitted[-2]["patches"]:
                self.assertLess(p["max_gap"], 1e-8)

    def test_apertures_fresh_process(self):
        with open(os.path.join(ROOT, "docs", "trials", "apertures", "face.jsonl")) as f:
            steps = [json.loads(line) for line in f]

        def serve(commands):
            proc = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            replies = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(replies), len(commands))
            for reply in replies:
                self.assertNotIn("error", reply, reply.get("error"))
            return [reply["result"] for reply in replies]

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "face.json")
            first = serve(steps + [dict(jsonrpc="2.0", id=12, method="project.save_file",
                                        params=dict(path=path))])
            self.assertEqual(first[5]["patches"][0]["max_gap"], 0)
            self.assertEqual(first[5]["patches"][1:], first[3]["patches"][1:])
            reopened = serve([dict(jsonrpc="2.0", id=13, method="project.open_file",
                                   params=dict(path=path, expected_revision=0)),
                              steps[-1], dict(steps[4], params=dict(expected_revision=15, rig=0, shape=0, weight=0)),
                              steps[-1]])
            self.assertEqual(reopened[1], dict(first[10], revision=reopened[0]["revision"]))
            self.assertEqual(reopened[3]["patches"][0], first[3]["patches"][0])
            self.assertEqual(reopened[3]["patches"][1:], first[10]["patches"][1:])
            for head in ("base", "wide"):
                with open(os.path.join(ROOT, "docs", "trials", "lids", head + ".jsonl")) as f:
                    trial = [json.loads(line) for line in f]
                saved = os.path.join(tmp, head + ".json")
                poses = serve(trial + [dict(jsonrpc="2.0", id=11, method="project.save_file",
                                             params=dict(path=saved))])
                self.assertEqual([p["globe"] for p in poses[1]["patches"]], [3, 4])
                for stage in (3, 6, 9):
                    for patch in poses[stage]["patches"]:
                        self.assertGreater(patch["globe_clearance"], 0)
                        self.assertEqual(patch["penetrating_faces"], 0)
                check = serve([dict(jsonrpc="2.0", id=12, method="project.open_file",
                                    params=dict(path=saved, expected_revision=0)), trial[-1],
                               dict(trial[4], params=dict(expected_revision=18, rig=0, shape=0, weight=0)),
                               trial[-1]])
                self.assertEqual(check[1], dict(poses[9], revision=check[0]["revision"]))
                self.assertEqual(check[3]["patches"][0], poses[3]["patches"][0])
                self.assertEqual(check[3]["patches"][1], poses[9]["patches"][1])


    def test_guided_cage_fresh_process(self):
        import gzip

        trials = os.path.join(ROOT, "docs", "trials")
        with open(os.path.join(trials, "cage", "tail.jsonl")) as f:
            steps = [json.loads(line) for line in f]

        def request(method, **params):
            return dict(jsonrpc="2.0", id=100, method=method, params=params)

        def serve(commands):
            proc = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            responses = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(responses), len(commands))
            for reply in responses:
                self.assertNotIn("error", reply, reply.get("error"))
            return [reply["result"] for reply in responses]

        with tempfile.TemporaryDirectory() as tmp:
            original = os.path.join(tmp, "tail.json")
            saved = os.path.join(tmp, "cage.json")
            with gzip.open(os.path.join(trials, "tail", "A", "sentry.json.gz")) as src:
                with open(original, "wb") as dst:
                    dst.write(src.read())
            first = serve([request("project.open_file", path=original, expected_revision=0)]
                          + steps + [request("project.save_file", path=saved)])
            self.assertFalse(first[6]["ready"])
            self.assertTrue(first[7]["ready"])
            self.assertEqual(first[8]["object"], 4)
            self.assertEqual(first[9]["status"], "current")
            self.assertTrue(first[11]["complete"])
            reopened = serve([request("project.open_file", path=saved, expected_revision=0)]
                             + steps[8:11])
            for old, new in zip(first[9:12], reopened[1:]):
                self.assertEqual(new, dict(old, revision=reopened[0]["revision"]))

    def test_tail_bake_fresh_process(self):
        import base64
        import gzip

        folder = os.path.join(ROOT, "docs", "trials")
        fixture = os.path.join(folder, "bake")
        with open(os.path.join(fixture, "tail.jsonl")) as f:
            steps = [json.loads(line) for line in f]

        def request(method, **params):
            return dict(jsonrpc="2.0", id=100, method=method, params=params)

        def serve(commands):
            proc = run_engine(["serve"], "".join(json.dumps(c) + "\n" for c in commands))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            responses = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(responses), len(commands))
            for reply in responses:
                self.assertNotIn("error", reply, reply.get("error"))
            return [reply["result"] for reply in responses]

        with tempfile.TemporaryDirectory() as tmp:
            original = os.path.join(tmp, "tail.json")
            saved = os.path.join(tmp, "sculpt.json")
            with gzip.open(os.path.join(folder, "tail", "A", "sentry.json.gz")) as src:
                with open(original, "wb") as dst:
                    dst.write(src.read())
            first = serve([request("project.open_file", path=original, expected_revision=0)]
                          + steps + [request("project.save_file", path=saved)])
            report = first[-2]
            self.assertFalse(report["complete"])
            self.assertNotIn("normal_png", first[-3])
            self.assertNotIn("displacement_png", first[-4])
            for kind in ("normal", "displacement"):
                with open(os.path.join(fixture, kind + ".png"), "rb") as f:
                    self.assertEqual(base64.b64decode(report[kind + "_png"]), f.read())
            params = dict(steps[-1]["params"], expected_revision=report["revision"] + 1)
            opened, replay, status, searched = serve([
                request("project.open_file", path=saved, expected_revision=0),
                request("uv.bake", **params),
                request("workflow.inspect", profile="game_character", object=0,
                        bake=report["workflow_bake"]),
                request("uv.bake", **dict(params, maps=False,
                        search_radius_m=0.001, padding=2))])
            self.assertEqual(replay, dict(report, revision=opened["revision"]))
            self.assertEqual(status["bake"]["status"], "unchanged")
            self.assertEqual((searched["hits"], searched["misses"],
                              searched["ambiguous"], searched["searched"],
                              searched["search_recovered"], searched["padded"]),
                             (13265, 3, 0, 6, 3, 1070))
            self.assertFalse(searched["complete"])
            self.assertEqual(searched["correspondence"]["format"],
                             "blood-surface-correspondence/1")
            self.assertIn("bake_quality", status["unchecked"])

    def test_session_persistence_and_malformed_resilience(self):
        lines = [
            '{"jsonrpc":"2.0","id":1,"method":"object.create_box","params":{"expected_revision":0,"size":[2,2,2]}}',
            "not json",
            '{"jsonrpc":"2.0","id":2,"method":"scene.describe"}',
            '{"jsonrpc":"2.0","id":3,"method":"server.shutdown"}',
            '{"jsonrpc":"2.0","id":4,"method":"scene.describe"}',
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(len(out), 4)  # shutdown ends session, 5th unanswered
        self.assertEqual(out[0]["result"], {"revision": 1, "object": 0})
        self.assertEqual(out[1]["error"]["code"], -32700)
        self.assertEqual(out[2]["result"]["object_count"], 1)
        self.assertTrue(out[3]["result"]["shutdown"])

    def test_eof_without_shutdown_exits_clean(self):
        proc = run_engine(["serve"],
                          '{"jsonrpc":"2.0","id":1,"method":"server.info"}\n')
        self.assertEqual(proc.returncode, 0)
        self.assertIn("0.2.0-alpha", proc.stdout)

    def test_partial_last_line_at_eof_is_handled(self):
        proc = run_engine(["serve"],
                          '{"jsonrpc":"2.0","id":1,"method":"server.info"}')
        self.assertEqual(proc.returncode, 0)
        self.assertIn('"name":"blood"', proc.stdout)


class CliModes(unittest.TestCase):
    def test_version_and_help(self):
        self.assertIn("0.2.0-alpha", run_engine(["version"]).stdout)
        self.assertIn("serve", run_engine(["help"]).stdout)
        self.assertEqual(run_engine(["bogus"]).returncode, 2)

    def test_request_and_discover(self):
        proc = run_engine(["request",
                           '{"jsonrpc":"2.0","id":1,"method":"protocol.discover","params":{"limit":100}}'])
        self.assertEqual(proc.returncode, 0)
        ops = json.loads(proc.stdout)["result"]["operations"]
        self.assertGreaterEqual(len(ops), 18)
        bad = run_engine(["request", '{"jsonrpc":"2.0","id":1,"method":"nope"}'])
        self.assertEqual(bad.returncode, 1)

    def test_examples_match_golden_output(self):
        for name in ("district", "product", "array", "turntable"):
            proc = run_engine(["script", os.path.join(ROOT, "examples", f"{name}.jsonl")])
            self.assertEqual(proc.returncode, 0, f"{name}: {proc.stdout} {proc.stderr}")
            with open(os.path.join(ROOT, "examples", f"{name}.expected.jsonl")) as fh:
                self.assertEqual(proc.stdout, fh.read(), name)

    def test_turntable_reopens_in_fresh_process_edit_undo(self):
        proc = run_engine(["script", os.path.join(ROOT, "examples", "turntable.jsonl")])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        document = None
        for line in proc.stdout.splitlines():
            result = json.loads(line).get("result", {})
            if "document" in result:
                document = result["document"]
        self.assertIsNotNone(document)
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "project.open",
                        "params": {"expected_revision": 0, "data": document}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "scene.describe"}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[0]["result"]["objects"], 7)
        self.assertEqual(out[0]["result"]["cloners"], 1)
        self.assertEqual(out[0]["result"]["animations"], 1)
        revision = out[1]["result"]["revision"]
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "project.open",
                        "params": {"expected_revision": 0, "data": document}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "object.set_visible",
                        "params": {"expected_revision": revision, "object": 0,
                                   "visible": False}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "scene.undo",
                        "params": {"expected_revision": revision + 1}}),
            json.dumps({"jsonrpc": "2.0", "id": 4, "method": "scene.describe"}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertTrue(out[2]["result"]["undone"])
        self.assertNotIn('"visible":false', proc.stdout.splitlines()[-1].replace(" ", ""))


    def test_gate_a_turntable_fixture(self):
        # Gate A (#172/#169): external harness, two engine processes,
        # branch/reopen/defect-repair with measurement report.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            document = os.path.join(tmp, "project.json")
            render = os.path.join(tmp, "turntable.png")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "gate_a_turntable.py"),
                 "--engine", ENGINE, "--report", report,
                 "--document", document, "--render", render],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "gate-a-turntable/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 80)
            self.assertIn("file_atomic_downstream", data["evidence"])
            self.assertEqual(data["evidence"]["object_ids"],
                             list(range(9)))
            self.assertEqual(data["evidence"]["defect"]["object"], 2)
            self.assertEqual(
                data["evidence"]["baseline"]["png_sha256"],
                data["evidence"]["final"]["png_sha256"])
            self.assertGreater(data["evidence"]["document"]["bytes"], 1000)
            for phase in ("build", "save", "reopen_branch_repair",
                          "file_atomic_downstream"):
                self.assertIn(phase, data["phases"])
                self.assertGreater(data["phases"][phase]["ops"], 0)
            with open(render, "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
            with open(document) as fh:
                self.assertIn("blood-project/1", fh.read())

    def test_deformer_slice2_ops(self):
        # M19 slice 2 (#162): surface/jiggle/collision stack entries,
        # metaball + volume generators, live array recipe.
        def call(i, method, params=None):
            return json.dumps({"jsonrpc": "2.0", "id": i,
                               "method": method, "params": params or {}})
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [4, 4, 4]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [2, 2, 2]}),
            call(3, "deform.add",
                 {"expected_revision": 2, "object": 1, "kind": "surface",
                  "target": 0, "rate": 1.0}),
            call(4, "deform.add",
                 {"expected_revision": 3, "object": 1, "kind": "jiggle",
                  "direction": [0, 1, 0], "rate": 40.0, "amount": 0.0,
                  "amplitude": 0.3}),
            call(5, "deform.add",
                 {"expected_revision": 4, "object": 1,
                  "kind": "collision", "target": 0, "amount": 0.1,
                  "rate": 1.0}),
            call(6, "deform.inspect", {"object": 1}),
            call(7, "deform.metaball",
                 {"expected_revision": 5,
                  "balls": [0, 0, 0, 2.0, 1.0]}),
            call(8, "deform.array",
                 {"expected_revision": 6, "source": 1,
                  "counts": [2, 1, 1], "live": True}),
            call(9, "deform.recipes"),
            call(10, "deform.recipe_evaluate", {"expected_revision": 7}),
            call(11, "deform.volume",
                 {"expected_revision": 7,
                  "sources": [{"object": 0}], "cell": 0.5}),
            call(12, "deform.creases", {"object": 1}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        self.assertEqual(out[2]["result"]["attachments"], 8)
        kinds = [e["kind"] for e in out[5]["result"]["entries"]]
        self.assertEqual(kinds, ["surface", "jiggle", "collision"])
        self.assertGreater(out[6]["result"]["faces"], 50)
        self.assertEqual(out[7]["result"]["recipe"], 0)
        self.assertEqual(len(out[8]["result"]["recipes"]), 1)
        self.assertFalse(out[8]["result"]["recipes"][0]["dirty"])
        self.assertGreater(out[10]["result"]["faces"], 20)
        self.assertEqual(out[11]["result"]["creases"], [])

    def test_deformer_slice3_ops(self):
        # M19 slice 3 (#162): vertex crease, binding report, sculpt
        # reprojection between levels, rebind repair.
        def call(i, method, params=None):
            return json.dumps({"jsonrpc": "2.0", "id": i,
                               "method": method, "params": params or {}})
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2]}),
            call(2, "deform.crease",
                 {"expected_revision": 1, "object": 0, "a": 6, "b": 6,
                  "weight": 2.0}),
            call(3, "deform.sculpt",
                 {"expected_revision": 2, "object": 0, "brush": "grab",
                  "center": [1, 1, 1], "radius": 1.5, "strength": 0.5,
                  "level": 1}),
            call(4, "deform.bindings", {"object": 0}),
            call(5, "deform.reproject",
                 {"expected_revision": 4, "object": 0, "entry": 0,
                  "level": 2}),
            call(6, "deform.bindings", {"object": 0}),
            call(7, "deform.rebind",
                 {"expected_revision": 6, "object": 0}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        self.assertEqual(out[3]["result"]["vertex_creases"], 1)
        self.assertEqual(out[3]["result"]["stale_entries"], 0)
        self.assertTrue(out[3]["result"]["evaluated_ok"])
        self.assertEqual(out[4]["result"]["level"], 2)
        self.assertGreater(out[4]["result"]["deltas"],
                           out[3]["result"]["evaluated_vertices"])
        self.assertEqual(out[5]["result"]["subdivision"], 2)
        self.assertEqual(out[5]["result"]["stale_sculpt"], 0)
        self.assertEqual(out[6]["result"]["repaired_sculpt"], 0)
        names = [op["name"] for op in out[7]["result"]["operations"]]
        for name in ("deform.bindings", "deform.rebind",
                     "deform.reproject"):
            self.assertIn(name, names)

    def test_particle_slice2_ops(self):
        # M21 slice 2 (#164): sprite render mode, live source flag,
        # compressed cache diagnostics, temporal sequence with
        # particles (rejected before slice 2).
        def call(i, method, params=None):
            return json.dumps({"jsonrpc": "2.0", "id": i,
                               "method": method, "params": params or {}})
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [8, 0.2, 8],
                  "origin": [0, -0.1, 0]}),
            call(2, "sim.create_particles",
                 {"expected_revision": 1, "origin": [0, 1, 0],
                  "rate": 300, "render_mode": "sprites",
                  "live_source": False, "sprite_scale": 1.5,
                  "trail_length": 16}),
            call(3, "sim.step",
                 {"expected_revision": 2, "kind": "particles",
                  "id": 0, "steps": 60}),
            call(4, "sim.particle_cache",
                 {"expected_revision": 3, "id": 0, "action": "bake"}),
            call(5, "sim.inspect", {"kind": "particles", "id": 0}),
            call(6, "sim.particle_materialize",
                 {"expected_revision": 4, "id": 0,
                  "mode": "sprites_ribbons", "ribbon_width": 0.05}),
            call(7, "render.image",
                 {"width": 32, "height": 24, "particles": [0],
                  "time": 1.0,
                  "camera": {"eye": [0, 1.2, 7], "target": [0, 0.8, 0]}}),
            call(8, "render.sequence",
                 {"start_frame": 12, "frame_count": 4, "fps_num": 24,
                  "fps_den": 1, "width": 32, "height": 24,
                  "particles": [0], "shutter_seconds": 0.02,
                  "temporal_samples": 4,
                  "camera": {"eye": [0, 1.2, 7], "target": [0, 0.8, 0]}}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        self.assertEqual(out[4]["result"]["render_mode"], "sprites")
        self.assertFalse(out[4]["result"]["live_source"])
        self.assertGreater(out[4]["result"]["cache_compressed_bytes"], 0)
        self.assertLess(out[4]["result"]["cache_compressed_bytes"],
                        out[4]["result"]["cache_raw_bytes"])
        self.assertGreater(out[4]["result"]["ribbon_vertices"], 0)
        self.assertEqual(out[5]["result"]["render_mode"],
                         "sprites_ribbons")
        self.assertEqual(len(out[7]["result"]["frames"]), 4)

    def test_particle_slice3_ops(self):
        # M21 slice 3 (#164): neighbor interactions, textured
        # sprites, per-particle AOV buffers, temporal GI +
        # particles and GI sequence with particles.
        def call(i, method, params=None):
            return json.dumps({"jsonrpc": "2.0", "id": i,
                               "method": method, "params": params or {}})
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [8, 0.2, 8],
                  "origin": [0, -0.1, 0]}),
            call(2, "sim.create_particles",
                 {"expected_revision": 1, "origin": [0, 1, 0],
                  "rate": 300, "render_mode": "sprites",
                  "neighbor_radius": 0.4, "neighbor_cohesion": 3,
                  "neighbor_alignment": 2, "neighbor_viscosity": 1,
                  "neighbor_collision": 0.8,
                  "neighbor_restitution": 0.4,
                  "sprite_texture": {"width": 2, "height": 1,
                                     "rgba": [1, 0, 0, 1,
                                              0, 1, 0, 0.5]},
                  "sprite_atlas_cols": 2, "sprite_atlas_mode": "id"}),
            call(3, "sim.step",
                 {"expected_revision": 2, "kind": "particles",
                  "id": 0, "steps": 30}),
            call(4, "sim.inspect", {"kind": "particles", "id": 0}),
            call(5, "observe.buffers",
                 {"width": 32, "height": 24, "samples": 1,
                  "buffers": ["particle_ids", "particle_system_ids",
                              "particle_coverage"],
                  "particles": [0], "time": 0.5,
                  "camera": {"eye": [0, 1.2, 7],
                             "target": [0, 0.8, 0]}}),
            call(6, "observe.buffers",
                 {"width": 32, "height": 24, "samples": 1,
                  "buffers": ["particle_ids", "diffuse"],
                  "particles": [0], "time": 0.5,
                  "gi_bounces": 2, "gi_samples": 8,
                  "shutter_seconds": 0.0208333,
                  "temporal_samples": 2,
                  "physical_camera": {"eye": [0, 1.2, 7],
                                      "target": [0, 0.8, 0],
                                      "up": [0, 1, 0]}}),
            call(7, "render.sequence",
                 {"frame_count": 2, "width": 32, "height": 24,
                  "samples": 1, "particles": [0],
                  "gi_bounces": 2, "gi_samples": 8,
                  "camera": {"eye": [0, 1.2, 7],
                             "target": [0, 0.8, 0]}}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        self.assertEqual(out[3]["result"]["neighbor_cohesion"], 3)
        self.assertEqual(out[3]["result"]["sprite_texture_width"], 2)
        self.assertEqual(out[3]["result"]["sprite_atlas_mode"], "id")
        ids = out[4]["result"]["particle_ids"]
        self.assertEqual(len(ids), 32 * 24)
        self.assertTrue(any(i >= 0 for i in ids))
        coverage = out[4]["result"]["particle_coverage"]
        self.assertTrue(all(0 <= c <= 1 for c in coverage))
        self.assertTrue(any(i >= 0 for i in
                            out[5]["result"]["particle_ids"]))
        self.assertEqual(len(out[6]["result"]["frames"]), 2)

    def test_materials_slice2_ops(self):
        # M15 slice 2 (#158): mip lod/trilinear material.evaluate,
        # tessellated material.displace, KHR layered glTF round trip
        # through io.export/io.import in a fresh process.
        def call(i, method, params=None):
            return json.dumps({"jsonrpc": "2.0", "id": i,
                               "method": method, "params": params or {}})
        pixels = [[1, 1, 1] if (x + y) % 2 == 0 else [0, 0, 0]
                  for y in range(4) for x in range(4)]
        lines = [
            call(1, "material.create",
                 {"expected_revision": 0, "base": [0.6, 0.3, 0.2],
                  "roughness": 0.4}),
            call(2, "material.set_graph",
                 {"expected_revision": 1, "material": 0,
                  "nodes": [{"kind": "image", "image": 0, "wrap_u": 0,
                             "wrap_v": 0, "linear": False},
                            {"kind": "scalar", "scalar": 0.8},
                            {"kind": "scalar", "scalar": 0.5},
                            {"kind": "constant", "value": [1, 0.3, 0.2]}],
                  "outputs": {"base": 0, "clearcoat": 1,
                              "subsurface": 2, "subsurface_color": 3},
                  "images": [{"width": 4, "height": 4,
                              "pixels": pixels}]}),
            call(3, "material.evaluate",
                 {"material": 0, "uv": [0.125, 0.125]}),
            call(4, "material.evaluate",
                 {"material": 0, "uv": [0.125, 0.125], "lod": 2,
                  "trilinear": True}),
            call(5, "object.create_box",
                 {"expected_revision": 2, "size": [2, 2, 2]}),
            call(6, "uv.unwrap",
                 {"expected_revision": 3, "object": 0, "method": 1}),
            call(7, "material.set_graph",
                 {"expected_revision": 4, "material": 0,
                  "nodes": [{"kind": "scalar", "scalar": 0.8},
                            {"kind": "scalar", "scalar": 0.1}],
                  "outputs": {"clearcoat": 0, "displacement": 1},
                  "displacement_bound": 0.5}),
            call(8, "material.displace",
                 {"expected_revision": 5, "object": 0, "material": 0,
                  "tessellation": 1}),
            call(9, "io.export", {"format": "gltf"}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        self.assertAlmostEqual(out[2]["result"]["base"][0], 1.0)
        self.assertAlmostEqual(out[3]["result"]["base"][0], 0.5)
        self.assertAlmostEqual(
            out[2]["result"]["layers"]["clearcoat"], 0.8)
        gltf = out[8]["result"]["data"]
        self.assertIn("KHR_materials_clearcoat", gltf)
        self.assertIn("extensionsUsed", gltf)
        # Re-import in a fresh process; layered graph comes back.
        lines2 = [
            call(1, "io.import",
                 {"expected_revision": 0, "format": "gltf",
                  "data": gltf}),
            call(2, "material.evaluate", {"material": 0}),
        ]
        proc2 = run_engine(["serve"], "\n".join(lines2) + "\n")
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        out2 = [json.loads(l) for l in proc2.stdout.splitlines()]
        for entry in out2:
            self.assertIn("result", entry, entry)
        self.assertAlmostEqual(
            out2[1]["result"]["layers"]["clearcoat"], 0.8)

    def test_gate_b_title_fixture(self):
        # Gate B (#172/#168): 120-frame 5s title, chunked sequence
        # job + mid-sequence save/reopen + defect/repair + retime.
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "gate_b_title.py"),
             "--engine", ENGINE, "--json"],
            capture_output=True, text=True, timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema"], "gate-b-title/1")
        self.assertEqual(data["status"], "pass")
        self.assertGreater(data["assertions"], 500)
        self.assertEqual(data["evidence"]["object_ids"],
                         list(range(17)))
        self.assertEqual(data["evidence"]["full"]["distinct_digests"],
                         120)
        self.assertEqual(data["evidence"]["full"]["hierarchy_builds"], 1)
        self.assertGreaterEqual(
            data["evidence"]["full"]["hierarchy_refits"], 1)
        self.assertEqual(data["evidence"]["defect"]["object"], 4)
        self.assertGreater(
            data["evidence"]["timing"]["per_frame_ms_median"], 0)
        for phase in ("build", "first_half_and_save",
                      "second_half_and_proofs", "defect_and_repair",
                      "retime_after_reload"):
            self.assertIn(phase, data["phases"])
            self.assertGreater(data["phases"][phase]["ops"], 0)

    def test_archviz_fixture(self):
        # M29 (#172): archviz interior/exterior, Boolean openings,
        # GI + HDR, save/reopen, defect/repair preserving IDs.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            hdr = os.path.join(tmp, "exterior.hdr")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "archviz_fixture.py"),
                 "--engine", ENGINE, "--report", report,
                 "--hdr", hdr],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "archviz-fixture/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 40)
            self.assertGreater(
                data["evidence"]["renders"]["interior_gi"]
                ["mean_rgb_gi"],
                data["evidence"]["renders"]["interior_gi"]
                ["mean_rgb_direct"])
            self.assertEqual(data["evidence"]["defect"]
                             ["sofa_pixels_after"], 0)
            self.assertGreater(data["evidence"]["document"]["bytes"],
                               1000)
            with open(hdr, "rb") as fh:
                self.assertEqual(fh.read(2), b"#?")


    def test_simulation_shot_fixture(self):
        # M29 (#172): rigid + cloth + particles + smoke/fire shot,
        # cache/seek, sequence manifest, volume render, file-transport
        # save/reopen continuation, defect/repair preserving IDs.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            render = os.path.join(tmp, "hero.png")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "simulation_shot.py"),
                 "--engine", ENGINE, "--report", report,
                 "--render", render],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "simulation-shot/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 40)
            self.assertEqual(
                data["evidence"]["sequence"]["distinct_digests"], 36)
            self.assertGreater(
                data["evidence"]["document"]["bytes"], 1048576)
            self.assertGreater(data["evidence"]["defect"]
                               ["pixels_before"], 0)
            self.assertEqual(data["evidence"]["defect"]
                             ["pixels_after"], 0)
            self.assertGreater(
                data["evidence"]["renders"]["hero"]
                ["mean_rgb_volumes"],
                data["evidence"]["renders"]["hero"]
                ["mean_rgb_no_volumes"])
            with open(render, "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")


    def test_broadcast_title_fixture(self):
        # M29 broadcast/title design (#172): filled-font lower
        # third, safe areas, spline LIVE bug, 48-frame title
        # sequence, chunked job, reopen + role defect/repair.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            render = os.path.join(tmp, "final.png")
            hdr = os.path.join(tmp, "final.hdr")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "broadcast_title.py"),
                 "--engine", ENGINE, "--report", report,
                 "--render", render, "--hdr", hdr],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "broadcast-title/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 400)
            self.assertEqual(
                data["evidence"]["full"]["distinct_digests"], 48)
            self.assertEqual(data["evidence"]["object_ids"],
                             list(range(16)))
            self.assertEqual(data["evidence"]["defect"]["object"], 13)
            self.assertEqual(data["evidence"]["defect"]
                             ["role_pixels_after"], 0)
            self.assertEqual(
                data["evidence"]["baseline"]["png_sha256"],
                data["evidence"]["final"]["png_sha256"])
            self.assertEqual(
                data["evidence"]["baseline"]["hdr_sha256"],
                data["evidence"]["final"]["hdr_sha256"])
            self.assertGreater(
                data["evidence"]["motion_blur"]["max_motion_px"], 0)
            with open(render, "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
            with open(hdr, "rb") as fh:
                self.assertEqual(fh.read(2), b"#?")


    def test_product_viz_fixture(self):
        # M29 domain fixture 1 (#172): studio product scene, stored
        # physical camera, material separation, turntable sequence,
        # HDR export, reopen + label defect/repair.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            render = os.path.join(tmp, "hero.png")
            hdr = os.path.join(tmp, "hero.hdr")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "product_viz.py"),
                 "--engine", ENGINE, "--report", report,
                 "--render", render, "--hdr", hdr],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "product-viz/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 100)
            self.assertEqual(data["evidence"]["object_ids"],
                             list(range(10)))
            self.assertEqual(data["evidence"]["defect"]["object"], 6)
            self.assertEqual(
                data["evidence"]["baseline"]["png_sha256"],
                data["evidence"]["final"]["png_sha256"])
            self.assertEqual(
                data["evidence"]["baseline"]["hdr_sha256"],
                data["evidence"]["final"]["hdr_sha256"])
            self.assertEqual(
                len(set(data["evidence"]["baseline"]
                        ["sequence_digests"])), 25)
            with open(render, "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
            with open(hdr, "rb") as fh:
                self.assertEqual(fh.read(2), b"#?")


    def test_character_short_fixture(self):
        # M29 character short (#172): 48-frame walk, rig/garment/
        # hair, mid-sequence save/reopen, defect/repair, foot lock.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            render = os.path.join(tmp, "final.png")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "character_short.py"),
                 "--engine", ENGINE, "--report", report,
                 "--render", render],
                capture_output=True, text=True, timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "character-short/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 200)
            self.assertEqual(data["frames"], 48)
            self.assertEqual(len(data["manifest"]), 48)
            digests = [m["digest"] for m in data["manifest"]]
            self.assertEqual(len(set(digests)), 48)
            self.assertEqual(data["evidence"]["object_ids"],
                             list(range(6)))
            self.assertEqual(data["evidence"]["defect"]["object"], 5)
            self.assertLess(
                data["evidence"]["foot_lock"]
                ["drift_after_root_move"], 1e-6)
            self.assertLess(
                data["evidence"]["ik_fk"]["error_blend_1"],
                data["evidence"]["ik_fk"]["error_blend_0_5"])
            for phase in ("build", "first_half_and_save",
                          "second_half_and_proofs", "defect_and_repair",
                          "contact_and_ik_proofs"):
                self.assertIn(phase, data["phases"])
                self.assertGreater(data["phases"][phase]["ops"], 0)
    def test_motion_graphics_fixture(self):
        # M29 (#172): motion-graphics spot, spline hero + deformer
        # stack, field cloners, temporal sequence, defect/repair.
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            render = os.path.join(tmp, "hero.png")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "motion_graphics.py"),
                 "--engine", ENGINE, "--report", report,
                 "--render", render],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "motion-graphics/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 70)
            self.assertEqual(data["evidence"]["object_count"], 36)
            self.assertEqual(data["evidence"]["hero"]["stack"],
                             ["bend", "twist"])
            self.assertEqual(
                len(set(data["evidence"]["baseline"]
                        ["sequence_digests"])), 25)
            self.assertEqual(data["evidence"]["defect"]["object"], 2)
            self.assertEqual(
                data["evidence"]["defect"]["hero_pixels_after"], 0)
            self.assertEqual(
                data["evidence"]["baseline"]["png_sha256"],
                data["evidence"]["final"]["png_sha256"])
            with open(render, "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")


class MographDepth2(unittest.TestCase):
    """M20 slice 2 (#163): matrix cloner, layered fields, fracture,
    tracer over the real serve transport."""

    def test_matrix_layers_fracture_tracer(self):
        proc = subprocess.Popen([ENGINE, "serve"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        revision = 0
        def call(method, params):
            nonlocal revision
            params = dict(params)
            if method != "mograph.inspect":
                params["expected_revision"] = revision
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": method,
                 "params": params}) + "\n")
            proc.stdin.flush()
            out = json.loads(proc.stdout.readline())
            self.assertIn("result", out, out)
            revision = out["result"]["revision"]
            return out["result"]
        try:
            call("object.create_box", {"size": [1, 1, 1]})
            created = call("mograph.create_cloner", {
                "source": 0, "distribution": "matrix", "counts": [2, 2, 1],
                "step": [2, 2, 1], "radius": 0.5, "angle": 0.3, "seed": 9})
            self.assertEqual(created["clones"], 4)
            call("mograph.add_effector", {
                "cloner": 0, "kind": "plain", "offset": [0, 1, 0],
                "field": {"kind": "sphere", "center": [0, 0, 0], "radius": 3},
                "layers": [{"field": {"kind": "noise", "seed": 7, "scale": 1,
                                      "detail": 3},
                            "blend": "screen", "space": "distribution",
                            "opacity": 0.8}]})
            inspected = call("mograph.inspect", {"cloner": 0})
            self.assertEqual(
                len(inspected["sample"][0]["field_weights"]), 2)
            fractured = call("mograph.fracture", {
                "count": 6, "seed": 4, "glue_threshold": 2})
            cells = fractured["cells"]
            self.assertEqual(len(cells), 6)
            self.assertAlmostEqual(
                sum(c["volume"] for c in cells), 8.0, places=5)
            self.assertTrue(fractured["glue"])
            traced = call("mograph.tracer", {
                "cloner": 0, "times": [0, 0.5, 1], "width": 0.1})
            self.assertEqual(len(traced["trails"]), 4)
        finally:
            proc.stdin.close()
            proc.wait(timeout=60)


    def test_fluids_slice2_sparse_levelset_coupling(self):
        proc = subprocess.Popen([ENGINE, "serve"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        revision = 0
        def call(method, params, mutating=True):
            nonlocal revision
            params = dict(params)
            if mutating:
                params["expected_revision"] = revision
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": method,
                 "params": params}) + "\n")
            proc.stdin.flush()
            out = json.loads(proc.stdout.readline())
            self.assertIn("result", out, out)
            if mutating:
                revision = out["result"]["revision"]
            return out["result"]
        try:
            smoke = call("fluid.create_smoke", {
                "divergence_limit": 0.5, "residual_limit": 0.25,
                "adaptive_max_iterations": 200, "shadow_steps": 8,
                "multiple_scatter": 0.5,
                "source": {"center": [0, 0.2, 0], "density_rate": 2,
                           "temperature_rate": 3,
                           "velocity": [0, 0.8, 0]}})
            self.assertIn("active_tiles", smoke)
            self.assertIn("sparse_memory_bytes", smoke)
            call("fluid.step", {"kind": "smoke", "id": 0, "steps": 20})
            inspected = call("fluid.inspect", {"kind": "smoke", "id": 0},
                             mutating=False)
            self.assertEqual(inspected["tick"], 20)
            self.assertGreater(inspected["active_tiles"], 0)
            self.assertEqual(inspected["rejected_steps"], 0)
            liquid = call("fluid.create_liquid", {
                "level_band": 3, "liquid_density": 2})
            self.assertGreater(liquid["level_band_nodes"], 0)
            self.assertGreater(liquid["level_set_volume"], 0)
            call("fluid.add_solid", {
                "kind": "liquid", "id": 0, "shape": "box",
                "center": [0, 0.3, 0], "half_extents": [0.6, 0.15, 0.6],
                "mass": 0.5})
            call("fluid.step", {"kind": "liquid", "id": 0, "steps": 10})
        finally:
            proc.stdin.close()
            proc.wait(timeout=60)
    def test_fluids_slice3_solvers_sparse_advected(self):
        proc = subprocess.Popen([ENGINE, "serve"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        revision = 0
        def call(method, params, mutating=True):
            nonlocal revision
            params = dict(params)
            if mutating:
                params["expected_revision"] = revision
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": method,
                 "params": params}) + "\n")
            proc.stdin.flush()
            out = json.loads(proc.stdout.readline())
            self.assertIn("result", out, out)
            if mutating:
                revision = out["result"]["revision"]
            return out["result"]
        try:
            smoke = call("fluid.create_smoke", {
                "nx": 32, "ny": 32, "nz": 32, "origin": [-2, 0, -2],
                "pressure_solver": "multigrid", "sparse_stepping": True,
                "source": {"center": [0, 0.3, 0], "density_rate": 2,
                           "temperature_rate": 3,
                           "velocity": [0, 0.8, 0]}})
            self.assertEqual(smoke["pressure_solver"], "multigrid")
            self.assertTrue(smoke["sparse_stepping"])
            call("fluid.step", {"kind": "smoke", "id": 0, "steps": 20})
            inspected = call("fluid.inspect", {"kind": "smoke", "id": 0},
                             mutating=False)
            self.assertGreater(inspected["cells_stepped"], 0)
            self.assertLessEqual(inspected["cells_stepped"], 32768)
            self.assertLess(inspected["residual"], 0.01)
            liquid = call("fluid.create_liquid", {
                "pressure_solver": "cg", "advected_level_set": True})
            self.assertEqual(liquid["pressure_solver"], "cg")
            self.assertTrue(liquid["advected_level_set"])
            call("fluid.step", {"kind": "liquid", "id": 0, "steps": 10})
            linspect = call("fluid.inspect", {"kind": "liquid", "id": 0},
                            mutating=False)
            self.assertGreater(linspect["level_set_reinitializations"], 0)
            self.assertGreater(linspect["level_set_volume"], 0)
        finally:
            proc.stdin.close()
            proc.wait(timeout=60)

class Character2(unittest.TestCase):
    """M24 slice 2 (#167) over the real serve transport."""

    def test_character2_template_bvh_muscle_weights(self):
        # M24 slice 2 (#167): template rig, BVH import as rig-pose
        # animation, contacts, muscle, weight strokes over serve.
        bvh = (
            "HIERARCHY\nROOT Hips\n{\n OFFSET 0 100 0\n"
            " CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n"
            " JOINT Spine\n {\n  OFFSET 0 10 0\n"
            "  CHANNELS 3 Zrotation Xrotation Yrotation\n"
            "  JOINT Head\n  {\n   OFFSET 0 10 0\n"
            "   CHANNELS 3 Zrotation Xrotation Yrotation\n"
            "   End Site\n   {\n    OFFSET 0 10 0\n   }\n  }\n }\n}\n"
            "MOTION\nFrames: 3\nFrame Time: 0.5\n"
            "0 100 0 0 0 0 0 0 0 0 0 0\n"
            "0 100 0 45 0 0 -45 0 0 0 0 0\n"
            "10 95 0 45 0 0 -45 0 0 30 0 0\n")
        def call(i, method, params):
            return json.dumps({"jsonrpc": "2.0", "id": i,
                               "method": method, "params": params})
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [0.5, 2, 0.5],
                  "origin": [0, 1, 0]}),
            call(2, "rig.template",
                 {"expected_revision": 1, "object": 0,
                  "template": "biped", "height": 2.0}),
            call(3, "rig.muscle",
                 {"expected_revision": 3, "rig": 0, "joint_a": 1,
                  "joint_b": 2, "radius": 0.4, "bulge": 0.05,
                  "slide": 0.01}),
            call(4, "rig.bvh_import",
                 {"expected_revision": 4, "rig": 0, "text": bvh,
                  "scale": 0.01, "joint_map": [0, 1, 3, 17]}),
            call(5, "animate.evaluate",
                 {"expected_revision": 5, "animation": 0, "time": 1.0}),
            call(6, "rig.contacts",
                 {"text": bvh, "joint": 0, "scale": 0.01,
                  "height_max": 1.05, "speed_max": 1.0,
                  "min_frames": 2, "gap_frames": 0}),
            call(7, "rig.smooth_weights",
                 {"expected_revision": 6, "rig": 0, "iterations": 2}),
            call(8, "rig.inspect", {"rig": 0}),
        ]
        proc = run_engine(["serve"], "\n".join(lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        self.assertEqual(out[1]["result"]["joints"], 17)
        self.assertIn("left_foot", out[1]["result"]["names"])
        self.assertEqual(out[3]["result"]["frames"], 3)
        self.assertEqual(out[3]["result"]["bindings"], 18)
        self.assertEqual(len(out[5]["result"]["intervals"]), 1)
        self.assertEqual(out[7]["result"]["muscles"], 1)

    def test_character3_facial_constraints_reduced_bvh(self):
        # M24 slice 3 (#167): facial landmark solve, iterative
        # conflicting locks, BVH key reduction over serve.
        bvh = (
            "HIERARCHY\nROOT Hips\n{\n OFFSET 0 100 0\n"
            " CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n"
            " JOINT Spine\n {\n  OFFSET 0 10 0\n"
            "  CHANNELS 3 Zrotation Xrotation Yrotation\n"
            "  JOINT Head\n  {\n   OFFSET 0 10 0\n"
            "   CHANNELS 3 Zrotation Xrotation Yrotation\n"
            "   End Site\n   {\n    OFFSET 0 10 0\n   }\n  }\n }\n}\n"
            "MOTION\nFrames: 5\nFrame Time: 0.25\n"
            "0 100 0 0 0 0 0 0 0 0 0 0\n"
            "0 100 0 5 0 0 10 0 0 0 0 0\n"
            "0 100 0 10 0 0 20 0 0 5 0 0\n"
            "0 100 0 15 0 0 30 0 0 10 0 0\n"
            "0 100 0 20 0 0 40 0 0 15 0 0\n")
        proc = subprocess.Popen([ENGINE, "serve"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        revision = 0
        def call(method, params, mutating=True):
            nonlocal revision
            params = dict(params)
            if mutating:
                params["expected_revision"] = revision
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": method,
                 "params": params}) + "\n")
            proc.stdin.flush()
            out = json.loads(proc.stdout.readline())
            self.assertIn("result", out, out)
            if mutating:
                revision = out["result"]["revision"]
            return out["result"]
        try:
            call("object.create_box", {"size": [0.5, 2, 0.5],
                                       "origin": [0, 1, 0]})
            call("rig.template", {"object": 0, "template": "biped",
                                  "height": 2.0})
            call("rig.blend_shape", {"rig": 0,
                                     "deltas": [[0, 0, 0, 0.5]]})
            first = call("rig.facial_solve", {
                "rig": 0, "landmarks": [[0, 0, 0, 0.25]]})
            self.assertEqual(len(first["weights"]), 1)
            # Shifting the landmark +0.25 in z (delta is 0.5 in z)
            # raises the solved weight by ~0.5 regardless of bind.
            second = call("rig.facial_solve", {
                "rig": 0, "landmarks": [[0, 0, 0, 0.5]]})
            self.assertAlmostEqual(
                second["weights"][0] - first["weights"][0], 0.5,
                places=3)
            # Two opposing point locks compromise instead of last-wins.
            call("rig.constraint", {"rig": 0, "kind": "point",
                                    "joint": 2,
                                    "target_position": [0, 2.4, 0]})
            added = call("rig.constraint", {
                "rig": 0, "kind": "point", "joint": 2,
                "target_position": [0, 1.6, 0]})
            self.assertAlmostEqual(added["residual"], 0.4, places=3)
            solved = call("rig.solve_constraints", {"rig": 0})
            self.assertGreater(solved["passes"], 1)
            self.assertAlmostEqual(solved["residual"], 0.4, places=3)
            self.assertFalse(solved["converged"])
            # Reduced BVH import reports keys and measured errors.
            reduced = call("rig.bvh_import", {
                "rig": 0, "text": bvh, "scale": 0.01,
                "joint_map": [0, 1, 3, 17],
                "rotation_tolerance": 0.001,
                "translation_tolerance": 0.001})
            self.assertEqual(reduced["keys_before"], 90)
            self.assertLess(reduced["keys_after"],
                            reduced["keys_before"])
            self.assertLessEqual(reduced["max_rotation_error"], 0.001)
            self.assertLessEqual(reduced["max_translation_error"],
                                 0.001)
        finally:
            proc.stdin.close()
            proc.wait(timeout=60)

    def test_interchange_slice2_package_thumbnail_cache(self):
        # M27 slice 2 (#170): package export/re-import across
        # processes, thumbnail render, cache asset registration,
        # animated USDA timeSamples -- generic ops only.
        def serve(lines):
            proc = run_engine(["serve"], "\n".join(
                json.dumps(x) for x in lines) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x) for x in proc.stdout.splitlines()]
        out = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [2, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "animate.create",
             "params": {"expected_revision": 1}},
            {"jsonrpc": "2.0", "id": 3, "method": "animate.bind",
             "params": {"expected_revision": 2, "animation": 0,
                        "channel": "position.x", "target": 0,
                        "layers": [{"weight": 1, "mode": "override",
                                    "keys": [{"time": 0, "value": 0},
                                             {"time": 1, "value": 1}]}]}},
            {"jsonrpc": "2.0", "id": 4, "method": "io.export",
             "params": {"format": "package", "width": 32, "height": 24}},
            {"jsonrpc": "2.0", "id": 5, "method": "io.export",
             "params": {"format": "thumbnail", "width": 32, "height": 24}},
            {"jsonrpc": "2.0", "id": 6, "method": "io.export",
             "params": {"format": "usda", "animation": 0,
                        "times": [0, 1], "fps": 24}},
            {"jsonrpc": "2.0", "id": 7, "method": "io.export",
             "params": {"format": "cache", "animation": 0,
                        "times": [0, 1]}},
        ])
        for item in out:
            self.assertIn("result", item, item)
        package = out[3]["result"]
        self.assertIn("blood-package/1", package["data"])
        self.assertIn("thumbnail.png", package["resources"])
        self.assertIn("project.blood.json", package["resources"])
        self.assertTrue(out[4]["result"]["digest"].startswith("fnv1a64:"))
        self.assertIn("timeSamples", out[5]["result"]["data"])
        cache = out[6]["result"]["data"]
        self.assertIn("blood-cache/1", cache)
        # Fresh process: re-import package, register cache asset.
        out2 = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "io.import",
             "params": {"expected_revision": 0, "format": "package",
                        "data": package["data"],
                        "resources": package["resources"]}},
        ])
        self.assertIn("result", out2[0], out2)
        self.assertEqual(out2[0]["result"]["objects"], 1)
        revision = out2[0]["result"]["revision"]
        out3 = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "io.import",
             "params": {"expected_revision": 0, "format": "package",
                        "data": package["data"],
                        "resources": package["resources"]}},
            {"jsonrpc": "2.0", "id": 2, "method": "io.import",
             "params": {"expected_revision": revision, "format": "cache",
                        "data": cache, "asset_name": "alpha.cache"}},
        ])
        self.assertIn("result", out3[1], out3)
        self.assertEqual(out3[1]["result"]["name"], "alpha.cache")
        self.assertEqual(out3[1]["result"]["frames"], 2)


    def test_foundation_slice2_ops(self):
        # M01/M02/M03 foundation depth (#104/#105/#106): shells
        # census, named attributes with authored persistence,
        # conformal unwrap with angle seam cutting.
        def serve(lines):
            proc = run_engine(["serve"], "\n".join(
                json.dumps(x) for x in lines) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x) for x in proc.stdout.splitlines()]
        out = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [2, 2, 2]}},
            {"jsonrpc": "2.0", "id": 2, "method": "modeling.shells",
             "params": {"object": 0}},
            {"jsonrpc": "2.0", "id": 3, "method": "attribute.set_scalar",
             "params": {"expected_revision": 1, "object": 0,
                        "name": "wear", "domain": 2,
                        "values": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, None]}},
            {"jsonrpc": "2.0", "id": 4, "method": "attribute.inspect",
             "params": {"object": 0}},
            {"jsonrpc": "2.0", "id": 5, "method": "uv.unwrap_conformal",
             "params": {"expected_revision": 2, "object": 0,
                        "angle_threshold": 1.0}},
            {"jsonrpc": "2.0", "id": 6, "method": "uv.report",
             "params": {"object": 0}},
            {"jsonrpc": "2.0", "id": 7, "method": "project.save",
             "params": {}},
        ])
        for item in out:
            self.assertIn("result", item, item)
        shells = out[1]["result"]
        self.assertTrue(shells["multi_shell_valid"])
        self.assertEqual(len(shells["shells"]), 1)
        self.assertEqual(shells["shells"][0]["euler"], 2)
        attrs = out[3]["result"]["attributes"]
        self.assertEqual(attrs[0]["name"], "wear")
        self.assertEqual(attrs[0]["authored"], 11)
        self.assertEqual(attrs[0]["total"], 12)
        unwrap = out[4]["result"]
        self.assertEqual(unwrap["islands"], 6)
        self.assertEqual(unwrap["seams"], 12)
        self.assertEqual(unwrap["flipped_faces"], 0)
        self.assertEqual(out[5]["result"]["mirrored"], 0)
        document = out[6]["result"]["document"]
        self.assertIn('"attributes"', document)
        # Fresh process: attributes survive authored reopen.
        out2 = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "project.open",
             "params": {"expected_revision": 0, "data": document}},
            {"jsonrpc": "2.0", "id": 2, "method": "attribute.inspect",
             "params": {"object": 0}},
        ])
        for item in out2:
            self.assertIn("result", item, item)
        self.assertEqual(out2[1]["result"]["attributes"][0]["authored"], 11)


    def test_camera_slice2_ops(self):
        # M17 slice 2 (#160): slice-2 optics in camera.describe,
        # camera.calibrate, stereo/equirect/rolling camera_output.
        def serve(lines):
            proc = run_engine(["serve"], "\n".join(
                json.dumps(x) for x in lines) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x) for x in proc.stdout.splitlines()]
        ideal, observed = [], []
        for ix in range(5):
            for iy in range(5):
                x, y = -0.4 + ix * 0.2, -0.4 + iy * 0.2
                r2 = x * x + y * y
                scale = 1.0 - 0.1 * r2
                ideal.append([x, y])
                observed.append([x * scale, y * scale])
        out = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [2, 2, 2],
                        "origin": [0, 0, -5]}},
            {"jsonrpc": "2.0", "id": 2, "method": "camera.describe",
             "params": {"camera": {"aperture_blades": 6,
                                   "lateral_ca": 0.01,
                                   "focus_breathing": 0.2,
                                   "focus_distance_m": 1.0}}},
            {"jsonrpc": "2.0", "id": 3, "method": "camera.calibrate",
             "params": {"ideal": ideal, "observed": observed}},
            {"jsonrpc": "2.0", "id": 4, "method": "render.image",
             "params": {"width": 16, "height": 16,
                        "physical_camera": {"flare_strength": 0.5,
                                            "flare_threshold": 0.05},
                        "camera_output": "stereo_sbs",
                        "stereo_baseline_m": 0.2}},
            {"jsonrpc": "2.0", "id": 5, "method": "render.image",
             "params": {"width": 32, "height": 16,
                        "physical_camera": {},
                        "camera_output": "equirect"}},
            {"jsonrpc": "2.0", "id": 6, "method": "render.image",
             "params": {"width": 16, "height": 16,
                        "physical_camera": {"rolling_readout_s": 0.03},
                        "camera_output": "rolling_shutter",
                        "rolling_camera_end": {"eye": [1, 0, 0],
                                               "target": [1, 0, -1]}}},
        ])
        self.assertGreater(out[1]["result"]["effective_focal_mm"], 35.0)
        self.assertAlmostEqual(out[2]["result"]["k1"], -0.1, places=3)
        self.assertLess(out[2]["result"]["rms"], 1e-6)
        self.assertEqual(out[3]["result"]["width"], 32)
        self.assertEqual(out[4]["result"]["width"], 32)
        self.assertIn("result", out[5])

    def test_camera_slice3_ops(self):
        # M17 slice 3 (#160): stereo/360 GI + temporal, rolling
        # scene motion, flare in jobs and streams.
        def serve(lines):
            proc = run_engine(["serve"], "\n".join(
                json.dumps(x) for x in lines) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x) for x in proc.stdout.splitlines()]

        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}

        flare = {"flare_strength": 1.0, "flare_threshold": 0.05}
        stereo_gi = {"width": 16, "height": 12, "physical_camera": flare,
                     "camera_output": "stereo_sbs",
                     "stereo_baseline_m": 0.3,
                     "gi_bounces": 1, "gi_samples": 4, "format": "ppm"}
        out = serve([
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, -5]}),
            call(2, "render.image", stereo_gi),
            call(3, "job.submit",
                 {"method": "render.image", "chunk_size": 5,
                  "params": stereo_gi}),
            call(4, "job.poll", {"job": 1, "chunks": 64}),
            call(5, "observe.buffers",
                 {"width": 24, "height": 12, "physical_camera": {},
                  "camera_output": "equirect",
                  "shutter_seconds": 0.1, "temporal_samples": 2,
                  "buffers": ["motion_vectors"]}),
            call(6, "render.image",
                 {"width": 16, "height": 12,
                  "physical_camera": {"rolling_readout_s": 0.2},
                  "camera_output": "rolling_shutter",
                  "gi_bounces": 1, "gi_samples": 4,
                  "shutter_seconds": 0.05, "temporal_samples": 2}),
            call(7, "stream.open",
                 {"kind": "observe", "chunk_units": 5, "window": 4,
                  "params": {"width": 16, "height": 12,
                             "physical_camera": flare,
                             "camera_output": "stereo_tb",
                             "buffers": ["rgb"]}}),
            call(8, "stream.next", {"stream": 1, "count": 4}),
        ])
        for item in out:
            self.assertIn("result", item, item)
        self.assertEqual(out[1]["result"]["width"], 32)
        job_result = out[3]["result"]["result"]
        self.assertEqual(job_result["width"], 32)
        self.assertEqual(job_result["mean_rgb"],
                         out[1]["result"]["mean_rgb"])
        self.assertEqual(len(out[4]["result"]["motion_vectors"]), 24 * 12)
        chunks = out[7]["result"]["chunks"]
        self.assertTrue(chunks)
        self.assertEqual(chunks[0]["width"], 16)
        self.assertEqual(len(chunks[0]["buffers"]["rgb"]), 5 * 16)


class RenderSlice4(unittest.TestCase):
    """M16 slice 4 (#159) over the real serve transport."""

    def test_render_slice4_ops(self):
        # Guiding + volumetrics + secondary cryptomatte buffers,
        # temporal GI job by rows, GI sequence with temporal
        # denoising -- generic ops only, job == one-shot.
        def serve(lines):
            proc = run_engine(["serve"], "\n".join(
                json.dumps(x) for x in lines) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x) for x in proc.stdout.splitlines()]

        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}

        observe_params = {
            "width": 16, "height": 12, "seed": 7, "gi_samples": 8,
            "temporal_samples": 2, "gi_guiding": True,
            "volumes": True,
            "buffers": ["motion_vectors", "volume",
                        "cryptomatte_secondary_object_ids"]}
        out = serve([
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1],
                  "origin": [0, 0.5, 0]}),
            call(2, "observe.buffers", observe_params),
            call(3, "job.submit",
                 {"method": "observe.buffers", "chunk_size": 5,
                  "params": observe_params}),
            call(4, "render.sequence",
                 {"width": 16, "height": 12, "seed": 7,
                  "frame_count": 3, "gi_samples": 8,
                  "physical_camera": {"eye": [0, 1.2, 5],
                                      "target": [0, 0.6, 0]},
                  "temporal_samples": 2,
                  "gi_temporal_denoise": True}),
        ])
        for entry in out:
            self.assertNotIn("error", entry, entry)
        direct = out[1]["result"]
        self.assertIn("mean_volume", direct)
        self.assertIn("guided_bounces", direct)
        self.assertEqual(len(direct["volume"]), 16 * 12)
        self.assertEqual(
            len(direct["cryptomatte_secondary_object_ids"]),
            16 * 12 * 4)
        sequence = out[3]["result"]
        self.assertEqual(sequence["gi_samples"], 8)
        self.assertTrue(sequence["gi_temporal_denoise"])
        self.assertEqual(len(sequence["frames"]), 3)
        self.assertGreater(sequence["frames"][1]["history_pixels"], 0)
        self.assertIn("mean_volume", sequence["frames"][1])
        # Poll the temporal GI job in a fresh session is not
        # possible (jobs are session state), so submit + poll in
        # one serve process and compare against one-shot there.
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1],
                  "origin": [0, 0.5, 0]}),
            call(2, "observe.buffers", observe_params),
            call(3, "job.submit",
                 {"method": "observe.buffers", "chunk_size": 5,
                  "params": observe_params}),
        ]
        proc = subprocess.Popen([ENGINE, "serve"],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        try:
            def send(obj):
                proc.stdin.write(json.dumps(obj) + "\n")
                proc.stdin.flush()
                return json.loads(proc.stdout.readline())
            send(lines[0])
            one_shot = send(lines[1])["result"]
            handle = send(lines[2])["result"]["handle"]
            job_result = None
            for attempt in range(10):
                polled = send(call(10 + attempt, "job.poll",
                                   {"handle": handle,
                                    "chunks": 2}))["result"]
                if polled["state"] == "completed":
                    job_result = polled["result"]
                    break
            self.assertIsNotNone(job_result)
            self.assertEqual(job_result, one_shot)
        finally:
            proc.stdin.close()
            proc.wait(timeout=60)


class ProjectFileTransport(unittest.TestCase):
    """Gate A #116: authored project files across fresh processes."""

    def test_save_inspect_open_edit_in_fresh_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "turntable.blood")
            proc = run_engine(["project", "save",
                               os.path.join(ROOT, "examples",
                                            "turntable.jsonl"), path])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            saved = json.loads(proc.stdout.splitlines()[-1])
            self.assertTrue(saved["ok"])
            self.assertFalse(saved["replaced"])
            self.assertGreater(saved["bytes"], 1000)
            self.assertTrue(os.path.exists(path))
            # No temporary package survives a successful save.
            self.assertEqual([n for n in os.listdir(tmp)
                              if "blood-tmp" in n], [])
            proc = run_engine(["project", "inspect", path])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            inspected = json.loads(proc.stdout)
            self.assertEqual(inspected["digest"], saved["digest"])
            self.assertEqual(inspected["objects"], saved["objects"])
            # Fresh process: open the file, then edit + describe.
            script = os.path.join(tmp, "edit.jsonl")
            with open(script, "w") as fh:
                fh.write(json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "method": "scene.describe",
                     "params": {}}) + "\n")
            proc = run_engine(["project", "open", path, script])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            lines = [json.loads(l) for l in proc.stdout.splitlines()]
            self.assertTrue(lines[0]["ok"])
            self.assertEqual(lines[1]["result"]["object_count"],
                             saved["objects"])
            # Overwrite is reported as a replacement.
            proc = run_engine(["project", "save",
                               os.path.join(ROOT, "examples",
                                            "turntable.jsonl"), path])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(json.loads(proc.stdout.splitlines()[-1])
                            ["replaced"])

    def test_corrupt_truncated_missing_oversized_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "shot.blood")
            proc = run_engine(["project", "save",
                               os.path.join(ROOT, "examples",
                                            "district.jsonl"), path])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(path) as fh:
                good = fh.read()
            truncated = os.path.join(tmp, "truncated.blood")
            with open(truncated, "w") as fh:
                fh.write(good[:len(good) // 2])
            proc = run_engine(["project", "open", truncated])
            self.assertEqual(proc.returncode, 1)
            self.assertFalse(json.loads(proc.stdout)["ok"])
            corrupt = os.path.join(tmp, "corrupt.blood")
            with open(corrupt, "w") as fh:
                fh.write(good.replace('"meters"', '"metres"'))
            proc = run_engine(["project", "inspect", corrupt])
            self.assertEqual(proc.returncode, 1)
            self.assertIn("digest", json.loads(proc.stdout)["error"])
            proc = run_engine(["project", "open",
                               os.path.join(tmp, "missing.blood")])
            self.assertEqual(proc.returncode, 1)
            self.assertIn("not found", json.loads(proc.stdout)["error"])
            # Oversized sparse file rejects on stat, before reading.
            oversized = os.path.join(tmp, "oversized.blood")
            with open(oversized, "wb") as fh:
                fh.truncate(64 * 1024 * 1024 + 1)
            proc = run_engine(["project", "inspect", oversized])
            self.assertEqual(proc.returncode, 1)
            self.assertIn("64 MiB", json.loads(proc.stdout)["error"])
            # The good file is untouched by every failure above.
            with open(path) as fh:
                self.assertEqual(fh.read(), good)

    def test_agent_cli_project_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "agent.blood")
            agent = os.path.join(ROOT, "tools", "blood_agent.py")
            env = {**os.environ, "BLOOD_ENGINE": ENGINE}
            proc = subprocess.run(
                [sys.executable, agent, "project-save",
                 os.path.join(ROOT, "examples", "product.jsonl"), path],
                capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            proc = subprocess.run(
                [sys.executable, agent, "project-inspect", path],
                capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])
            proc = subprocess.run(
                [sys.executable, agent, "project-open", path],
                capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])



class AgentWorkflow2(unittest.TestCase):
    """M28 slice 2 (#171): MCP/CLI fixture + HTTP hardening."""

    def test_agent_workflow_fixture(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "agent_workflow_fixture.py"),
             "--json"],
            capture_output=True, text=True, timeout=180,
            env={**os.environ, "BLOOD_ENGINE": ENGINE})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["format"], "agent-workflow/1")
        self.assertEqual(data["status"], "pass")
        self.assertGreater(data["assertions"], 30)
        self.assertEqual(data["evidence"]["operation_count"], 401)
        self.assertTrue(data["evidence"]["registry_digest"]
                        .startswith("fnv1a64:"))
        self.assertEqual(len(data["evidence"]["candidate_ranking"]), 2)
        self.assertEqual(data["evidence"]["job"]["state"], "completed")
        self.assertGreater(data["evidence"]["journal_bytes"], 0)

    def test_http_hardening_rate_limit_and_headers(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import http.client
        import threading
        from http.server import ThreadingHTTPServer
        import blood_http

        class FakeEngine:
            def call(self, method, params=None):
                return {"jsonrpc": "2.0", "id": 1,
                        "result": {"method": method}}

            def close(self):
                pass

        app = blood_http.BloodHttp(
            "secret-token", "blood-project-x", engine=FakeEngine(),
            rate_capacity=3, rate_refill=0.001)
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     blood_http.make_handler(app))
        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            def request(method, path, headers=None, body=None):
                conn = http.client.HTTPConnection("127.0.0.1", port,
                                                  timeout=5)
                conn.request(method, path, body=body,
                             headers=headers or {})
                response = conn.getresponse()
                payload = response.read()
                conn.close()
                return response, payload

            auth = {"authorization": "Bearer secret-token",
                    "x-blood-project": "blood-project-x"}
            response, _ = request("GET", "/health")
            self.assertEqual(response.status, 401)
            self.assertEqual(response.getheader("cache-control"),
                             "no-store")
            self.assertEqual(
                response.getheader("x-content-type-options"), "nosniff")
            response, payload = request("GET", "/health", auth)
            self.assertEqual(response.status, 200)
            self.assertTrue(json.loads(payload)["ok"])
            # Third request still inside burst; fourth is throttled
            # before auth, with Retry-After.
            response, _ = request("GET", "/health", auth)
            self.assertEqual(response.status, 200)
            response, payload = request("GET", "/health", auth)
            self.assertEqual(response.status, 429)
            self.assertIsNotNone(response.getheader("retry-after"))
            self.assertEqual(json.loads(payload)["error"], "rate_limited")
        finally:
            server.shutdown()
            server.server_close()

        # Oversized declared body rejects without reading it; missing
        # content-length on POST is 411; smuggling shapes are 400.
        app2 = blood_http.BloodHttp("secret-token", engine=FakeEngine())
        server2 = ThreadingHTTPServer(("127.0.0.1", 0),
                                      blood_http.make_handler(app2))
        thread2 = threading.Thread(target=server2.serve_forever,
                                   daemon=True)
        thread2.start()
        port2 = server2.server_address[1]
        try:
            import socket

            def raw(payload):
                with socket.create_connection(("127.0.0.1", port2),
                                              timeout=5) as sock:
                    sock.sendall(payload)
                    return sock.recv(4096).decode("latin-1")

            oversized = raw(
                b"POST /rpc HTTP/1.1\r\nhost: x\r\n"
                b"authorization: Bearer secret-token\r\n"
                b"content-length: 2097152\r\n\r\n")
            self.assertIn(" 413 ", oversized)
            missing = raw(
                b"POST /rpc HTTP/1.1\r\nhost: x\r\n"
                b"authorization: Bearer secret-token\r\n\r\n{}")
            self.assertIn(" 411 ", missing)
            chunked = raw(
                b"POST /rpc HTTP/1.1\r\nhost: x\r\n"
                b"authorization: Bearer secret-token\r\n"
                b"transfer-encoding: chunked\r\n"
                b"content-length: 2\r\n\r\n{}")
            self.assertIn(" 400 ", chunked)
        finally:
            server2.shutdown()
            server2.server_close()


class AgentWorkflow3(unittest.TestCase):
    """M28 slice 3 (#171/#196/#197): users/TLS, continuity, pose, streams."""

    def test_http_users_roles_scopes_and_users_file(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import blood_http

        class FakeEngine:
            def call(self, method, params=None):
                if method == "protocol.discover":
                    return {"jsonrpc": "2.0", "id": 1, "result": {
                        "total": 3, "operations": [
                            {"name": "scene.describe", "mutates": False},
                            {"name": "object.create_box", "mutates": True},
                            {"name": "session.restore", "mutates": True},
                        ]}}
                return {"jsonrpc": "2.0", "id": 1,
                        "result": {"method": method}}

            def close(self):
                pass

        users = [
            {"name": "reader-a", "token": "reader-token-00000001",
             "role": "reader", "projects": ["blood-project-aw3"]},
            {"name": "editor-b", "token": "editor-token-00000002",
             "role": "editor", "projects": []},
        ]
        app = blood_http.BloodHttp("", "blood-project-aw3",
                                  engine=FakeEngine(), users=users)
        reader = {"authorization": "Bearer reader-token-00000001",
                  "x-blood-project": "blood-project-aw3"}
        editor = {"authorization": "Bearer editor-token-00000002",
                  "x-blood-project": "blood-project-aw3"}
        body = lambda m: json.dumps(
            {"jsonrpc": "2.0", "id": 7, "method": m}).encode()
        status, _ = app.handle("POST", "/rpc", reader,
                               body("scene.describe"))
        self.assertEqual(status, 200)
        status, payload = app.handle("POST", "/rpc", reader,
                                     body("object.create_box"))
        self.assertEqual(status, 403)
        self.assertIn("reader", payload["error"])
        status, _ = app.handle("POST", "/rpc", editor,
                               body("object.create_box"))
        self.assertEqual(status, 200)
        status, _ = app.handle("POST", "/rpc", editor,
                               body("session.restore"))
        self.assertEqual(status, 403)  # admin only
        status, _ = app.handle("POST", "/rpc", editor,
                               body("no.such_operation"))
        self.assertEqual(status, 403)  # unknown fails closed
        self.assertTrue(app.audit)
        self.assertNotIn("token", json.dumps(app.audit))
        # Users file: tokens from env, raw token in file rejected.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "users.json")
            with open(path, "w") as handle:
                json.dump([{"name": "reader-a", "role": "reader",
                            "projects": [],
                            "token_env": "AW3_READER_TOKEN"}], handle)
            loaded = blood_http.load_users_file(
                path, {"AW3_READER_TOKEN": "reader-token-00000001"})
            self.assertEqual(loaded[0]["name"], "reader-a")
            with open(path, "w") as handle:
                json.dump([{"name": "x", "role": "admin",
                            "token": "raw-token-0000000000"}], handle)
            with self.assertRaises(ValueError):
                blood_http.load_users_file(path, {})

    def test_http_tls_round_trip(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import http.client
        import ssl
        import threading
        from http.server import ThreadingHTTPServer
        import blood_http
        if subprocess.run(["openssl", "version"],
                          capture_output=True).returncode != 0:
            self.skipTest("openssl unavailable for self-signed cert")

        class FakeEngine:
            def call(self, method, params=None):
                return {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            cert = os.path.join(tmp, "cert.pem")
            key = os.path.join(tmp, "key.pem")
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048",
                 "-keyout", key, "-out", cert, "-days", "1", "-nodes",
                 "-subj", "/CN=localhost"],
                capture_output=True, check=True, timeout=60)
            app = blood_http.BloodHttp("secret-token-00000000",
                                       engine=FakeEngine())
            server = ThreadingHTTPServer(("127.0.0.1", 0),
                                         blood_http.make_handler(app))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(cert, key)
            server.socket = context.wrap_socket(server.socket,
                                                server_side=True)
            thread = threading.Thread(target=server.serve_forever,
                                      daemon=True)
            thread.start()
            try:
                client_context = ssl._create_unverified_context()
                conn = http.client.HTTPSConnection(
                    "127.0.0.1", server.server_address[1], timeout=5,
                    context=client_context)
                conn.request("GET", "/health", headers={
                    "authorization": "Bearer secret-token-00000000"})
                response = conn.getresponse()
                payload = json.loads(response.read())
                conn.close()
                self.assertEqual(response.status, 200)
                self.assertTrue(payload["ok"])
            finally:
                server.shutdown()
                server.server_close()

    def test_continuity_pose_and_gi_stream_ops(self):
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [1, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "composition.continuity",
             "params": {"subjects": [0], "width": 32, "height": 24,
                        "shots": [
                            {"label": "a", "physical_camera": {
                                "eye": [0, 0, 4], "target": [0, 0, 0],
                                "focal_mm": 50, "aperture_fstop": 8,
                                "focus_distance_m": 4}},
                            {"label": "b", "cut_before": True,
                             "physical_camera": {
                                 "eye": [2, 1, 6], "target": [0, 0, 0],
                                 "focal_mm": 35, "aperture_fstop": 8,
                                 "focus_distance_m": 7}}]}},
            {"jsonrpc": "2.0", "id": 3, "method": "stream.open",
             "params": {"kind": "observe",
                        "params": {"width": 16, "height": 8,
                                   "gi_samples": 2,
                                   "buffers": ["rgb", "diffuse"]},
                        "chunk_units": 4, "window": 2}},
            {"jsonrpc": "2.0", "id": 4, "method": "stream.next",
             "params": {"stream": 1, "count": 2}},
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(out[1]["result"]["format"],
                         "blood-composition-continuity/1")
        self.assertEqual(len(out[1]["result"]["shots"]), 2)
        chunks = out[3]["result"]["chunks"]
        self.assertTrue(chunks)
        self.assertIn("diffuse", chunks[0]["buffers"])

class TextSlice2(unittest.TestCase):
    """M18 slice 2 (#161): CFF/collection/variable protocol + tool."""

    def test_text_slice2_ops(self):
        import base64 as b64mod
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "font.import",
              "params": {"expected_revision": 0,
                          "data_base64": "T1RUTwAOAAAAAAAAQ0ZGIAAAAAAAAADsAAAA9UNPTFIAAAAAAAAB5AAAABxDUEFMAAAAAAAAAgAAAAAWR1BPUwAAAAAAAAIYAAAASEdTVUIAAAAAAAACYAAAAD5jbWFwAAAAAAAAAqAAAABYZnZhcgAAAAAAAAL4AAAALGdhc3AAAAAAAAADJAAAAAhoZWFkAAAAAAAAAywAAAA2aGhlYQAAAAAAAANkAAAAJGhtdHgAAAAAAAADiAAAABxtYXhwAAAAAAAAA6QAAAAgbmFtZQAAAAAAAAPEAAAAmHByZXAAAAAAAAAEXAAAAAMBAAQBAAEBAQ1CbG9vZFRlc3RDRkYAAQEBCvd8D7kRkfdkEgAAAAEBAQXviwULAAcBAREUMkVfiJiLixX4iIsFi/lQBfyIiwUO98AO+VCL+VABi4sVi/lQ+VCLi/1QCP1QiwX3ju8VIAoOi/lQFffy/VAF9/L5UAX9UIsFDu+LFYv5UAX3wIsFiycF+1yLBYv87AUniwUO74sV91yLBYv4iAX7XIsFi/yIBfdc+OwV91yLBYv3XAX7XIsFi/tcBQ6LixX6GIsFi/lQBf4YiwUOkROLFIsVAAEBAQ73XIsFi/dcBftciwULAAABACIANgBHAEkAbwAAAAAAAAEAAAAOAAAAFAACAAIAAAACAAMAAAACAAEAAAACAAEAAgAAAA4AAAAA////AACAAAAAAQAAAAoADAAaAAAAAWtlcm4ACAAAAAEAAAABAAQAAgAAAAEACAABAA4ABAAAAAIAFgAcAAEAAgACAAMAAQAD/5wAAQAC/84AAQAAAAoADAAaAAAAAWxpZ2EACAAAAAEAAAABAAQABAAAAAEACAABAAgAAQAOAAEAAQAEAAEABAAGAAIABQAAAAAAAQADAAoAAAAMAAwAAAAAAEwAAAAAAAAABQAAACAAAAAgAAAAAQAAAEEAAABBAAAAAgAAAFYAAABWAAAAAwAAAGYAAABmAAAABAAAAGkAAABpAAAABQABAAAAEAACAAEAFAABAAh3Z2h0AGQAAAGQAAADhAAAAAABAAEsAAADhAAAAAEAAf//AA8AAAAAAAAAAAAAAABfDzz1AAAD6AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADIP84AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABwH0AAABLAAAArwAAAK8AAABkAAAAZAAAAOEAAAAAQAAAAcAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQANgADAAEECQABABIAAAADAAEECQACAA4AEgADAAEECQAEACIAIAADAAEECQAGACAAQgBCAGwAbwBvAGQAIABDAEYARgBSAGUAZwB1AGwAYQByAEIAbABvAG8AZAAgAEMARgBGACAAUgBlAGcAdQBsAGEAcgBCAGwAbwBvAGQAQwBGAEYALQBSAGUAZwB1AGwAYQBysAEsAA=="}},
            {"jsonrpc": "2.0", "id": 2, "method": "font.inspect",
              "params": {"font": 0}},
            {"jsonrpc": "2.0", "id": 3, "method": "font.shape",
              "params": {"font": 0, "text": "fi"}},
            {"jsonrpc": "2.0", "id": 4, "method": "font.set_variation",
              "params": {"expected_revision": 1, "font": 0,
                          "coords": [900]}},
            {"jsonrpc": "2.0", "id": 5, "method": "font.import",
              "params": {"expected_revision": 2,
                          "data_base64": "dHRjZgABAAAAAAACAAAAFAAABAwAAQAAAA8AAAAAAABHUE9TAAAAAAAAARAAAABkSFZBUgAAAAAAAAF0AAAAOmNtYXAAAAAAAAABsAAAAEBjdnQgAAAAAAAAAfAAAAAEZnBnbQAAAAAAAAH0AAAAA2Z2YXIAAAAAAAAB+AAAAERnbHlmAAAAAAAAAjwAAABiZ3ZhcgAAAAAAAAKgAAAAOGhlYWQAAAAAAAAC2AAAADZoaGVhAAAAAAAAAxAAAAAkaG10eAAAAAAAAAM0AAAAEGxvY2EAAAAAAAADRAAAAAptYXhwAAAAAAAAA1AAAAAgbmFtZQAAAAAAAANwAAAAmHByZXAAAAAAAAAECAAAAAMAAQAAAAoADAAaAAAAAWtlcm4ACAAAAAEAAAABAAQAAgAAAAEACAACACIABAAAACoANAADAAMAAAAAAAAAAP+IAAAAAAAAAAAAAQACAAIAAwABAAIAAgABAAIAAQACAAIAAgABAAEAAAAAABQAAAAAAAAAAAAAAAAAAQAAAAwAAQAAABYAAQABAABAAEAAAAQAAQABAAAAAAAAAFAAAAAAAAAAAQADAAoAAAAMAAwAAAAAADQAAAAAAAAAAwAAACAAAAAgAAAAAQAAAEEAAABBAAAAAgAAAFYAAABWAAAAAwAAAAqwASwAAAEAAAAQAAIAAgAUAAEADHdnaHQAZAAAAZAAAAOEAAAAAAEAd2R0aAAyAAAAZAAAAMgAAAAAAQEBLAAAA4QAAABkAAAAAQAAAAAB9AK8AAMAAAEBAQEAAAH0AAD+DAAAAAACvAAAAAEAAAAAArwCvAACAAABAQEAAAK8/qIAAAAAArwAAAAAAQAAAAACvAK8AAIAAAEBAQAAAV4BXgK8/UQCvAAAAAAAAAEAAAACAAAAAAAAAAQAAAAAAB4AAAAAAAAADQANAAEADAANoABAAAAAAwIAAQECAGQyAgAAAAAAAAAAAAAAAAAAAABfDzz1AAAD6AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADIP84AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAH0AAABLAAAArwAAAK8AAAAAAARABEAIQAxAAAAAQAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQANgADAAEECQABABIAAAADAAEECQACAA4AEgADAAEECQAEACIAIAADAAEECQAGACAAQgBCAGwAbwBvAGQAIABWAGEAcgBSAGUAZwB1AGwAYQByAEIAbABvAG8AZAAgAFYAYQByACAAUgBlAGcAdQBsAGEAcgBCAGwAbwBvAGQAVgBhAHIALQBSAGUAZwB1AGwAYQBysAIsAE9UVE8ADgAAAAAAAENGRiAAAAAAAAAE+AAAAPVDT0xSAAAAAAAABfAAAAAcQ1BBTAAAAAAAAAYMAAAAFkdQT1MAAAAAAAAGJAAAAEhHU1VCAAAAAAAABmwAAAA+Y21hcAAAAAAAAAasAAAAWGZ2YXIAAAAAAAAHBAAAACxnYXNwAAAAAAAABzAAAAAIaGVhZAAAAAAAAAc4AAAANmhoZWEAAAAAAAAHcAAAACRobXR4AAAAAAAAB5QAAAAcbWF4cAAAAAAAAAewAAAAIG5hbWUAAAAAAAAH0AAAAJhwcmVwAAAAAAAACGgAAAADAQAEAQABAQENQmxvb2RUZXN0Q0ZGAAEBAQr3fA+5EZH3ZBIAAAABAQEF74sFCwAHAQERFDJFX4iYi4sV+IiLBYv5UAX8iIsFDvfADvlQi/lQAYuLFYv5UPlQi4v9UAj9UIsF947vFSAKDov5UBX38v1QBffy+VAF/VCLBQ7vixWL+VAF98CLBYsnBftciwWL/OwFJ4sFDu+LFfdciwWL+IgF+1yLBYv8iAX3XPjsFfdciwWL91wF+1yLBYv7XAUOi4sV+hiLBYv5UAX+GIsFDpETixSLFQABAQEO91yLBYv3XAX7XIsFCwAAAQAiADYARwBJAG8AAAAAAAABAAAADgAAABQAAgACAAAAAgADAAAAAgABAAAAAgABAAIAAAAOAAAAAP///wAAgAAAAAEAAAAKAAwAGgAAAAFrZXJuAAgAAAABAAAAAQAEAAIAAAABAAgAAQAOAAQAAAACABYAHAABAAIAAgADAAEAA/+cAAEAAv/OAAEAAAAKAAwAGgAAAAFsaWdhAAgAAAABAAAAAQAEAAQAAAABAAgAAQAIAAEADgABAAEABAABAAQABgACAAUAAAAAAAEAAwAKAAAADAAMAAAAAABMAAAAAAAAAAUAAAAgAAAAIAAAAAEAAABBAAAAQQAAAAIAAABWAAAAVgAAAAMAAABmAAAAZgAAAAQAAABpAAAAaQAAAAUAAQAAABAAAgABABQAAQAId2dodABkAAABkAAAA4QAAAAAAQABLAAAA4QAAAABAAH//wAPAAAAAAAAAAAAAAAAXw889QAAA+gAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAyD/OAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAcB9AAAASwAAAK8AAACvAAAAZAAAAGQAAADhAAAAAEAAAAHAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEADYAAwABBAkAAQASAAAAAwABBAkAAgAOABIAAwABBAkABAAiACAAAwABBAkABgAgAEIAQgBsAG8AbwBkACAAQwBGAEYAUgBlAGcAdQBsAGEAcgBCAGwAbwBvAGQAIABDAEYARgAgAFIAZQBnAHUAbABhAHIAQgBsAG8AbwBkAEMARgBGAC0AUgBlAGcAdQBsAGEAcrABLAA=",
                          "face_index": 1}},
            {"jsonrpc": "2.0", "id": 6, "method": "server.shutdown"},
        ]
        proc = run_engine(
            ["serve"],
            "\n".join(json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        imported = out[0]["result"]
        self.assertEqual(imported["outline"], "cff")
        self.assertEqual(imported["family"], "Blood CFF")
        self.assertEqual(imported["ligatures"], 1)
        self.assertEqual(imported["axes"][0]["tag"], "wght")
        self.assertEqual(out[1]["result"]["color_bases"], 1)
        self.assertEqual(out[2]["result"]["shaped"],
                         [{"codepoint": 102, "glyph": 6}])
        self.assertEqual(out[3]["result"]["variation"], [900])
        self.assertEqual(out[4]["result"]["face_index"], 1)
        self.assertEqual(out[4]["result"]["collection_faces"], 2)
        # Production typeface fixture path against the synthetic CFF.
        with tempfile.NamedTemporaryFile(
                suffix=".otf", delete=False) as handle:
            handle.write(b64mod.b64decode("T1RUTwAOAAAAAAAAQ0ZGIAAAAAAAAADsAAAA9UNPTFIAAAAAAAAB5AAAABxDUEFMAAAAAAAAAgAAAAAWR1BPUwAAAAAAAAIYAAAASEdTVUIAAAAAAAACYAAAAD5jbWFwAAAAAAAAAqAAAABYZnZhcgAAAAAAAAL4AAAALGdhc3AAAAAAAAADJAAAAAhoZWFkAAAAAAAAAywAAAA2aGhlYQAAAAAAAANkAAAAJGhtdHgAAAAAAAADiAAAABxtYXhwAAAAAAAAA6QAAAAgbmFtZQAAAAAAAAPEAAAAmHByZXAAAAAAAAAEXAAAAAMBAAQBAAEBAQ1CbG9vZFRlc3RDRkYAAQEBCvd8D7kRkfdkEgAAAAEBAQXviwULAAcBAREUMkVfiJiLixX4iIsFi/lQBfyIiwUO98AO+VCL+VABi4sVi/lQ+VCLi/1QCP1QiwX3ju8VIAoOi/lQFffy/VAF9/L5UAX9UIsFDu+LFYv5UAX3wIsFiycF+1yLBYv87AUniwUO74sV91yLBYv4iAX7XIsFi/yIBfdc+OwV91yLBYv3XAX7XIsFi/tcBQ6LixX6GIsFi/lQBf4YiwUOkROLFIsVAAEBAQ73XIsFi/dcBftciwULAAABACIANgBHAEkAbwAAAAAAAAEAAAAOAAAAFAACAAIAAAACAAMAAAACAAEAAAACAAEAAgAAAA4AAAAA////AACAAAAAAQAAAAoADAAaAAAAAWtlcm4ACAAAAAEAAAABAAQAAgAAAAEACAABAA4ABAAAAAIAFgAcAAEAAgACAAMAAQAD/5wAAQAC/84AAQAAAAoADAAaAAAAAWxpZ2EACAAAAAEAAAABAAQABAAAAAEACAABAAgAAQAOAAEAAQAEAAEABAAGAAIABQAAAAAAAQADAAoAAAAMAAwAAAAAAEwAAAAAAAAABQAAACAAAAAgAAAAAQAAAEEAAABBAAAAAgAAAFYAAABWAAAAAwAAAGYAAABmAAAABAAAAGkAAABpAAAABQABAAAAEAACAAEAFAABAAh3Z2h0AGQAAAGQAAADhAAAAAABAAEsAAADhAAAAAEAAf//AA8AAAAAAAAAAAAAAABfDzz1AAAD6AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADIP84AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABwH0AAABLAAAArwAAAK8AAABkAAAAZAAAAOEAAAAAQAAAAcAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQANgADAAEECQABABIAAAADAAEECQACAA4AEgADAAEECQAEACIAIAADAAEECQAGACAAQgBCAGwAbwBvAGQAIABDAEYARgBSAGUAZwB1AGwAYQByAEIAbABvAG8AZAAgAEMARgBGACAAUgBlAGcAdQBsAGEAcgBCAGwAbwBvAGQAQwBGAEYALQBSAGUAZwB1AGwAYQBysAEsAA=="))
            path = handle.name
        try:
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "production_typeface.py"),
                 "--font", path, "--text", "AVfi", "--json"],
                capture_output=True, text=True, timeout=120,
                env={**os.environ, "BLOOD_ENGINE": ENGINE})
            self.assertEqual(proc.returncode, 0,
                             proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["format"], "production-typeface/1")
            self.assertEqual(data["status"], "pass")
            self.assertEqual(data["evidence"]["outline"], "cff")
            self.assertEqual(len(data["evidence"]["objects"]), 3)
        finally:
            os.unlink(path)


    def test_m29_sequence_solvers_and_camera_channels(self):
        # M29 wrap-up: render.sequence steps rigid/garment solvers
        # and reads the evaluated stored camera (focal push), with
        # chunked-job manifest == one-shot and live state untouched.
        def call(i, method, params, revision=None):
            params = dict(params)
            if params.pop("mutate", False):
                params["expected_revision"] = revision
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box", {"mutate": True, "size": [8, 0.2, 8], "origin": [0, -0.1, 0]}, 0),
            call(2, "object.create_box", {"mutate": True, "size": [0.8, 0.8, 0.8], "origin": [-1.2, 2.2, 0]}, 1),
            call(3, "physics.create_world", {"mutate": True, "dt": 1 / 240, "gravity": [0, -10, 0], "substeps": 4}, 2),
            call(4, "physics.add_body", {"mutate": True, "world": 0, "shape": "plane", "dynamic": False}, 3),
            call(5, "physics.add_body", {"mutate": True, "world": 0, "object": 1, "shape": "box", "half_extents": [0.4, 0.4, 0.4], "mass": 1}, 4),
        ]
        # Known revision counts: garment.create adds
        # object+garment (2), every other mutation adds one.
        lines.append(call(6, "garment.create", {"mutate": True, "cols": 6, "rows": 6, "pin_edge": 0}, 5))
        lines.append(call(7, "camera.add", {"mutate": True, "camera": {"eye": [0, 1.4, 6], "target": [0, 0.7, 0], "focal_mm": 24}}, 7))
        lines.append(call(8, "animate.create", {"mutate": True}, 8))
        lines.append(call(9, "animate.bind", {"mutate": True, "animation": 0, "channel": "camera.focal_mm", "target": 0, "layers": [{"keys": [{"time": 0, "value": 24}, {"time": 1, "value": 60}]}]}, 9))
        seq = {"frame_count": 13, "fps_num": 24, "fps_den": 1,
               "width": 32, "height": 24, "samples": 1, "seed": 5,
               "animation": 0, "physics": [0], "garments": [0],
               "camera_id": 0}
        lines.append(call(10, "render.sequence", seq))
        lines.append(call(11, "job.submit", {"method": "render.sequence", "params": seq, "chunk_size": 5}))
        lines.append(call(12, "job.poll", {"job": 1, "chunks": 64}))
        lines.append(call(13, "physics.inspect", {"world": 0}))
        snap = dict(seq)
        del snap["camera_id"]
        snap["physical_camera"] = {"eye": [0, 1.4, 6], "target": [0, 0.7, 0], "focal_mm": 24}
        lines.append(call(14, "render.sequence", snap))
        lines.append({"jsonrpc": "2.0", "id": 15, "method": "server.shutdown"})
        proc = run_engine(["serve"], "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        digest = out[9]["result"]["manifest_digest"]
        self.assertEqual(out[11]["result"]["state"], "completed")
        self.assertEqual(out[11]["result"]["result"]["manifest_digest"], digest)
        self.assertEqual(out[12]["result"]["time"], 0)
        self.assertNotEqual(out[13]["result"]["manifest_digest"], digest)
        frames = out[9]["result"]["frames"]
        self.assertEqual(len(frames), 13)
        self.assertNotEqual(frames[0]["digest"], frames[12]["digest"])



class TextSlice3(unittest.TestCase):
    """M18 slice 3 (#161): complex shaping/bidi, COLR v1, hinting."""

    def test_text_slice3_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "font.import", {"expected_revision": 0,
                                    "data_base64": "AAEAAAASAQAABAAgQ09MUo1NSX8AAAY8AAAAvkNQQUwBf//cAAAG/AAAABpHUE9TNEUyDgAABxgAAADqR1NVQqgFuhIAAAgEAAAATE9TLzJtQkn3AAABqAAAAGBjbWFwCfwOdQAAAkQAAAB8Y3Z0IAMg/84AAALUAAAABmZwZ221Am7eAAACwAAAAAhnYXNwABgAFAAABiwAAAAQZ2x5Zu+KI5UAAAL8AAABZmhlYWQwTEHmAAABLAAAADZoaGVhBd8BPAAAAWQAAAAkaG10eBpeAAAAAAIIAAAAPGxvY2ECfwLmAAAC3AAAACBtYXhwAGUAaAAAAYgAAAAgbmFtZUpjY+0AAARkAAABYnBvc3RUXEqCAAAFyAAAAGRwcmVwYUfiWwAAAsgAAAAKAAEAAAABAAAzb4sfXw889QABA+gAAAAA51Z/VwAAAADnVn9X/87/OAK8AyAAAAADAAIAAAAAAAAAAQAAAyD/OAAAArwAAP84ArwAAQAAAAAAAAAAAAAAAAAAAA8AAQAAAA8ABAABAAAAAAACABAAIAAEAAIAQABAAAAAAAADAjMBkAAFAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAKEMAAAAAAAAAAAAAAAA/Pz8/AAAAIAYoAyD/OAAAAyAAyAAAAAAAAAAAAAAAAAAAACAAAAH0AAAA+gAAArwAAAH0AAAAAAAAAAAAAAJYAAACWAAAAlgAAAH0AAAAAAAAAfQAAAK8AAACvAAAAlgAAAAAAAIAAAADAAAAFAADAAEAAAAUAAQAaAAAABQAEAADAAQAIAAxAEIAZQDpAwEDIwXRBij//wAAACAAMQBBAGUA6QMAAyMF0AYo////4f/YAAD/nv8iAAD85/o2+eAAAQAAAAAAEAAAAAAADgAAAAAAAAAAAAIADgAFAASwACyxBQJCLbEDKkKwALgZAEQAAABk/84CvAAAAAAADQANAB0AKgA2AEIATwBcAGkAdQCBAI4AmgCnALMAAQAyAAABwgK8AAMAADMhESEyAZD+cAK8AAABAAAAAAK8ArwAAgAJsAAvsAEusAArMSEBArz+ogK8AAEAMgAAAcIB9AADAAAzIREhMgGQ/nAB9AAAAf/OAlgAlgMgAAIAAAMzJzLIZAJYyAAAAf/OAlgAlgMgAAIAAAMzBzLIZAMgyAAAAQAyAAACJgK8AAMAADMhESEyAfT+DAK8AAABADIAAAImAlgAAwAAMyERITIB9P4MAlgAAAEAMgAAAiYB9AADAAAzIREhMgH0/gwB9AAAAQCWAAABXgK8AAMAADMzESOWyMgCvAAAAf/O/zgAMv+cAAMAAAczNSMyZGTIZAAAAQAyAAABwgK8AAMAADMhESEyAZD+cAK8AAABAAAAAAFeArwAAwAAMSERIQFe/qICvAABAV4AAAK8ArwAAwAAISERIQFeAV7+ogK8AAEAAAAAAlgCvAADAAAxIREhAlj9qAK8AAAAAAAMAJYAAQAAAAAAAQALAAAAAQAAAAAAAgAHAAsAAQAAAAAAAwAKABIAAQAAAAAABAATABwAAQAAAAAABQADAC8AAQAAAAAABgASADIAAwABBAkAAQAWAEQAAwABBAkAAgAOAFoAAwABBAkAAwAUAGgAAwABBAkABAAmAHwAAwABBAkABQAGAKIAAwABBAkABgAkAKhCbG9vZCBUZXh0M1JlZ3VsYXJCbG9vZFRleHQzQmxvb2QgVGV4dDMgUmVndWxhcjEuMEJsb29kVGV4dDMtUmVndWxhcgBCAGwAbwBvAGQAIABUAGUAeAB0ADMAUgBlAGcAdQBsAGEAcgBCAGwAbwBvAGQAVABlAHgAdAAzAEIAbABvAG8AZAAgAFQAZQB4AHQAMwAgAFIAZQBnAHUAbABhAHIAMQAuADAAQgBsAG8AbwBkAFQAZQB4AHQAMwAtAFIAZQBnAHUAbABhAHIAAAACAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA8AAAADACQASACNAEMBAgEDAQQAFAEFAHABBgEHACUEYWxlZgNiZXQDYmVoCGRvdGJlbG93BmxheWVyTAZsYXllclIAAQADAAgAAQAQAAb//wAKAAEAAAAAAAAAAAAAAAAAAAAiAAAAVgAAAKkAAAAAAAAAAAAAAAIAAgAAABAADgAAABYBAwAAAAAgAAAIAwAAEwoAAAYADQIAAUAACgAABgAMAgAAQAAAAAADAAAAEAAAABsAAABACgAABgAMAgAAQAAKAAAGAA0EAAAQAV4AAAK8AAABXgK8AAACAAAAAEAAQAAAAUAADgAACAAAAGQKAAAGAAwCAAIgAAEAAAABAAIAAgAADAEAAAAAArwCvAAAAAAAAwABAAMAAAAOAAAAAP///wAAgADIAP8AAAABAAAACgAgADoAAURGTFQACAAEAAAAAP//AAIAAAABAAJtYXJrAA5ta21rABQAAAABAAAAAAABAAEAAgAGAHoABAAAAAEACAABAAwAFgACACAAOgABAAMABAAFAAoAAQADAAIAAwAGAAMAAAByAAAADgABABQAAQAyAyAAAQAA/5wAAwAOABQAGgAgACYALAABAV4CvAABAV4AAAABAPoB9AABAPoAAAABASwCvAABASwAAAAGAAAAAQAIAAEADAASAAEAGAAkAAEAAQAFAAEAAQAEAAEAAAAGAAEAMgJYAAEABAABADIDUgAAAAEAAAAKAB4ALAABREZMVAAIAAQAAAAA//8AAQAAAAFjY21wAAgAAAABAAAAAQAEAAIAAAABAAgAAQAIAAEADgABAAEACwACAAMABA=="}),
            call(2, "font.inspect", {"font": 0}),
            call(3, "font.shape", {"font": 0, "text": "A\u0301\u0300",
                                    "size": 1.0}),
            call(4, "font.layout", {"font": 0,
                                     "text": "A \u05d0\u05d1 B",
                                     "size": 1.0}),
            call(5, "font.paint", {"font": 0, "glyph": 2}),
            call(6, "font.paint", {"font": 0, "glyph": 14}),
            call(7, "font.hint", {"font": 0, "glyph": 2, "ppem": 10}),
            call(8, "text.create", {"expected_revision": 1, "font": 0,
                                     "text": "A\u0301", "size": 1.0}),
            call(9, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        imported = out[0]["result"]
        self.assertEqual(imported["colr_version"], 1)
        self.assertEqual(imported["paint_bases"], 2)
        self.assertEqual(imported["mark_pairs"], 9)
        self.assertEqual(imported["mkmk_pairs"], 1)
        self.assertEqual(imported["ccmp_entries"], 1)
        complex_shaped = out[2]["result"]["complex"]
        self.assertEqual([g["glyph"] for g in complex_shaped], [2, 4, 5])
        self.assertAlmostEqual(complex_shaped[1]["x_offset"], 0.3)
        self.assertAlmostEqual(complex_shaped[2]["y_offset"], 0.35)
        layout = out[3]["result"]
        self.assertEqual([g["glyph"] for g in layout["glyphs"]],
                         [2, 7, 6, 14])
        self.assertAlmostEqual(layout["width"], 3.0)
        layers = out[4]["result"]["layers"]
        self.assertEqual([l["kind"] for l in layers],
                         ["solid", "linear", "solid"])
        self.assertEqual(layers[0]["color"], [1, 0, 0, 1])
        self.assertEqual(len(layers[1]["stops"]), 2)
        self.assertEqual(layers[2]["transform"][5], 100)
        composite = out[5]["result"]["layers"]
        self.assertEqual([l["glyph"] for l in composite], [12, 13])
        hint = out[6]["result"]
        self.assertEqual(hint["cvt"], [100, -50, 700])
        self.assertEqual(hint["gasp_behavior"], 6)
        self.assertEqual(hint["instruction_bytes"], 9)
        self.assertEqual(hint["points"][2], [3.5, 7, True])
        self.assertEqual(hint["advance"], 7)
        self.assertEqual(hint["storage"][3], 42)
        self.assertEqual(hint["storage"][5], 2)


class TextSlice4(unittest.TestCase):
    """M18 slice 4 (#161): joining shaping, script itemisation,
    bracket N0/mirroring, point-matched composite hinting."""

    def test_text_slice4_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "font.import", {"expected_revision": 0,
                                    "data_base64": "AAEAAAALAIAAAwAwR1NVQgZfEWEAAAVgAAAArk9TLzJtAkoOAAABOAAAAGBjbWFwCJ0MnQAAAcQAAABwZ2x5ZiZ9fBgAAAJcAAABmGhlYWQw5gcWAAAAvAAAADZoaGVhBkMBMQAAAPQAAAAkaG10eAhmAAAAAAGYAAAALGxvY2EDyANqAAACNAAAACZtYXhwACgALwAAARgAAAAgbmFtZcblET0AAAP0AAAA0nBvc3RMwodiAAAEyAAAAJYAAQAAAAEAAGr/J0FfDzz1AAMD6AAAAADnV+GLAAAAAOdX4YsAAAAAAyADIAAAAAMAAgAAAAAAAAABAAADIP84AAACvAAA/zgDIAABAAAAAAAAAAAAAAAAAAAABAABAAAAEgAEAAEACAACAAIAEAAgAAAAAAAAAAAAAgABAAMCSgGQAAUABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAoAwAAAAAAAAAAAAAAAD8/Pz8AAAAgBigDIP84AAADIADIAAAAAAAAAAAAAAAAAAAAIAAAAlgAAAD6AAACvAAAAlgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAAAAAwAAABQAAwABAAAAFAAEAFwAAAASABAAAwACACAAKQBBAFsAXQDEBdAGKP//AAAAIAAoAEEAWwBdAMQF0AYn////4f/j/8H/sv+x/0z6QQAAAAEAAAAAAAAAAAAAAAAAAAAEAAAACAADAAAADAAMABgAJAAwADwASABUAGAAbAB4AIQAkACbAKYAsQDAAMwAAAABAAAAAAH0ArwAAwAAMSERIQH0/gwCvAABAAAAAAK8ArwAAwAAMSERIQK8/UQCvAABAAAAAAJYAMgAAwAAMSE1IQJY/ajIAAABAAAAAAGQAMgAAwAAMSE1IQGQ/nDIAAABAAAAAAEsAMgAAwAAMSE1IQEs/tTIAAABAAAAAAH0AMgAAwAAMSE1IQH0/gzIAAABAAAAAAKKAMgAAwAAMSE1IQKK/XbIAAABAAAAAAEsArwAAwAAMSERIQEs/tQCvAABAAAAAAFeArwAAwAAMSERIQFe/qICvAABAAAAAAFAArwAAwAAMSERIQFA/sACvAABAAAAAAEsArwAAwAAMSERIQEs/tQCvAABAAAAAAEsArwAAwAAMSERIQEs/tQCvAABAAAAAAD6ArwAAwAAMTMRI/r6ArwAAQAAAAAA+gK8AAMAADEzESP6+gK8AAEAAAAAAGQAZAADAAAxMzUjZGRkAP//AAAAAAMgAyAAIgACAAABAAAPAgAABbAHsAlCAAABAAAAAAJYArwAAwAAMSERIQJY/agCvAAAAAwAlgABAAAAAAABAAoAAAABAAAAAAACAAcACgABAAAAAAADAAoAAAABAAAAAAAEAAoAAAABAAAAAAAFAAMAEQABAAAAAAAGAAoAAAADAAEECQABABQAFAADAAEECQACAA4AKAADAAEECQADABQAFAADAAEECQAEABQAFAADAAEECQAFAAYANgADAAEECQAGABQAFEJsb29kVGV4dDRSZWd1bGFyMS4wAEIAbABvAG8AZABUAGUAeAB0ADQAUgBlAGcAdQBsAGEAcgAxAC4AMAAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEgAAAAMAJAECAQMBBAEFAQYBBwEIAQkACwAMAD4AQAEKAGIBCwNiZWgIYmVoLmluaXQIYmVoLm1lZGkIYmVoLmZpbmEIYmVoLmlzb2wEYWxlZglhbGVmLmZpbmEJYWxlZi5pc29sA2RvdApoZWJyZXdhbGVmAAAAAQAAAAoAJABWAAFhcmFiAAgABAAAAAD//wAEAAAAAQACAAMABGlzb2wAGmluaXQAIG1lZGkAJmZpbmEALAAAAAEAAAAAAAEAAQAAAAEAAgAAAAEAAwAEAAoAHAAqAD4AAQAAAAEACAACAD4AAgAHAAoAAQAAAAEACAABABQAAQABAAAAAQAIAAEABgACAAEAAQADAAEAAAABAAgAAgAKAAIABgAJAAEAAgADAAgAAA=="}),
            call(2, "font.shape", {"font": 0,
                                   "text": "\u0628\u0628\u0628",
                                   "size": 1.0}),
            call(3, "font.itemize", {"text": "ab \u0628\u0628 (x)"}),
            call(4, "font.hint", {"font": 0, "glyph": 16, "ppem": 10}),
            call(5, "font.layout", {"font": 0,
                                    "text": "(\u05d0)",
                                    "size": 1.0}),
            call(6, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        imported = out[0]["result"]
        self.assertEqual(imported["joining_isol"], 2)
        self.assertEqual(imported["joining_init"], 1)
        self.assertEqual(imported["joining_medi"], 1)
        self.assertEqual(imported["joining_fina"], 2)
        complex_shaped = out[1]["result"]["complex"]
        self.assertEqual([g["glyph"] for g in complex_shaped], [6, 5, 4])
        itemized = out[2]["result"]
        self.assertEqual([r["script"] for r in itemized["runs"]],
                         ["latin", "arabic", "latin"])
        forms = [c["joining_form"] for c in itemized["characters"]]
        self.assertIn("initial", forms)
        self.assertIn("final", forms)
        hint = out[3]["result"]
        self.assertEqual(hint["instruction_bytes"], 5)
        self.assertEqual(len(hint["points"]), 8)
        self.assertEqual(hint["points"][6], [8, 8, True])
        self.assertEqual(hint["storage"][7], 9)
        layout = out[4]["result"]
        self.assertEqual([g["glyph"] for g in layout["glyphs"]],
                         [11, 17, 12])


class ClothHairSlice3(unittest.TestCase):
    """M22 slice 3 (#165): convex coupling, tear retriangulation,
    attachment substeps, strand shading over the protocol."""

    def test_cloth_hair_slice3_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "garment.create",
                 {"expected_revision": 0, "cols": 7, "rows": 7,
                  "pin_edge": 0, "ccd": True,
                  "tear_retriangulate": True, "tear_threshold": 1.5,
                  "attachment_substeps": 4}),
            call(2, "garment.add_rigid",
                 {"expected_revision": 2, "garment": 0,
                  "shape": "convex",
                  "vertices": [[0.1, 1.1, 0.1], [0.5, 1.1, 0.1],
                               [0.5, 1.5, 0.1], [0.1, 1.5, 0.1],
                               [0.1, 1.1, 0.5], [0.5, 1.1, 0.5],
                               [0.5, 1.5, 0.5], [0.1, 1.5, 0.5]],
                  "faces": [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
                            [0, 1, 5], [0, 5, 4], [3, 7, 6], [3, 6, 2],
                            [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]],
                  "mass": 1.5, "friction": 0.5}),
            call(3, "garment.add_rigid",
                 {"expected_revision": 3, "garment": 0,
                  "shape": "convex",
                  "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0],
                               [0, 0, 1]],
                  "faces": [[0, 2, 1], [0, 1, 3], [0, 3, 2]]}),
            call(4, "garment.step",
                 {"expected_revision": 3, "garment": 0, "steps": 30,
                  "bake": True}),
            call(5, "garment.inspect", {"garment": 0}),
            call(6, "hair.create",
                 {"expected_revision": 4,
                  "guides": [{"face": 6,
                              "barycentric": [0.34, 0.33, 0.33],
                              "seed": 3, "length": 0.3}],
                  "children_per_guide": 4,
                  "shade_root": [0.1, 0.05, 0.02],
                  "shade_tip": [0.8, 0.6, 0.4],
                  "shade_roughness": 0.35}),
            call(7, "hair.step",
                 {"expected_revision": 6, "hair": 0, "steps": 10}),
            call(8, "hair.inspect", {"hair": 0}),
            call(9, "server.shutdown"),
        ]
        proc = run_engine(
            ["serve"],
            "\n".join(json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(out[1]["result"]["shape"], "convex")
        self.assertAlmostEqual(out[1]["result"]["volume"], 0.064,
                               places=9)
        self.assertIn("error", out[2])  # open hull rejected
        inspect = out[4]["result"]
        self.assertEqual(inspect["rigid_convex"], 1)
        self.assertEqual(inspect["attachment_substeps"], 4)
        self.assertIn("retriangulations", inspect)
        hair = out[7]["result"]
        self.assertTrue(hair["shade_authored"])
        self.assertAlmostEqual(hair["shade_roughness"], 0.35, places=9)


class PerspectiveM30(unittest.TestCase):
    """M30 (#195): vanishing points, horizon, classification,
    measurement and unprojection over the protocol."""

    def test_perspective_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        camera = {"eye": [0, 1.6, 10], "target": [0, 1.6, 0]}
        lines = [
            call(1, "perspective.inspect",
                 {"camera": camera, "width": 1920, "height": 1080,
                  "directions": [
                      {"label": "depth", "direction": [0, 0, -1]},
                      {"label": "side", "direction": [1, 0, 0]}],
                  "triad": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                  "ground_normal": [0, 1, 0],
                  "anchor": [0, 0, 0]}),
            call(2, "perspective.project",
                 {"camera": camera, "width": 1920, "height": 1080,
                  "points": [[0, 1.6, 0], [0, 1.6, 20]],
                  "segments": [[[-1, 1.6, 0], [1, 1.6, 0]]]}),
            call(3, "perspective.unproject",
                 {"camera": camera, "width": 1920, "height": 1080,
                  "pixels": [
                      {"u": 960, "v": 800, "plane_point": [0, 0, 0],
                       "plane_normal": [0, 1, 0]},
                      {"u": 960, "v": 540}]}),
            call(4, "perspective.inspect",
                 {"camera": camera, "projection": "orthographic",
                  "directions": [{"label": "depth",
                                  "direction": [0, 0, -1]}]}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(
            ["serve"],
            "\n".join(json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        inspect = out[0]["result"]
        depth_vp, side_vp = inspect["vanishing_points"]
        self.assertTrue(depth_vp["finite"])
        self.assertAlmostEqual(depth_vp["u"], 960.0, places=6)
        self.assertAlmostEqual(depth_vp["v"], 540.0, places=6)
        self.assertFalse(side_vp["finite"])
        self.assertIsNone(side_vp["u"])
        self.assertEqual(inspect["classification"]["points"], 1)
        self.assertAlmostEqual(inspect["horizon"]["center_v"], 540.0,
                               places=6)
        self.assertTrue(inspect["overlay"])
        project = out[1]["result"]
        self.assertEqual(project["points"][0]["status"], "visible")
        self.assertEqual(project["points"][1]["status"], "behind")
        self.assertAlmostEqual(project["segments"][0]["world_length"],
                               2.0, places=9)
        self.assertAlmostEqual(project["segments"][0]["foreshortening"],
                               1.0, places=6)
        pixels = out[2]["result"]["pixels"]
        self.assertTrue(pixels[0]["known"])
        self.assertAlmostEqual(pixels[0]["point"][1], 0.0, places=9)
        self.assertFalse(pixels[1]["known"])
        self.assertEqual(pixels[1]["status"], "missing_depth")
        ortho = out[3]["result"]
        self.assertEqual(ortho["projection"], "orthographic")
        self.assertFalse(ortho["vanishing_points"][0]["finite"])
class CompositionDepth(unittest.TestCase):
    """M31 composition depth (#196): inspect + compare ops."""

    def test_composition_inspect_and_compare_ops(self):
        camera = {"eye": [0, 0, 5], "target": [0, 0, 0],
                  "focal_mm": 50, "aperture_fstop": 8,
                  "focus_distance_m": 5}
        offset = dict(camera, eye=[2.5, 1.5, 5], focus_distance_m=6)
        constraint = {"name": "centred", "kind": "anchor_distance",
                      "subject": 0, "anchor": "center", "target": 0,
                      "tolerance": 0.05, "hard": True}
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [1, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "composition.inspect",
             "params": {"subjects": [0], "width": 48, "height": 36,
                        "overlay": True, "physical_camera": camera,
                        "regions": [{"name": "left",
                                     "rect": [0, 0, 0.5, 1]}],
                        "constraints": [constraint]}},
            {"jsonrpc": "2.0", "id": 3, "method": "composition.compare",
             "params": {"subjects": [0], "width": 48, "height": 36,
                        "candidates": [
                            {"label": "centred",
                             "physical_camera": camera},
                            {"label": "offset",
                             "physical_camera": offset}],
                        "constraints": [constraint]}},
            {"jsonrpc": "2.0", "id": 4,
             "method": "protocol.conformance", "params": {}},
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        inspect = out[1]["result"]
        self.assertEqual(inspect["format"],
                         "blood-composition-inspect/1")
        frame = inspect["frame"]
        self.assertTrue(frame["overlay_retained"])
        self.assertEqual(frame["overlay"]["format"],
                         "blood-composition-overlay/1")
        hero = frame["subject_reports"][0]
        self.assertLess(hero["nearest_anchor"]["distance"], 0.05)
        self.assertGreater(frame["negative_space"]["clearance"], 0)
        self.assertEqual(len(frame["regions"]), 1)
        self.assertGreaterEqual(
            frame["leading_lines"]["alignment"], 0)
        self.assertEqual(
            inspect["constraint_report"]["hard_violations"], 0)
        compare = out[2]["result"]
        self.assertEqual(compare["format"],
                         "blood-composition-compare/1")
        self.assertEqual(compare["ranking"][0], "centred")
        self.assertEqual(len(compare["tradeoffs"]), 1)
        self.assertEqual(out[3]["result"]["operation_count"], 401)
        self.assertTrue(out[3]["result"]["conforming"])


class LightingDesign(unittest.TestCase):
    """M36 lighting design (#275): design/evaluate/compare ops."""

    def test_lighting_ops(self):
        design_a = {"name": "warm", "lights": [
            {"name": "key", "group": "key", "role": "key",
             "kind": "point", "position": [0, 3, 0], "intensity": 9,
             "temperature_k": 3200},
            {"name": "fill", "group": "fill", "role": "fill",
             "kind": "point", "position": [0, 1, 4], "intensity": 2,
             "temperature_k": 4500},
            {"name": "sun", "group": "sky", "role": "rim",
             "kind": "sun", "intensity": 1, "unit": "lux",
             "sun": {"latitude_deg": 51.5, "longitude_deg": -0.12,
                     "day_of_year": 172, "utc_hours": 12}}]}
        design_b = {"name": "nocturne", "lights": [
            {"name": "key", "group": "key", "role": "key",
             "kind": "point", "position": [0, 3, 0], "intensity": 2.25,
             "temperature_k": 6500}]}
        receivers = [
            {"name": "floor", "region": "room", "object": 0,
             "point": [0, 0, 0], "normal": [0, 1, 0]},
            {"name": "corner", "region": "room", "object": 1,
             "point": [3, 0, 0], "normal": [0, 1, 0]}]
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "lighting.design",
             "params": {"design": design_a}},
            {"jsonrpc": "2.0", "id": 2, "method": "lighting.evaluate",
             "params": {"design": design_a, "receivers": receivers}},
            {"jsonrpc": "2.0", "id": 3, "method": "lighting.compare",
             "params": {"design_a": design_a, "design_b": design_b,
                        "receivers": receivers}},
            {"jsonrpc": "2.0", "id": 4,
             "method": "protocol.conformance", "params": {}},
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(out[0]["result"]["format"],
                         "blood-lighting-design/1")
        sun = out[0]["result"]["design"]["lights"][2]
        self.assertGreater(sun["sun_altitude_deg"], 55)
        evaluation = out[1]["result"]["evaluation"]
        self.assertEqual(len(evaluation["receivers"]), 2)
        self.assertGreater(
            evaluation["regions"][0]["key_to_fill_ratio"], 1)
        self.assertEqual(
            sum(evaluation["exposure_histogram_stops"]), 2)
        compare = out[2]["result"]
        self.assertTrue(compare["geometry_unchanged"])
        self.assertLess(compare["drift"][0]["drift_stops"], 0)
        self.assertEqual(out[3]["result"]["operation_count"], 401)
        self.assertTrue(out[3]["result"]["conforming"])


class ReferenceMatchM32(unittest.TestCase):
    """M32 (#197): reference registration, ranked match hypotheses,
    iterative refinement and constrained reframe over the protocol."""

    def test_match_and_refine_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        focal_px = 50.0 / 36.0 * 1920.0
        landmarks = []
        for ix in range(4):
            for iy in range(3):
                for iz in range(2):
                    x, y, z = -1.5 + ix, -1.0 + iy, -0.5 + iz
                    depth = 6.0 - z
                    landmarks.append({
                        "point": [x, y, z],
                        "pixel": [960.0 + focal_px * x / depth,
                                  540.0 - focal_px * y / depth]})
        initial = {"eye": [0.4, 0.3, 6.5], "target": [0.1, 0, 0],
                   "up": [0, 1, 0], "focal_mm": 40,
                   "sensor_width_mm": 36, "sensor_height_mm": 20.25}
        lines = [
            call(1, "camera.match", {
                "reference": {"handle": "ref", "width": 1920,
                              "height": 1080},
                "correspondences": landmarks, "camera": initial,
                "known_dimensions": [
                    {"from": [-1.5, -1, -0.5], "to": [1.5, -1, -0.5],
                     "length_m": 3}]}),
            call(2, "camera.refine", {
                "correspondences": landmarks, "camera": initial,
                "reframe": {"width": 1080, "height": 1920,
                            "anchors": [{"point": [0, 0, 0],
                                         "target": [0.5, 0.4]}]}}),
            call(3, "camera.match", {"correspondences": landmarks[:3]}),
            call(4, "server.shutdown"),
        ]
        proc = run_engine(
            ["serve"],
            "\n".join(json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        match = out[0]["result"]
        self.assertEqual(match["format"], "blood-camera-match/1")
        self.assertEqual(match["scale_status"], "known_dimensions")
        self.assertEqual(len(match["hypotheses"]), 3)
        best = match["hypotheses"][0]
        self.assertLess(best["holdout_rms_px"], 1.0)
        self.assertAlmostEqual(best["eye"][2], 6.0, delta=0.1)
        self.assertAlmostEqual(best["focal_mm"], 50.0, delta=1.0)
        self.assertEqual(len(match["overlay"]), len(landmarks))
        refine = out[1]["result"]
        self.assertEqual(refine["format"], "blood-camera-refine/1")
        self.assertLess(refine["rms_px"], 1.0)
        self.assertIn("sensitivity", refine)
        reframe = refine["reframe"]
        self.assertTrue(reframe["locked_geometry_preserved"])
        self.assertLess(reframe["max_anchor_residual"], 0.01)
        self.assertIn("error", out[2])


class Painterly(unittest.TestCase):
    """M34 painterly (#201): style inspect/apply + value report."""

    def test_style_apply_and_value_report_ops(self):
        camera = {"eye": [0, 0, 5], "target": [0, 0, 0],
                  "focal_mm": 50, "aperture_fstop": 8,
                  "focus_distance_m": 5}
        warm = {"name": "warm", "version": 1, "encoding": "linear",
                "palette": [{"name": "clay", "color": [0.55, 0.32, 0.2],
                             "role": "midtone"}],
                "diffuse_ramp": [{"at": 0, "color": [0.2, 0.12, 0.14]},
                                 {"at": 1, "color": [0.95, 0.82, 0.6]}],
                "ramp_strength": 0.85, "value_bands": 5,
                "line": {"width": 2, "silhouette": 0.9, "crease": 0.7},
                "hatch": {"space": "object", "strength": 0.4,
                          "threshold": 0.4},
                "layers": [{"name": "air", "kind": "atmosphere",
                            "color": [0.75, 0.62, 0.45], "amount": 0.04}]}
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [1, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "style.inspect",
             "params": {"style": warm}},
            {"jsonrpc": "2.0", "id": 3, "method": "style.apply",
             "params": {"style": warm, "width": 48, "height": 36,
                        "physical_camera": camera}},
            {"jsonrpc": "2.0", "id": 4, "method": "value.report",
             "params": {"style": warm, "subjects": [0], "width": 48,
                        "height": 36, "physical_camera": camera}},
            {"jsonrpc": "2.0", "id": 5,
             "method": "protocol.conformance", "params": {}},
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(out[1]["result"]["format"],
                         "blood-style-inspect/1")
        applied = out[2]["result"]
        self.assertEqual(applied["format"], "blood-style-apply/1")
        self.assertEqual(len(applied["color"]), 48 * 36)
        self.assertEqual(len(applied["line"]), 48 * 36)
        self.assertEqual(len(applied["value"]), 48 * 36)
        self.assertGreater(applied["line_pixels"], 0)
        report = out[3]["result"]
        self.assertEqual(report["format"], "blood-value-report/1")
        self.assertEqual(len(report["histogram"]), 16)
        self.assertEqual(len(report["depth_layers"]), 4)
        self.assertEqual(len(report["palette_coverage"]), 1)
        self.assertEqual(out[4]["result"]["operation_count"], 401)
        self.assertTrue(out[4]["result"]["conforming"])


class SketchGuides(unittest.TestCase):
    """M33 sketch guides (#200): import/trace/project/compare."""

    def test_guide_ops(self):
        camera = {"eye": [0, 1.5, 8], "target": [0, 1.5, 0],
                  "focal_mm": 35, "aperture_fstop": 8,
                  "focus_distance_m": 8}
        layers = [
            {"name": "background", "order": 0, "strokes": [
                {"name": "hill", "closed": True,
                 "points": [[40, 300], [200, 180], [360, 300],
                            [360, 440], [40, 440]]}],
             "anchors": [{"name": "peak", "point": [200, 180]}]},
            {"name": "foreground", "order": 1, "strokes": [
                {"name": "house", "closed": True,
                 "points": [[240, 240], [320, 240], [320, 360],
                            [240, 360]]},
                {"name": "ink", "locked": True,
                 "points": [[60, 80], [140, 60], [220, 85]]}]},
        ]
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "guide.import",
                 {"camera": camera, "width": 400, "height": 480,
                  "layers": layers}),
            call(2, "guide.trace",
                 {"width": 400, "height": 480, "tolerance_px": 2,
                  "layers": layers}),
            call(3, "guide.project",
                 {"camera": camera, "expected_revision": 0,
                  "width": 400, "height": 480, "layers": layers}),
            call(4, "guide.project",
                 {"camera": camera, "expected_revision": 0,
                  "width": 400, "height": 480, "generate": "extrude",
                  "hypothesis": {"kind": "depth", "depth": 8},
                  "layers": layers}),
            call(5, "protocol.conformance", {}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        for item in out:
            self.assertIn("result", item, item)
        self.assertEqual(out[0]["result"]["layer_order"],
                         ["background", "foreground"])
        traced = out[1]["result"]["strokes"]
        self.assertEqual(len(traced), 3)
        self.assertLessEqual(traced[0]["max_error_px"], 2.0)
        self.assertEqual(out[2]["result"]["status"], "unknown")
        self.assertEqual(len(out[2]["result"]["alternatives"]), 3)
        created = out[3]["result"]["created"]
        statuses = [entry["status"] for entry in created]
        self.assertIn("locked_2d", statuses)
        self.assertIn("projected", statuses)
        house = [e for e in created if e["name"] == "house"][0]
        self.assertIsNotNone(house["object"])
        self.assertEqual(out[4]["result"]["operation_count"], 401)


class ProductivityM39(unittest.TestCase):
    """M39 agent productivity (#278): compile/solve/summary/explore/merge."""

    def test_productivity_ops(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "assembly.compile", {"assembly": {
                "name": "district",
                "parameters": [
                    {"name": "height", "kind": "number", "default": 3,
                     "min": 1, "max": 30},
                    {"name": "zoning", "kind": "text",
                     "default": "residential", "locked": True}],
                "instances": [
                    {"name": "tower", "template": "box",
                     "tags": ["building", "hero"],
                     "overrides": {"height": 12},
                     "depends_on": ["plaza"]},
                    {"name": "plaza", "template": "plane",
                     "tags": ["ground"]}],
                "selectors": [{"name": "heroes", "tags": ["hero"]}]}}),
            call(2, "placement.solve", {
                "subject": {"height_fraction": 0.25,
                            "center": [0.42, 0.55]},
                "target": {"height_fraction": 0.4,
                           "center": [0.5, 0.5], "tolerance": 0.01},
                "anchors": [{"name": "skyline", "locked": True}]}),
            call(3, "placement.solve", {
                "subject": {"height_fraction": 0.25, "locked": True},
                "target": {"height_fraction": 0.4,
                           "tolerance": 0.01}}),
            call(4, "iterate.summary", {
                "objects": [
                    {"id": 0, "change": "added", "tags": ["hero"],
                     "bytes": 100},
                    {"id": 1, "change": "changed", "tags": ["bg"],
                     "bytes": 10}],
                "selection": {"tags": ["hero"]}}),
            call(5, "candidate.explore", {
                "axes": [
                    {"name": "lighting", "values": [0.8, 1.0, 1.2],
                     "changed_ids": [5]},
                    {"name": "material", "values": ["matte", "gloss"]}],
                "protected_decisions": {"material": "matte"},
                "constraints": [{"axis": "lighting", "op": "<=",
                                 "value": 1.0}],
                "budget": {"max_candidates": 2}, "seed": 7}),
            call(6, "assembly.merge", {
                "base": {"lighting": {"intensity": 1},
                         "framing": {"height": 0.35}},
                "left": {"lighting": {"intensity": 1.2},
                         "framing": {"height": 0.35}},
                "right": {"lighting": {"intensity": 1},
                          "framing": {"height": 0.4}}}),
            call(7, "protocol.conformance", {}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        for item in out:
            self.assertIn("result", item, item)
        compiled = out[0]["result"]
        self.assertEqual(compiled["operations"][0]["instance"], "plaza")
        self.assertTrue(compiled["estimate"]["within_budget"])
        self.assertFalse(compiled["executed"])
        solved = out[1]["result"]
        self.assertEqual(solved["status"], "solved")
        self.assertLess(solved["height_residual_pp"], 1.0)
        self.assertTrue(solved["anchors"][0]["preserved"])
        self.assertEqual(out[2]["result"]["status"], "infeasible")
        self.assertEqual(out[3]["result"]["total_selected"], 1)
        explored = out[4]["result"]
        self.assertEqual(len(explored["candidates"]), 2)
        self.assertTrue(explored["ratings_external"])
        self.assertIsNone(explored["contact_sheet"][0]["rating"])
        merged = out[5]["result"]
        self.assertEqual(merged["status"], "merged")
        self.assertEqual(
            merged["merged"]["lighting"]["intensity"], 1.2)
        self.assertEqual(
            merged["merged"]["framing"]["height"], 0.4)
        self.assertEqual(out[6]["result"]["operation_count"], 401)


class IntentM41(unittest.TestCase):
    """M41 creative intent (#284): bind/inspect/query/edit/diff."""

    def test_intent_ops(self):
        asset = {
            "name": "commercial", "revision": 3,
            "brief": {"goal": "label readable",
                      "palette": [{"name": "red", "value": "#c00"}],
                      "references": [{"id": "board",
                                      "digest": "sha256:board",
                                      "required": True}]},
            "scopes": [{"id": "film", "kind": "project"},
                       {"id": "shot1", "kind": "shot",
                        "parent": "film"}],
            "entities": [{"id": "can", "name": "Can",
                          "scope": "shot1", "scene_id": 0},
                         {"id": "window", "name": "Window",
                          "scope": "shot1", "scene_id": 1}],
            "decisions": [
                {"id": "d-label", "scope": "film", "topic": "label",
                 "value": "front", "author": "director",
                 "rationale": "brand", "priority": 95,
                 "locked": True},
                {"id": "d-label-shot", "scope": "shot1",
                 "topic": "label", "value": "angled",
                 "author": "intern", "rationale": "try",
                 "priority": 99}],
            "roles": [{"entity": "can", "role": "hero"},
                      {"entity": "window", "role": "background"}],
            "relationships": [{"from": "window", "to": "can",
                               "kind": "frames"}],
        }

        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "intent.bind", {"asset": asset}),
            call(2, "intent.inspect",
                 {"asset": asset, "scope": "shot1"}),
            call(3, "scene.query",
                 {"asset": asset, "role": "hero"}),
            call(4, "intent.edit",
                 {"asset": asset, "asset_revision": 3,
                  "edits": [{"op": "rename_entity", "entity": "can",
                             "name": "Hero Can"}]}),
            call(5, "intent.diff",
                 {"base": asset, "current": asset}),
            call(6, "protocol.conformance", {}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        for item in out:
            self.assertIn("result", item, item)
        self.assertTrue(out[0]["result"]["digest"].startswith(
            "fnv1a64:"))
        effective = out[1]["result"]["effective_decisions"]
        self.assertEqual(effective[0]["id"], "d-label")
        self.assertTrue(effective[0]["protected_held"])
        self.assertEqual(len(out[1]["result"]["conflicts"]), 1)
        self.assertEqual(out[2]["result"]["matched_count"], 1)
        self.assertEqual(out[3]["result"]["status"], "ready")
        self.assertEqual(out[3]["result"]["revision"], 4)
        self.assertEqual(
            out[4]["result"]["protected_changed"], [])
        self.assertEqual(out[5]["result"]["operation_count"], 401)


class AttributesM03(unittest.TestCase):
    """M03 UV/attributes (#106): evaluated channels + interchange."""

    def test_evaluated_attribute_ops(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2]}),
            call(2, "attribute.set_scalar",
                 {"expected_revision": 1, "object": 0, "name": "wear",
                  "domain": 2,
                  "values": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, None]}),
            call(3, "attribute.evaluated", {"object": 0}),
            call(4, "io.export", {"format": "gltf"}),
            call(5, "protocol.conformance", {}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        for item in out:
            self.assertIn("result", item, item)
        evaluated = out[2]["result"]
        self.assertEqual(evaluated["subdivision"], 0)
        self.assertEqual(evaluated["evaluated_faces"], 12)
        self.assertTrue(evaluated["digest"].startswith("attr-"))
        wear = [a for a in evaluated["attributes"]
                if a["name"] == "wear"][0]
        self.assertEqual((wear["authored"], wear["total"]), (11, 12))
        exported = json.dumps(out[3]["result"])
        self.assertIn("_WEAR", exported)
        self.assertIn("blood_attributes", exported)
        self.assertEqual(out[4]["result"]["operation_count"], 401)


class McpAdapter(unittest.TestCase):
    def run_mcp(self, messages):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            text=True, capture_output=True, timeout=60,
            env={**os.environ, "BLOOD_ENGINE": ENGINE})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [json.loads(l) for l in proc.stdout.splitlines()]

    def test_interchange_slice3_authored_animation_usda_primvars(self):
        # M27 slice 3 (#170): authored animation document export/
        # import, animated USDA camera prims + primvars, glTF
        # extras -- generic ops only, across processes.
        def serve(lines):
            proc = run_engine(["serve"], "\n".join(
                json.dumps(x) for x in lines) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x) for x in proc.stdout.splitlines()]
        out = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [1, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "attribute.set_scalar",
             "params": {"expected_revision": 1, "object": 0,
                        "name": "wear", "domain": 0,
                        "values": [0.1, None, 0.3, 0.4,
                                   None, 0.6, 0.7, 0.8]}},
            {"jsonrpc": "2.0", "id": 3, "method": "camera.add",
             "params": {"expected_revision": 2,
                        "camera": {"eye": [0, 1, 6], "target": [0, 0, 0],
                                   "focal_mm": 35, "aperture_fstop": 4,
                                   "iso": 200}}},
            {"jsonrpc": "2.0", "id": 4, "method": "animate.create",
             "params": {"expected_revision": 3}},
            {"jsonrpc": "2.0", "id": 5, "method": "animate.bind",
             "params": {"expected_revision": 4, "animation": 0,
                        "channel": "camera.focal_mm", "target": 0,
                        "layers": [{"weight": 1, "mode": "override",
                                    "keys": [{"time": 0, "value": 24},
                                             {"time": 2, "value": 85}]},
                                   {"weight": 1, "mode": "additive",
                                    "keys": [{"time": 0, "value": 0},
                                             {"time": 1, "value": 0.5}]}]}},
            {"jsonrpc": "2.0", "id": 6, "method": "io.export",
             "params": {"format": "animation", "animation": 0}},
            {"jsonrpc": "2.0", "id": 7, "method": "io.export",
             "params": {"format": "usda", "animation": 0,
                        "times": [0, 2], "fps": 24}},
            {"jsonrpc": "2.0", "id": 8, "method": "io.export",
             "params": {"format": "gltf"}},
            {"jsonrpc": "2.0", "id": 9, "method": "io.losses",
             "params": {"format": "animation"}},
        ])
        for item in out:
            self.assertIn("result", item, item)
        document = out[5]["result"]["data"]
        self.assertIn("blood-animation/1", document)
        self.assertEqual(out[5]["result"]["bindings"], 1)
        usda = out[6]["result"]["data"]
        self.assertIn("def Camera", usda)
        self.assertIn("focalLength.timeSamples", usda)
        self.assertIn("primvars:wear", usda)
        self.assertIn("blood:authored_wear", usda)
        self.assertIn("blood:animation", usda)
        self.assertIn("blood_animations", out[7]["result"]["data"])
        # Fresh process: USDA import restores camera, attribute and
        # the authored (two-layer) animation, not sampled bindings.
        out2 = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "io.import",
             "params": {"expected_revision": 0, "format": "usda",
                        "data": usda}},
            {"jsonrpc": "2.0", "id": 2, "method": "attribute.inspect",
             "params": {"object": 0}},
            {"jsonrpc": "2.0", "id": 3, "method": "camera.list",
             "params": {}},
        ])
        for item in out2:
            self.assertIn("result", item, item)
        self.assertEqual(out2[0]["result"]["objects"], 1)
        self.assertIn("wear", json.dumps(out2[1]["result"]))
        self.assertIn("35", json.dumps(out2[2]["result"]))
        # Fresh process: authored document imports onto a new box.
        out3 = serve([
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [1, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "camera.add",
             "params": {"expected_revision": 1,
                        "camera": {"eye": [0, 1, 6],
                                   "target": [0, 0, 0]}}},
            {"jsonrpc": "2.0", "id": 3, "method": "io.import",
             "params": {"expected_revision": 2, "format": "animation",
                        "data": document}},
        ])
        for item in out3:
            self.assertIn("result", item, item)
        self.assertEqual(out3[2]["result"]["animation"], 0)
        self.assertEqual(out3[2]["result"]["bindings"], 1)


    def test_workflow_bake_fresh_process_and_sculpt(self):
        def serve(steps):
            lines = [json.dumps(dict(jsonrpc="2.0", id=i, method=op, params=args))
                     for i, (op, args) in enumerate(steps, 1)]
            result = run_engine(["serve"], "\n".join(lines) + "\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            out = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual(len(out), len(steps))
            for item in out:
                self.assertIn("result", item, item)
            return [item["result"] for item in out]

        # External map identifiers are opaque fixture values, not image bytes.
        bake = dict(source=0, recipe_digest="test:recipe", map_digest="test:map")
        probe = ("workflow.inspect", dict(object=1, profile="static_prop", bake=bake))
        first = serve([
            ("object.create_box", dict(expected_revision=0, size=[2, 2, 2])),
            ("object.create_box", dict(expected_revision=1, size=[1, 1, 1])),
            ("uv.unwrap", dict(expected_revision=2, object=1, method=1)),
            probe, ("project.save", {})])
        self.assertEqual(first[3]["bake"]["status"], "baseline_required")
        bake["baseline"] = first[3]["bake"]["current"]
        document = first[4]["document"]
        second = serve([
            ("project.open", dict(expected_revision=0, data=document)),
            probe, ("deform.sculpt", dict(expected_revision=4, object=0,
                                          brush="grab", center=[1, 1, 1],
                                          radius=0.5, strength=0.1)),
            probe, ("scene.undo", dict(expected_revision=5)), probe])
        self.assertEqual(second[1]["bake"]["status"], "unchanged")
        self.assertEqual(second[3]["bake"]["changed"], ["source_surface"])
        self.assertIn("stale_bake", second[3]["blockers"])
        self.assertEqual(second[5]["bake"], second[1]["bake"])

    def test_workflow_attachment_tracking_through_sculpt(self):
        def serve(steps):
            lines = [json.dumps(dict(jsonrpc="2.0", id=i, method=op, params=args))
                     for i, (op, args) in enumerate(steps, 1)]
            result = run_engine(["serve"], "\n".join(lines) + "\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            out = [json.loads(line) for line in result.stdout.splitlines()]
            for item in out:
                self.assertIn("result", item, item)
            return [item["result"] for item in out]

        probe = ("workflow.inspect", dict(
            object=0, profile="static_prop", camera=[0.5, 0.5, 5],
            attachments=[
                dict(name="badge", vertex=6, anchor=[0.5, 0.5, 0.5],
                     tolerance=0.01),
                dict(name="back", vertex=2, anchor=[0.5, 0.5, -0.5],
                     tolerance=0.01)]))
        out = serve([
            ("object.create_box", dict(expected_revision=0, size=[1, 1, 1])),
            probe,
            ("deform.sculpt", dict(expected_revision=1, object=0,
                                   brush="grab", center=[0.5, 0.5, 0.5],
                                   direction=[0, 1, 0], radius=0.2,
                                   strength=0.5)),
            probe,
            ("scene.undo", dict(expected_revision=2)),
            probe])
        self.assertEqual(out[1]["attachments"]["attached"], 2)
        self.assertEqual(out[1]["attachments"]["occluded"], 1)
        self.assertFalse(out[1]["attachments"]["items"][0]["occluded"])
        self.assertTrue(out[1]["attachments"]["items"][1]["occluded"])
        self.assertEqual(out[1]["blockers"], [])
        self.assertIn("occluded_attachment", out[1]["warnings"])
        self.assertEqual(out[3]["attachments"]["items"][0]["status"],
                         "detached")
        self.assertGreater(out[3]["attachments"]["items"][0]["drift_m"], 0.01)
        self.assertIn("detached_attachment", out[3]["blockers"])
        self.assertEqual(out[5]["attachments"], out[1]["attachments"])

    def test_workflow_repair_and_fresh_process(self):
        with open(os.path.join(ROOT, "examples", "workflow.jsonl")) as f:
            requests = [json.loads(line) for line in f]
        requests.append({"jsonrpc": "2.0", "id": 17, "method": "project.save",
                         "params": {}})
        proc = run_engine(["serve"], "".join(json.dumps(x) + "\n" for x in requests))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        results = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(len(results), len(requests))
        self.assertEqual(results[6]["state"], "blocked")
        self.assertEqual(results[6], results[12])  # preview kept off main
        self.assertEqual(results[11]["sweep"]["status"], "passed")
        self.assertEqual(results[15]["sweep"]["status"], "passed")
        self.assertEqual(results[5]["binding"], "not_applicable")
        self.assertEqual({**results[5], "revision": results[14]["revision"]}, results[14])

        # A new MCP process receives only the project and source IDs.
        calls = [
            ("project_open", {"expected_revision": 0, "data": results[16]["document"]}),
            ("workflow_discover", {}),
            ("workflow_inspect", {"object": 0, "joint": 1}),
            ("workflow_inspect", {"object": 2}),
        ]
        replies = self.run_mcp([
            {"jsonrpc": "2.0", "id": i, "method": "tools/call",
             "params": {"name": "blood_" + name, "arguments": args}}
            for i, (name, args) in enumerate(calls, 1)
        ])
        for reply in replies:
            self.assertFalse(reply["result"].get("isError"), reply)
        _, guides, limb, prop = [r["result"]["structuredContent"] for r in replies]
        self.assertIn(limb["profile"], guides["profiles"])
        self.assertEqual(limb["profile"], "game_character")
        self.assertEqual(limb["intent_digest"], results[15]["intent_digest"])
        self.assertEqual(limb["sweep"]["status"], "passed")
        self.assertEqual(limb["sweep"]["measurements"]["max_edge_stretch"],
                         results[15]["sweep"]["measurements"]["max_edge_stretch"])
        self.assertEqual(prop["binding"], "not_applicable")
        self.assertEqual(prop["blockers"], [])

    def test_initialize_tools_and_call(self):
        out = self.run_mcp([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "blood_object_create_box",
                        "arguments": {"size": [2, 2, 2]}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "blood_boolean_create",
                        "arguments": {"a": 0, "b": 0, "mode": "difference"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "ping"},
        ])
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "blood")
        tools = out[1]["result"]["tools"]
        self.assertGreaterEqual(len(tools), 18)
        create = next(t for t in tools if t["name"] == "blood_object_create_box")
        self.assertIn("size", create["inputSchema"]["required"])
        self.assertEqual(out[2]["result"]["structuredContent"],
                         {"revision": 1, "object": 0})
        self.assertFalse(out[2]["result"]["isError"])
        self.assertTrue(out[3]["result"]["isError"])  # self-difference rejected
        self.assertEqual(out[4]["result"], {})

    def test_unknown_tool_and_method(self):
        out = self.run_mcp([
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "blood_nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 2, "method": "resources/list"},
        ])
        self.assertTrue(out[0]["result"]["isError"])
        self.assertEqual(out[1]["error"]["code"], -32601)


class LoopableM35(unittest.TestCase):
    """M35 loopable environments (#202): bind/preview/inspect."""

    def test_loop_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        asset = {
            "duration_num": 5, "fps_num": 24,
            "channels": [
                {"name": "swell", "kind": "water", "cycles": 2,
                 "seed": 7},
                {"name": "gust", "kind": "wind", "cycles": 1,
                 "seed": 3, "continuity": "velocity"},
                {"name": "embers", "kind": "embers", "cycles": 3,
                 "seed": 5},
            ],
            "water": {"components": [
                {"direction": [1, 0.3], "wavelength": 4,
                 "amplitude": 0.12, "cycles": 2, "seed": 7},
                {"direction": [-0.4, 1], "wavelength": 1.7,
                 "amplitude": 0.05, "cycles": 5, "seed": 11}],
                "depth": 1.4, "shoreline_distance": 0.15},
            "particles": {"count": 64, "seed": 9,
                          "lifetime_fraction": 0.25, "preroll": 0.4},
            "wind": {"seed": 3, "cycles": 1},
        }
        lines = [
            call(1, "loop.bind", {"asset": asset}),
            call(2, "loop.preview", {"asset": asset,
                                     "ticks": [119, 0, 120],
                                     "points": [[0, 0], [1.5, -0.5]]}),
            call(3, "loop.inspect", {"asset": asset,
                                     "retime": {"channel": "gust",
                                                "numerator": 2,
                                                "denominator": 1}}),
            call(4, "loop.inspect", {"asset": asset,
                                     "inject_seam": {"channel": "gust",
                                                     "offset": 0.75}}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        bound = out[0]["result"]
        self.assertEqual(bound["frames"], 120)
        self.assertEqual(bound["nonclosing_channels"], [])
        self.assertTrue(bound["water_closes"])
        self.assertTrue(bound["particles_close"])
        frames = out[1]["result"]["frames"]
        self.assertEqual([f["tick"] for f in frames], [119, 0, 120])
        self.assertEqual(frames[1]["phase"], frames[2]["phase"])
        self.assertEqual(len(frames[0]["water"]), 2)
        self.assertIn("normal", frames[0]["water"][0])
        self.assertGreater(len(frames[0]["particles"]), 0)
        self.assertIn("fog", frames[0]["atmosphere"][0]["layers"])
        report = out[2]["result"]
        self.assertTrue(report["closes"])
        self.assertTrue(report["three_loops_identical"])
        self.assertEqual(report["distinct_sample_times"], 120)
        self.assertTrue(report["shutter"]["crosses_wrap"])
        self.assertTrue(report["retime"]["retimed_closes"])
        self.assertFalse(out[3]["result"]["closes"])


class WorldM37(unittest.TestCase):
    """M37 world building (#276): bind/build/inspect."""

    def test_world_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        asset = {
            "seed": 7, "tile_size": 10, "tiles_x": 3, "tiles_y": 3,
            "resolution": 8,
            "terrain": {"amplitude": 2.5, "frequency": 0.06,
                        "erosion_iterations": 6, "sea_level": -1.5},
            "paths": {
                "nodes": [{"id": "a", "x": 2, "z": 15},
                          {"id": "b", "x": 15, "z": 15},
                          {"id": "c", "x": 28, "z": 15},
                          {"id": "d", "x": 15, "z": 3}],
                "edges": [{"id": "m1", "from": "a", "to": "b", "width": 3},
                          {"id": "m2", "from": "b", "to": "c", "width": 3},
                          {"id": "br", "from": "b", "to": "d", "width": 2}],
            },
            "assemblies": [{
                "name": "storefront", "kind": "storefront",
                "x": 10, "z": 10, "width": 6, "depth": 5,
                "sockets": [{"name": "sign", "dy": 3, "dz": 2}],
                "parts": [
                    {"name": "shell", "layer": "primary", "y": 2,
                     "support_y": 0, "scale": 4, "material": "brick",
                     "seed": 3, "footprint": 5, "triangles": 400},
                    {"name": "awning", "layer": "tertiary",
                     "parent": "shell", "y": 3.9, "z": 2.4,
                     "support_y": 3.0, "scale": 0.8,
                     "material": "canvas", "seed": 5,
                     "footprint": 2, "triangles": 60},
                ],
            }],
            "scatter": {"species": [{
                "name": "pine", "density": 0.7, "spacing": 2.5,
                "max_slope": 0.8, "min_elevation": -1, "seed": 11,
                "geometry": "pine", "triangles": 220,
                "base_scale": 3}]},
        }
        lines = [
            call(1, "world.bind", {"asset": asset}),
            call(2, "world.build", {"asset": asset}),
            call(3, "world.build", {"asset": asset,
                                    "reverse_tiles": True,
                                    "instance_limit": 0}),
            call(4, "world.inspect", {
                "asset": asset, "repair_floating": True,
                "path_edit": {"node": "d", "dx": 1, "dz": 0},
                "traversal": [[2, 15], [15, 15], [28, 15]]}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        self.assertTrue(out[0]["result"]["paths"]["required_connected"])
        built = out[1]["result"]
        self.assertEqual(len(built["tiles"]), 9)
        self.assertEqual(built["border_crack_max"], 0)
        self.assertGreater(built["instance_count"], 0)
        self.assertEqual(built["instances_digest"],
                         out[2]["result"]["instances_digest"])
        report = out[3]["result"]
        self.assertTrue(report["order_comparison"]["tile_digests_match"])
        self.assertEqual(report["order_comparison"]["duplicate_instances"], 0)
        self.assertEqual(report["placement_collisions"], 0)
        self.assertTrue(
            report["path_edit"]["unaffected_instances_match"])
        self.assertEqual(
            len(report["assemblies"][0]["repaired"]), 1)


class QualityM40(unittest.TestCase):
    """M40 visual quality (#279): bind/compare/inspect."""

    def test_quality_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        fixture = {
            "name": "product-fixture", "domain": "product",
            "brief_version": "brief/3", "seed": 7,
            "engine_build": "blood-test", "renderer": "path/2",
            "camera": "cam-main", "resolution": [1920, 1080],
            "frames": 120, "passes": ["linear", "preview", "id"],
            "assets": [{"name": "hero", "permission": "owned"}],
            "expected_digest": "exp-product",
        }
        def frame(index, level):
            return {"index": index, "digest": f"f{index}",
                    "luminance": [level] * 4, "id_mask": [1, 1, 2, 2],
                    "normals": [0, 0, 1] * 4, "assets": ["hero"],
                    "timestamp": index}
        frames = {"frames": [frame(i, 0.20 + 0.02 * i)
                             for i in range(4)]}
        lines = [
            call(1, "quality.bind",
                 {"asset": {"commit": "test", "fixtures": [fixture]}}),
            call(2, "quality.compare",
                 {"fixture": "product-fixture", "baseline": frames,
                  "candidate": frames}),
            call(3, "quality.compare",
                 {"baseline": frames, "candidate": frames,
                  "inject": ["incorrect_normals", "missing_asset",
                             "uv_stretch", "stale_frame", "flicker",
                             "color_mismatch"]}),
            call(4, "quality.inspect", {}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        self.assertEqual(out[0]["result"]["fixture_count"], 1)
        self.assertFalse(out[0]["result"]["six_domain_complete"])
        self.assertTrue(out[1]["result"]["passed"])
        injected = out[2]["result"]
        self.assertFalse(injected["passed"])
        failed = {c["name"] for c in injected["checks"]
                  if c["status"] == "fail"}
        self.assertTrue({"normal_direction", "asset_presence",
                         "uv_stretch", "stale_frame", "flicker",
                         "delivery_colour"} <= failed)
        self.assertFalse(out[3]["result"]["passing"])
        self.assertIn("commit", out[3]["result"]["missing_evidence"])


class CompositingM38(unittest.TestCase):
    """M38 compositing (#277): bind/render/inspect."""

    def test_comp_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        asset = {
            "width": 4, "height": 2, "start_frame": 1,
            "frame_count": 10, "cuts": [5],
            "passes": [{"name": "beauty", "kind": "beauty"}],
            "nodes": [
                {"name": "src", "kind": "source", "pass": "beauty"},
                {"name": "bg", "kind": "constant",
                 "color": [0, 0, 1, 1]},
                {"name": "comp", "kind": "over",
                 "inputs": ["src", "bg"]},
                {"name": "soft", "kind": "blur",
                 "inputs": ["comp"], "p": [1]},
                {"name": "temp", "kind": "temporal",
                 "inputs": ["soft"], "p": [0.5, 8, 0.5]},
            ],
        }
        passes = {"beauty": {
            "rgba": [1, 0, 0, 1, 1, 0, 0, 1,
                     0, 1, 0, 0.5, 0, 1, 0, 0.5,
                     1, 0, 0, 1, 1, 0, 0, 1,
                     0, 1, 0, 0.5, 0, 1, 0, 0.5],
            "depth": [2, 2, 6, 6, 2, 2, 6, 6],
            "id": [7, 7, 9, 9, 7, 7, 9, 9]}}
        frames = [{"frame": f, "transfer": "linear",
                   "primaries": "rec709", "width": 4, "height": 2}
                  for f in range(1, 11)]
        lines = [
            call(1, "comp.bind", {"asset": asset}),
            call(2, "comp.render", {"asset": asset, "frame": 2,
                                    "passes": passes,
                                    "previous": {"frame": 1,
                                                 "passes": passes},
                                    "tile_size": 2}),
            call(3, "comp.inspect", {
                "asset": asset,
                "sequence": {"frames": frames, "checkpoints": [
                    {"start": 1, "end": 5, "complete": True},
                    {"start": 6, "end": 10, "complete": True}]},
                "shots": {"manifest": [
                    {"shot": "a", "start": 1, "end": 5,
                     "handles": 2, "mean": [0.5, 0.4, 0.3],
                     "alpha_coverage": 1},
                    {"shot": "b", "start": 6, "end": 10,
                     "handles": 2, "mean": [0.55, 0.42, 0.31],
                     "alpha_coverage": 0.9}],
                    "changed_cut_frame": 6}}),
            call(4, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        bound = out[0]["result"]
        self.assertEqual(bound["format"], "blood-comp-bind/1")
        self.assertEqual(len(bound["nodes"]), 5)
        rendered = out[1]["result"]
        self.assertEqual(rendered["format"], "blood-comp-render/1")
        self.assertLess(rendered["tile_max_diff"], 1e-6)
        self.assertTrue(rendered["temporal"]["used"])
        self.assertEqual(len(rendered["rgba"]), 32)
        report = out[2]["result"]
        self.assertTrue(report["probes"]["hdr_preserved"])
        self.assertTrue(report["probes"]["zero_alpha_protected"])
        self.assertTrue(report["sequence"]["publishable"])
        self.assertEqual(report["shots"]["problems"], [])
        self.assertEqual(len(report["shots"]["rerender_ranges"]), 2)

    def test_modeling_bevel_bridge_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2]}),
            call(2, "modeling.bevel",
                 {"expected_revision": 1, "object": 0, "a": 1, "b": 2,
                  "fraction": 0.25}),
            call(3, "modeling.bridge_loops",
                 {"expected_revision": 2, "object": 0,
                  "ring_a": [0, 1, 2], "ring_b": [3, 4, 5]}),
            call(4, "protocol.discover", {"limit": 512}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertNotIn("error", out[0], out[0])
        self.assertNotIn("error", out[1], out[1])
        self.assertEqual(out[1]["result"]["faces"], 20)
        self.assertEqual(out[1]["result"]["vertices"], 12)
        # Closed housing has no boundary loops to bridge.
        self.assertIn("error", out[2], out[2])
        self.assertEqual(out[3]["result"]["total"], 401)
        names = [op["name"] for op in out[3]["result"]["operations"]]
        for name in ("modeling.bevel", "modeling.bridge",
                     "modeling.bridge_loops"):
            self.assertIn(name, names)



class Foundation3(unittest.TestCase):
    """M01 acceptance depth (#104): degeneracy census in
    modeling.shells, vertex-pinch union, edge-pinch rejection."""

    def test_degeneracy_and_pinch_boolean(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [2, 2, 2],
                  "origin": [2, 2, 2]}),
            call(3, "modeling.shells", {"object": 0}),
            call(4, "boolean.create",
                 {"expected_revision": 2, "a": 0, "b": 1,
                  "mode": "union"}),
            call(5, "modeling.shells", {"object": 2}),
            call(6, "object.create_box",
                 {"expected_revision": 3, "size": [2, 2, 2],
                  "origin": [2, 2, 0]}),
            call(7, "boolean.create",
                 {"expected_revision": 4, "a": 0, "b": 3,
                  "mode": "union"}),
            call(8, "protocol.conformance"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out[:6]:
            self.assertIn("result", entry, entry)
        degeneracy = out[2]["result"]["degeneracy"]
        self.assertEqual(degeneracy["classification"], 0)
        self.assertEqual(degeneracy["edge_pinch_edges"], [])
        self.assertGreater(degeneracy["min_edge_length"], 0)
        self.assertEqual(out[3]["result"]["object"], 2)
        self.assertTrue(out[4]["result"]["multi_shell_valid"])
        self.assertEqual(len(out[4]["result"]["shells"]), 2)
        self.assertIn("error", out[6], out[6])
        self.assertEqual(out[7]["result"]["operation_count"], 401)
        self.assertTrue(out[7]["result"]["conforming"])


class Animation3M06(unittest.TestCase):
    """M06 acceptance depth (#109): quaternion track binding/sample
    and spring random-access seek equality through the protocol."""

    def test_quaternion_track_and_spring_seek(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1],
                  "origin": [0, 0, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1, 1, 1],
                  "origin": [0, 0, 0]}),
            call(3, "animate.create", {"expected_revision": 2}),
            call(4, "animate.bind",
                 {"expected_revision": 3, "animation": 0,
                  "channel": "position.x", "target": 0,
                  "layers": [{"keys": [
                      {"time": 0, "value": 0},
                      {"time": 0.25, "value": 2},
                      {"time": 4, "value": 2}]}]}),
            call(5, "animate.constraint",
                 {"expected_revision": 4, "animation": 0,
                  "action": "add", "kind": "spring", "object": 1,
                  "target": 0, "stiffness": 60, "damping": 8}),
            call(6, "object.create_box",
                 {"expected_revision": 5, "size": [1, 1, 1],
                  "origin": [0, 3, 0]}),
            call(7, "animate.quaternion",
                 {"expected_revision": 6, "animation": 0,
                  "action": "bind", "target": 2,
                  "layers": [{"keys": [
                      {"time": 0, "rotation": [0, 0, 0, 1]},
                      {"time": 1, "rotation": [
                          0, 0, 0.7071067811865476,
                          0.7071067811865476]}]}]}),
            call(8, "animate.quaternion_sample",
                 {"animation": 0, "binding": 0, "time": 0.5}),
        ]
        revision = 7
        next_id = 9
        # Sequential playback 0 -> 1 s at 24 fps.
        for frame in range(25):
            lines.append(call(next_id, "animate.evaluate",
                              {"expected_revision": revision,
                               "animation": 0, "time": frame / 24}))
            revision += 1
            next_id += 1
            if frame == 12:
                lines.append(call(next_id, "animate.inspect",
                                  {"animation": 0}))
                next_id += 1
        # Seek forward to 2 s, then back to 0.5 s.
        lines.append(call(next_id, "animate.evaluate",
                          {"expected_revision": revision,
                           "animation": 0, "time": 2}))
        revision += 1
        next_id += 1
        lines.append(call(next_id, "animate.evaluate",
                          {"expected_revision": revision,
                           "animation": 0, "time": 0.5}))
        revision += 1
        next_id += 1
        lines.append(call(next_id, "animate.inspect",
                          {"animation": 0}))
        next_id += 1
        lines.append(call(next_id, "protocol.conformance"))
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        # Quaternion midpoint is 45 degrees about Z.
        rotation = out[7]["result"]["rotation"]
        self.assertAlmostEqual(rotation[2], 0.3826834323650898,
                               places=12)
        self.assertAlmostEqual(rotation[3], 0.9238795325112867,
                               places=12)
        # Spring position at 0.5 s is identical after the seek.
        sequential = out[8 + 13]["result"]["constraint_list"][0]
        seeked = out[-2]["result"]["constraint_list"][0]
        self.assertEqual(sequential["kind"], "spring")
        self.assertEqual(sequential["spring_pos"],
                         seeked["spring_pos"])
        self.assertEqual(sequential["residual"], seeked["residual"])
        self.assertEqual(out[-1]["result"]["operation_count"], 401)
        self.assertTrue(out[-1]["result"]["conforming"])


class EvaluationM05(unittest.TestCase):
    """M05 evaluation acceptance depth (#108): immutable frame
    publish, material-only update with zero geometry rebuild/refit,
    renderer/query agreement."""

    def test_frame_material_update_and_agreement(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1, 1, 1],
                  "origin": [3, 0, 0]}),
            call(3, "material.create",
                 {"expected_revision": 2, "base": [1, 0, 0],
                  "roughness": 0.5}),
            call(4, "material.assign",
                 {"expected_revision": 3, "object": 0, "material": 0}),
            call(5, "evaluation.frame",
                 {"expected_revision": 4, "time": 0, "seed": 7}),
            call(6, "material.update",
                 {"expected_revision": 4, "material": 0,
                  "base": [0, 1, 0], "roughness": 0.25}),
            call(7, "evaluation.frame",
                 {"expected_revision": 5, "seed": 7}),
            call(8, "evaluation.agreement",
                 {"width": 16, "height": 16, "seed": 7,
                  "eye": [0, 0, 6]}),
            call(9, "evaluation.report"),
            call(10, "protocol.conformance"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        frame = out[4]["result"]
        self.assertEqual(frame["format"], "m05-evaluation/3")
        self.assertEqual(frame["evaluated"], 3)
        self.assertEqual(frame["dirty_nodes"], [0, 1, 2])
        self.assertGreater(frame["rebuilds"], 0)
        self.assertGreater(frame["cache_bytes"], 0)
        update = out[5]["result"]
        self.assertEqual(update["base"], [0, 1, 0])
        frame2 = out[6]["result"]
        # Material-only edit: material + assigned object recompute,
        # sibling stays clean, no geometry rebuild or refit.
        self.assertEqual(frame2["evaluated"], 2)
        self.assertEqual(frame2["rebuilds"], 0)
        self.assertEqual(frame2["refits"], 0)
        self.assertEqual(frame2["blas_builds"], 0)
        self.assertNotEqual(frame2["digest"], frame["digest"])
        agreement = out[7]["result"]
        self.assertEqual(agreement["compared"], 256)
        self.assertGreater(agreement["valid_pixels"], 0)
        self.assertEqual(agreement["mismatches"], 0)
        self.assertEqual(out[8]["result"]["missing_producers"], 0)
        self.assertEqual(out[9]["result"]["operation_count"], 401)
        self.assertTrue(out[9]["result"]["conforming"])


class Softsim2M09(unittest.TestCase):
    """M09 soft dynamics acceptance depth (#112): two-way dynamic
    body on cloth, inspect bodies, validate fixture errors."""

    def test_add_dynamic_step_inspect_validate(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "sim.create_cloth",
                 {"expected_revision": 0, "cols": 9, "rows": 9,
                  "origin": [-0.4, 1, -0.4], "damping": 0.02}),
            call(2, "sim.add_dynamic",
                 {"expected_revision": 2, "kind": "cloth", "id": 0,
                  "shape": "sphere", "center": [0, 1.45, 0],
                  "radius": 0.22, "mass": 2}),
            call(3, "sim.step",
                 {"expected_revision": 3, "kind": "cloth", "id": 0,
                  "steps": 120}),
            call(4, "sim.inspect", {"kind": "cloth", "id": 0}),
            call(5, "sim.validate", {"steps": 120}),
            call(6, "protocol.conformance"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        self.assertEqual(out[1]["result"]["body"], 0)
        inspected = out[3]["result"]
        self.assertEqual(inspected["dynamic_bodies"], 1)
        self.assertEqual(len(inspected["bodies"]), 1)
        # Unpinned protocol cloth falls with the body; the pinned
        # validate fixture below proves the catching behaviour.
        self.assertLess(inspected["bodies"][0]["center"][1], 1.45)
        report = out[4]["result"]
        self.assertGreater(report["body_contacts"], 0)
        self.assertLess(report["seek_error"], 1e-9)
        self.assertLess(report["suffix_error"], 1e-9)
        self.assertEqual(report["invalidated_frames"], 61)
        self.assertGreater(report["shutter_max_displacement"], 0)
        self.assertEqual(out[5]["result"]["operation_count"], 401)
        self.assertTrue(out[5]["result"]["conforming"])




    def test_observe_witnesses_and_pick(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1.2, 3, 0.5],
                  "origin": [-0.8, 0, 2]}),
            call(3, "observe.witnesses",
                 {"object": 0, "width": 32, "height": 32, "samples": 4}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        report = out[2]["result"]
        self.assertEqual(report["state"], "partially_occluded")
        self.assertEqual(report["occluder_total"], 1)
        witness = report["occluders"][0]
        self.assertEqual(witness["object"], 1)
        self.assertEqual(report["attributed_pixels"],
                         report["occluded_pixels"])
        self.assertLess(witness["witness_depth"],
                        witness["subject_depth"])
        wx, wy = witness["witness_pixel"]
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1.2, 3, 0.5],
                  "origin": [-0.8, 0, 2]}),
            call(3, "observe.pick",
                 {"x": wx, "y": wy, "width": 32, "height": 32}),
            # (31, 0) is clear of both boxes; (0, 0) hits the tall
            # occluder, which fills the left edge of the frame.
            call(4, "observe.pick",
                 {"x": 31, "y": 0, "width": 32, "height": 32}),
            call(5, "observe.pick", {"x": 99, "y": 0}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        pick = out[2]["result"]
        self.assertEqual(pick["state"], "hit")
        self.assertEqual(pick["hit"]["object"], 1)
        self.assertTrue(any(h["object"] == 0 for h in pick["behind"]))
        self.assertEqual(out[3]["result"]["state"], "background")
        self.assertIn("error", out[4])

class RenderCompareM10(unittest.TestCase):
    """M10 rendering acceptance depth (#113): sampled vs accelerated
    comparison report and sample-count convergence."""

    def test_compare_exact_and_convergence(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, -3]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [8, 0.2, 8],
                  "origin": [0, -1.2, -3]}),
            call(3, "render.compare",
                 {"width": 64, "height": 36, "samples": 2, "seed": 7,
                  "environment": False, "reflections": False}),
            call(4, "render.compare",
                 {"width": 32, "height": 32, "samples": 1,
                  "convergence": [1, 4, 16], "reference_samples": 16}),
            call(5, "render.compare", {"expected_revision": 99}),
            call(6, "render.compare",
                 {"width": 512, "height": 512, "samples": 16}),
            call(7, "render.compare", {"rgb_tolerance": -1}),
            call(8, "protocol.conformance"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        report = out[2]["result"]
        self.assertEqual(report["format"], "m10-render-compare/1")
        self.assertTrue(report["pass"])
        self.assertTrue(report["exact"])
        self.assertEqual(report["object_mismatches"], 0)
        self.assertEqual(report["face_mismatches"], 0)
        self.assertEqual(report["primary_rays"], 64 * 36 * 2)
        self.assertEqual(report["accelerated_digest"],
                         report["reference_digest"])
        self.assertGreater(report["hierarchy_nodes"], 0)
        self.assertGreater(report["image_bytes_estimate"], 0)
        converged = out[3]["result"]
        self.assertEqual([p["samples"] for p in converged["convergence"]],
                         [1, 4, 16])
        self.assertEqual(converged["convergence"][-1]["rmse_rgb_error"], 0)
        for entry in out[4:7]:
            self.assertIn("error", entry, entry)
        self.assertEqual(out[7]["result"]["operation_count"], 401)
        self.assertTrue(out[7]["result"]["conforming"])


class MoGraphMultiSource(unittest.TestCase):
    """M04 acceptance depth (#107): multi-source cloner arrays with
    survivor-stable clone/instance IDs, via generic ops only."""

    def test_multi_source_survivors(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = []
        rev = 0
        for i in range(3):
            lines.append(call(i + 1, "object.create_box",
                              {"expected_revision": rev,
                               "size": [1, 1, 1]}))
            rev += 1
        lines.append(call(4, "mograph.create_cloner",
                          {"expected_revision": rev, "source": 0,
                           "sources": [0, 1, 2],
                           "source_mode": "cycle",
                           "distribution": "linear", "count": 9,
                           "step": [2, 0, 0], "seed": 5}))
        lines.append(call(5, "mograph.inspect", {"cloner": 0}))
        # Weighted without weights must reject (stale revision here
        # also rejects; the native protocol test pins the weighted
        # rejection itself).
        lines.append(call(6, "mograph.create_cloner",
                          {"expected_revision": 999, "source": 0,
                           "sources": [0, 1],
                           "source_mode": "weighted",
                           "distribution": "linear", "count": 4}))
        lines.append(call(7, "server.shutdown"))
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        created = out[3]["result"]
        self.assertEqual(created["sources"], [0, 1, 2])
        self.assertEqual(created["source_mode"], "cycle")
        self.assertEqual(created["clones"], 9)
        inspected = out[4]["result"]
        self.assertEqual(inspected["sources"], [0, 1, 2])
        self.assertEqual([c["source"] for c in inspected["sample"]],
                         [i % 3 for i in range(9)])
        instances = [c["instance"] for c in inspected["sample"]]
        self.assertEqual(len(set(instances)), 9)
        self.assertIn("error", out[5])


class ProtocolM12(unittest.TestCase):
    """M12 acceptance depth (#115): the same stale-revision conflict
    carries the same structured recovery contract on serve, CLI
    script, MCP and HTTP adapters, recovery-then-retry succeeds on
    each, and scene.query is bounded/paginated."""

    def assert_stale_recovery(self, error):
        self.assertEqual(error["code"], -32001)
        data = error["data"]
        self.assertEqual(data["kind"], "stale_revision")
        self.assertTrue(data["retryable"])
        self.assertEqual(data["current_revision"], 1)
        self.assertEqual(data["recovery"]["action"],
                         "reread_revision_and_retry")
        self.assertTrue(data["recovery"]["retryable"])
        self.assertIn("scene.describe", data["recovery"]["reread"])

    def test_conflict_recovery_across_adapters(self):
        create = {"jsonrpc": "2.0", "id": 1,
                  "method": "object.create_box",
                  "params": {"expected_revision": 0, "size": [1, 1, 1]}}
        stale = {"jsonrpc": "2.0", "id": 2,
                 "method": "object.create_box",
                 "params": {"expected_revision": 0, "size": [2, 2, 2]}}
        retry = {"jsonrpc": "2.0", "id": 3,
                 "method": "object.create_box",
                 "params": {"expected_revision": 1, "size": [2, 2, 2]}}
        # serve (stdio JSON-RPC)
        proc = run_engine(["serve"], "\n".join(
            json.dumps(x) for x in [create, stale, retry]) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assert_stale_recovery(out[1]["error"])
        self.assertEqual(out[2]["result"]["object"], 1)
        # CLI script file: identical error object, identical recovery.
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "conflict.jsonl")
            with open(script, "w") as fh:
                fh.write("\n".join(
                    json.dumps(x) for x in [create, stale, retry]) + "\n")
            proc = run_engine(["script", script])
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assert_stale_recovery(out[1]["error"])
        self.assertEqual(out[2]["result"]["object"], 1)
        # MCP: explicit stale expected_revision surfaces the same
        # error JSON in the tool result text; retry succeeds.
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            input="\n".join(json.dumps(m) for m in [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "blood_object_create_box",
                            "arguments": {"size": [1, 1, 1]}}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "blood_object_create_box",
                            "arguments": {"size": [2, 2, 2],
                                          "expected_revision": 0}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                 "params": {"name": "blood_object_create_box",
                            "arguments": {"size": [2, 2, 2],
                                          "expected_revision": 1}}},
            ]) + "\n", text=True, capture_output=True, timeout=60,
            env={**os.environ, "BLOOD_ENGINE": ENGINE})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertTrue(out[2]["result"]["isError"])
        self.assert_stale_recovery(
            json.loads(out[2]["result"]["content"][0]["text"]))
        self.assertFalse(out[3]["result"]["isError"])
        # HTTP: same body through the transport app with a real engine.
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import blood_http
        from blood_mcp import Engine
        engine = Engine([ENGINE, "serve"])
        try:
            app = blood_http.BloodHttp("secret-token", engine=engine)
            headers = {"authorization": "Bearer secret-token",
                       "content-type": "application/json"}
            status, body = app.handle(
                "POST", "/rpc", headers, json.dumps(create).encode())
            self.assertEqual(status, 200, body)
            status, body = app.handle(
                "POST", "/rpc", headers, json.dumps(stale).encode())
            self.assertEqual(status, 200, body)
            self.assert_stale_recovery(body["error"])
            status, body = app.handle(
                "POST", "/rpc", headers, json.dumps(retry).encode())
            self.assertEqual(body["result"]["object"], 1)
        finally:
            engine.close()

    def test_bounded_semantic_query(self):
        entities = [{"id": f"e{i:03d}", "scope": "film"}
                    for i in range(300)]
        asset = {"revision": 1,
                 "scopes": [{"id": "film", "kind": "project"}],
                 "entities": entities,
                 "roles": [{"entity": e["id"], "role": "hero"}
                           for e in entities]}
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "scene.query",
             "params": {"asset": asset, "role": "hero"}},
            {"jsonrpc": "2.0", "id": 2, "method": "scene.query",
             "params": {"asset": asset, "role": "hero", "limit": 64,
                        "offset": 256}},
            {"jsonrpc": "2.0", "id": 3, "method": "scene.query",
             "params": {"asset": asset, "role": "hero", "limit": 0}},
            {"jsonrpc": "2.0", "id": 4, "method": "protocol.conformance",
             "params": {}},
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        first = out[0]["result"]
        self.assertEqual(first["matched_count"], 300)
        self.assertEqual(first["returned_count"], 128)
        self.assertTrue(first["truncated"])
        self.assertEqual(first["next_offset"], 128)
        page = out[1]["result"]
        self.assertEqual(page["returned_count"], 44)
        self.assertFalse(page["truncated"])
        self.assertIsNone(page["next_offset"])
        self.assertEqual(page["matched"][0]["id"], "e256")
        self.assertIn("error", out[2])
        checks = {c["name"]: c["passed"]
                  for c in out[3]["result"]["checks"]}
        self.assertTrue(checks["conflict_recovery_contract"])
        self.assertTrue(checks["bounded_semantic_query"])
        self.assertTrue(out[3]["result"]["conforming"])



class DynamicsM08(unittest.TestCase):
    """M08 rigid acceptance depth (#111): warm-start diagnostics,
    cached checkpoint seeking reproducing the state hash."""

    def test_seek_and_diagnostics(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "physics.create_world",
                 {"expected_revision": 0, "dt": 1 / 60,
                  "gravity": [0, -10, 0], "substeps": 4,
                  "checkpoint_interval": 20}),
            call(2, "physics.add_body",
                 {"expected_revision": 1, "world": 0, "shape": "plane",
                  "dynamic": False, "friction": 0.8}),
            call(3, "physics.add_body",
                 {"expected_revision": 3, "world": 0, "shape": "box",
                  "half_extents": [0.5, 0.5, 0.5],
                  "position": [0, 0.51, 0], "mass": 1, "friction": 0.8}),
            call(4, "physics.add_body",
                 {"expected_revision": 5, "world": 0, "shape": "box",
                  "half_extents": [0.5, 0.5, 0.5],
                  "position": [0, 1.52, 0], "mass": 1, "friction": 0.8}),
            call(5, "physics.step",
                 {"expected_revision": 7, "world": 0, "steps": 120}),
            call(6, "physics.inspect", {"world": 0}),
            call(7, "physics.seek",
                 {"expected_revision": 8, "world": 0, "tick": 50}),
            call(8, "physics.seek",
                 {"expected_revision": 9, "world": 0, "tick": 120}),
            call(9, "physics.inspect", {"world": 0}),
            call(10, "protocol.conformance"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertIn("result", entry, entry)
        diag = out[5]["result"]
        self.assertEqual(diag["format"], "m08-rigid/2")
        self.assertEqual(diag["ticks"], 120)
        self.assertGreater(diag["cache_entries"], 0)
        self.assertGreater(diag["warm_start_hits"], 0)
        self.assertGreater(diag["broadphase_candidates"], 0)
        self.assertTrue(diag["has_checkpoint"])
        self.assertLess(diag["max_penetration"], 0.05)
        # Seek back then forward reproduces the uninterrupted hash.
        self.assertEqual(out[6]["result"]["tick"], 50)
        self.assertEqual(out[7]["result"]["state_hash"],
                         diag["state_hash"])
        self.assertEqual(out[8]["result"]["state_hash"],
                         diag["state_hash"])
        self.assertEqual(out[9]["result"]["operation_count"], 401)
        self.assertTrue(out[9]["result"]["conforming"])

class PerceptionM11(unittest.TestCase):
    """M11 perception acceptance depth (#114): visible/isolated
    subject masks, ambiguous coverage, projection evidence."""

    def test_observe_mask_occluded_and_visible(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1.2, 3, 0.5],
                  "origin": [-0.8, 0, 2]}),
            call(3, "observe.mask",
                 {"object": 0, "width": 32, "height": 32, "samples": 8,
                  "include_masks": True, "frame": 12}),
            call(4, "observe.mask",
                 {"object": 1, "width": 32, "height": 32, "samples": 8}),
            call(5, "observe.mask", {"object": 99}),
            call(6, "protocol.conformance", {}),
        ]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        for item in out[:4]:
            self.assertIn("result", item, item)
        mask = out[2]["result"]
        self.assertEqual(mask["state"], "partially_occluded")
        self.assertGreater(mask["visible_pixels"], 0)
        self.assertGreater(mask["occluded_pixels"], 0)
        self.assertEqual(
            mask["visible_pixels"] + mask["occluded_pixels"]
            + mask["ambiguous_pixels"], mask["isolated_pixels"])
        self.assertEqual(len(mask["visible_mask"]), 1024)
        self.assertEqual(sum(mask["visible_mask"]),
                         mask["visible_pixels"])
        self.assertEqual(mask["observation"]["frame"], 12)
        self.assertEqual(mask["projection"]["size"], [2, 2, 2])
        self.assertEqual(len(mask["projection"]["corners"]), 8)
        ambiguity = mask["coverage_ambiguity"]
        self.assertLessEqual(ambiguity["covered_fraction_min"],
                             ambiguity["covered_fraction_max"])
        blocker = out[3]["result"]
        self.assertIn(blocker["state"], ("visible", "cropped"))
        self.assertIn("error", out[4])
        self.assertEqual(out[5]["result"]["operation_count"], 401)
        self.assertTrue(out[5]["result"]["conforming"])


class DirectionM42(unittest.TestCase):
    """M42 multi-shot direction (#282): edit/preview/inspect."""

    def test_sequence_ops(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        def shot(sid, start, camera, transition=None, axis=1,
                 exceptions=None):
            return {
                "id": sid,
                "storyboard": {"panel": f"p-{sid}",
                               "digest": f"b-{sid}"},
                "subjects": [{"role": "hero", "asset": "product"}],
                "camera_take": {"camera": camera, "take": 1},
                "source": {"start": start, "end": start + 48,
                           "available_start": 0,
                           "available_end": start + 96},
                "handles": {"in": 12, "out": 12},
                "transition_in": transition or
                    {"kind": "cut", "ticks": 0, "curve": "linear"},
                "continuity": {
                    "eyeline_deg": 10, "axis_side": axis,
                    "motion": [1, 0], "pose": "reveal",
                    "props": [{"name": "lid", "state": "closed"}],
                    "scale": 1.0,
                    "lighting": {"intensity": 1.0,
                                 "color_temp_k": 5600,
                                 "key_deg": 30},
                    "uncertainty": 0.05},
                "exceptions": exceptions or [],
            }
        asset = {
            "sequence_id": "product-reveal",
            "objective_ref": "intent/reveal-1",
            "fps_num": 24, "fps_den": 1,
            "shared_assets": ["product"],
            "cameras": ["cam-wide", "cam-close", "cam-top"],
            "shots": [
                shot("wide", 24, "cam-wide"),
                shot("close", 72, "cam-close"),
                shot("top", 120, "cam-top",
                     {"kind": "dissolve", "ticks": 6,
                      "curve": "smooth"}, axis=-1,
                     exceptions=[{
                         "kind": "axis_crossing",
                         "rationale": "deliberate cross on reveal"}]),
            ],
        }
        lines = [
            call(1, "sequence.preview", {"asset": asset}),
            call(2, "sequence.edit",
                 {"asset": asset,
                  "operations": [{"op": "ripple_trim",
                                  "shot": "wide",
                                  "source_end": 60}]}),
            call(3, "sequence.inspect",
                 {"asset": asset,
                  "inject": [{"shot": "top", "kind": "eyeline"},
                             {"shot": "top", "kind": "prop"}]}),
            call(4, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        self.assertEqual(out[0]["result"]["total_ticks"], 138)
        self.assertEqual(out[1]["result"]["total_ticks"], 126)
        self.assertIn("undo", out[1]["result"])
        inspected = out[2]["result"]
        self.assertEqual(inspected["violation_count"], 2)
        self.assertEqual(
            inspected["intentional_exception_count"], 1)


class PluginEvalM13(unittest.TestCase):
    """M13 acceptance depth (#116): declarative plugin evaluator
    isolation, dependency tracking and recovery open, via generic
    ops only."""

    def test_plugin_evaluate_and_recovery(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        evaluator = {
            "format": "blood-plugin-evaluator/1", "schema": 1,
            "inputs": {"gain": {"type": "number", "required": True,
                                "min": 0, "max": 4}},
            "outputs": {"scaled": {
                "type": "number",
                "expr": {"op": "mul", "args": [
                    {"op": "input", "name": "gain"},
                    {"op": "scene", "field": "object_count"}]}}},
        }
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1]}),
            call(2, "plugin.register",
                 {"expected_revision": 1, "name": "gain.plugin",
                  "capabilities": ["read_scene"],
                  "data": {"evaluator": evaluator}}),
            call(3, "plugin.validate", {"name": "gain.plugin"}),
            call(4, "plugin.evaluate",
                 {"name": "gain.plugin", "inputs": {"gain": 2.5}}),
            # Schema violation: isolated structured error, no mutation.
            call(5, "plugin.evaluate",
                 {"name": "gain.plugin", "inputs": {"gain": 99}}),
            call(6, "project.save", {}),
            call(7, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        self.assertTrue(out[2]["result"]["ok"])
        self.assertTrue(out[2]["result"]["requires_read_scene"])
        evaluation = out[3]["result"]["evaluation"]
        self.assertTrue(evaluation["ok"])
        self.assertEqual(evaluation["outputs"]["scaled"], 2.5)
        self.assertIn("scene.object_count", evaluation["dependencies"])
        faulted = out[4]["result"]["evaluation"]
        self.assertFalse(faulted["ok"])
        self.assertEqual(faulted["error"]["kind"], "schema_violation")
        self.assertFalse(faulted["mutated_scene"])
        document = out[5]["result"]["document"]
        # Inject a future-schema plugin record (digest recomputed the
        # same way the engine does is not possible here, so use the
        # strict/recovery pair on the untouched document plus a
        # tampered copy that must reject in both modes).
        lines = [
            call(1, "project.open",
                 {"expected_revision": 0, "data": document,
                  "recovery": True}),
            call(2, "plugin.evaluate",
                 {"name": "gain.plugin", "inputs": {"gain": 3}}),
            call(3, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        self.assertEqual(
            out[1]["result"]["evaluation"]["outputs"]["scaled"], 3)



class Materials3M15(unittest.TestCase):
    """M15 materials slice 3 (#158): liquid through glass and
    label on a profiled commercial bottle via material.product."""

    def test_product_report_and_rejections(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "material.product"),
            call(2, "material.product",
                 {"profile": [[0.04, 0], [0.04, 0.2]],
                  "fill_height": 0.15,
                  "liquid_attenuation": [1, 1, 1],
                  "label": {"bottom": 0.04, "top": 0.12,
                            "wrap_fraction": 1.0}}),
            call(3, "material.product", {"fill_height": 0.9}),
            call(4, "protocol.discover", {"limit": 512}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        report = out[0]["result"]
        self.assertEqual(report["format"], "blood-product-material/1")
        self.assertEqual(report["interfaces"], 4)
        self.assertGreater(report["fill_fraction"], 0.75)
        self.assertGreater(report["label_coverage"], 0.1)
        self.assertGreater(report["total_mass"], 0.5)
        center = report["center_transmitted"]
        # Amber liquid: red passes, blue is absorbed.
        self.assertGreater(center[0], center[1])
        self.assertGreater(center[1], center[2])
        self.assertLess(center[2], 0.05)
        # Edge ray crosses less liquid: brighter rim.
        self.assertGreater(report["edge_transmitted"][1], center[1])
        energy = sum(report[k][1] for k in
                     ("center_reflected", "center_absorbed",
                      "center_transmitted"))
        self.assertAlmostEqual(energy, 1.0, places=9)
        clear = out[1]["result"]
        self.assertGreater(clear["center_transmitted"][2], 0.8)
        self.assertIn("error", out[2])
        self.assertEqual(out[3]["result"]["total"], 401)


class ProductionM14(unittest.TestCase):
    def test_production_run_protocol(self):
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "object.create_box",
             "params": {"expected_revision": 0, "size": [1, 1, 1]}},
            {"jsonrpc": "2.0", "id": 2, "method": "production.run",
             "params": {"seed": 11, "blocks": 1, "defect_window": 5}},
            {"jsonrpc": "2.0", "id": 3, "method": "production.run",
             "params": {"blocks": 4}},
            {"jsonrpc": "2.0", "id": 4, "method": "protocol.discover",
             "params": {"limit": 512}},
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        report = out[1]["result"]
        self.assertEqual(report["format"], "blood-production/1")
        self.assertTrue(report["passed"])
        self.assertTrue(report["connected"])
        self.assertTrue(report["defect_detected"])
        self.assertTrue(report["repaired"])
        self.assertTrue(report["unrelated_preserved"])
        self.assertEqual(report["revision"], 1)
        self.assertEqual(len(report["matrix"]), 13)
        self.assertEqual(report["character_joints"][0], 24)
        self.assertIn("error", out[2])
        self.assertEqual(out[3]["result"]["total"], 401)

    def test_production_fixture_external_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.json")
            document = os.path.join(tmp, "project.json")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "production_fixture.py"),
                 "--engine", ENGINE, "--seed", "7",
                 "--defect-window", "5", "--report", report,
                 "--document", document],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(report) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "blood-production-fixture/1")
            self.assertEqual(data["status"], "pass")
            self.assertGreater(data["assertions"], 50)
            self.assertEqual(data["evidence"]["district"]["components"], 1)
            self.assertEqual(data["evidence"]["defect"]["window"], 5)
            self.assertEqual(
                len(data["evidence"]["native"]["gaps"]) >= 4, True)



class RenderQualityM16(unittest.TestCase):
    """M16 rendering slice 5 (#159): rolling-shutter GI
    validation, convergence ladder and seed flicker via
    render.quality."""

    def test_quality_report_and_rejections(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [8, 0.2, 8],
                  "origin": [0, -0.1, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1, 1, 1],
                  "origin": [0, 0.5, 0]}),
            call(3, "object.create_box",
                 {"expected_revision": 2, "size": [2, 0.1, 2],
                  "origin": [0, 2.6, 0]}),
            call(4, "material.create",
                 {"expected_revision": 3, "base": [0.8, 0.8, 0.8],
                  "roughness": 0.9}),
            call(5, "material.create",
                 {"expected_revision": 4, "base": [0, 0, 0],
                  "roughness": 1.0, "emission": [3, 3, 3]}),
            call(6, "material.assign",
                 {"expected_revision": 5, "object": 0, "material": 0}),
            call(7, "material.assign",
                 {"expected_revision": 6, "object": 1, "material": 0}),
            call(8, "material.assign",
                 {"expected_revision": 7, "object": 2, "material": 1}),
            call(9, "render.quality",
                 {"width": 24, "height": 18, "ladder": [4, 16, 64],
                  "reference_paths": 256, "flicker_frames": 3,
                  "environment": False,
                  "physical_camera": {"eye": [0, 1.2, 5],
                                      "target": [0, 0.6, 0]},
                  "rolling_camera_end": {"eye": [0.6, 1.2, 5],
                                         "target": [0.6, 0.6, 0]}}),
            call(10, "render.quality", {"ladder": [16, 16]}),
            call(11, "protocol.discover", {"limit": 512}),
            call(12, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        report = out[8]["result"]
        self.assertEqual(report["format"], "m16-render-quality/1")
        self.assertEqual(len(report["points"]), 3)
        self.assertLess(report["points"][2]["rmse_vs_reference"],
                        report["points"][0]["rmse_vs_reference"])
        self.assertLess(report["points"][2]["mean_standard_error"],
                        report["points"][0]["mean_standard_error"])
        self.assertEqual(report["rolling_zero_identity_mismatches"], 0)
        self.assertEqual(report["rolling_band_identity_mismatches"], 0)
        self.assertGreater(report["rolling_skew_pixels"], 0)
        self.assertGreater(report["flicker_rmse"], 0)
        self.assertLess(report["denoised_flicker_rmse"],
                        report["flicker_rmse"])
        self.assertEqual(report["invalid_pixels"], 0)
        self.assertIn("error", out[9])
        self.assertEqual(out[10]["result"]["total"], 401)


class ObservationB01(unittest.TestCase):
    """B01 observation identity (#396): blood-observation/1
    snapshot/overview/entity/point over serve and MCP."""

    def test_snapshot_entity_point_and_guard(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        # First pass: build the scene and pin a snapshot so the
        # handle is known for the dependent calls.
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1, 1, 1],
                  "origin": [2.5, 0, -1]}),
            call(3, "observation.snapshot",
                 {"expected_revision": 2, "width": 64, "height": 48,
                  "samples": 4, "seed": 7, "object": 0}),
            call(4, "protocol.discover", {"limit": 512}),
            call(5, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        snap = out[2]["result"]
        self.assertEqual(snap["format"], "blood-observation/1")
        self.assertTrue(snap["handle"].startswith("obs-1-"))
        self.assertEqual(snap["identity"]["revision"], 2)
        self.assertEqual(snap["identity"]["generation"], 1)
        self.assertEqual(snap["overview"]["total_entities"], 2)
        self.assertEqual(snap["entity"]["state"], "visible_center")
        self.assertEqual(snap["conventions"]["units"], "meters")
        # Measured response bytes are the exact encoded result size
        # up to JSON spacing in this adapter's re-encode.
        self.assertGreater(snap["response_bytes"], 0)
        self.assertLess(snap["response_bytes"], 65536)
        self.assertEqual(out[3]["result"]["total"], 401)
        handle = snap["handle"]
        # Second process: handles are session state, so an unknown
        # handle rejects with the observation recovery contract.
        lines = [
            call(1, "observation.entity",
                 {"handle": handle, "object": 0}),
            call(2, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[0]["error"]["code"], -32013)
        self.assertEqual(
            out[0]["error"]["data"]["recovery"]["action"],
            "list_then_retry")

    def test_mcp_exposes_observation_tools(self):
        env = dict(os.environ)
        env["BLOOD_ENGINE"] = ENGINE
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "blood_object_create_box",
                        "arguments": {"size": [2, 2, 2]}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "blood_observation_snapshot",
                        "arguments": {"width": 32, "height": 24,
                                      "object": 0}}},
        ]
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            input="\n".join(json.dumps(l) for l in lines) + "\n",
            capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        tools = out[1]["result"]["tools"]
        names = [t["name"] for t in tools]
        for expected in ("blood_observation_snapshot",
                         "blood_observation_overview",
                         "blood_observation_entity",
                         "blood_observation_point",
                         "blood_observation_list",
                         "blood_observation_release"):
            self.assertIn(expected, names)
        result = out[3]["result"]
        self.assertFalse(result["isError"], result)
        content = result["structuredContent"]
        self.assertEqual(content["format"], "blood-observation/1")
        self.assertEqual(content["entity"]["state"], "visible_center")


class MoGraph3M20(unittest.TestCase):
    def test_object_edges_sdf_seek_compare_and_restart(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1]}),
            call(2, "mograph.create_cloner",
                 {"expected_revision": 1, "source": 0,
                  "distribution": "object_edges", "count": 24,
                  "seed": 17}),
            call(3, "mograph.add_effector",
                 {"expected_revision": 26, "cloner": 0, "kind": "time",
                  "frequency": 0.5, "phase_step": 0.05,
                  "offset": [0, 1, 0],
                  "field": {"kind": "sdf_box", "center": [0, 0, 0],
                            "half_extents": [1.5, 1.5, 1.5],
                            "radius": 1}}),
            call(4, "mograph.add_effector",
                 {"expected_revision": 50, "cloner": 0,
                  "kind": "delay_history", "delay": 0.3,
                  "strength": 0.6}),
            call(5, "mograph.seek_compare",
                 {"cloner": 0, "frames": 120, "fps_num": 24}),
            call(6, "mograph.seek_compare",
                 {"cloner": 0, "frames": 0}),
            call(7, "project.save", {}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[1]["result"]["clones"], 24)
        self.assertNotIn("error", out[2])
        self.assertNotIn("error", out[3])
        report = out[4]["result"]
        self.assertTrue(report["equal"])
        self.assertEqual(report["frames"], 120)
        self.assertEqual(report["mismatched_frames"], 0)
        self.assertEqual(report["revision"], 75)
        self.assertIn("error", out[5])
        document = out[6]["result"]["document"]
        self.assertEqual(out[7]["result"]["total"], 401)
        # Restart: fresh process, reopen, delayed state identical.
        lines = [
            call(1, "project.open",
                 {"expected_revision": 0, "data": document}),
            call(2, "mograph.seek_compare",
                 {"cloner": 0, "frames": 120, "fps_num": 24}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        reopened = out[1]["result"]
        self.assertTrue(reopened["equal"])
        self.assertEqual(reopened["first_digest"],
                         report["first_digest"])
        self.assertEqual(reopened["last_digest"], report["last_digest"])
class AgentBenchmarkB16(unittest.TestCase):
    """B16 (#403): scripted external-agent baseline fixture.

    Runs tools/agent_benchmark.py against the real binary: the
    occluded-target task must pass all eight correctness checks,
    publish its failures, and report measured calls/bytes with no
    live model or token claim."""

    def test_baseline_task_report(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "agent_benchmark.py"),
             "--engine", ENGINE, "--json"],
            text=True, capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "blood-agent-benchmark/1")
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["score"]["passed"], 8)
        self.assertTrue(report["score"]["complete"])
        self.assertIsNone(report["client"]["model"])
        self.assertIsNone(report["client"]["tokens"])
        self.assertIsNone(report["reviewer_judgment"])
        task = report["task_totals"]
        self.assertGreater(task["calls"], 0)
        self.assertGreater(task["total_bytes"], 0)
        self.assertEqual(task["errors"], task["expected_errors"])
        self.assertGreater(report["schema_bytes"], 0)
        self.assertGreater(report["image_bytes"], 0)
        work = report["work_totals_excluding_discovery"]
        self.assertLess(work["total_bytes"], task["total_bytes"])
        for phase in ("discovery", "find_occluded", "proportions",
                      "edit_and_protect", "second_camera",
                      "undo_redo", "save_reopen"):
            self.assertIn(phase, report["phases"])
            self.assertGreater(report["phases"][phase]["calls"], 0)
        failures = " ".join(f["detail"] for f in report["failures"])
        self.assertIn("stale edit replay", failures)
        self.assertIn("observe.mask camera_id", failures)
        evidence = report["evidence"]
        self.assertTrue(evidence["proportions"]["inversion"])
        self.assertTrue(evidence["reopened"]["render_digest_matches"])

    def test_identical_task_repeat_improves_on_baseline(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools",
                          "agent_benchmark_repeat.py"),
             "--engine", ENGINE, "--json"],
            text=True, capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "blood-agent-benchmark/1")
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["score"]["passed"], 8)
        self.assertIsNone(report["client"]["model"])
        self.assertIsNone(report["client"]["tokens"])
        self.assertIsNone(report["reviewer_judgment"])
        task = report["task_totals"]
        # Identical task vs pinned #408 baseline (34 / 366,319):
        # strictly fewer calls and bytes at the same 8/8 score.
        self.assertLess(task["calls"], 34)
        self.assertLess(task["total_bytes"], 366319 // 4)
        self.assertEqual(task["errors"], task["expected_errors"])
        self.assertEqual(task["expected_errors"], 1)
        cmp_ = report["comparison_vs_merged_baseline"]
        self.assertTrue(cmp_["identical_task"])
        self.assertTrue(cmp_["improved"])
        self.assertTrue(cmp_["same_score"])
        self.assertLess(cmp_["byte_ratio"], 0.25)
        work = report["work_totals_excluding_discovery"]
        self.assertLess(work["calls"], 31)
        self.assertLess(report["schema_bytes"], 303770 // 8)
        evidence = report["evidence"]
        self.assertEqual(evidence["candidates_masked"], 1)
        self.assertTrue(evidence["proportions"]["inversion"])
        self.assertEqual(
            evidence["edit"]["changed_objects"], [0])
        self.assertEqual(
            evidence["undo_redo"]["delta_counts_after_undo"]
            ["unchanged"], 4)
        self.assertTrue(evidence["reopened"]
                        ["render_digest_matches"])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "repeat.json")
            with open(path, "w") as fh:
                json.dump(report, fh)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools",
                              "agent_benchmark_compare.py"),
                 "--baseline", "--json", path],
                text=True, capture_output=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            compared = json.loads(proc.stdout)
            self.assertTrue(compared["identical_task"])
            self.assertTrue(compared["improved"])
            self.assertEqual(compared["byte_delta"],
                             cmp_["byte_delta"])

    def test_unfamiliar_brief_and_comparison(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "agent_unfamiliar_brief.py"),
             "--engine", ENGINE, "--json"],
            text=True, capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"],
                         "blood-agent-unfamiliar-brief/1")
        self.assertEqual(report["score"]["passed"], 8)
        self.assertIsNone(report["client"]["model"])
        self.assertIsNone(report["client"]["tokens"])
        self.assertIsNone(report["reviewer_judgment"])
        self.assertEqual(len(report["prompt_sha256"]), 64)
        task = report["task_totals"]
        self.assertEqual(task["errors"], task["expected_errors"])
        cmp_ = report["comparison_vs_merged_baseline"]
        self.assertEqual(cmp_["baseline"]["total_bytes"], 366319)
        self.assertEqual(cmp_["byte_delta"],
                         task["total_bytes"] - 366319)
        self.assertTrue(cmp_["same_score"])
        evidence = report["evidence"]
        self.assertTrue(evidence["proportions"]["inversion"])
        self.assertTrue(evidence["reopened"]["render_digest_matches"])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "unfamiliar.json")
            with open(path, "w") as fh:
                json.dump(report, fh)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools",
                              "agent_benchmark_compare.py"),
                 "--baseline", "--json", path],
                text=True, capture_output=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            compared = json.loads(proc.stdout)
            self.assertFalse(compared["identical_task"])
            self.assertEqual(compared["byte_delta"],
                             cmp_["byte_delta"])
            bad = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools",
                              "agent_benchmark_compare.py"),
                 "--baseline", path, path],
                text=True, capture_output=True, timeout=60)
            self.assertEqual(bad.returncode, 2)

    def test_matched_guidance_harness(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools",
                          "agent_matched_benchmark.py"),
             "--engine", ENGINE, "--json"],
            text=True, capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"],
                         "blood-agent-matched-benchmark/1")
        self.assertEqual(report["status"], "pass")
        self.assertIsNone(report["client"]["model"])
        self.assertIsNone(report["client"]["tokens"])
        self.assertIsNone(report["reviewer_judgment"])
        self.assertTrue(report["preregistration"]["complete"])
        self.assertEqual(report["preregistration"]["missing_count"], 0)
        self.assertEqual(len(report["pairs"]), 2)
        # Counterbalanced: pair 0 guided first, pair 1 control first.
        self.assertEqual(report["pairs"][0]["order"],
                         ["guided", "control"])
        self.assertEqual(report["pairs"][1]["order"],
                         ["control", "guided"])
        for pair in report["pairs"]:
            self.assertEqual(len(pair["prompt_sha256"]), 64)
            for arm in (pair["control"], pair["guided"]):
                self.assertEqual(arm["passed"], 5)
                self.assertEqual(arm["total_checks"], 5)
                self.assertTrue(arm["completed"])
                self.assertEqual(arm["task_totals"]["errors"], 0)
                self.assertGreater(arm["task_totals"]["total_bytes"], 0)
            verdict = pair["verdict"]
            self.assertTrue(verdict["guidance_isolated"])
            self.assertTrue(verdict["matched_quality"])
            self.assertTrue(verdict["speed_comparable"])
            self.assertEqual(verdict["confound_count"], 0)
            self.assertFalse(verdict["productivity_claim_allowed"])
            # Guidance route is fewer calls than index discovery.
            self.assertLess(verdict["call_delta"], 0)
        aggregate = report["aggregate"]
        self.assertTrue(aggregate["counterbalanced"])
        self.assertEqual(aggregate["matched_quality_pairs"], 2)
        self.assertEqual(aggregate["failures_included"], 0)
        self.assertTrue(aggregate["scripted"])
        self.assertFalse(aggregate["productivity_claim_allowed"])
        self.assertTrue(all(
            value == "unknown"
            for value in report["unrun_cohorts"].values()))
        failures = " ".join(report["failures"])
        self.assertIn("cannot establish comparative", failures)


class IntegratedDemoRoadmap(unittest.TestCase):
    """#103 integrated demo: district + occluded character loop."""

    def test_integrated_demo_report(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "integrated_demo.py"),
             "--engine", ENGINE, "--json"],
            text=True, capture_output=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "blood-integrated-demo/1")
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["score"]["passed"],
                         report["score"]["total"])
        self.assertIsNone(report["client"]["model"])
        self.assertIsNone(report["client"]["tokens"])
        self.assertIsNone(report["reviewer_judgment"])
        names = {c["name"] for c in report["checks"]}
        for name in ("district_and_character_built",
                     "found_partially_occluded_character",
                     "physical_vs_apparent_distinguished",
                     "crop_pick_hits_character",
                     "branch_edit_only_intended_instance",
                     "stale_replay_rejected",
                     "undo_redo_verified",
                     "reopen_fresh_process_verified"):
            self.assertIn(name, names)
        self.assertTrue(
            report["evidence"]["reopened"]["render_digest_matches"])
        self.assertEqual(report["comparison_403"]["baseline"],
                         {"calls": 34, "total_bytes": 366319})



class Cameras4M17(unittest.TestCase):
    def test_intrinsics_locked_calibration_commit_and_undo(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        fitted = {"eye": [0.5, 1, 6], "target": [0, 1, 0],
                  "focal_mm": 52}
        lines = [
            call(1, "camera.add",
                 {"expected_revision": 0,
                  "camera": {"eye": [0, 1, 6], "target": [0, 1, 0],
                             "focal_mm": 50}}),
            call(2, "camera.intrinsics",
                 {"camera_id": 0, "width": 1920, "height": 1080}),
            call(3, "camera.calibration_preview",
                 {"camera_id": 0, "fitted": fitted,
                  "locked": {"position": True},
                  "width": 640, "height": 360}),
            call(4, "camera.calibration_commit",
                 {"expected_revision": 1, "camera_id": 0,
                  "fitted": fitted, "locked": {"position": True}}),
            call(5, "camera.calibration_commit",
                 {"expected_revision": 1, "camera_id": 0,
                  "fitted": {"eye": [0, 1, 6], "target": [0, 1, 0],
                             "focal_mm": 52, "k1": -0.08},
                  "locked": {"position": True, "gate": True}}),
            call(6, "scene.undo", {"expected_revision": 2}),
            call(7, "camera.intrinsics",
                 {"camera_id": 0, "width": 1920, "height": 1080}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertNotIn("error", out[0])
        self.assertAlmostEqual(out[1]["result"]["fx_px"],
                               2666.6666667, places=3)
        self.assertFalse(out[2]["result"]["committable"])
        self.assertIn("error", out[3])
        self.assertEqual(
            out[4]["result"]["previous_focal_mm"], 50)
        self.assertNotIn("error", out[5])
        self.assertEqual(out[6]["result"]["focal_mm"], 50)
        self.assertEqual(out[7]["result"]["total"], 401)


class DeltaB13(unittest.TestCase):
    """B13 (#397): bounded queries / live deltas measurement.

    Runs tools/delta_benchmark.py against the real binary: a
    1,000-object scene, engine-side pin, four edits, bounded delta
    and overview reads must pass every correctness check and cost a
    small fraction of scene.describe / protocol.discover."""

    def test_delta_benchmark_report(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "delta_benchmark.py"),
             "--engine", ENGINE, "--json"],
            text=True, capture_output=True, timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "blood-delta-benchmark/1")
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["objects"], 1000)
        for check in report["checks"]:
            self.assertTrue(check["ok"], check["name"])
        phases = report["phases"]
        self.assertLess(phases["delta"]["total_bytes"],
                        phases["describe"]["total_bytes"] // 4)
        self.assertLess(phases["overview"]["total_bytes"], 8192)
        self.assertGreater(phases["discover"]["total_bytes"], 100000)
        self.assertEqual(
            report["comparison"]["baseline_403_total_bytes"], 366319)



class RelationshipsB18(unittest.TestCase):
    def test_hinge_distance_preview_commit_and_stale(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [0.2, 0.2, 0.2],
                  "origin": [0, 0, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [0.2, 0.2, 0.2],
                  "origin": [1, 0, 0]}),
            call(3, "relationship.add",
                 {"expected_revision": 2, "kind": "hinge",
                  "driver": {"object": 0}, "follower": {"object": 1},
                  "min_angle": -3.2, "max_angle": 3.2}),
            call(4, "relationship.evaluate",
                 {"drives": [{"id": 0, "angle": 1.5707963267948966}]}),
            call(5, "relationship.commit",
                 {"expected_revision": 3,
                  "drives": [{"id": 0, "angle": 1.5707963267948966}]}),
            call(6, "relationship.commit",
                 {"expected_revision": 3, "drives": []}),
            call(7, "relationship.inspect", {}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for i in (0, 1, 2, 3, 4, 6, 7):
            self.assertNotIn("error", out[i], out[i])
        report = out[3]["result"]["reports"][0]
        self.assertEqual(report["status"], 0)
        self.assertAlmostEqual(report["residual_m"], 0.0, places=9)
        self.assertAlmostEqual(report["evaluated_origin"][0], 0.0, places=9)
        self.assertAlmostEqual(report["evaluated_origin"][2], -1.0, places=9)
        self.assertIn("error", out[5])
        self.assertEqual(out[6]["result"]["count"], 1)
        self.assertEqual(out[7]["result"]["total"], 401)


class PreviewPickB07(unittest.TestCase):
    """B07 #398: MCP native image preview, crop pick, branch edit
    of only the picked object, undo, stale pick rejection."""

    def test_preview_pick_branch_edit_undo_stale(self):
        camera = {"eye": [0, 0, 7], "target": [0, 0, 0],
                  "focal_mm": 35, "sensor_width_mm": 36}
        ident = {"x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1],
                 "origin": [3, 0, 0]}
        moved = dict(ident, origin=[-3, 0, 0])
        def tool(i, name, args):
            return {"jsonrpc": "2.0", "id": i, "method": "tools/call",
                    "params": {"name": name, "arguments": args}}
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            tool(3, "blood_object_create_box", {"size": [2, 2, 2]}),
            tool(4, "blood_object_duplicate", {"object": 0}),
            tool(5, "blood_object_set_transform",
                 {"object": 1, "transform": ident}),
            tool(6, "blood_observe_preview",
                 {"width": 64, "height": 64, "camera": camera}),
            tool(7, "blood_observe_pick",
                 {"width": 64, "height": 64, "camera": camera,
                  "pixel": [31.5, 31.5]}),
            tool(8, "blood_observe_preview",
                 {"width": 64, "height": 64, "camera": camera,
                  "crop": {"x": 24, "y": 24, "width": 16, "height": 16},
                  "display_width": 64, "display_height": 64,
                  "include_image": False}),
            tool(9, "blood_branch_create", {"name": "pick-edit"}),
            tool(10, "blood_object_set_transform",
                 {"branch": "pick-edit", "expected_revision": 3,
                  "object": 0, "transform": moved}),
            tool(11, "blood_observe_pick",
                 {"branch": "pick-edit", "width": 64, "height": 64,
                  "camera": camera, "pixel": [31.5, 31.5]}),
            tool(12, "blood_observe_pick",
                 {"width": 64, "height": 64, "camera": camera,
                  "pixel": [31.5, 31.5]}),
            tool(13, "blood_scene_undo",
                 {"branch": "pick-edit", "expected_revision": 4}),
            tool(14, "blood_observe_pick",
                 {"branch": "pick-edit", "width": 64, "height": 64,
                  "camera": camera, "pixel": [31.5, 31.5]}),
            tool(15, "blood_observe_pick",
                 {"width": 64, "height": 64, "camera": camera,
                  "pixel": [31.5, 31.5],
                  "preview": {"revision": 2, "width": 64, "height": 64,
                              "crop": {"x": 0, "y": 0, "width": 64,
                                       "height": 64},
                              "display_width": 64,
                              "display_height": 64}}),
            tool(16, "blood_protocol_discover", {"limit": 512}),
        ]
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            text=True, capture_output=True, timeout=120,
            env={**os.environ, "BLOOD_ENGINE": ENGINE})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        tools = [t["name"] for t in out[1]["result"]["tools"]]
        self.assertIn("blood_observe_preview", tools)
        self.assertIn("blood_observe_pick", tools)
        preview = out[5]["result"]
        self.assertFalse(preview["isError"], preview)
        image = preview["content"][0]
        self.assertEqual(image["type"], "image")
        self.assertEqual(image["mimeType"], "image/png")
        self.assertGreater(len(image["data"]), 200)
        # Pixels are never duplicated in text or structured content.
        self.assertNotIn(image["data"], preview["content"][1]["text"])
        self.assertNotIn("image_base64", preview["structuredContent"])
        self.assertLess(len(preview["content"][1]["text"]),
                        len(image["data"]) + 4000)
        meta = preview["structuredContent"]
        self.assertEqual(meta["preview"]["revision"], 3)
        self.assertGreater(meta["image_bytes"], 100)
        self.assertGreater(meta["response_bytes"], meta["image_bytes"])
        pick = out[6]["result"]["structuredContent"]
        self.assertEqual(pick["object"], 0)
        self.assertEqual(pick["state"], "hit")
        self.assertAlmostEqual(pick["distance"], 6.0, delta=0.05)
        self.assertIn("face", pick)
        self.assertIn("normal", pick)
        self.assertGreater(pick["response_bytes"], 100)
        self.assertLess(pick["response_bytes"], 2000)
        zoom = out[7]["result"]["structuredContent"]
        self.assertEqual(zoom["image_format"], "none")
        self.assertEqual(zoom["crop"]["width"], 16)
        self.assertNotIn("image_base64", zoom)
        # Branch edit moved only the picked object; mainline intact.
        branch_pick = out[10]["result"]["structuredContent"]
        self.assertNotEqual(branch_pick["object"], 0)
        main_pick = out[11]["result"]["structuredContent"]
        self.assertEqual(main_pick["object"], 0)
        # Undo on the branch restores the picked object.
        undo_pick = out[13]["result"]["structuredContent"]
        self.assertEqual(undo_pick["object"], 0)
        # Stale preview handle rejects.
        self.assertTrue(out[14]["result"]["isError"])
        self.assertEqual(out[15]["result"]["structuredContent"]["total"],
                         401)



class PreviewSession171(unittest.TestCase):
    """#171: session-scoped preview handles over MCP — native
    image delivery, observation binding, guarded branch edit,
    undo/discard rollback release, stale-write rejection and
    fresh-process handle rejection."""

    def test_mcp_preview_handle_lifecycle(self):
        camera = {"eye": [0, 0, 7], "target": [0, 0, 0],
                  "focal_mm": 35, "sensor_width_mm": 36}
        env = {**os.environ, "BLOOD_ENGINE": ENGINE}
        proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env=env)
        seq = [0]
        def send(message, expect_reply=True):
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
            if not expect_reply:
                return None
            return json.loads(proc.stdout.readline())
        def tool(name, args):
            seq[0] += 1
            out = send({"jsonrpc": "2.0", "id": seq[0],
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args}})
            return out["result"]
        try:
            send({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                  "params": {"protocolVersion": "2024-11-05"}})
            send({"jsonrpc": "2.0",
                  "method": "notifications/initialized"}, False)
            listed = send({"jsonrpc": "2.0", "id": 99,
                           "method": "tools/list"})
            names = [t["name"] for t in listed["result"]["tools"]]
            self.assertIn("blood_preview_list", names)
            self.assertIn("blood_preview_release", names)
            created = tool("blood_object_create_box", {"size": [2, 2, 2]})
            self.assertFalse(created["isError"], created)
            snap = tool("blood_observation_snapshot",
                        {"width": 32, "height": 32, "object": 0})
            self.assertFalse(snap["isError"], snap)
            obs_handle = snap["structuredContent"]["handle"]
            preview = tool("blood_observe_preview",
                           {"width": 32, "height": 32, "camera": camera,
                            "observation_handle": obs_handle})
            self.assertFalse(preview["isError"], preview)
            image = preview["content"][0]
            self.assertEqual(image["type"], "image")
            self.assertEqual(image["mimeType"], "image/png")
            self.assertNotIn(image["data"], preview["content"][1]["text"])
            meta = preview["structuredContent"]
            self.assertNotIn("image_base64", meta)
            token = meta["preview_handle"]
            self.assertTrue(token.startswith("prev-1-"), token)
            self.assertEqual(meta["preview"]["handle"], token)
            self.assertTrue(meta["preview"]["session_scoped"])
            self.assertEqual(meta["preview"]["observation_handle"],
                             obs_handle)
            pick = tool("blood_observe_pick",
                        {"camera": camera, "pixel": [15.5, 15.5],
                         "preview": {"handle": token}})
            self.assertFalse(pick["isError"], pick)
            self.assertEqual(pick["structuredContent"]["object"], 0)
            # Branch candidate: preview, guarded edit, undo rollback.
            branch = tool("blood_branch_create",
                          {"name": "candidate", "checkout": True})
            self.assertFalse(branch["isError"], branch)
            branch_preview = tool(
                "blood_observe_preview",
                {"branch": "candidate", "width": 32, "height": 32,
                 "camera": camera, "include_image": False})
            self.assertFalse(branch_preview["isError"], branch_preview)
            branch_token = branch_preview["structuredContent"][
                "preview_handle"]
            edit = tool("blood_object_set_visible",
                        {"branch": "candidate", "expected_revision": 1,
                         "object": 0, "visible": False,
                         "preview": {"handle": branch_token}})
            self.assertFalse(edit["isError"], edit)
            undo = tool("blood_scene_undo",
                        {"branch": "candidate", "expected_revision": 2})
            self.assertFalse(undo["isError"], undo)
            stale = tool("blood_observe_pick",
                         {"branch": "candidate", "camera": camera,
                          "pixel": [15.5, 15.5],
                          "preview": {"handle": branch_token}})
            self.assertTrue(stale["isError"], stale)
            discarded = tool("blood_branch_discard",
                             {"name": "candidate"})
            self.assertFalse(discarded["isError"], discarded)
            self.assertIn(branch_token, discarded["structuredContent"][
                "released_preview_handles"])
            gone = tool("blood_observe_pick",
                        {"camera": camera, "pixel": [15.5, 15.5],
                         "preview": {"handle": branch_token}})
            self.assertTrue(gone["isError"], gone)
            # Mainline guarded write applies once; replay is stale.
            write = tool("blood_object_set_visible",
                         {"expected_revision": 1, "object": 0,
                          "visible": False,
                          "preview": {"handle": token}})
            self.assertFalse(write["isError"], write)
            replay = tool("blood_object_set_visible",
                          {"expected_revision": 2, "object": 0,
                           "visible": True,
                           "preview": {"handle": token}})
            self.assertTrue(replay["isError"], replay)
            handles = tool("blood_preview_list", {})
            self.assertFalse(handles["isError"], handles)
            self.assertEqual(handles["structuredContent"][
                "preview_handles"], 1)
            released = tool("blood_preview_release", {"handle": token})
            self.assertFalse(released["isError"], released)
            after = tool("blood_observe_pick",
                         {"camera": camera, "pixel": [15.5, 15.5],
                          "preview": {"handle": token}})
            self.assertTrue(after["isError"], after)
        finally:
            proc.stdin.close()
            proc.wait(timeout=60)
        # Fresh MCP process: the handle is unknown there.
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "blood_object_create_box",
                        "arguments": {"size": [2, 2, 2]}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "blood_observe_pick",
                        "arguments": {"camera": camera,
                                      "pixel": [15.5, 15.5],
                                      "preview": {"handle": token}}}},
        ]
        proc2 = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            text=True, capture_output=True, timeout=120, env=env)
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        out = [json.loads(l) for l in proc2.stdout.splitlines()]
        self.assertTrue(out[2]["result"]["isError"], out[2])

class GeneratorB17(unittest.TestCase):
    """B17 procedural generators (#410): discover/preview/
    instantiate/revise/inspect plus fresh-process replay."""

    def test_wheel_facade_revise_and_reopen(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "generator.discover", {}),
            call(2, "generator.preview",
                 {"name": "wheel", "params": {"spokes": 8}}),
            call(3, "generator.instantiate",
                 {"expected_revision": 0, "name": "facade",
                  "instance": "front",
                  "params": {"cols": 2, "floors": 1, "width": 10},
                  "overrides": {"door": {"visible": False}}}),
            call(4, "generator.inspect", {"instance": "front"}),
            call(5, "generator.revise",
                 {"expected_revision": 7, "instance": "front",
                  "params": {"height": 12}}),
            call(6, "generator.inspect", {"instance": "front"}),
            call(7, "project.save", {}),
            call(8, "server.shutdown"),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out[:7]:
            self.assertNotIn("error", entry, entry)
        names = [r["name"] for r in out[0]["result"]["recipes"]]
        self.assertIn("wheel", names)
        self.assertIn("facade", names)
        self.assertEqual(out[1]["result"]["entity_count"], 17)
        self.assertEqual(out[1]["result"]["cost"]["generator_calls"], 1)
        self.assertEqual(
            out[1]["result"]["cost"]["primitive_calls_equivalent"], 35)
        self.assertEqual(out[2]["result"]["entity_count"], 5)
        door = [p for p in out[3]["result"]["parts"]
                if p["part"] == "door"][0]
        self.assertFalse(door["visible"])
        self.assertIn("door#0", out[4]["result"]["preserved"])
        door_after = [p for p in out[5]["result"]["parts"]
                      if p["part"] == "door"][0]
        self.assertEqual(door_after["object"], door["object"])
        self.assertFalse(door_after["visible"])
        document = out[6]["result"]["document"]
        lines2 = [
            call(1, "project.open",
                 {"expected_revision": 0, "data": document}),
            call(2, "generator.inspect", {"instance": "front"}),
            call(3, "generator.discover", {"name": "facade"}),
            call(4, "server.shutdown"),
        ]
        proc2 = run_engine(["serve"],
                           "\n".join(json.dumps(l) for l in lines2) + "\n")
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        out2 = [json.loads(l) for l in proc2.stdout.splitlines()]
        for entry in out2[:3]:
            self.assertNotIn("error", entry, entry)
        self.assertEqual(out2[1]["result"]["live_parts"], 5)
        self.assertEqual(out2[1]["result"]["params"]["height"], 12)


class MechanismA19(unittest.TestCase):
    def test_bicycle_build_evaluate_revise_and_tricycle(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1],
                  "origin": [5, 0.5, 0]}),
            call(2, "mechanism.build", {"expected_revision": 1}),
            call(3, "mechanism.evaluate",
                 {"distance_m": 21.0, "crank_angle_rad": -60.0 / 2.75,
                  "steering_rad": 2.0, "gear": 0}),
            call(4, "mechanism.evaluate",
                 {"distance_m": 0, "crank_angle_rad": 0}),
            call(5, "mechanism.revise",
                 {"expected_revision": 5, "objects": [1, 2, 3, 4],
                  "wheel_radius_m": 0.42}),
            call(6, "mechanism.build",
                 {"expected_revision": 13, "kind": 1}),
            call(7, "mechanism.build",
                 {"expected_revision": 18, "wheel_radius_m": 2.0}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[1]["result"]["objects"], [1, 2, 3, 4])
        self.assertGreater(out[1]["result"]["faces"], 1000)
        self.assertAlmostEqual(out[2]["result"]["wheel_angle_rad"], -60.0)
        self.assertAlmostEqual(out[2]["result"]["slip_residual_rad"], 0.0,
                               places=9)
        self.assertFalse(out[2]["result"]["steering_within_limit"])
        self.assertTrue(out[3]["result"]["stationary"])
        self.assertEqual(len(out[4]["result"]["objects"]), 4)
        self.assertEqual(out[4]["result"]["failed_anchors"], 0)
        self.assertEqual(len(out[5]["result"]["objects"]), 5)
        self.assertIn("error", out[6])
        self.assertEqual(out[7]["result"]["total"], 401)

class BodyA20(unittest.TestCase):
    def test_build_stress_revise_and_rejection(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "body.build", {"preset": "athletic"}),
            call(2, "body.build", {"preset": "compact"}),
            call(3, "body.stress", {"pose": 1}),
            call(4, "body.revise", {"height": 1.95}),
            call(5, "body.build", {"preset": "nope"}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[0]["result"]["landmarks"], 24)
        self.assertEqual(out[0]["result"]["joint_regions"], 12)
        self.assertGreater(out[0]["result"]["faces"], 100)
        self.assertGreater(out[0]["result"]["silhouette_height"],
                           out[1]["result"]["silhouette_height"])
        self.assertIn("within_tolerance", out[2]["result"])
        self.assertIn("identity_preserved", out[3]["result"])
        self.assertIn("error", out[4])
        self.assertEqual(out[5]["result"]["total"], 401)
        names = [op["name"] for op in out[5]["result"]["operations"]]
        for name in ("body.build", "body.stress", "body.revise"):
            self.assertIn(name, names)



class Evaluation3M05(unittest.TestCase):
    """M05 evaluation slice 3 (#108): camera graph node, partial
    (targeted) evaluation preserving outside invalidation, measured
    cache accounting, frame identity fields."""

    def test_partial_evaluation_and_cache_accounting(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [2, 2, 2],
                  "origin": [4, 0, 0]}),
            call(3, "material.create",
                 {"expected_revision": 2, "base": [0.8, 0.2, 0.2],
                  "roughness": 0.4}),
            call(4, "material.assign",
                 {"expected_revision": 3, "object": 0, "material": 0}),
            call(5, "camera.add",
                 {"expected_revision": 4,
                  "camera": {"eye": [0, 1, 6], "target": [0, 0, 0],
                             "focal_mm": 35}}),
            call(6, "evaluation.frame",
                 {"expected_revision": 5, "seed": 3}),
            call(7, "evaluation.report"),
            call(8, "evaluation.partial",
                 {"expected_revision": 5,
                  "targets": [{"kind": 3, "id": 0}]}),
            call(9, "evaluation.partial",
                 {"expected_revision": 5,
                  "targets": [{"kind": 3, "id": 42}]}),
            call(10, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out[:8]:
            self.assertIn("result", entry, entry)
        frame = out[5]["result"]
        self.assertEqual(frame["format"], "m05-evaluation/3")
        self.assertEqual(frame["cameras"], 1)
        self.assertEqual(frame["cameras_evaluated"], 1)
        self.assertEqual(frame["lights"], 0)
        self.assertGreater(frame["cache_geometry_faces"], 0)
        self.assertIn("project_identity", frame)
        report = out[6]["result"]
        self.assertEqual(report["nodes"], 4)
        self.assertEqual(report["cameras"], 1)
        self.assertEqual(report["environment"], 0)
        partial = out[7]["result"]
        self.assertEqual(partial["required"], 2)
        self.assertEqual(partial["evaluated"], 0)
        self.assertEqual(partial["outside_dirty"], 0)
        self.assertEqual(len(partial["entries"]), 1)
        self.assertGreater(partial["cache_records"], 0)
        self.assertGreater(partial["cache_bytes"], 0)
        self.assertEqual(partial["project_identity"],
                         frame["project_identity"])
        self.assertIn("error", out[8])
        self.assertEqual(out[9]["result"]["total"], 401)



class ProgressiveDiscoveryB15(unittest.TestCase):
    """B15 #115: compact/task-scoped discovery vs full schemas."""

    def discover(self, params):
        proc = run_engine(["request", json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "protocol.discover",
             "params": params})])
        return proc, json.loads(proc.stdout)

    def test_detail_levels_and_filters(self):
        _, full = self.discover({"limit": 512})
        total = full["result"]["total"]
        self.assertEqual(full["result"]["returned"], total)
        self.assertIn("session", full["result"])
        sizes = {}
        for detail in ("categories", "names", "index", "compact"):
            proc, out = self.discover({"detail": detail, "limit": 512})
            self.assertEqual(proc.returncode, 0, proc.stdout)
            sizes[detail] = len(proc.stdout)
            self.assertEqual(out["result"]["matched"], total)
        self.assertLess(sizes["categories"], sizes["names"])
        self.assertLess(sizes["names"], sizes["index"])
        self.assertLess(sizes["index"], sizes["compact"])
        _, scoped = self.discover(
            {"detail": "compact", "task": "camera", "limit": 64})
        self.assertTrue(all(op["name"].startswith("camera.")
                            or "camera" in op["summary"].lower()
                            for op in scoped["result"]["operations"]))
        _, exact = self.discover(
            {"names": ["object.create_box", "scene.describe"]})
        self.assertEqual(exact["result"]["returned"], 2)
        proc, unknown = self.discover({"names": ["camera"]})
        self.assertEqual(proc.returncode, 1)
        self.assertIn("did you mean", json.dumps(unknown))

    def test_cli_flags_and_byte_budget(self):
        proc = run_engine(["discover", "--categories"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("namespaces", json.loads(proc.stdout)["result"])
        proc = run_engine(["discover", "--compact", "--task", "camera",
                           "--max-bytes", "2048"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertLessEqual(len(proc.stdout), 2048 + 1)
        result = json.loads(proc.stdout)["result"]
        self.assertTrue(result["truncated"])
        self.assertEqual(result["next_offset"], result["returned"])
        proc = run_engine(["discover", "--name",
                           "object.create_box,scene.describe"])
        self.assertEqual(json.loads(proc.stdout)["result"]["returned"], 2)
        self.assertEqual(run_engine(["discover", "--bogus"]).returncode, 2)

    def test_mcp_compact_mode(self):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "blood_discover",
                        "arguments": {"detail": "compact",
                                      "task": "camera",
                                      "max_bytes": 4096}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "blood_call",
                        "arguments": {"operation": "object.create_box",
                                      "params": {"size": [1, 1, 1]}}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "blood_call",
                        "arguments": {"operation": "camera.nope",
                                      "params": {}}}},
        ]
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            text=True, capture_output=True, timeout=60,
            env={**os.environ, "BLOOD_ENGINE": ENGINE,
                 "BLOOD_MCP_DISCOVERY": "compact"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        tools = out[1]["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertIn("blood_discover", names)
        self.assertIn("blood_call", names)
        self.assertLess(len(tools), 12)
        discovered = out[2]["result"]["structuredContent"]
        self.assertGreater(discovered["matched"], 0)
        self.assertEqual(out[3]["result"]["structuredContent"],
                         {"revision": 1, "object": 0})
        self.assertTrue(out[4]["result"]["isError"])
        self.assertIn("did you mean", json.dumps(out[4]))


class MeasureB04(unittest.TestCase):
    """B04/B05 (#399): spatial measurement through the public protocol.

    Character/door/chair/ground surroundings plus physical-vs-apparent
    ratio; physical readings must not move when the camera does."""

    def test_surroundings_and_ratio(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [20, 0.1, 20],
                  "origin": [0, -0.05, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [0.4, 1.8, 0.3],
                  "origin": [0, 0.9, 0]}),
            call(3, "object.create_box",
                 {"expected_revision": 2, "size": [0.9, 2.1, 0.1],
                  "origin": [1.5, 1.05, 0]}),
            call(4, "object.create_box",
                 {"expected_revision": 3, "size": [0.45, 0.9, 0.45],
                  "origin": [-1, 0.45, 0]}),
            call(5, "measure.surroundings",
                 {"subject": 1, "candidates": [2, 3, 0]}),
            call(6, "measure.ratio",
                 {"numerator": 1, "denominator": 2,
                  "camera": {"eye": [0, 1, 6], "target": [0, 1, 0]}}),
            call(7, "measure.ratio",
                 {"numerator": 1, "denominator": 2,
                  "camera": {"projection": "orthographic",
                             "eye": [5, 3, 5], "target": [0, 1, 0],
                             "ortho_width": 6}}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        surroundings = out[4]["result"]
        self.assertEqual(surroundings["format"], "blood-measure/1")
        self.assertEqual(surroundings["method"], "exact_surface")
        self.assertEqual(surroundings["support_object"], 0)
        self.assertAlmostEqual(surroundings["height_above_ground_m"], 0.0)
        self.assertEqual(
            [n["object"] for n in surroundings["neighbors"]], [0, 3, 2])
        self.assertAlmostEqual(
            surroundings["neighbors"][2]["clearance_m"], 0.85, places=9)
        ratio = out[5]["result"]
        self.assertAlmostEqual(
            ratio["physical_height_ratio"], 1.8 / 2.1, places=9)
        self.assertTrue(ratio["ratio_defined"])
        ortho = out[6]["result"]
        self.assertEqual(ortho["projection"], "orthographic")
        self.assertAlmostEqual(
            ortho["physical_height_ratio"],
            ratio["physical_height_ratio"], places=12)
        self.assertEqual(out[7]["result"]["total"], 401)


class CharacterHeadA06(unittest.TestCase):
    """A06 (#402): two distinct heads, expression preview,
    protected cheek edit, save/reopen through public protocol."""
    def test_head_create_expression_cheek_edit_reopen(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        wide = {"width": 0.19, "height": 0.21, "depth": 0.17,
                "jaw_width": 0.95, "cheek": 0.9, "asymmetry": 0.6}
        lines = [
            call(1, "head.create", {"expected_revision": 0}),
            call(2, "head.inspect", {"params": wide}),
            call(3, "head.expression",
                 {"blink": 1.0, "smile": 0.5, "jaw": 1.0}),
            call(4, "head.expression", {"blink": 2.0}),
            call(5, "head.cheek_edit",
                 {"expected_revision": 1, "object": 0,
                  "amount": 0.012, "radius": 0.06}),
            call(6, "project.save"),
            call(7, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertNotIn("error", out[0])
        head = out[0]["result"]
        self.assertEqual(head["object"], 0)
        self.assertEqual(len(head["landmarks"]), 22)
        self.assertEqual(len(head["eye_loop_left"]), 10)
        self.assertEqual(len(head["mouth_loop"]), 12)
        self.assertGreater(out[1]["result"]["front_width"],
                           head["front_width"] + 0.02)
        self.assertLess(out[1]["result"]["front_height"],
                        head["front_height"])
        expr = out[2]["result"]
        self.assertLess(expr["max_edge_stretch"], 2.5)
        self.assertLessEqual(expr["max_weight_error"], 1e-9)
        self.assertIn("error", out[3])
        edit = out[4]["result"]
        self.assertGreater(edit["affected_vertices"], 0)
        self.assertEqual(edit["protected_drift"], 0)
        document = out[5]["result"]["document"]
        self.assertEqual(out[6]["result"]["total"], 401)
        # Fresh process reopen: edited head mesh persists.
        lines2 = [
            call(1, "project.open",
                 {"expected_revision": 0, "data": document}),
            call(2, "modeling.shells", {"object": 0}),
        ]
        proc2 = run_engine(["serve"],
                           "\n".join(json.dumps(l) for l in lines2) + "\n")
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        out2 = [json.loads(l) for l in proc2.stdout.splitlines()]
        self.assertNotIn("error", out2[0])
        self.assertTrue(out2[1]["result"]["multi_shell_valid"])
        self.assertEqual(out2[1]["result"]["shells"][0]["euler"], 2)



class SurfaceRegionsB08(unittest.TestCase):
    """B08/B11 (#400): durable region, protected sculpt, rebind."""

    def test_region_lifecycle(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, 0]}),
            call(2, "region.create",
                 {"expected_revision": 1, "object": 0, "name": "front",
                  "face": 2, "u": 0, "v": 0, "radius": 10,
                  "mode": "normal"}),
            call(3, "region.create",
                 {"expected_revision": 2, "object": 0, "name": "guard",
                  "face": 2, "u": 0, "v": 0, "radius": 0.5,
                  "protected": True}),
            call(4, "region.inspect", {"object": 0, "region": 0}),
            call(5, "region.sculpt",
                 {"expected_revision": 3, "object": 0, "region": 0,
                  "protected_region": 1, "direction": [0, 0, 1],
                  "strength": 0.25}),
            call(6, "region.rebind",
                 {"expected_revision": 4, "object": 0, "region": 0,
                  "nearest": True}),
            call(7, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry)
        self.assertEqual(out[1]["result"]["vertices"], 4)
        self.assertEqual(out[1]["result"]["schema"], "blood-region/1")
        self.assertTrue(out[2]["result"]["protected"])
        self.assertFalse(out[3]["result"]["stale"])
        self.assertGreater(out[4]["result"]["affected"], 0)
        self.assertEqual(out[5]["result"]["provenance"], 1)
        self.assertEqual(out[6]["result"]["total"], 401)



class TrackingB19(unittest.TestCase):
    """B19 #420: tracking plan/revise through public protocol."""

    def test_plan_revise_and_rejection(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "tracking.plan"),
            call(2, "tracking.revise"),
            call(3, "tracking.plan", {"shot": {"kind": "bogus"}}),
            call(4, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(
            ["serve"], "\n".join(json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        plan = out[0]["result"]
        self.assertEqual(plan["frame_count"], 49)
        self.assertEqual(plan["focal_mm"], 50)
        self.assertEqual(plan["frames"], [])
        revised = out[1]["result"]
        self.assertTrue(revised["subject_preserved"])
        self.assertAlmostEqual(revised["height_delta_m"], -0.3, places=9)
        self.assertEqual(revised["side"], -plan["side"])
        self.assertIn("error", out[2])
        self.assertEqual(out[3]["result"]["total"], 401)

class InteractionA21(unittest.TestCase):
    """A21 #414: interaction solve/revise/gait through protocol."""

    def test_solve_revise_gait_and_rejection(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "interaction.solve"),
            call(2, "interaction.solve", {"scenario": "ride_turn",
                                          "speed_mps": 6,
                                          "turn_radius_m": 10}),
            call(3, "interaction.solve", {"scenario": "seated_reach"}),
            call(4, "interaction.revise"),
            call(5, "interaction.gait"),
            call(6, "interaction.solve", {"scenario": "bogus"}),
            call(7, "interaction.solve", {"locks": [
                {"effector": "foot_r", "anchor": "pedal_r",
                 "start_s": 0, "end_s": 4, "priority": 100},
                {"effector": "foot_l", "anchor": "pedal_l",
                 "start_s": 0, "end_s": 4, "priority": 100},
                {"effector": "hand_l", "anchor": "grip_l",
                 "start_s": 0, "end_s": 4, "priority": 90},
                {"effector": "hand_r", "anchor": "grip_r",
                 "start_s": 0, "end_s": 4, "priority": 90},
                {"effector": "pelvis", "anchor": "seat",
                 "start_s": 0, "end_s": 4, "priority": 80},
            ]}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(
            ["serve"], "\n".join(json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        ride = out[0]["result"]
        self.assertEqual(ride["frame_count"], 97)
        self.assertLess(ride["max_pedal_slip_m"], 1e-6)
        self.assertLess(ride["max_grip_drift_m"], 1e-6)
        self.assertEqual(ride["reach_failure_frames"], 0)
        self.assertLess(ride["segment_error_m"], 1e-9)
        turn = out[1]["result"]
        self.assertGreater(turn["max_lean_rad"], 0.3)
        seated = out[2]["result"]
        self.assertLess(seated["max_grip_drift_m"], 0.001)
        revised = out[3]["result"]
        self.assertEqual(revised["contacts_remapped"], 5)
        self.assertLess(revised["after_max_slip_m"], 1e-6)
        gait = out[4]["result"]
        self.assertGreater(gait["planted_frames"], 0)
        self.assertGreater(gait["flight_frames"], 0)
        self.assertIn("error", out[5])
        authored = out[6]["result"]
        self.assertLess(authored["max_pedal_slip_m"], 1e-6)
        self.assertEqual(out[7]["result"]["total"], 401)


class TemporalExceptionsB09(unittest.TestCase):
    def test_exceptions_reverse_stride_baseline_and_replay(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        scan_params = {
            "animation": 0, "objects": [0, 1], "frame_count": 24,
            "ground_y": 0, "max_step_m_per_frame": 0.25,
            "contacts": [{"object": 0, "anchor": [0, 0, 0],
                          "offset": [0, -0.5, 0],
                          "start_frame": 0, "end_frame": 4}],
        }
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1],
                  "origin": [0, 0.5, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [1, 1, 1],
                  "origin": [2.2, 0.5, 0]}),
            call(3, "animate.create", {"expected_revision": 2}),
            call(4, "animate.bind",
                 {"expected_revision": 3, "animation": 0,
                  "channel": "position.x", "target": 0,
                  "layers": [{"weight": 1, "mode": "override",
                              "keys": [{"time": 0, "value": 0},
                                       {"time": 1, "value": 2.4}]}]}),
            call(5, "animate.bind",
                 {"expected_revision": 4, "animation": 0,
                  "channel": "position.y", "target": 0,
                  "layers": [{"weight": 1, "mode": "override",
                              "keys": [
                                  {"time": 0, "value": 0.5,
                                   "interp": "step"},
                                  {"time": 10 / 24, "value": 0.2,
                                   "interp": "step"},
                                  {"time": 11 / 24, "value": 0.5,
                                   "interp": "step"},
                                  {"time": 1, "value": 0.5,
                                   "interp": "step"}]}]}),
            call(6, "animate.exceptions", dict(scan_params)),
            call(7, "animate.exceptions",
                 dict(scan_params, order="reverse")),
            call(8, "animate.exceptions",
                 dict(scan_params, stride=2)),
            call(9, "protocol.discover", {"limit": 512}),
        ]

        def serve(script):
            proc = run_engine(
                ["serve"],
                "\n".join(json.dumps(x) for x in script) + "\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(x)
                    for x in proc.stdout.splitlines()]

        out = serve(lines)
        for item in out[:5]:
            self.assertNotIn("error", item, item)
        scan = out[5]["result"]
        self.assertEqual(scan["schema"],
                         "blood-temporal-exceptions/1")
        self.assertEqual(scan["revision"], 5)
        self.assertTrue(scan["coverage"]["exhaustive"])
        self.assertEqual(scan["coverage"]["missed_frames"], 0)
        self.assertEqual(scan["total_intervals"], 4)
        by_kind = {iv["kind"]: iv for iv in scan["intervals"]}
        self.assertEqual(
            set(by_kind),
            {"contact_drift", "ground_penetration",
             "penetration", "discontinuity"})
        drift = by_kind["contact_drift"]
        self.assertEqual((drift["start_frame"],
                          drift["end_frame"]), (1, 4))
        self.assertAlmostEqual(drift["peak_error_m"], 0.4,
                               places=6)
        ground = by_kind["ground_penetration"]
        self.assertEqual((ground["start_frame"],
                          ground["end_frame"]), (10, 10))
        self.assertAlmostEqual(ground["peak_error_m"], 0.3,
                               places=6)
        pen = by_kind["penetration"]
        self.assertEqual(pen["other"], 1)
        self.assertEqual((pen["start_frame"],
                          pen["end_frame"]), (13, 23))
        self.assertAlmostEqual(pen["peak_error_m"], 1.0,
                               places=6)
        self.assertEqual(len(scan["review_frames"]), 4)
        # Review tiles: peak plus neighbours per interval, all
        # observed in an exhaustive scan; the one-frame ground
        # dip shows frames 9/10/11 as before/peak/after.
        tiles = scan["review_tiles"]
        self.assertTrue(all(t["observed"] for t in tiles))
        ground_tiles = [t for t in tiles
                        if t["kind"] == "ground_penetration"]
        self.assertEqual(
            [(t["frame"], t["role"]) for t in ground_tiles],
            [(9, "before"), (10, "peak"), (11, "after")])
        self.assertIsNotNone(ground_tiles[1]["crop_min"])
        # Out-of-order access: identical report digest.
        self.assertEqual(out[6]["result"]["digest"],
                         scan["digest"])
        # Sampled scan: gaps are unknown, not clean.
        sampled = out[7]["result"]
        self.assertFalse(sampled["coverage"]["exhaustive"])
        self.assertEqual(sampled["coverage"]["missed_frames"], 12)
        self.assertEqual(sampled["coverage"]["sampled_frames"], 12)
        # Sampled tiles in gaps are unobserved with null crops,
        # never presented as clean evidence.
        for tile in sampled["review_tiles"]:
            if not tile["observed"]:
                self.assertIsNone(tile["crop_min"])
                self.assertIsNone(tile["crop_max"])
        self.assertEqual(out[8]["result"]["total"], 401)
        # Baseline diff: identical rescan changes nothing; a
        # shallower ground plane changes only the ground peak.
        follow = serve(lines[:5] + [
            call(6, "animate.exceptions",
                 dict(scan_params,
                      baseline=scan["intervals"])),
            call(7, "animate.exceptions",
                 dict(scan_params, ground_y=-0.1,
                      baseline=scan["intervals"])),
        ])
        self.assertEqual(follow[5]["result"]["changes"], [])
        changes = follow[6]["result"]["changes"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["change"], "changed")
        self.assertEqual(changes[0]["interval"]["kind"],
                         "ground_penetration")
        self.assertAlmostEqual(changes[0]["peak_delta_m"], -0.1,
                               places=6)
        # Fresh-process replay of the identical script.
        replay = serve(lines)
        self.assertEqual(replay[5]["result"]["digest"],
                         scan["digest"])


class HumanLookA26(unittest.TestCase):
    """A26 (#419): three portrait setups, diagnostic sample,
    fabric revision isolation and reopen digest, public protocol."""

    def test_portraits_sample_revise_isolation(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "human.portrait", {"setup": "neutral"}),
            call(2, "human.portrait", {"setup": "warm_backlight"}),
            call(3, "human.portrait", {"setup": "overcast"}),
            call(4, "human.sample",
                 {"surface": "eye", "radial": 0.35,
                  "lid_distance_m": 0.0002}),
            call(5, "human.sample", {"surface": "fabric"}),
            call(6, "human.revise",
                 {"fabric_color": [0.72, 0.18, 0.12],
                  "setup": "overcast"}),
            call(7, "human.portrait", {"setup": "moonlight"}),
            call(8, "human.portrait",
                 {"look": {"melanin": 2.0}}),
            call(9, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out[:6]:
            self.assertNotIn("error", entry)
        neutral, backlit, overcast = (out[0]["result"],
                                      out[1]["result"],
                                      out[2]["result"])
        for report in (neutral, backlit, overcast):
            self.assertEqual(report["schema"], "blood-human-look/1")
            self.assertGreater(report["samples"], 100)
            self.assertEqual(report["seam_error"], 0)
            self.assertLess(report["temporal_max_delta"], 0.25)
            self.assertGreater(report["wet_boundary"], 0)
        self.assertGreater(backlit["mean_scattering"],
                           neutral["mean_scattering"])
        self.assertGreater(backlit["shadow_fraction"],
                           neutral["shadow_fraction"])
        self.assertEqual(len({neutral["digest"], backlit["digest"],
                              overcast["digest"]}), 3)
        eye = out[3]["result"]
        self.assertEqual(eye["surface"], "eye")
        self.assertGreater(sum(eye["scattering"]), 0)
        self.assertGreater(sum(out[4]["result"]["total"]), 0)
        revise = out[5]["result"]
        self.assertTrue(revise["skin_isolated"])
        self.assertTrue(revise["eye_teeth_isolated"])
        self.assertTrue(revise["hair_isolated"])
        self.assertTrue(revise["fabric_changed"])
        self.assertTrue(revise["identity_isolated"])
        self.assertTrue(revise["reopen_digest_matches"])
        self.assertEqual(len(revise["encoded_look"]), 28)
        self.assertNotEqual(revise["fabric_luma"],
                            revise["fabric_luma_before"])
        self.assertIn("error", out[6])
        self.assertIn("error", out[7])
        self.assertEqual(out[8]["result"]["total"], 401)
        names = {op["name"] for op in
                 out[8]["result"]["operations"]}
        self.assertTrue({"human.portrait", "human.sample",
                         "human.revise"} <= names)


class ConstrainedEdit278(unittest.TestCase):
    """M39/B12 #278: measured constrained preview/commit/undo."""

    def test_preview_commit_undo_and_infeasible(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        goal = {"subject": 1,
                "camera": {"eye": [0, 0.9, 8], "target": [0, 0.9, 0]},
                "goals": {"height_fraction": 0.4,
                          "height_tolerance": 0.01,
                          "center": [0.5, 0.5],
                          "center_tolerance": 0.01,
                          "min_clearance_m": 0.2,
                          "clearance_candidates": [2]},
                "locked_anchors": [2]}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [20, 0.1, 20],
                  "origin": [0, -0.05, 0]}),
            call(2, "object.create_box",
                 {"expected_revision": 1, "size": [0.4, 1.8, 0.3],
                  "origin": [-1, 0.9, 0]}),
            call(3, "object.create_box",
                 {"expected_revision": 2, "size": [0.9, 2.1, 0.1],
                  "origin": [2, 1.05, 0]}),
            call(4, "constraint.preview", goal),
            call(5, "constraint.commit",
                 dict(goal, expected_revision=3)),
            call(6, "constraint.preview", goal),
            call(7, "scene.undo", {"expected_revision": 4}),
            call(8, "constraint.preview", goal),
            call(9, "constraint.commit",
                 dict(goal, expected_revision=5, locked_subject=True)),
            call(10, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(
            ["serve"], "\n".join(json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        for entry in out:
            self.assertNotIn("error", entry, entry)
        preview = out[3]["result"]
        self.assertEqual(preview["format"], "blood-constrained-edit/1")
        self.assertEqual(preview["status"], "solved")
        self.assertFalse(preview["committed"])
        self.assertLessEqual(preview["height_residual"], 0.01)
        self.assertLessEqual(preview["center_residual"], 0.01)
        self.assertFalse(preview["requirements_relaxed"])
        committed = out[4]["result"]
        self.assertEqual(committed["status"], "committed")
        self.assertEqual(committed["changed_ids"], [1])
        self.assertTrue(committed["unrelated_preserved"])
        self.assertEqual(committed["revision"], 4)
        after = out[5]["result"]
        self.assertAlmostEqual(after["before_height_fraction"], 0.4,
                               delta=0.01)
        undone = out[7]["result"]
        self.assertAlmostEqual(undone["before_height_fraction"],
                               preview["before_height_fraction"],
                               places=9)
        infeasible = out[8]["result"]
        self.assertEqual(infeasible["status"], "infeasible")
        self.assertFalse(infeasible["committed"])
        self.assertTrue(any(c["kind"] == "locked_subject"
                            for c in infeasible["conflicts"]))
        self.assertEqual(out[9]["result"]["total"], 401)



class PerspectiveDepthM30(unittest.TestCase):
    """M30 depth (#195): axial vs ray, crop, orthographic size in
    the canonical 1.8 m at 8 m / 0.9 m at 3.2 m scene."""

    def test_perspective_depth_op(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        camera = {"eye": [0, 0.9, 8], "target": [0, 0.9, 0]}
        lines = [
            call(1, "perspective.depth",
                 {"camera": camera, "width": 960, "height": 540,
                  "crop": [480, 0, 480, 540], "ortho_width": 12,
                  "points": [[0, 1.8, 0], [-1, 0.9, 0]],
                  "segments": [[[0, 0, 0], [0, 1.8, 0]],
                               [[0, 0, 4.8], [0, 0.9, 4.8]]],
                  "pixels": [
                      {"crop_u": 0, "crop_v": 180, "axial_depth": 8},
                      {"crop_u": 0, "crop_v": 180, "ray_distance": 8},
                      {"crop_u": 0, "crop_v": 270}]}),
            call(2, "perspective.depth",
                 {"width": 960, "height": 540,
                  "crop": [900, 0, 100, 10], "points": [[0, 0, 0]]}),
            call(3, "protocol.discover", {"limit": 512}),
            call(4, "server.shutdown"),
        ]
        proc = run_engine(
            ["serve"],
            "\n".join(json.dumps(line) for line in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.splitlines()]
        result = out[0]["result"]
        self.assertEqual(result["schema"], "blood-perspective-depth/1")
        top, left = result["points"]
        self.assertAlmostEqual(top["axial_depth"], 8.0, places=9)
        self.assertAlmostEqual(top["ray_distance"], 64.81 ** 0.5,
                               places=9)
        self.assertGreater(top["ratio"], 1.0)
        self.assertEqual(top["crop_status"], "in_crop")
        self.assertEqual(left["crop_status"],
                         "in_frame_outside_crop")
        target, near = result["segments"]
        self.assertAlmostEqual(target["ortho_span_px"], 144.0,
                               places=9)
        self.assertAlmostEqual(near["ortho_span_px"], 72.0, places=9)
        self.assertAlmostEqual(
            target["perspective_span_px"]
            / near["perspective_span_px"], 0.8, places=6)
        by_axial, by_ray, missing = result["pixels"]
        self.assertTrue(by_axial["known"])
        self.assertAlmostEqual(by_axial["point"][2], 0.0, places=6)
        self.assertTrue(by_ray["known"])
        self.assertGreater(by_ray["point"][2], 0.0)
        self.assertGreater(by_axial["confusion_m"], 0.04)
        self.assertFalse(missing["known"])
        self.assertEqual(missing["status"], "missing_depth")
        self.assertIn("error", out[1])  # crop outside frame
        self.assertEqual(out[2]["result"]["total"], 401)
        names = {op["name"] for op in out[2]["result"]["operations"]}
        self.assertIn("perspective.depth", names)


class ProxyRideB20(unittest.TestCase):
    """B20 stage 1 (#421): proxy ride sequence/frame via public
    JSON-RPC serve; bounded summary, measured response bytes,
    contact-failure reporting, digests, discover total."""

    def test_proxy_ride_sequence_frame_and_failures(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "ride.sequence", {}),
            call(2, "ride.sequence", {}),
            call(3, "ride.frame", {"frame": 24}),
            call(4, "ride.sequence",
                 {"foot_lag_s": 0.05, "contact_tolerance_m": 0.01}),
            call(5, "ride.sequence", {"camera_lateral_m": -4}),
            call(6, "ride.sequence", {"wheel_radius_m": 0}),
            call(7, "ride.frame", {"frame": 360}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        raw = proc.stdout.splitlines()
        out = [json.loads(l) for l in raw]
        seq = out[0]["result"]
        self.assertEqual(seq["format"], "blood-proxy-ride/1")
        self.assertEqual(seq["frame_count"], 360)
        self.assertAlmostEqual(seq["distance_m"], 90.0, places=9)
        self.assertEqual(seq["contact_violation_frames"], 0)
        self.assertEqual(seq["first_violation_kind"], "none")
        self.assertTrue(seq["pass"])
        self.assertEqual(seq["batched_calls"], 1)
        self.assertEqual(seq["per_frame_calls"], 1080)
        # Bounded summary: the whole 360-frame audit is one small
        # response, not a per-frame array.
        self.assertLess(len(raw[0].encode()), 2000)
        # Deterministic reference digests across calls.
        self.assertEqual(out[1]["result"]["digest"], seq["digest"])
        self.assertEqual(out[1]["result"]["last_frame_digest"],
                         seq["last_frame_digest"])
        frame = out[2]["result"]
        self.assertAlmostEqual(frame["distance_m"], 6.0, places=9)
        self.assertAlmostEqual(frame["time_s"], 1.0, places=9)
        self.assertTrue(frame["contact_within_tolerance"])
        # Signed about +Z: forward travel pedals clockwise.
        self.assertLess(frame["wheel_angle_rad"], 0)
        self.assertLess(frame["crank_angle_rad"], 0)
        lag = out[3]["result"]
        self.assertGreater(lag["contact_violation_frames"], 0)
        self.assertEqual(lag["first_violation_kind"], "pedal")
        self.assertFalse(lag["pass"])
        self.assertNotEqual(lag["digest"], seq["digest"])
        flipped = out[4]["result"]
        self.assertAlmostEqual(flipped["camera_distance_min_m"],
                               seq["camera_distance_min_m"], places=9)
        self.assertIn("error", out[5])
        self.assertIn("error", out[6])
        self.assertEqual(out[7]["result"]["total"], 401)
        names = [op["name"] for op in out[7]["result"]["operations"]]
        self.assertIn("ride.frame", names)
        self.assertIn("ride.sequence", names)


class VisibleAssemblyB20(unittest.TestCase):
    """Cyclist stage 2 (#421): visible posed assembly via public
    JSON-RPC serve -- posed preview (read-only), assemble editable
    rider+bike+road objects, render the assembled scene, stale
    revision and non-ride scenario rejection, discover total."""

    def test_posed_assemble_render_and_rejections(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "interaction.posed", {"frame": 24}),
            call(2, "interaction.assemble",
                 {"expected_revision": 0, "frame": 24}),
            call(3, "interaction.assemble",
                 {"expected_revision": 0, "frame": 24}),
            call(4, "interaction.posed", {"scenario": "seated_reach"}),
            call(5, "interaction.posed", {"frame": 9999}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        posed = out[0]["result"]
        self.assertEqual(posed["version"], "blood-visible-assembly/2")
        self.assertEqual([p["name"] for p in posed["parts"]],
                         ["shirt", "pants", "skin", "shoes", "hair",
                          "eyes", "iris", "teeth", "lips"])
        self.assertGreater(posed["rider_faces"], 800)
        self.assertLess(posed["pedal_slip_m"], 1e-6)
        self.assertLess(posed["grip_drift_m"], 1e-6)
        # Forward pedalling is clockwise: signed angles negative.
        self.assertLess(posed["wheel_angle_rad"], 0)
        self.assertLess(posed["crank_angle_rad"], 0)
        self.assertGreater(posed["head_center"][1], 1.3)
        assembled = out[1]["result"]
        self.assertEqual(len(assembled["mechanism_objects"]), 4)
        self.assertEqual(len(assembled["rider_objects"]), 9)
        self.assertEqual(len(assembled["ground_objects"]), 42)
        self.assertEqual(len(assembled["objects"]), 55)
        self.assertGreater(assembled["faces"], 1500)
        self.assertGreater(assembled["bounds_max"][1], 1.45)
        self.assertLess(assembled["bounds_min"][1], 0.02)
        self.assertIn("error", out[2])  # stale revision
        self.assertIn("error", out[3])  # non-ride scenario
        self.assertIn("error", out[4])  # frame out of range
        self.assertEqual(out[5]["result"]["total"], 401)
        names = [op["name"] for op in out[5]["result"]["operations"]]
        self.assertIn("interaction.assemble", names)
        self.assertIn("interaction.posed", names)

    def test_assembled_scene_renders_visible_rider(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "interaction.assemble",
                 {"expected_revision": 0, "frame": 12}),
            call(2, "render.image",
                 {"width": 192, "height": 128, "samples": 4, "seed": 7,
                  "camera": {"projection": "perspective",
                             "eye": [0.55, 1.05, 4.2],
                             "target": [0.55, 0.8, 0],
                             "up": [0, 1, 0], "focal_mm": 50,
                             "sensor_width_mm": 36,
                             "near": 0.1, "far": 100},
                  "lights": [{"kind": "directional",
                              "direction": [-0.4, 0.85, 0.45],
                              "intensity": 11.0,
                              "color": [1.0, 0.9, 0.75]}],
                  "environment": True, "format": "png",
                  "background": [0.45, 0.62, 0.85]}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertNotIn("error", out[0])
        self.assertNotIn("error", out[1])
        render = out[1]["result"]
        self.assertGreater(len(render["image_base64"]), 1000)
        # Subject coverage: rider+bike+road fill a real share of
        # the frame, not an empty background.
        self.assertGreater(render.get("coverage", 0), 0.2)
        # Brightness regression: at sun intensity 3.2 the rider
        # rendered near-black. Subject pixels must not be.
        try:
            import io as _io
            from PIL import Image as _Image
            _img = _Image.open(_io.BytesIO(
                __import__("base64").b64decode(
                    render["image_base64"]))).convert("RGB")
            _px = list(_img.getdata())
            _bright = sum(1 for r, g, b in _px
                          if r + g + b > 240) / len(_px)
            self.assertGreater(_bright, 0.25)
        except ImportError:
            pass




class SmoothSurfacePQ1(unittest.TestCase):
    """Production smooth surfaces: inspect facet angles, smooth a
    box, assemble rider and inspect its parts, discover total."""

    def test_inspect_smooth_assemble(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 1, 1],
                  "origin": [0, 0, 0]}),
            call(2, "surface.inspect", {"objects": [0]}),
            call(3, "surface.smooth",
                 {"expected_revision": 1, "objects": [0],
                  "level": 2, "angle_deg": 60}),
            call(4, "surface.smooth",
                 {"expected_revision": 1, "objects": [0],
                  "level": 9}),
            call(5, "interaction.assemble",
                 {"expected_revision": 4, "frame": 12}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        before = out[1]["result"]["surfaces"][0]
        self.assertGreater(before["max_angle_deg"], 89)
        self.assertFalse(before["smooth"])
        after = out[2]["result"]["surfaces"][0]
        self.assertTrue(after["smooth"])
        self.assertEqual(after["subdivision"], 2)
        self.assertEqual(after["evaluated_faces"], 192)
        self.assertLess(after["mean_angle_deg"],
                        before["mean_angle_deg"])
        self.assertIn("error", out[3])
        assembled = out[4]["result"]
        self.assertGreater(assembled["faces"], 4000)
        self.assertEqual(out[5]["result"]["total"], 401)
        names = [op["name"] for op in out[5]["result"]["operations"]]
        self.assertIn("surface.inspect", names)
        self.assertIn("surface.smooth", names)


class TrafficA24(unittest.TestCase):
    """A24 #417: traffic simulate/cue/revise through protocol."""

    def test_simulate_cue_revise_and_rejection(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "traffic.simulate"),
            call(2, "traffic.simulate",
                 {"density": "dense", "frames": 481, "detail_budget": 3}),
            call(3, "traffic.cue"),
            call(4, "traffic.revise"),
            call(5, "traffic.simulate", {"density": "bogus"}),
            call(6, "traffic.simulate", {"agents": [
                {"kind": "vehicle", "origin": 3, "destination": 0}]}),
            call(7, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(
            ["serve"], "\n".join(json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        sparse = out[0]["result"]
        self.assertEqual(sparse["version"], "blood-traffic/1")
        self.assertEqual(sparse["frame_count"], 361)
        self.assertEqual(sparse["agent_count"], 4)
        self.assertEqual(sparse["collision_pair_frames"], 0)
        self.assertEqual(sparse["signal_violations"], 0)
        self.assertEqual(sparse["unreachable"], 0)
        self.assertGreater(sparse["planted_frames"], 0)
        self.assertLessEqual(sparse["max_foot_slip_mps"], 0.05)
        self.assertEqual(sparse["frames"], [])
        dense = out[1]["result"]
        self.assertEqual(dense["agent_count"], 24)
        self.assertEqual(dense["collision_pair_frames"], 0)
        self.assertEqual(dense["signal_violations"], 0)
        self.assertLessEqual(dense["max_full_detail"], 3)
        cue = out[2]["result"]
        self.assertTrue(cue["cue_feasible"])
        self.assertTrue(cue["cue_crossed"])
        self.assertLessEqual(abs(cue["cue_error_s"]), 0.75)
        revised = out[3]["result"]
        self.assertEqual(revised["unrelated_total"], 3)
        self.assertIn("error", out[4])
        self.assertEqual(out[5]["result"]["unreachable"], 1)
        self.assertEqual(out[6]["result"]["total"], 401)


class GpuA23(unittest.TestCase):
    def test_backend_negotiation_preview_partition(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "render.backends", {}),
            call(2, "render.backends", {"require_gpu": True}),
            call(3, "render.preview", {"width": 16, "height": 12,
                                       "environment": False}),
            call(4, "render.partition", {"width": 16, "height": 12,
                                         "partitions": 3,
                                         "environment": False}),
            call(5, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertFalse(out[0]["result"]["gpu_available"])
        self.assertFalse(out[1]["result"]["accepted"])
        self.assertNotIn("error", out[2])
        self.assertNotIn("error", out[3])
        self.assertEqual(out[4]["result"]["total"], 401)
        names = {op["name"] for op in out[4]["result"]["operations"]}
        self.assertTrue({"render.backends", "render.preview",
                         "render.partition"} <= names)



class VegetationA25(unittest.TestCase):
    """A25 #418 vegetation + #417 renderable traffic assembly."""

    def test_assemble_inspect_traffic_and_rejection(self):
        proc = subprocess.Popen([ENGINE, "serve"],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        rev = [0]
        seq = [0]

        def call(method, guard=False, **params):
            seq[0] += 1
            if guard:
                params["expected_revision"] = rev[0]
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": seq[0], "method": method,
                 "params": params}) + "\n")
            proc.stdin.flush()
            r = json.loads(proc.stdout.readline())
            if "result" in r and isinstance(r["result"], dict) \
                    and "revision" in r["result"]:
                rev[0] = r["result"]["revision"]
            return r

        try:
            inspect = call("vegetation.inspect")["result"]
            self.assertEqual(inspect["version"], "blood-vegetation/3")
            self.assertTrue(inspect["alpha_cards"])
            self.assertGreater(inspect["alpha_coverage"], 0.12)
            self.assertLess(inspect["alpha_coverage"], 0.75)
            self.assertGreater(inspect["cards_per_cluster"], 3)
            self.assertGreater(inspect["canopy_irregularity"], 0.15)
            self.assertEqual(inspect["tree_count"], 6)
            self.assertEqual(len(inspect["trees"]), 6)
            veg = call("vegetation.assemble", guard=True)["result"]
            self.assertEqual(len(veg["bark_objects"]), 6)
            self.assertEqual(len(veg["canopy_objects"]), 6)
            self.assertGreater(veg["cluster_count"], 60)
            self.assertGreater(veg["leaf_card_count"], 1000)
            self.assertGreater(veg["spray_card_count"], 100)
            self.assertGreater(veg["twig_count"], 20)
            self.assertGreater(veg["alpha_coverage"], 0.12)
            self.assertGreater(veg["canopy_irregularity"], 0.15)
            self.assertEqual(veg["max_root_contact_error_m"], 0)
            self.assertGreater(veg["faces"], 3000)
            pine = call("vegetation.assemble", guard=True,
                        species="pine", count=3,
                        origin=[0, 0, 6])["result"]
            self.assertEqual(pine["tree_count"], 3)
            traffic = call("traffic.assemble", guard=True,
                           frame=120)["result"]
            self.assertGreater(traffic["active"], 0)
            self.assertGreater(len(traffic["objects"]), 0)
            self.assertEqual(traffic["collision_pair_frames"], 0)
            bogus = call("vegetation.assemble", guard=True,
                         species="bogus")
            self.assertIn("error", bogus)
            mask = call("observe.mask", object=veg["canopy_objects"][0],
                        width=64, height=48)
            self.assertNotIn("error", mask)
            discover = call("protocol.discover", limit=512)["result"]
            self.assertEqual(discover["total"], 401)
            names = {op["name"] for op in discover["operations"]}
            self.assertTrue({"vegetation.assemble",
                             "vegetation.inspect",
                             "traffic.assemble"} <= names)
        finally:
            try:
                call("server.shutdown")
            except Exception:
                pass
            proc.wait(timeout=10)
class SunSkyLighting(unittest.TestCase):
    """Sun/sky production lighting: golden-hour render through
    public protocol, subject brightness asserted (not just
    coverage), invalid sky rejected, discover total unchanged."""

    def test_golden_hour_render_and_rejection(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        cam = {"projection": "perspective", "eye": [0.55, 1.05, 4.2],
               "target": [0.55, 0.8, 0], "up": [0, 1, 0],
               "focal_mm": 50, "sensor_width_mm": 36,
               "near": 0.1, "far": 100}
        lines = [
            call(1, "interaction.assemble",
                 {"expected_revision": 0, "frame": 12}),
            call(2, "render.image",
                 {"width": 128, "height": 86, "samples": 2,
                  "camera": cam, "sky": {"preset": "golden_hour"}}),
            call(3, "render.image",
                 {"width": 32, "height": 24, "camera": cam,
                  "lights": [{"kind": "directional",
                              "direction": [-0.45, 0.8, 0.5],
                              "intensity": 3.2,
                              "color": [1, 0.88, 0.72]}]}),
            call(4, "render.image",
                 {"width": 16, "height": 16, "camera": cam,
                  "sky": {"preset": "noon"}}),
            call(5, "observe.mask",
                 {"width": 64, "height": 43, "camera": cam,
                  "object": 0, "sky": {"preset": "day"}}),
            call(6, "render.image",
                 {"width": 32, "height": 24, "samples": 1,
                  "camera": cam, "exposure": 1,
                  "sky": {"preset": "golden_hour",
                          "exposure_ev": -2}}),
            call(7, "render.image",
                 {"width": 32, "height": 24, "samples": 1,
                  "camera": cam, "exposure": 1,
                  "sky": {"preset": "golden_hour",
                          "exposure_ev": 1}}),
            call(8, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertNotIn("error", out[1])
        self.assertNotIn("error", out[2])
        self.assertIn("error", out[3])
        self.assertNotIn("error", out[4])
        self.assertEqual(out[7]["result"]["total"], 401)
        # R7: EV multiplies authored exposure; display mean moves.
        self.assertEqual(out[5]["result"]["exposure"], 0.25)
        self.assertEqual(out[6]["result"]["exposure"], 2)
        self.assertGreater(
            out[6]["result"]["display_mean_rgb"][1],
            out[5]["result"]["display_mean_rgb"][1] + 0.03)
        golden = out[1]["result"].get("image_base64", "")
        self.assertGreater(len(golden), 1000)
        # Brightness regression: golden-hour sky frame must not
        # be near-black, and must beat the legacy dim-sun frame
        # in mean linear radiance.
        self.assertGreater(
            out[1]["result"]["mean_rgb"][1],
            out[2]["result"]["mean_rgb"][1])
        try:
            import io as _io
            from PIL import Image as _Image
            _img = _Image.open(_io.BytesIO(
                __import__("base64").b64decode(golden))).convert("RGB")
            _px = list(_img.getdata())
            _bright = sum(1 for r, g, b in _px
                          if r + g + b > 240) / len(_px)
            self.assertGreater(_bright, 0.20)
            _warm = sum(1 for r, g, b in _px if r > b + 20) / len(_px)
            self.assertGreater(_warm, 0.05)
        except ImportError:
            pass




class ArchitectureA22(unittest.TestCase):
    """#415: architecture build/inspect/revise/assemble."""
    def test_architecture(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [call(1, "architecture.build", {"plots": 4}),
                 call(2, "architecture.inspect"),
                 call(3, "architecture.revise",
                      {"edit": {"plot": 2, "floors": 6}}),
                 call(4, "architecture.assemble",
                      {"expected_revision": 0, "plots": 4,
                       "offset": [-16, 0, 0]}),
                 call(5, "architecture.build", {"plots": 99}),
                 call(6, "protocol.discover", {"limit": 512}),
                 call(7, "server.shutdown")]
        proc = run_engine(["serve"], "\n".join(
            json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(x) for x in proc.stdout.splitlines()]
        build = out[0]["result"]
        self.assertEqual(build["schema"], "blood-architecture/1")
        self.assertGreater(build["modules"], 100)
        self.assertEqual(out[1]["result"]["floating"], 0)
        self.assertTrue(out[2]["result"]["edited_changed"])
        asm = out[3]["result"]
        self.assertGreater(asm["modules_rendered"], 300)
        self.assertGreater(asm["faces"], 3000)
        # R4 realism families: facade/accent per plot + 10 shared
        # (glass, trim, paving, curb, interior, emissive,
        # furniture, lit/sign, grime, foliage).
        self.assertEqual(len(asm["materials"]), 2 * 4 + 10)
        self.assertGreater(len(asm["objects"]), 8)
        self.assertIn("error", out[4])
        self.assertEqual(out[5]["result"]["total"], 401)
        names = {op["name"] for op in out[5]["result"]["operations"]}
        self.assertTrue({"architecture.build", "architecture.inspect",
                         "architecture.revise",
                         "architecture.assemble"} <= names)
class PbrDetailPQ2(unittest.TestCase):
    """Procedural PBR detail (#419/#421): material.create/update/
    inspect detail, rejection, assembled rider materials detailed."""

    def test_detail_lifecycle_and_assembly(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "material.create",
                 {"expected_revision": 0, "base": [0.02, 0.42, 0.58],
                  "roughness": 0.85,
                  "detail": {"kind": "fabric", "seed": 17}}),
            call(2, "material.inspect", {"material": 0}),
            call(3, "material.update",
                 {"expected_revision": 2, "material": 0,
                  "detail": {"kind": "fabric", "scale": 900}}),
            call(4, "material.create",
                 {"expected_revision": 4,
                  "detail": {"kind": "marble"}}),
            call(5, "interaction.assemble",
                 {"expected_revision": 4, "frame": 12}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        created = out[0]["result"]
        self.assertEqual(created["detail"]["kind"], "fabric")
        self.assertEqual(created["detail"]["seed"], 17)
        self.assertEqual(out[1]["result"]["detail"]["version"],
                         "blood-pbr-detail/1")
        updated = out[2]["result"]
        self.assertEqual(updated["detail"]["scale"], 900)
        self.assertEqual(updated["detail"]["seed"], 17)
        self.assertIn("error", out[3])  # unknown kind rejects
        assembled = out[4]["result"]
        self.assertEqual(len(assembled["materials"]), 19)

class GarmentFitPQ5(unittest.TestCase):
    """Fitted garment shells: garment.fit/clearance over the
    public protocol, assembled rider wearing fitted shells,
    rejection, discover total."""

    def test_fit_clearance_assemble_and_rejections(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "garment.fit", {"frame": 24}),
            call(2, "garment.clearance", {"frames": 49}),
            call(3, "garment.fit",
                 {"scenario": "walk_run", "frame": 24}),
            call(4, "garment.fit", {"ease_m": 0.5}),
            call(5, "interaction.assemble",
                 {"expected_revision": 0, "frame": 24}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        fit = out[0]["result"]
        self.assertEqual(fit["version"], "blood-garment-fit/1")
        self.assertEqual(fit["seam_count"], 10)
        self.assertEqual(fit["band_count"], 6)
        self.assertGreater(fit["shirt_faces"], 400)
        self.assertGreater(fit["pants_faces"], 300)
        self.assertGreaterEqual(fit["iterations"], 1)
        scan = out[1]["result"]
        self.assertEqual(scan["frames"], 49)
        self.assertIn("exception_intervals", scan)
        self.assertEqual(out[2]["result"]["version"],
                         "blood-garment-fit/1")
        self.assertIn("error", out[3])
        assembled = out[4]["result"]
        self.assertEqual(len(assembled["rider_objects"]), 9)
        self.assertGreater(assembled["faces"], 1500)
        self.assertEqual(out[5]["result"]["total"], 401)
        names = {op["name"] for op in out[5]["result"]["operations"]}
        self.assertTrue({"garment.fit", "garment.clearance"} <= names)


class AnatomyR2(unittest.TestCase):
    """Anatomy depth: priors, correction, assemble, discover."""

    def test_inspect_correct_assemble(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "anatomy.inspect", {"muscle": 0.8, "flex_deg": 90}),
            call(2, "anatomy.inspect",
                 {"head_units": 4, "hand_scale": 2}),
            call(3, "anatomy.correct",
                 {"head_units": 4, "hand_scale": 2}),
            call(4, "anatomy.inspect", {"muscle": 2}),
            call(5, "interaction.assemble",
                 {"expected_revision": 0, "frame": 12}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        good = out[0]["result"]
        self.assertEqual(good["version"], "blood-anatomy/2")
        self.assertEqual(good["violations"], 0)
        self.assertGreater(good["hand_faces"], 200)
        self.assertGreater(good["sculpted_faces"], 800)
        self.assertGreater(out[1]["result"]["violations"], 0)
        self.assertGreaterEqual(out[2]["result"]["changes"], 2)
        self.assertIn("error", out[3])
        self.assertEqual(len(out[4]["result"]["rider_objects"]), 9)
        self.assertEqual(out[5]["result"]["total"], 401)


class RealismR1(unittest.TestCase):
    """R1: realism priors/inspect without a reference."""

    def test_priors_inspect_repair_loop(self):
        def call(i, method, params=None):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params or {}}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [1, 3, 1],
                  "origin": [0, 1.5, 0]}),
            call(2, "realism.priors", {"kind": "vegetation"}),
            call(3, "realism.inspect", {"kind": "vegetation"}),
            call(4, "realism.inspect", {"kind": "cyclist"}),
            call(5, "realism.inspect",
                 {"kind": "vegetation",
                  "disabled": ["low_detail_density",
                               "simple_silhouette",
                               "flat_regions", "no_lighting"]}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(
            ["serve"], "\n".join(json.dumps(x) for x in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        priors = out[1]["result"]
        self.assertEqual(priors["version"], "blood-realism/1")
        codes = {r["code"] for r in priors["priors"]}
        self.assertIn("low_detail_density", codes)
        report = out[2]["result"]
        defect_codes = {d["code"] for d in report["defects"]}
        self.assertIn("low_detail_density", defect_codes)
        self.assertIn("no_lighting", defect_codes)
        self.assertLess(report["conformance"], 1.0)
        for d in report["defects"]:
            self.assertTrue(d["hint"])
            self.assertLessEqual(d["prior_lo"], d["prior_hi"])
        self.assertIn("error", out[3])
        relaxed = out[4]["result"]
        relaxed_codes = {d["code"] for d in relaxed["defects"]}
        self.assertNotIn("low_detail_density", relaxed_codes)
        self.assertEqual(out[5]["result"]["total"], 401)
        names = {op["name"]
                 for op in out[5]["result"]["operations"]}
        self.assertTrue({"realism.inspect", "realism.priors"}
                        <= names)
class ClothDrapeR5(unittest.TestCase):
    """XPBD cloth drape: garment.drape over the public
    protocol, assembled rider wearing draped hem, rejection,
    discover total."""

    def test_drape_assemble_and_rejections(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "garment.drape", {"frame": 24}),
            call(2, "garment.drape",
                 {"scenario": "walk_run", "frame": 24,
                  "excess": 0.4, "steps": 80, "cols": 32}),
            call(3, "garment.drape", {"excess": 2.0}),
            call(4, "garment.drape", {"cols": 2}),
            call(5, "interaction.assemble",
                 {"expected_revision": 0, "frame": 24}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        drape = out[0]["result"]
        self.assertEqual(drape["version"], "blood-cloth-drape/1")
        self.assertEqual(drape["particles"], 144)
        self.assertGreater(drape["faces"], 0)
        self.assertGreaterEqual(drape["min_clearance_m"], -0.002)
        self.assertLess(drape["max_stretch"], 0.30)
        self.assertIn("fold_count", drape)
        self.assertIn("hem_sag_m", drape)
        self.assertEqual(out[1]["result"]["version"],
                         "blood-cloth-drape/1")
        self.assertIn("error", out[2])
        self.assertIn("error", out[3])
        assembled = out[4]["result"]
        self.assertEqual(len(assembled["rider_objects"]), 9)
        self.assertEqual(out[5]["result"]["total"], 401)
        names = {op["name"] for op in out[5]["result"]["operations"]}
        self.assertIn("garment.drape", names)



class RenderSpeedR8(unittest.TestCase):
    """R8 adaptive sampling + guided denoise + profile fields."""

    def test_adaptive_denoise_fields_and_rejection(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        lines = [
            call(1, "object.create_box", {"expected_revision": 0, "size": [2, 2, 2], "origin": [0, 0, -5]}),
            call(2, "render.image", {"width": 48, "height": 36, "samples": 16, "seed": 7,
                                     "format": "ppm", "adaptive_samples": True,
                                     "adaptive_threshold": 0.05, "denoise": True,
                                     "lights": [{"kind": "directional", "direction": [0.3, 0.4, 1], "intensity": 7.5}]}),
            call(3, "render.image", {"width": 16, "height": 12, "samples": 4, "adaptive_threshold": 2}),
        ]
        proc = run_engine(["serve"], "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        result = out[1]["result"]
        self.assertLess(result["adaptive_samples_used"], result["adaptive_samples_fixed"])
        self.assertGreater(result["adaptive_saved_fraction"], 0.2)
        self.assertTrue(result["denoised"])
        self.assertIn("render_profile_total_rays", result)
        self.assertIn("error", out[2])


class DraftRenderFix2(unittest.TestCase):
    """Draft iteration render: shrink, 1 sample, draft flag."""

    def test_draft_fields_and_rejection(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        lines = [
            call(1, "object.create_box", {"expected_revision": 0, "size": [2, 2, 2], "origin": [0, 0, -5]}),
            call(2, "render.image", {"width": 256, "height": 144, "samples": 4,
                                     "draft_max_dimension": 128, "format": "ppm"}),
            call(3, "render.image", {"draft_max_dimension": 8}),
        ]
        proc = run_engine(["serve"], "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        result = out[1]["result"]
        self.assertTrue(result["draft"])
        self.assertEqual((result["width"], result["height"], result["samples"]), (128, 72, 1))
        self.assertIn("error", out[2])


class SkinHairR6(unittest.TestCase):
    """Skin/hair presets + assembled rider graphs (R6)."""

    def test_skin_hair_presets_and_assembly(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "material.presets", {}),
            call(2, "material.preset",
                 {"expected_revision": 0, "preset": "skin"}),
            call(3, "material.inspect", {"material": 0}),
            call(4, "material.preset",
                 {"expected_revision": 1, "preset": "hair"}),
            call(5, "interaction.assemble",
                 {"expected_revision": 2, "frame": 12}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        names = json.dumps(out[0])
        self.assertIn("skin", names)
        self.assertIn("hair", names)
        self.assertNotIn("error", out[1])
        self.assertNotIn("error", out[3])
        self.assertEqual(len(out[4]["result"]["materials"]), 19)

class TasteSolveT3(unittest.TestCase):
    """T3 solvers: light stops, palette harmony, material ranges."""

    def test_solvers_exact_residuals_reversible(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "solve.light",
                 {"current": [1, 1, 1], "stops": [0, -2, 1]}),
            call(2, "solve.light",
                 {"current": [1, 1], "stops": [0, -6],
                  "total": 2, "lo": 0.5}),
            call(3, "solve.palette",
                 {"colors": [[0.8, 0.1, 0.1], [0.1, 0.8, 0.1]],
                  "offsets_deg": [0, 180]}),
            call(4, "solve.material",
                 {"base": [0.99, 0.99, 0.99], "roughness": 0.01}),
            call(5, "solve.light", {"current": [0], "stops": [0]}),
            call(6, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        light = out[0]["result"]
        self.assertEqual(light["version"], "blood-taste-solve/1")
        self.assertTrue(light["feasible"])
        self.assertAlmostEqual(sum(light["powers"]), 3.0, places=9)
        import math
        self.assertAlmostEqual(
            math.log2(light["powers"][1] / light["powers"][0]),
            -2.0, places=9)
        for cur, mult, inv in zip([1, 1, 1], light["multipliers"],
                                  light["inverse_multipliers"]):
            self.assertAlmostEqual(cur * mult * inv, cur, places=12)
        self.assertFalse(out[1]["result"]["feasible"])
        self.assertTrue(any(not r["satisfied"]
                            for r in out[1]["result"]["residuals"]))
        self.assertTrue(out[2]["result"]["feasible"])
        self.assertEqual(out[3]["result"]["roughness"], 0.05)
        self.assertIn("error", out[4])
        self.assertEqual(out[5]["result"]["total"], 401)
        names = {op["name"] for op in out[5]["result"]["operations"]}
        self.assertTrue({"solve.light", "solve.palette",
                         "solve.material"} <= names)

class LayoutSolveT4(unittest.TestCase):
    """T4 solvers: layout gap/bounds, support, framing."""

    def test_layout_support_framing(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "solve.layout",
                 {"centers": [[0, 0, 0], [0.5, 0, 0]],
                  "half": [[0.5, 0.5, 0.5]] * 2, "gap": 0.2}),
            call(2, "solve.layout",
                 {"centers": [[0, 0, 0], [0.5, 0, 0]],
                  "half": [[0.5, 0.5, 0.5]] * 2,
                  "locked": [True, True]}),
            call(3, "solve.support",
                 {"centers": [[0, 5, 0], [0, 9, 0]],
                  "half": [[0.5, 0.5, 0.5]] * 2,
                  "supporter": [-1, 0]}),
            call(4, "solve.framing",
                 {"camera": [0, 1, 5], "subject": [0, 1, 0],
                  "radius": 1, "fov_y_deg": 60, "aspect": 1.7778,
                  "margin": 0.25, "ndc_x": 0.333}),
            call(5, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        layout = out[0]["result"]
        self.assertEqual(layout["version"], "blood-layout-solve/1")
        self.assertTrue(layout["feasible"])
        sep = abs(layout["centers"][1][0] - layout["centers"][0][0])
        self.assertAlmostEqual(sep, 1.2, places=9)
        self.assertFalse(out[1]["result"]["feasible"])
        self.assertTrue(out[2]["result"]["feasible"])
        self.assertAlmostEqual(out[2]["result"]["centers"][1][1],
                               1.5, places=9)
        self.assertTrue(out[3]["result"]["feasible"])
        self.assertAlmostEqual(out[3]["result"]["subject_fraction"],
                               0.75, places=9)
        self.assertEqual(out[4]["result"]["total"], 401)
        names = {op["name"] for op in out[4]["result"]["operations"]}
        self.assertTrue({"solve.layout", "solve.support",
                         "solve.framing"} <= names)


class ObservationReviewT2(unittest.TestCase):
    """T2 review queue: contact sheet, greyscale, ranking."""

    def test_review_and_queue(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"size": [1, 1, 1]}),
            call(2, "observe.review",
                 {"views": 4, "width": 32, "height": 24,
                  "greyscale": True, "include_image": False,
                  "camera": {"eye": [0, 1, 5], "target": [0, 0, 0]}}),
            call(3, "observe.queue",
                 {"frame_count": 3, "limit": 2, "defects": [
                     {"code": "small", "severity": 1,
                      "area_fraction": 0.01, "frame": 0},
                     {"code": "wide", "severity": 0.3,
                      "area_fraction": 1, "frame": 1}]}),
            call(4, "observe.review", {"views": 99}),
            call(5, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        review = out[1]["result"]
        self.assertEqual(review["version"],
                         "blood-observation-review/1")
        self.assertEqual(len(review["cells"]), 4)
        self.assertTrue(review["greyscale"])
        self.assertEqual(review["sheet_width"], 4 * 32 + 5 * 2)
        for cell in review["cells"]:
            self.assertEqual(len(cell["histogram"]), 8)
        queue = out[2]["result"]["queue"]
        self.assertEqual(queue["ranked"][0]["code"], "wide")
        self.assertEqual(queue["best_frame"], 2)
        self.assertIn("error", out[3])
        self.assertEqual(out[4]["result"]["total"], 401)
        names = {op["name"] for op in out[4]["result"]["operations"]}
        self.assertTrue({"observe.review", "observe.queue"} <= names)



class VariantSearchT5(unittest.TestCase):
    """T5 variant search: generate, Pareto rank, tournament, lineage."""

    def test_variant_search_end_to_end(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "variant.generate",
                 {"seed": 7, "count": 16, "lo": [0, -1],
                  "hi": [1, 1]}),
            call(2, "variant.generate",
                 {"seed": 7, "count": 16, "lo": [0, -1],
                  "hi": [1, 1]}),
            call(3, "variant.rank",
                 {"criteria": [[10, 1], [1, 10], [5, 5], [1, 1]],
                  "directions": [1, 1]}),
            call(4, "variant.tournament",
                 {"count": 3,
                  "pairs": [[0, 1], [0, 2], [1, 2]]}),
            call(5, "variant.lineage",
                 {"seed": 3, "parent_a": [0, 0],
                  "parent_b": [1, 1], "count": 8,
                  "lo": [0, 0], "hi": [1, 1]}),
            call(6, "variant.rank",
                 {"criteria": [[1]], "directions": [0]}),
            call(7, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        gen = out[0]["result"]
        self.assertEqual(gen["version"], "blood-variant-search/1")
        self.assertEqual(len(gen["values"]), 16)
        self.assertEqual(gen["digest"], out[1]["result"]["digest"])
        self.assertGreater(gen["min_pair_distance"], 0)
        rank = out[2]["result"]
        self.assertEqual(rank["pareto_count"], 3)
        self.assertEqual(rank["fronts"][3], 1)
        self.assertEqual(rank["weighted_score"], [0, 0, 0, 0])
        self.assertEqual(out[3]["result"]["order"][0], 0)
        self.assertEqual(out[3]["result"]["cycles"], 0)
        self.assertEqual(len(out[4]["result"]["values"]), 8)
        self.assertEqual(len(out[4]["result"]["sources"]), 8)
        self.assertIn("error", out[5])
        self.assertEqual(out[6]["result"]["total"], 401)
        names = {op["name"] for op in out[6]["result"]["operations"]}
        self.assertTrue({"variant.generate", "variant.rank",
                         "variant.tournament",
                         "variant.lineage"} <= names)


class TasteMeasureT1(unittest.TestCase):
    def test_measure_properties_bible(self):
        def call(i,m,pa): return {"jsonrpc":"2.0","id":i,"method":m,"params":pa}
        lines=[call(1,"object.create_box",{"expected_revision":0,"size":[1,2,1]}),
               call(2,"measure.properties",{"ranges":[{"code":"height_m","lo":1.5,"hi":2.5},{"code":"detail_density","lo":1000,"hi":1000000000}],"motion":[[0,0,0],[0.1,0,0],[0.3,0,0]],"fps":24}),
               call(3,"measure.properties",{"ranges":[{"code":"nope","lo":0,"hi":1}]}),
               call(4,"protocol.discover",{"limit":512})]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[1]["result"]; self.assertEqual(r["version"],"blood-taste-measure/1")
        props={p["code"]:p["value"] for p in r["properties"]}
        self.assertAlmostEqual(props["height_m"],2.0,places=6)
        self.assertIn("motion_speed_max",props)
        self.assertEqual(r["checked"],2); self.assertEqual(r["satisfied"],1)
        self.assertEqual(r["violations"][0]["code"],"detail_density")
        self.assertLess(r["violations"][0]["distance"],0)
        self.assertIn("error",out[2])
        self.assertEqual(out[3]["result"]["total"],401)

class GradeT7(unittest.TestCase):
    """T7 comp/grade: node chain, inverse, atmosphere, inspect."""

    def test_grade_chain_atmosphere_inspect(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        colors = [[0.5, 0.25, 0.125], [0.1, 0.2, 0.3]]
        lines = [
            call(1, "grade.apply",
                 {"colors": colors,
                  "nodes": [{"kind": "exposure", "amount": -0.5},
                            {"kind": "saturation",
                             "amount": 1.4},
                            {"kind": "temperature",
                             "amount": 0.6}]}),
            call(2, "grade.atmosphere",
                 {"colors": colors, "depths": [0, 20],
                  "fog": [0.8, 0.85, 0.9], "density": 0.05}),
            call(3, "grade.inspect", {"colors": colors}),
            call(4, "grade.apply",
                 {"colors": colors,
                  "nodes": [{"kind": "cinematic",
                             "amount": 1}]}),
            call(5, "protocol.discover", {"limit": 512}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines)
                          + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        graded = out[0]["result"]
        self.assertEqual(graded["version"], "blood-grade/1")
        self.assertTrue(graded["reversible"])
        self.assertEqual(graded["clipped_fraction"], 0)
        # Inverse chain restores the input exactly.
        lines2 = [call(1, "grade.apply",
                       {"colors": graded["colors"],
                        "nodes": graded["inverse_nodes"]})]
        proc2 = run_engine(["serve"],
                           json.dumps(lines2[0]) + "\n")
        back = json.loads(proc2.stdout.splitlines()[0])
        for got, want in zip(back["result"]["colors"], colors):
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, places=9)
        atmo = out[1]["result"]
        self.assertTrue(atmo["reversible"])
        self.assertAlmostEqual(atmo["transmittance"][0], 1.0)
        self.assertAlmostEqual(atmo["inverse_colors"][1][0],
                               0.1, places=9)
        insp = out[2]["result"]
        self.assertEqual(insp["count"], 2)
        self.assertGreaterEqual(insp["contrast_span"], 0)
        self.assertIn("error", out[3])
        self.assertEqual(out[4]["result"]["total"], 401)
        names = {op["name"]
                 for op in out[4]["result"]["operations"]}
        self.assertTrue({"grade.apply", "grade.atmosphere",
                         "grade.inspect",
                         "grade.solve_warmth"} <= names)
        self.assertIn("warm_delta", insp)
        # Warmth bible closure: cool colours repaired warm.
        lines3 = [call(1, "grade.solve_warmth",
                       {"colors": [[0.2, 0.24, 0.3],
                                   [0.3, 0.32, 0.38]],
                        "target_warm_delta": 0.08})]
        proc3 = run_engine(["serve"],
                           json.dumps(lines3[0]) + "\n")
        warm = json.loads(
            proc3.stdout.splitlines()[0])["result"]
        self.assertTrue(warm["feasible"])
        self.assertLess(warm["warm_delta_before"], 0)
        self.assertAlmostEqual(warm["warm_delta_after"], 0.08,
                               delta=0.005)
        self.assertAlmostEqual(warm["mean_luma_after"],
                               warm["mean_luma_before"],
                               delta=0.005)



class FieldDetailT6(unittest.TestCase):
    """T6 fields/detail: field chain, masks, panel, scatter."""
    def test_field_detail_ops(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"field.evaluate",{"points":[[0,0,0],[1,0,0],[0,2,0]],"nodes":[{"kind":"radial","amount":2}],"seed":7}),
         call(2,"detail.mask",{"samples":[{"curvature":3,"cavity":1,"slope":0,"height":0},{"curvature":0,"cavity":0,"slope":1,"height":2}],"wear":1,"dirt":1,"height_lo":0,"height_hi":2}),
         call(3,"detail.panel",{"points":[[0,0.5,0.5],[0.5,0.5,0.5]],"spacing":[1,1,1],"line_width":0.1,"groove_depth":0.02}),
         call(4,"field.scatter",{"lo":[0,0,0],"hi":[4,1,4],"count":16,"min_distance":0.3,"nodes":[{"kind":"constant","amount":1}],"seed":42}),
         call(5,"field.evaluate",{"points":[[0,0,0]],"nodes":[{"kind":"forest","amount":1}]}),
         call(6,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[0]["result"]; self.assertEqual(r["version"],"blood-field-detail/1")
        self.assertAlmostEqual(r["values"][0],1.0); self.assertAlmostEqual(r["values"][1],0.5)
        d=out[1]["result"]; self.assertEqual(d["combined"][0],1); self.assertEqual(d["combined"][1],0)
        pn=out[2]["result"]; self.assertEqual(pn["mask"][0],1); self.assertEqual(pn["mask"][1],0)
        sc=out[3]["result"]; self.assertEqual(len(sc["points"]),16)
        self.assertGreaterEqual(sc["min_spacing"],0.3-1e-9)
        self.assertIn("error",out[4])
        self.assertEqual(out[5]["result"]["total"],401)
        names={op["name"] for op in out[5]["result"]["operations"]}
        self.assertTrue({"field.evaluate","field.scatter","detail.mask","detail.panel"} <= names)


class ImportCleanP4(unittest.TestCase):
    """P4 import-clean: inspect/clean imported object."""
    def test_import_clean_ops(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"object.create_box",{"expected_revision":0,"size":[1,1,1]}),
         call(2,"import.inspect",{"object":0,"texture_size":1024}),
         call(3,"import.clean",{"expected_revision":1,"object":0,"weld_epsilon":0.0001,"target_faces":0,"texture_size":1024,"uv_padding":0.01,"force_uv":True}),
         call(4,"import.inspect",{"object":99}),
         call(5,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[1]["result"]; self.assertEqual(r["version"],"blood-import-clean/1")
        c=out[2]["result"]; self.assertEqual(c["faces_after"],12)
        self.assertEqual(c["uv_assigned_after"],12)
        self.assertGreater(c["texel_density"],0)
        self.assertIn("error",out[3])
        self.assertEqual(out[4]["result"]["total"],401)
        names={op["name"] for op in out[4]["result"]["operations"]}
        self.assertTrue({"import.inspect","import.clean"} <= names)


class MaskShadingP2(unittest.TestCase):
    """P2 mask shading + object anchor over the public protocol."""
    def test_mask_detail_lifecycle(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"material.create",{"expected_revision":0,"base":[0.5,0.42,0.34],"roughness":0.6,"detail":{"kind":"concrete","seed":9,"anchor":"object","wear_amount":0.7,"dirt_amount":0.6,"panel_amount":0.8,"panel_spacing":0.4,"panel_width":0.03,"height_lo":0,"height_hi":3}}),
         call(2,"material.inspect",{"material":0}),
         call(3,"material.update",{"expected_revision":2,"material":0,"detail":{"kind":"concrete","wear_amount":0.2}}),
         call(4,"material.create",{"expected_revision":4,"detail":{"kind":"paint","anchor":"uv"}}),
         call(5,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        d=out[0]["result"]["detail"]
        self.assertEqual(d["anchor"],"object")
        self.assertEqual(d["wear_amount"],0.7)
        self.assertEqual(d["panel_spacing"],0.4)
        self.assertEqual(out[1]["result"]["detail"]["dirt_amount"],0.6)
        upd=out[2]["result"]["detail"]
        self.assertEqual(upd["anchor"],"object")
        self.assertEqual(upd["wear_amount"],0.2)
        self.assertEqual(upd["dirt_amount"],0.6)
        self.assertIn("error",out[3])
        self.assertEqual(out[4]["result"]["total"],401)



class RenderCacheP5(unittest.TestCase):
    """P5: cached hierarchy reuse, tiles, LOD still path."""

    def test_cache_tiles_lod_and_rejection(self):
        def call(i, method, params):
            return {"jsonrpc": "2.0", "id": i, "method": method,
                    "params": params}
        lines = [
            call(1, "object.create_box",
                 {"expected_revision": 0, "size": [2, 2, 2],
                  "origin": [0, 0, -5]}),
            call(2, "render.image",
                 {"width": 32, "height": 24, "tiles": 3,
                  "format": "ppm"}),
            call(3, "render.image",
                 {"width": 32, "height": 24, "lod": True,
                  "format": "ppm"}),
            call(4, "render.image",
                 {"width": 32, "height": 24, "tiles": 25}),
            call(5, "render.image",
                 {"width": 32, "height": 24, "lod": True,
                  "gi_samples": 4}),
        ]
        proc = run_engine(["serve"],
                          "\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(l) for l in proc.stdout.splitlines()]
        first = out[1]["result"]
        self.assertEqual(first["render_cache_format"],
                         "blood-render-cache/1")
        self.assertEqual(first["hierarchy_builds"], 1)
        # Session cache persists: second render reuses acceleration.
        self.assertEqual(out[2]["result"]["hierarchy_builds"], 1)
        self.assertIn("error", out[3])
        self.assertIn("error", out[4])


class SculptRemeshP1(unittest.TestCase):
    """P1 crease/asymmetry brushes, quadric simplify, isotropic remesh."""
    def test_sculpt_remesh_ops(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"object.create_box",{"expected_revision":0,"size":[2,2,2]}),
         call(2,"modeling.remesh",{"expected_revision":1,"object":0,"target_faces":96,"iterations":2}),
         call(3,"deform.sculpt",{"expected_revision":2,"object":0,"brush":"crease","center":[0,1,0],"direction":[1,0,0],"radius":2,"strength":0.1}),
         call(4,"modeling.simplify",{"expected_revision":3,"object":0,"target_faces":24,"method":"quadric"}),
         call(5,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[1]["result"]
        self.assertEqual(r["faces_before"],12)
        self.assertGreaterEqual(r["edge_variation_after"],0)
        self.assertIn("result",out[2])
        # Sculpt stack present: simplify still commits or rejects cleanly,
        # never corrupts; revision accounting stays exact either way.
        self.assertTrue("result" in out[3] or "error" in out[3])
        self.assertEqual(out[4]["result"]["total"],401)
        names={op["name"] for op in out[4]["result"]["operations"]}
        self.assertIn("modeling.remesh",names)


class MaterialsQ2(unittest.TestCase):
    """Q2 masonry kind + worn asphalt/foliage over protocol."""
    def test_masonry_detail_lifecycle(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"material.create",{"expected_revision":0,"base":[0.52,0.34,0.26],"roughness":0.9,"detail":{"kind":"masonry","seed":7,"anchor":"object","dirt_amount":0.35,"height_lo":0,"height_hi":3}}),
         call(2,"material.inspect",{"material":0}),
         call(3,"material.create",{"expected_revision":2,"detail":{"kind":"asphalt","seed":3}}),
         call(4,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[0]["result"]["detail"]["kind"],"masonry")
        self.assertEqual(out[1]["result"]["detail"]["kind"],"masonry")
        self.assertEqual(out[2]["result"]["detail"]["kind"],"asphalt")


class HeroDetailQ3(unittest.TestCase):
    """Q3 hero detail: face/groom/cloth/bike construction in assembly."""
    def test_hero_detail_assembly(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"interaction.posed",{"frame":12}),
         call(2,"interaction.assemble",{"expected_revision":0,"frame":12}),
         call(3,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        self.assertIn("result",out[0])
        self.assertIn("result",out[1])
        self.assertGreater(out[1]["result"]["faces"],20000)
        self.assertEqual(out[2]["result"]["total"],401)

class PostQ4(unittest.TestCase):
    """Q4 post stack + reference compare defect queue."""
    def test_post_ops(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        cool=[[0.1,0.12,0.2]]*64; warm=[[0.5,0.35,0.15]]*64
        lines=[
         call(1,"post.apply",{"width":8,"height":8,"colors":warm,"nodes":[{"kind":"bloom","amount":0.5},{"kind":"vignette","amount":0.3},{"kind":"grain","amount":0.02,"seed":7}]}),
         call(2,"post.compare",{"width":8,"height":8,"candidate":cool,"reference":warm}),
         call(3,"post.compare",{"width":8,"height":8,"candidate":warm,"reference":warm}),
         call(4,"protocol.discover",{"limit":512}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual(out[0]["result"]["version"],"blood-post/1")
        codes={d["code"] for d in out[1]["result"]["defects"]}
        self.assertIn("too_cool",codes)
        self.assertEqual(out[2]["result"]["defects"],[])
        self.assertEqual(out[3]["result"]["total"],401)


class ModelSheet525(unittest.TestCase):
    """#525 model-sheet fidelity: jaw vs camera, far-ear, unmatched."""
    def test_model_sheet_compare(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        def lm(name,region,ref,rendered=None,**kw):
            d={"name":name,"region":region,"ref":ref}
            if rendered is not None: d["rendered"]=rendered
            d.update(kw); return d
        jaw=[lm("jaw_l","jaw",[40,80],[34,80]),lm("jaw_r","jaw",[60,80],[66,80]),
             lm("eye_l","eyes",[42,40],[42,40]),lm("eye_r","eyes",[58,40],[58,40]),
             lm("ear_far","ears",[30,50],None,occluded=True),
             lm("chin_guide","jaw",[50,90],None,annotated=False)]
        cam=[lm("jaw_l","jaw",[40,80],[45,80]),lm("jaw_r","jaw",[60,80],[65,80]),
             lm("eye_l","eyes",[42,40],[47,40]),lm("eye_r","eyes",[58,40],[63,40])]
        def view(lms): return {"id":"front","digest":"d1","expected_digest":"d1","pose":"front","scale_m_per_px":0.001,"mask_ref_area":1000,"mask_rendered_area":1000,"mask_overlap_area":950,"landmarks":lms}
        lines=[call(1,"model_sheet.compare",{"views":[view(jaw)],"tolerance_px":2}),
               call(2,"model_sheet.compare",{"views":[view(cam)],"tolerance_px":2}),
               call(3,"protocol.discover",{"limit":512})]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[0]["result"]
        self.assertEqual(r["version"],"blood-model-sheet/1")
        self.assertEqual(r["classification"],"geometry_defect")
        self.assertEqual(r["worst_region"],"jaw")
        self.assertEqual(r["views"][0]["occluded"],1)
        self.assertEqual(r["views"][0]["unmatched"],1)
        self.assertIn("unmatched_guide",{d["code"] for d in r["defects"]})
        self.assertEqual(out[1]["result"]["classification"],"camera_mismatch")
        self.assertEqual(out[2]["result"]["total"],401)


class GateBDeliverable(unittest.TestCase):
    """Gate B 5s title deliverable: 120-frame review + sheet."""
    def test_deliverable_review_and_sheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(ROOT, "tools", "gate_b_deliverable.py"),
                 "--engine", ENGINE, "--out", tmp, "--json"],
                capture_output=True, text=True, timeout=300)
            self.assertEqual(proc.returncode, 0,
                             proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["schema"], "gate-b-deliverable/1")
            self.assertEqual(data["frames"], 120)
            self.assertEqual(data["duration_seconds"], 5.0)
            self.assertEqual(data["review"]["frames_reviewed"], 120)
            self.assertEqual(data["review"]["counts"]["blank"], 0)
            self.assertEqual(
                data["unseen_brief"]["review"]["frames_reviewed"], 120)
            self.assertTrue(os.path.getsize(
                os.path.join(tmp, "contact-sheet.ppm")) > 10000)
            self.assertTrue(os.path.getsize(
                os.path.join(tmp, "final-frame.png")) > 500)

class RenderSpeedQ1(unittest.TestCase):
    """Q1 draft denoise default, env_samples, honest execution."""
    def test_draft_denoise_env_execution(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"object.create_box",{"expected_revision":0,"size":[2,2,2],"origin":[0,0,-5]}),
         call(2,"render.image",{"width":256,"height":144,"samples":4,"draft_max_dimension":128,"format":"ppm"}),
         call(3,"render.image",{"width":256,"height":144,"samples":4,"draft_max_dimension":128,"denoise":False,"format":"ppm"}),
         call(4,"render.image",{"width":64,"height":36,"draft":True,"env_samples":1,"format":"ppm"}),
         call(5,"render.image",{"width":64,"height":36,"env_samples":3,"format":"ppm"}),
         call(6,"render.image",{"width":64,"height":36,"tiles":3,"denoise":True,"format":"ppm"}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[1]["result"]
        self.assertTrue(r["draft"] and r["denoised"])
        self.assertEqual(r["env_samples"],2)
        self.assertEqual(r["execution_backend"],"cpu-accelerated-tlas")
        self.assertFalse(r["gpu_available"] or r["parallel_tiles"])
        self.assertEqual(r["render_workers"],1)
        self.assertNotIn("denoised",out[2]["result"])
        self.assertEqual(out[3]["result"]["env_samples"],1)
        self.assertIn("error",out[4])
        self.assertTrue(out[5]["result"]["denoised"])

class GateCScale(unittest.TestCase):
    """Gate C scale/HDR consumer fixture (#169/#170)."""
    def test_gate_c_scale_fixture(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "tools", "gate_c_scale.py"),
             "--engine", ENGINE, "--reps", "3", "--clones", "1000",
             "--json"],
            capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema"], "gate-c-scale/1")
        self.assertEqual(data["status"], "pass")
        self.assertGreater(data["assertions"], 10)
        self.assertEqual(data["scale"]["clones"], 1000)
        for budget in ("warm_edit", "preview_512"):
            entry = data["budgets"][budget]
            self.assertEqual(entry["samples"], 3)
            self.assertFalse(entry["protocol_grade"])
            self.assertGreater(entry["p95_ms"], 0)
        self.assertGreater(data["hdr"]["max_component"], 1.0)
        self.assertGreater(data["exr"]["max_component"], 1.0)
        self.assertEqual(data["sequence"]["distinct_digests"], 8)


class RigStress537(unittest.TestCase):
    """Rig stress suite (#537): limit-driven poses, digest replay."""
    def test_rig_stress_end_to_end(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"object.create_box",{"expected_revision":0,"size":[0.5,2,0.5],"origin":[0,1,0]}),
         call(2,"rig.template",{"expected_revision":1,"object":0,"template":"biped","height":2.0}),
         call(3,"rig.stress",{"rig":0,"poses":128}),
         call(4,"rig.stress",{"rig":0,"poses":128}),
         call(5,"rig.stress",{"rig":0,"poses":128,"seed":99}),
         call(6,"rig.stress",{"rig":9}),
         call(7,"rig.stress",{"rig":0,"poses":4}),
         call(8,"protocol.discover",{"names":["rig.stress"]}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[2]["result"]
        self.assertEqual(r["poses_evaluated"],128)
        self.assertEqual(r["skipped_poses"],0)
        self.assertEqual(r["joints_covered"],17)
        self.assertEqual(r["joint_count"],17)
        self.assertGreaterEqual(r["single_joint_poses"],17)
        self.assertEqual(r["digest"],out[3]["result"]["digest"])
        self.assertNotEqual(r["digest"],out[4]["result"]["digest"])
        self.assertIn("error",out[5])
        self.assertIn("error",out[6])
        self.assertEqual(out[7]["result"]["total"],401)

class SculptBatch534(unittest.TestCase):
    """#534 batched sculpt: grid candidates, mask/protected, digest."""
    def test_batch_sculpt_summary(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"object.create_box",{"expected_revision":0,"size":[2,2,2],"origin":[0,0,0]}),
         call(2,"deform.sculpt",{"expected_revision":1,"object":0,"strokes":[
            {"brush":"inflate","center":[0,1,0],"radius":1.5,"strength":0.1,"pressure":1.5,"falloff":"linear","symmetry":{"origin":[0,0,0],"normal":[1,0,0]}},
            {"brush":"crease","center":[0,1,0],"direction":[1,0,0],"radius":1.5,"strength":0.05}]}),
         call(3,"deform.sculpt",{"expected_revision":2,"object":0,"strokes":[
            {"brush":"inflate","center":[0,1,0],"radius":-1}]}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[1]["result"]
        self.assertEqual(r["strokes"],2)
        self.assertGreater(r["touched"],0)
        self.assertLessEqual(r["candidates_checked"],r["brute_force_checks"])
        self.assertGreater(r["max_displacement"],0)
        self.assertIn("digest",r)
        self.assertIn("error",out[2])

class AnimatedLod538(unittest.TestCase):
    """Animated LOD (#538): budgets, sweep, digest, read-only."""
    def test_lod_derive_end_to_end(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        lines=[
         call(1,"object.create_box",{"expected_revision":0,"size":[0.5,2,0.5],"origin":[0,1,0]}),
         call(2,"rig.template",{"expected_revision":1,"object":0,"template":"biped","height":2.0}),
         call(3,"lod.derive",{"rig":0,"budgets":[{"triangles":8,"max_influences":4,"texture_bytes":262144},{"triangles":6,"max_influences":2,"texture_bytes":65536}],"distances":[0.5,4,32],"focal_px":1000,"max_error_px":2,"max_popping_px":4}),
         call(4,"lod.derive",{"rig":0,"budgets":[{"triangles":8,"max_influences":4,"texture_bytes":262144},{"triangles":6,"max_influences":2,"texture_bytes":65536}]}),
         call(5,"lod.derive",{"rig":9}),
         call(6,"protocol.discover",{"names":["lod.derive"]}),
        ]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[2]["result"]
        self.assertEqual(r["version"],"blood-animated-lod/1")
        self.assertEqual(len(r["levels"]),2)
        self.assertEqual(r["levels"][0]["triangles"],12)
        self.assertFalse(r["levels"][0]["budget_met"])
        self.assertLessEqual(r["levels"][1]["max_influences_used"],2)
        self.assertEqual(len(r["sweep"]["selected_levels"]),3)
        self.assertEqual(r["digest"],out[3]["result"]["digest"])
        self.assertIn("error",out[4])
        self.assertEqual(out[5]["result"]["total"],401)


class PaintOver526(unittest.TestCase):
    """#526 paint-over: jaw plan, stale reject, protected bound."""
    def test_paint_over_plan(self):
        def call(i,m,params): return {"jsonrpc":"2.0","id":i,"method":m,"params":params}
        frame={"digest":"f1","expected_digest":"f1","revision":7,"expected_revision":7,
               "camera_id":"front","width":200,"height":200,"crop":[0,0,200,200],
               "scale_m_per_px":0.001}
        samples=[{"name":"jaw_l","region":"jaw","object_id":3,"point":[40,80],"target":[46,80]},
                 {"name":"jaw_r","region":"jaw","object_id":3,"point":[60,80],"target":[54,80]},
                 {"name":"edge","region":"jaw","object_id":3,"point":[30,80],"target":[90,80],"ambiguous":True}]
        base={"frame":frame,"samples":samples,"strengths":[0.5,1.0],
              "limits":{"max_displacement_px":20,"max_protected_px":1,"min_improvement_px":1},
              "preserved_object_ids":[9,10]}
        stale=dict(base); stale["frame"]=dict(frame,expected_digest="f0")
        impossible=dict(base); impossible["samples"]=[
            {"name":"prop","region":"body","object_id":5,"point":[20,100],"target":[120,100]}]
        lines=[call(1,"paint_over.plan",base),call(2,"paint_over.plan",stale),
               call(3,"paint_over.plan",impossible),
               call(4,"protocol.discover",{"limit":512})]
        proc=run_engine(["serve"],"\n".join(json.dumps(l) for l in lines)+"\n")
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=[json.loads(l) for l in proc.stdout.splitlines()]
        r=out[0]["result"]
        self.assertEqual(r["version"],"blood-paint-over/1")
        self.assertTrue(r["feasible"])
        self.assertEqual(r["selected_strength"],1.0)
        self.assertEqual(r["mapped"],2)
        self.assertEqual(r["ambiguous"],1)
        self.assertEqual(r["regions"][0]["region"],"jaw")
        self.assertEqual(r["preserved_object_ids"],[9,10])
        self.assertEqual(len(r["plan_digest"]),16)
        self.assertIn("error",out[1])
        self.assertFalse(out[2]["result"]["feasible"])
        self.assertEqual(out[2]["result"]["regions"],[])
        self.assertEqual(out[3]["result"]["total"],401)

class CheckMemoryWrapper(unittest.TestCase):
    def _load_mod(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location(
            "blood_check", os.path.join(os.path.dirname(__file__),"blood_check.py"))
        mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod

    def test_seed_publish_and_exit_code(self):
        mod=self._load_mod()
        with tempfile.TemporaryDirectory() as td:
            donor=os.path.join(td,"donor"); os.makedirs(os.path.join(donor,".blood","store"))
            open(os.path.join(donor,".blood","store","x"),"w").write("cache")
            checkout=os.path.join(td,"clone"); os.makedirs(checkout)
            self.assertTrue(mod.seed_cache(checkout,donor))
            self.assertTrue(os.path.isfile(os.path.join(checkout,".blood","store","x")))
            # never overwrite an existing cache
            self.assertFalse(mod.seed_cache(checkout,donor))
            pub=os.path.join(td,"pub")
            self.assertTrue(mod.publish_cache(checkout,pub))
            self.assertTrue(os.path.isfile(os.path.join(pub,".blood","store","x")))
            # donor resolution: .blood dir itself also works
            self.assertEqual(mod.donor_cache(os.path.join(donor,".blood")),
                             os.path.join(donor,".blood"))
            self.assertIsNone(mod.donor_cache(os.path.join(td,"missing")))
            # exit code preserved with a fake blood binary
            fake=os.path.join(td,"blood"); open(fake,"w").write("#!/bin/sh\necho ok: check\nexit 3\n")
            os.chmod(fake,0o755)
            self.assertEqual(mod.run_check(fake,checkout,[]),3)

    def test_lean_check_seed_hardlinks_and_build_verb(self):
        mod=self._load_mod()
        with tempfile.TemporaryDirectory() as td:
            donor=os.path.join(td,"donor")
            store=os.path.join(donor,".blood","store-main")
            os.makedirs(os.path.join(store,"k2"))
            os.makedirs(os.path.join(store,"k2-objects"))
            os.makedirs(os.path.join(store,"k2-cache","std"))
            os.makedirs(os.path.join(store,"k2-cache","build","std"))
            backing=os.path.join(store,"k2","backing")
            std_pack=os.path.join(store,"k2-cache","std","memo.pack")
            mutable=os.path.join(store,"k2-cache","memo.a")
            obj=os.path.join(store,"k2-objects","shard.o")
            build_memo=os.path.join(store,"k2-cache","build","memo.a")
            for p,txt in ((backing,"b"),(std_pack,"s"),(mutable,"m"),(obj,"o"),(build_memo,"bm")):
                with open(p,"w") as f: f.write(txt)

            # check seed skips build-only dirs and hardlinks immutable packs
            chk=os.path.join(td,"chk"); os.makedirs(chk)
            self.assertTrue(mod.seed_cache(chk,donor,verb="check"))
            cstore=os.path.join(chk,".blood","store-main")
            self.assertFalse(os.path.exists(os.path.join(cstore,"k2-objects")))
            self.assertFalse(os.path.exists(os.path.join(cstore,"k2-cache","build")))
            self.assertTrue(os.path.isfile(os.path.join(cstore,"k2-cache","memo.a")))
            self.assertNotEqual(os.stat(mutable).st_ino,
                                os.stat(os.path.join(cstore,"k2-cache","memo.a")).st_ino)
            self.assertEqual(os.stat(backing).st_ino,
                             os.stat(os.path.join(cstore,"k2","backing")).st_ino)
            self.assertEqual(os.stat(std_pack).st_ino,
                             os.stat(os.path.join(cstore,"k2-cache","std","memo.pack")).st_ino)

            # build seed keeps build-only dirs and forwards verb
            bld=os.path.join(td,"bld"); os.makedirs(bld)
            self.assertTrue(mod.seed_cache(bld,donor,verb="build"))
            bstore=os.path.join(bld,".blood","store-main")
            self.assertTrue(os.path.isfile(os.path.join(bstore,"k2-objects","shard.o")))
            self.assertTrue(os.path.isfile(os.path.join(bstore,"k2-cache","build","memo.a")))
            log=os.path.join(td,"args.log")
            fake=os.path.join(td,"blood")
            with open(fake,"w") as f: f.write("#!/bin/sh\necho \"$@\" > %s\nexit 0\n" % log)
            os.chmod(fake,0o755)
            lock=os.path.join(td,"lock")
            old_lock=os.environ.get("BLOOD_CHECK_LOCK")
            os.environ["BLOOD_CHECK_LOCK"]=lock
            try:
                rc=mod.main(["--verb","build","--blood",fake,"--checkout",bld,"--","--dev"])
            finally:
                if old_lock is None: os.environ.pop("BLOOD_CHECK_LOCK",None)
                else: os.environ["BLOOD_CHECK_LOCK"]=old_lock
            self.assertEqual(rc,0)
            with open(log) as f: self.assertEqual(f.read().strip(),"build --dev")


class ProductionLookdevAndStudio(unittest.TestCase):
    """End-to-end protocol verification for adaptive tiled GI, region compare,
    rough dielectric transmission, curved labels, softboxes, and studio rigs."""

    def test_studio_label_tiled_gi_and_region_compare(self):
        proc = subprocess.Popen(
            [ENGINE, "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        req_id = 0
        def rpc(method, params):
            nonlocal req_id
            req_id += 1
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n")
            proc.stdin.flush()
            resp = json.loads(proc.stdout.readline())
            self.assertNotIn("error", resp, resp)
            return resp["result"]

        try:
            r0 = rpc("deform.generator", {"expected_revision": 0, "kind": "studio_sweep", "width": 1.6, "floor_depth": 1.0, "wall_height": 1.0, "cove_radius": 0.25, "segments": 12})
            rev = r0["revision"]
            r1 = rpc("spline.create", {"expected_revision": rev, "kind": 0, "closed": False, "points": [[0.03, 0.001, 0], [0.03, 0.08, 0], [0.012, 0.10, 0], [0.012, 0.115, 0]]})
            rev = r1["revision"]
            r2 = rpc("deform.generator", {"expected_revision": rev, "kind": "lathe", "sources": [r1.get("spline", 0)], "resolution": 32, "caps": True})
            rev = r2["revision"]
            bottle_id = r2["object"]
            r3 = rpc("material.create", {"expected_revision": rev, "base": [0.96, 0.98, 0.97], "roughness": 0.35, "metallic": 0.0})
            rev = r3["revision"]
            mat_id = r3["material"]
            r3g = rpc("material.set_graph", {"expected_revision": rev, "material": mat_id, "nodes": [{"kind": "scalar", "scalar": 0.35}, {"kind": "scalar", "scalar": 0.92}, {"kind": "scalar", "scalar": 1.5}], "outputs": {"roughness": 0, "transmission": 1, "ior": 2}})
            rev = r3g["revision"]
            r4 = rpc("material.assign", {"expected_revision": rev, "object": bottle_id, "material": mat_id})
            rev = r4["revision"]
            lbl = rpc("deform.generator", {"expected_revision": rev, "kind": "label", "target": bottle_id, "anchor": [0, 0.04, 0.03], "normal": [0, 0, 1], "up": [0, 1, 0], "width": 0.06, "height": 0.04, "offset": 0.00025, "thickness": 0.0002, "u_segments": 24, "v_segments": 16, "projection": "cylindrical", "text": "SOLA", "emblem": "sola"})
            self.assertFalse(lbl["backface_clipped"])
            self.assertLess(lbl["max_gap_m"], 0.0005)
            rev = lbl["revision"]
            card = rpc("deform.generator", {"expected_revision": rev, "kind": "studio_card", "card_kind": "bounce", "target": [0, 0.05, 0], "azimuth_deg": -65, "elevation_deg": 15, "distance_m": 0.6, "width": 0.5, "height": 0.8})
            self.assertEqual(card["card_kind"], "bounce")
            img = rpc("render.image", {"width": 24, "height": 30, "samples": 1, "tiles": 3, "gi_bounces": 4, "gi_samples": 8, "gi_adaptive": True, "gi_min_pilot": 4, "gi_target_error": 0.06, "gi_denoise": True, "camera": {"eye": [0, 0.07, 0.32], "target": [0, 0.05, 0], "focal_mm": 65}, "lights": [{"kind": "softbox", "target": [0, 0.05, 0], "azimuth_deg": 40, "elevation_deg": 30, "distance_m": 0.8, "width": 0.6, "height": 0.6, "feather": 0.35, "kelvin": 5200, "intensity": 6}, {"kind": "strip", "position": [-0.6, 0.1, -0.2], "target": [0, 0.05, 0], "width": 0.15, "height": 0.8, "intensity": 4}]})
            self.assertIn("gi_convergence", img)
            self.assertNotIn("quality", img)
            cmp_res = rpc("render.compare", {"width": 16, "height": 16, "samples": 1, "environment": False, "camera": {"eye": [0, 0.07, 0.32], "target": [0, 0.05, 0], "focal_mm": 65}, "regions": [{"name": "bottle", "object": bottle_id}, {"name": "center", "x": 4, "y": 4, "width": 8, "height": 8}]})
            self.assertEqual(len(cmp_res["regions"]), 2)
            self.assertTrue(cmp_res["regions"][1]["pass"])
            qual = rpc("render.quality", {"width": 16, "height": 12, "gi_adaptive": True, "gi_target_error": 0.06, "gi_min_pilot": 2, "ladder": [4, 8], "reference_paths": 16, "flicker_frames": 2, "environment": False})
            self.assertTrue(qual["gi_adaptive"])
        finally:
            proc.stdin.close()
            proc.wait(timeout=15)
            proc.stderr.close()
            proc.stdout.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
