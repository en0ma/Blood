# Gaze, blinking and corner repair

| Straight ahead | Up and right | Down and left | Blink in that pose |
|---|---|---|---|
| ![Neutral](broad4.png) | ![Up](broad9.png) | ![Down](broad14.png) | ![Closed](broad19.png) |

The renders show the positive-X eye of the [independent OBJ head](../socket/README.md) with the wider guide. The iris and pupil are editable face materials on a rigid spherical shell. No compositing or image feedback drives the pose.

## Drive an eye

In a fitted socket on retopo.apertures, supply e.g.

```json
{"socket":{"brow":0.00085,"fold":0.00045,"lower":0.0006,"follow":0.25,"repair":true}}
```

Omitting follow retains the separate static eye. Setting follow to 0–0.5 appends a rigid eye shell to the rig mesh and returns eye_start (back pole, then front pole) and gaze_joint for that patch. Zero gives a moving eye with stationary lids. The joint influences both margins equally and fades toward the corners and outer boundary. Follow is a skin weight. The resulting angular displacement depends on dual quaternion interpolation.

Use rig.pose with the returned joint and local XYZ Euler rotation in radians. In this +Z facing trial negative X looks up and positive Y looks right. Drive each side independently. Keep using rig.blend_weight on the returned shape to blink. The examples use absolute angles rather than increments. Read the returned revision after each edit.

Use retopo.gaps to read the posed eye_center and gaze_direction from opposite poles, plus lid_midpoint (midpoint of the two central lid samples). The clearance test compares posed skin triangles against the live sphere and excludes the eye shells. On the wide guide, rotation [-0.24, 0.32, 0] shifts the open lid midpoint up 0.851 mm and right 1.128 mm. The negative control translates a closed eye forward 4 mm and requires measured penetration over 1 mm.

## Repair before posing

The corner report is computed on the rest mesh during construction. It measures the largest angle between incident triangle normals across the radial edges at each corner and its two neighbours. The face field identifies one face at the initial maximum. A value over 30° is a trial review threshold, not an anatomical standard.

Repair is optional. It searches up to 16 local adjustments around the worst edge. The preserved border and lid margins remain fixed. Each movable vertex stays within half the lid thickness of its starting point. A step must reduce the worst measured angle without flipping affected triangles or driving them into the eye at rest. A remaining pinched flag calls for guide revision and visual review. Always repeat pose checks.

| Guide | Positive-X corner peak | Negative-X corner peak | Minimum clearance | Peak stretch |
|---|---:|---:|---:|---:|
| Imported, 24 edges | 34.95° → 29.86° | 35.14° → 29.84° | 0.354 mm | 1.74× |
| Imported, 28 edges | 25.65° unchanged | 26.03° unchanged | 0.374 mm | 1.74× |
| Default head, 16 edges | 34.02° → 32.39° | 33.69° → 31.96° | 0.257 mm | 1.69× |

The narrower imported guide still deserves visual review, even below the threshold.

| Narrow guide after repair | Closed |
|---|---|
| ![Open](grid4.png) | ![Closed](grid19.png) |

The diagnostic sweep sampled X in {-0.24, 0, 0.24}, Y in {-0.32, 0, 0.32} and blink in {0, 0.5, 1}. Each guide reached closure within 10 nm with no detected penetration, crossed pairs or failed normal checks. The automated transport regression repeats the full sweep on both imported guides and reopens each saved pose in a fresh process. The native test exercises the default head and an intentional collision. This measures selected poses against rigid spheres. It does not certify continuous collision avoidance, the tear line or appearance at arbitrary angles.

## Replay

```sh
trial=docs/trials/gaze
./app serve < "$trial/broad.jsonl"
for n in 4 9 14 19; do
  { head -n "$n" "$trial/broad.jsonl"; cat "$trial/camera.jsonl"; } |
    ./app serve | tail -1 | jq -r .result.image_base64 | base64 -d > "/tmp/gaze-$n.png"
done
blood test -k A28
python3 tools/test_agent_alpha.py ServeTransport.test_live_gaze
```
