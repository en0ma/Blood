#!/usr/bin/env python3
"""Cyclist stage-2 detect-repair loop using Blood feedback tools.

External client, public protocol only. Assembles the posed rider,
then interrogates it with the engine's own observation/measurement
tools instead of eyeballing pixels alone:

  observation.snapshot/overview  entity states, occlusion, bounds
  observe.preview + observe.pick native image, pixel -> object/face
  observe.mask / observe.witnesses  visible fraction, occluders
  measure.surroundings / measure.ratio  clearance, physical vs apparent
  composition.inspect            framing constraints, negative space
  constraint.preview             framing goal feasibility (no commit)
  delta.pin/read                 edit one part, prove others unchanged
  render.compare                 accelerated vs reference exactness
  tracking.plan                  shot framing for the moving subject
  animate.exceptions             temporal scan of a bound channel
  quality.bind/compare           evidence gate + fault injection

Each check records evidence and a pass/fail verdict; failures are
the repair list for the next iteration. Prints JSON.

Usage: cyclist_feedback_loop.py ENGINE
"""
import base64
import hashlib
import json
import subprocess
import sys

ENGINE = sys.argv[1]
CAM = {"projection": "perspective", "eye": [0.55, 1.05, 4.2],
       "target": [0.55, 0.8, 0], "up": [0, 1, 0], "focal_mm": 50,
       "sensor_width_mm": 36, "near": 0.1, "far": 100}
LIGHTS = [
    {"kind": "directional", "direction": [-0.45, 0.8, 0.5],
     "intensity": 7.5, "color": [1.0, 0.88, 0.72]},
    {"kind": "directional", "direction": [0.25, 0.25, 1.0],
     "intensity": 3.5, "color": [0.75, 0.85, 1.0]},
]
W, H = 256, 171
evidence = {}
checks = []


def check(name, ok, detail):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    return ok


class Engine:
    def __init__(self):
        self.p = subprocess.Popen([ENGINE, "serve"],
                                  stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.i = 0
        self.rev = 0

    def call(self, method, guard=False, **params):
        self.i += 1
        if guard:
            params["expected_revision"] = self.rev
        self.p.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.i, "method": method,
             "params": params}) + "\n")
        self.p.stdin.flush()
        r = json.loads(self.p.stdout.readline())
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        res = r["result"]
        if isinstance(res, dict) and "revision" in res:
            self.rev = res["revision"]
        return res

    def close(self):
        try:
            self.call("server.shutdown")
        except Exception:
            pass
        self.p.wait(timeout=10)


e = Engine()
try:
    posed = e.call("interaction.posed", frame=12)
    asm = e.call("interaction.assemble", guard=True, frame=12)
    rider = asm["rider_objects"]          # shirt pants skin shoes hair eyes iris teeth lips
    bike = asm["mechanism_objects"]       # frame rear front crank
    shirt, pants, skin, shoes, hair = rider[:5]
    evidence["assembly"] = {
        "objects": len(asm["objects"]), "faces": asm["faces"],
        "pedal_slip_m": asm["pedal_slip_m"],
        "grip_drift_m": asm["grip_drift_m"],
        "bounds_min": asm["bounds_min"], "bounds_max": asm["bounds_max"],
        "head_center": asm["head_center"]}
    check("contacts_exact",
          asm["pedal_slip_m"] < 1e-6 and asm["grip_drift_m"] < 1e-6,
          evidence["assembly"])
    check("wheels_on_ground", abs(asm["bounds_min"][1]) < 0.02,
          {"bounds_min_y": asm["bounds_min"][1]})
    check("head_height_plausible", 1.35 < asm["bounds_max"][1] < 1.75,
          {"bounds_max_y": asm["bounds_max"][1]})

    # --- observation snapshot / overview ---
    snap = e.call("observation.snapshot", guard=True, width=W,
                  height=H, samples=4, seed=7, camera=CAM)
    entities = {en["object"]: en for en in snap["overview"]["entities"]}
    states = {str(k): v["state"] for k, v in entities.items()}
    evidence["overview_states"] = states
    # Shirt/pants centres must be visible; shoes/skin centres are
    # legitimately occluded by overlapping parts (mask fractions
    # below quantify how much), but nothing may be unobserved.
    check("rider_visible_in_overview",
          entities[shirt]["state"] == "visible_center"
          and entities[pants]["state"] == "visible_center"
          and all(entities[o]["state"] != "not_observed"
                  for o in rider),
          {str(o): states.get(str(o)) for o in rider})
    ent = e.call("observation.entity", handle=snap["handle"],
                 object=shirt)
    evidence["shirt_entity_keys"] = sorted(ent["entity"].keys())

    # --- preview + pick at shirt centre ---
    preview = e.call("observe.preview", width=W, height=H, samples=4,
                     seed=7, camera=CAM, lights=LIGHTS,
                     background=[0.55, 0.68, 0.88])
    img = base64.b64decode(preview["image_base64"])
    evidence["preview"] = {
        "bytes": len(img),
        "sha256": hashlib.sha256(img).hexdigest()[:16],
        "valid_pixels": preview.get("valid_pixels")}
    centre = entities[shirt]["projection"]["center_pixel"]
    pick = e.call("observe.pick", width=W, height=H, camera=CAM,
                  pixel=[centre[0] - 0.5, centre[1] - 0.5],
                  preview=preview["preview"],
                  fields=["face", "material", "normal"])
    evidence["pick"] = {k: pick.get(k) for k in
                        ("state", "object", "face", "material")}
    check("pick_hits_shirt",
          pick["state"] == "hit" and pick["object"] == shirt,
          evidence["pick"])

    # --- mask + witnesses: how much of the rider is occluded ---
    for name, obj in (("shirt", shirt), ("pants", pants),
                      ("skin", skin)):
        mask = e.call("observe.mask", object=obj, width=128, height=86,
                      samples=4, camera=CAM)
        evidence[f"mask_{name}"] = {
            "state": mask["state"],
            "visible_fraction": mask["visible_fraction_of_isolated"],
            "visible_pixels": mask["visible_pixels"]}
        check(f"{name}_mostly_visible",
              mask["visible_fraction_of_isolated"] > 0.55,
              evidence[f"mask_{name}"])
    wit = e.call("observe.witnesses", object=pants, width=128,
                 height=86, samples=4, camera=CAM)
    evidence["witnesses_pants"] = {
        "state": wit["state"], "occluder_total": wit["occluder_total"],
        "occluders": [o["object"] for o in wit.get("occluders", [])]}

    # --- head close-up: preview/pick/mask on the cage face ---
    head = asm["head_center"]
    head_cam = {"projection": "perspective",
                "eye": [head[0] + 0.55, head[1] + 0.08, 0.75],
                "target": head, "up": [0, 1, 0], "focal_mm": 50,
                "sensor_width_mm": 36, "near": 0.05, "far": 100}
    eyes, iris, teeth, lips = rider[5], rider[6], rider[7], rider[8]
    evidence["head"] = {
        "head_faces": asm["head_faces"],
        "hair_strands": asm["hair_strands"],
        "eyelid_gap_m": asm["eyelid_gap_m"],
        "lip_gap_m": asm["lip_gap_m"],
        "identity_digest": asm["identity_digest"]}
    check("cage_head_not_ellipsoid", asm["head_faces"] > 1000
          and asm["hair_strands"] > 0, evidence["head"])
    hpreview = e.call("observe.preview", width=W, height=H,
                      samples=4, seed=7, camera=head_cam,
                      lights=LIGHTS, background=[0.55, 0.68, 0.88])
    evidence["head_preview"] = {
        "bytes": len(base64.b64decode(hpreview["image_base64"])),
        "valid_pixels": hpreview.get("valid_pixels")}
    hpick = e.call("observe.pick", width=W, height=H,
                   camera=head_cam, pixel=[W / 2 - 0.5, H / 2 - 0.5],
                   preview=hpreview["preview"],
                   fields=["face", "material", "normal"])
    evidence["head_pick"] = {k: hpick.get(k) for k in
                             ("state", "object", "face", "material")}
    check("head_pick_hits_rider",
          hpick["state"] == "hit" and hpick["object"] in rider,
          evidence["head_pick"])
    for name, obj in (("hair", hair), ("skin", skin),
                      ("eyes", eyes)):
        mask = e.call("observe.mask", object=obj, width=128,
                      height=86, samples=4, camera=head_cam)
        evidence[f"head_mask_{name}"] = {
            "state": mask["state"],
            "visible_fraction": mask["visible_fraction_of_isolated"],
            "visible_pixels": mask["visible_pixels"]}
    check("hair_visible_closeup",
          evidence["head_mask_hair"]["visible_pixels"] > 50,
          evidence["head_mask_hair"])
    check("eyes_visible_closeup",
          evidence["head_mask_eyes"]["visible_pixels"] > 0,
          evidence["head_mask_eyes"])
    # Expression evidence through the public posed preview.
    blink = e.call("interaction.posed", frame=12, blink=1.0)
    jaw = e.call("interaction.posed", frame=12, jaw=1.0)
    evidence["expression"] = {
        "eyelid_gap_open": posed["eyelid_gap_m"],
        "eyelid_gap_blink": blink["eyelid_gap_m"],
        "lip_gap_rest": posed["lip_gap_m"],
        "lip_gap_jaw": jaw["lip_gap_m"],
        "identity_digest": posed["identity_digest"]}
    check("expression_moves_gaps",
          blink["eyelid_gap_m"] < posed["eyelid_gap_m"]
          and jaw["lip_gap_m"] > posed["lip_gap_m"]
          and blink["identity_digest"] == posed["identity_digest"],
          evidence["expression"])

    # --- measurement ---
    surr = e.call("measure.surroundings", subject=shirt,
                  candidates=bike + [pants, skin])
    evidence["surroundings"] = {
        "support_object": surr.get("support_object"),
        "height_above_ground_m": surr.get("height_above_ground_m"),
        "neighbors": [(n["object"], round(n["clearance_m"], 4))
                      for n in surr["neighbors"]]}
    ratio = e.call("measure.ratio", numerator=shirt,
                   denominator=bike[2], camera=CAM, width=W, height=H)
    evidence["ratio_shirt_vs_front_wheel"] = {
        "physical": ratio["physical_height_ratio"],
        "apparent": ratio["apparent_height_ratio"],
        "method": ratio["method"]}
    check("ratio_defined", ratio["ratio_defined"], evidence[
        "ratio_shirt_vs_front_wheel"])

    # --- composition ---
    comp = e.call("composition.inspect", subjects=rider, width=W,
                  height=H, overlay=False,
                  physical_camera={"eye": CAM["eye"],
                                   "target": CAM["target"],
                                   "focal_mm": 50,
                                   "aperture_fstop": 8,
                                   "focus_distance_m": 4.2},
                  constraints=[{"name": "centred",
                                "kind": "anchor_distance",
                                "subject": shirt, "anchor": "center",
                                "target": 0, "tolerance": 0.35,
                                "hard": False}])
    evidence["composition"] = {
        "format": comp["format"],
        "hard_violations":
            comp["constraint_report"]["hard_violations"],
        "negative_space_clearance":
            comp["frame"]["negative_space"]["clearance"]}

    # --- constraint preview: can framing reach 65% height? ---
    goal = {"subject": shirt,
            "camera": {"eye": CAM["eye"], "target": CAM["target"]},
            "goals": {"height_fraction": 0.65,
                      "height_tolerance": 0.02,
                      "center": [0.5, 0.5],
                      "center_tolerance": 0.05},
            "locked_anchors": bike}
    cprev = e.call("constraint.preview", **goal)
    evidence["constraint_preview"] = {
        "status": cprev["status"],
        "before_height_fraction": cprev["before_height_fraction"],
        "height_residual": cprev["height_residual"],
        "requirements_relaxed": cprev["requirements_relaxed"]}
    check("constraint_not_relaxed",
          cprev["requirements_relaxed"] is False,
          evidence["constraint_preview"])

    # --- delta: edit shirt only, prove the rest unchanged ---
    pinned = e.call("delta.pin")
    ent2 = e.call("observation.entity", handle=snap["handle"],
                  object=shirt)
    tr = ent2["entity"]["authored"]["world_transform"]
    origin = list(tr["origin"])
    e.call("object.set_transform", guard=True, object=shirt,
           transform={"x": tr["x"], "y": tr["y"], "z": tr["z"],
                      "origin": [origin[0], origin[1] + 0.01,
                                 origin[2]]})
    delta = e.call("delta.read", handle=pinned["handle"],
                   fields=["origin"], max_bytes=8192)
    changed = [en["object"] for en in delta["entries"]]
    evidence["delta"] = {"changed": changed,
                         "counts": delta["counts"]}
    check("delta_isolates_edit", changed == [shirt], evidence["delta"])
    e.call("scene.undo", guard=True)

    # --- render compare: accelerated must equal reference ---
    rc = e.call("render.compare", width=96, height=64, samples=2,
                seed=7, camera=CAM, lights=LIGHTS,
                environment=False, reflections=False)
    evidence["render_compare"] = {
        "pass": rc["pass"], "exact": rc["exact"],
        "object_mismatches": rc["object_mismatches"],
        "face_mismatches": rc["face_mismatches"]}
    check("render_compare_exact", rc["pass"] and rc["exact"],
          evidence["render_compare"])

    # --- tracking plan for the moving subject ---
    plan = e.call("tracking.plan")
    evidence["tracking"] = {"frame_count": plan["frame_count"],
                            "focal_mm": plan["focal_mm"],
                            "keys": sorted(plan.keys())[:12]}
finally:
    e.close()

# --- temporal exceptions + quality gate, fresh process ---
e = Engine()
try:
    e.call("object.create_box", guard=True, size=[1, 1, 1],
           origin=[0, 0.5, 0])
    e.call("animate.create", guard=True)
    e.call("animate.bind", guard=True, animation=0,
           channel="position.x", target=0,
           layers=[{"weight": 1, "mode": "override",
                    "keys": [{"time": 0, "value": 0},
                             {"time": 1, "value": 2.4}]}])
    scan = e.call("animate.exceptions", animation=0, objects=[0],
                  frame_count=24, ground_y=0,
                  max_step_m_per_frame=0.25, contacts=[])
    evidence["exceptions"] = {
        "schema": scan["schema"],
        "total_intervals": scan["total_intervals"],
        "exhaustive": scan["coverage"]["exhaustive"],
        "kinds": [iv["kind"] for iv in scan["intervals"]]}
    check("exceptions_exhaustive", scan["coverage"]["exhaustive"],
          evidence["exceptions"])

    fixture = {"name": "cyclist-fixture", "domain": "character", "brief_version": "brief/1", "seed": 7, "engine_build": "blood",
               "renderer": "path/2", "camera": "side",
               "resolution": [256, 171], "frames": 4,
               "passes": ["linear", "preview", "id"],
               "assets": [{"name": "rider", "permission": "owned"}],
               "expected_digest": "exp-cyclist"}

    def qframe(i, level):
        return {"index": i, "digest": f"f{i}",
                "luminance": [level] * 4, "id_mask": [1, 1, 2, 2],
                "normals": [0, 0, 1] * 4, "assets": ["rider"],
                "timestamp": i}
    frames = {"frames": [qframe(i, 0.3 + 0.02 * i) for i in range(4)]}
    e.call("quality.bind",
           asset={"commit": "stage2", "fixtures": [fixture]})
    same = e.call("quality.compare", fixture="cyclist-fixture",
                  baseline=frames, candidate=frames)
    injected = e.call("quality.compare", baseline=frames,
                      candidate=frames,
                      inject=["incorrect_normals", "flicker",
                              "color_mismatch"])
    evidence["quality"] = {
        "identical_passed": same["passed"],
        "injected_passed": injected["passed"],
        "injected_failed": [c["name"] for c in injected["checks"]
                            if c["status"] == "fail"]}
    check("quality_gate_discriminates",
          same["passed"] and not injected["passed"],
          evidence["quality"])
finally:
    e.close()

failed = [c for c in checks if not c["ok"]]
print(json.dumps({"checks": checks, "evidence": evidence,
                  "passed": len(checks) - len(failed),
                  "failed": [c["name"] for c in failed]},
                 indent=1, default=str))
sys.exit(1 if failed else 0)
