# Kite with a rounded muzzle

| Portrait from #648 | Subdivided portrait |
| --- | --- |
| ![Original front](../portrait/front.png) | ![New front](front.png) |
| ![Original three-quarter](../portrait/oblique.png) | ![New three-quarter](oblique.png) |

The [editable project](surface.json.gz) starts from the [portrait](../portrait/README.md).
Both views use its frame-zero pose, lights, cameras and four samples per
pixel at 512 × 512. The 12 performance tracks and the original materials
are unchanged.

The new cheek control is shape 7 on rig 0. It raises the outer cream
marking, pushes the cheeks forward and fills out the lower jaw. The
528 edited vertices exclude the mouth and eyelid rims and both rigid
eyeballs. Set the shape weight to zero to isolate the effect of smoothing.
The six freckles use surface attachments bound before applying the shape.

## Why two engine fixes were necessary

* Each Loop refinement replaces one triangle with four. The old renderer
  ignored the original face paint when the counts differed. Material
  lookup now maps a child to its parent at either refinement level.
  A full set of evaluated face assignments takes precedence, including
  explicitly unassigned faces. Array and symmetry copies use the same rule.
* The rig previously updated the control mesh while leaving a previously
  generated surface in its old pose. Skinning now refreshes subdivision
  before notifying attached objects. This costs a new refinement on each
  rig update for subdivided outputs.

## Replay

With Blood 0.0.30 and Python 3.10 or newer, run from the repository root.

```sh
blood build
python3 tools/kite_surface.py --output kite-surface --render
```

Omit `--render` to rebuild the project and run the pose and attachment
checks alone. To edit the saved version, decompress `surface.json.gz`
and use `project.open_file`. In a fresh session it opens at revision 180.

![Kite blinking at frame 19](blink.png)

## Results and limits

The control mesh has 10,824 triangles. The refined face has 43,296.
Over 49 samples at 24 fps, the rig check found no opposed or degenerate
triangles or crossed pairs. Peak edge stretch on the cage fell from
1.985× to 1.943×. Minimum lid clearance remained 0.346 mm. The eye
seams closed within 10⁻⁸ m on frames 19 and 20 on the cage.

All 294 contact probes on the evaluated surface passed the [existing
limits](../contacts.json). Minimum exposure along the probe axis was
1.486 mm. This measures how far the spots protrude, independently of
colour or visibility. The cage measurements do not certify every triangle
of the refined eyelid. Inspect the blink above for the rendered result.

These changes leave the scarf construction, ear shadow bands and surface
grain from the portrait study in place.
