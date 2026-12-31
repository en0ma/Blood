# Kite's cheeks from two concept views

Can an agent use the drawing to find and correct multiple silhouette errors
without choosing mesh vertices by hand? This trial starts from the original
animated head. The [chin](sculpt.md) and [ear](outline.md) edits are separate.

| Camera | Original | Regional correction |
| --- | --- | --- |
| Front | ![Original front](after.png) | ![Fuller cheeks](reg-front.png) |
| Oblique | ![Original oblique](oblique.png) | ![Corrected oblique](reg-side.png) |
| Smile at frame 32 | ![Original smile](front.png) | ![Corrected smile](reg-smile.png) |

The cheeks are fuller. Some freckles on screen left become harder to see.
They are separate objects placed at construction time by `freckle` in
[kite.blood.in](kite.blood.in). The sculpt changes the rig output alone.
Check surface attachments and scarf contact before accepting this edit.

## What the agent supplies

![Front strip](cheeks-0.png)
![Oblique strip](cheeks-512.png)

We chose clean cheek strips from the [board](concept.jpg), using the same
registration as the ear study. Resize to 1024 × 512 and crop 512 × 60
at (0,310) and (512,310). The upper left crop edges map to (24.66,307.66)
and (65.72,296.42) in the 512-square cameras, at scales 0.86 and 0.82.
These are artistic alignments. The views need not agree on a single 3D shape.

[The request](region.json) selects a bind box, 50 mm brush radius,
14 mm total travel each way on X and Z, locked Y, and a 1.5× edge cap.
Blood extracts both boundaries at eight rows per view, remeasures the
posed mesh and updates connected brushes. There are no hand-picked targets.

## Results

| Horizontal error in render pixels | Original | After five steps |
| --- | ---: | ---: |
| Front RMS | 11.64 | 3.09 |
| Oblique RMS | 16.14 | 5.28 |
| Worst absolute error | 28.59 | 15.11 |
| Samples over one pixel | 31/32 | 28/32 |

The largest remaining error is on the oblique right edge at row 299.29,
near vertex 693. Its target is 15.11 px farther right. The fit reached its
iteration budget. The contour is still outside tolerance.

One shape at index 7 moves 815 vertices. All 96 tagged rim vertices stay
fixed. The largest edge ratio against the starting pose is 1.499×.
After saving and reopening, all 49 samples from 0 through 2 seconds at
24 fps have zero opposed or degenerate triangles and zero crossed rim
pairs. Maximum stretch against bind is 1.960× rounded up and minimum
eye clearance is 0.309 mm. Muting the shape restores exact initial
positions. These samples do not establish continuous collision safety.

## Which edit would we keep?

| 50 mm brush | 27 mm brush |
| --- | --- |
| ![Missing spots on screen left](reg-front.png) | ![Spots visible with narrower brushes](narrow.png) |

Prefer the 27 mm version for further work. Set only `radius` to `0.027`
in the request and restart from the original. Four accepted steps move
356 vertices, with front and oblique RMS of 4.13 and 6.37 px. The worst
error is 16.05 px and 29 of 32 samples remain outside tolerance.
All six freckles remain visible in front. Across 49 samples the maximum
stretch is below 1.957×, without crossed rim pairs or opposed triangles.

As a separate check, compare each freckle's maximum Z to the frontmost
triangle on the posed head at its centre X,Y. At frame zero all six
original spots protrude 1.50 mm along Z. With the wider brush the three
on screen left fall behind the surface at those coordinates by 1.58,
4.63 and 3.80 mm. With the smaller brush all six protrude at least
1.35 mm. This check is specific to this pose and viewing axis.
The solver does not automatically protect separate objects.

## Replay

Run `blood build` then `python3 tools/test_agent_alpha.py ServeTransport.test_region_sculpt`
from the repository root. The test sends both crops to the native engine,
compares preview and commit, checks bounds and pins, sweeps the animation
and verifies muting. To keep the edited project, run this example.

```sh
work=$(mktemp -d)
d=docs/trials/kite
gzip -dc "$d/kite.json.gz" > "$work/face.json"
base64 < "$d/cheeks-0.png" > "$work/front"
base64 < "$d/cheeks-512.png" > "$work/side"
{
  printf '{"jsonrpc":"2.0","id":0,"method":"project.open_file","params":{"expected_revision":0,"path":"%s/face.json"}}\n' "$work"
  jq -c --rawfile front "$work/front" --rawfile side "$work/side" '
    .views[0].png_base64=$front | .views[1].png_base64=$side |
    {jsonrpc:"2.0",id:1,method:"rig.sculpt_preview",params:.},
    {jsonrpc:"2.0",id:2,method:"rig.sculpt_commit",params:.}' "$d/region.json"
  printf '{"jsonrpc":"2.0","id":3,"method":"project.save_file","params":{"path":"%s/sculpted.json"}}\n' "$work"
} | ./app serve
```

For the renders, reopen the result and evaluate animation 0 at 0 or
32/24 seconds. Use [camera.jsonl](camera.jsonl) at 512 × 512 with eye X
set to 0 for front and smile or 0.38 for oblique.
