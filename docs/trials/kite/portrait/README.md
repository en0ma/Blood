# Kite portrait study

| Front | Three-quarter |
| --- | --- |
| ![Kite smiling at the camera](front.png) | ![Kite with the camera to one side](oblique.png) |

Compare the [concept](../concept.jpg) and [earlier front render](../readable.png).
This is a new version of the [native model](../kite.blood.in). The character
starts from the original cage and performance, independently of the later
cheek-fitting and freckle-binding trials. Framing and expression also changed.

The ears use a recessed shell with an unbroken loop around the lining and
a continuous UV gradient toward the tips. Separate curved meshes replace
the painted brows. A dark upper rim follows the blink. The opening is
slightly shorter to keep the moving lid clear of the eye. A more inward
gaze, raised lip corners and lighter lip seal give the first pose a smile.
The jaw extends lower, the cheek marking rises at the sides and the
goggle band has two rows of modelled stitches.

[Surface settings](materials.json) add procedural grain to the face and
leather, plus weave on the scarf. Three area lights and a warm directional
rim illuminate the two 512 × 512 views at four samples per pixel. The
camera and lights live in the [front](front.jsonl) and [oblique](oblique.jsonl)
render requests. Both PNGs are direct Blood output.

## Reproduce

The checked-in renders and rig measurements used Blood 0.0.22. Use the
compiler pinned in the repository for your checkout. Run these
commands with Python 3.10 or newer. The first checks the saved project
without rendering. The second writes an editable project and both PNGs
to the chosen output directory.

```sh
blood build
python3 tools/kite_portrait.py
python3 tools/kite_portrait.py --render --output kite-output
```

Use `--rebuild` to regenerate the project in a temporary build from
[the portrait entry point](main.blood.in), the shared model template,
the material edits and the [original tracks](../reaction.jsonl).
The script adjusts eye rotations, smile and seal keys before binding.
The [compressed project](portrait.json.gz) contains 45 objects, one rig
and 12 animation tracks. Opening it in a fresh process gives revision 168.

## Checks and limits

At all 49 samples from frame 0 through 48 at 24 fps, the rig reported
zero opposed or degenerate triangles and no crossed pairs. Minimum lid
clearance was 0.346 mm and peak edge stretch was 1.985×. Both eyes closed
within 10⁻⁸ m at frames 19 and 20. These measurements cover the facial
rig at the sampled times. They do not certify contacts between samples,
the static accessories or the appearance of every frame.

The concept has softer cheek transitions, larger eyes and finer surface
fibres. The current grain approximates surface variation. It cannot
produce a fuzzy silhouette. The scarf still uses overlapping rolls and
the goggle reflections include authored strips.
