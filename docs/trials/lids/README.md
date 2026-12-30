# Thick eyelids against a spherical eye

| Head | Rest | Half blink | Closed |
|---|---|---|---|
| Default | ![Open](base4.png) | ![Midpoint](base7.png) | ![Closure](base10.png) |
| Wider and shorter | ![Open](wide4.png) | ![Midpoint](wide7.png) | ![Closure](wide10.png) |

These close-ups show the positive-X eye. Both eyes have independent controls. The sphere has no iris or pupil. The raised margin leaves a line at closure. The faceted transitions near the corners and the dark recess beside the eye still need visual work.

## Reproduce

Run from the repository root after building Blood.

```sh
trial=docs/trials/lids
for head in base wide; do
  ./app serve < "$trial/$head.jsonl"
  for n in 4 7 10; do
    { head -n "$n" "$trial/$head.jsonl"; cat "$trial/camera.jsonl"; } |
      ./app serve | tail -1 | jq -r .result.image_base64 | base64 -d > "/tmp/$head$n.png"
  done
done
blood test -k A28
python3 tools/test_agent_alpha.py ServeTransport.test_apertures_fresh_process
```

## Fit and inspect

Follow the [frontal patch selection guide](../apertures/README.md). Supply an optional globe on a close patch. For example, use `"globe":{"radius":0.0145,"depth":0.083,"thickness":0.00125}` in local metres. The patch center supplies X and Y. Depth is the sphere center's Z coordinate. Radius must exceed both opening radii. Use positive thickness at most one quarter of the sphere radius.

The surface projection checks still apply. For fitted lids, the bands interpolate from the preserved border toward a raised rim. A strip joins it to an inner contact edge. Thickness is the Z offset between the edges. The inner edge uses a sphere enlarged by 5.5% to allow for straight edges and linear blend interpolation. The upper lid covers 60% of the opening at the center, tapering toward even travel at the corners. The returned globe ID identifies a separate sphere parented to the output. Without a globe the earlier thin rim behavior remains available.

Use rig.blend_weight over 0–1. At each step retopo.gaps compares the active skin triangles to the analytic sphere stored in bind space. The minimum signed distance in metres is globe_clearance. A negative value indicates intersection. Inspect nearest_face and the number of penetrating_faces deeper than 10 nanometres. If the globe protrudes, undo and revise depth or patch extent. Also inspect for excessive clearance and seams. The report tracks the original sphere, so moving or reshaping the visual sphere separately invalidates the comparison.

## Regression evidence

Both heads use the same underlying head generator and connectivity. The second changes width, height, depth, brow, cheeks and eye guides. Each trial samples both eyes at 21 equally spaced weights. The fixture requires minimum clearance in [0, 1) mm per eye per pose, peak stretch below 2×, closure gap below 10 nm, and zero penetrations, crossed pairs and opposed or collapsed triangles.

| Head | Minimum clearance | Weight at minimum | Peak stretch | Closed gap |
|---|---:|---:|---:|---:|
| 160 × 240 × 200 mm | 0.262 mm | 0.50 | 1.448× | < 10 nm |
| 176 × 216 × 180 mm | 0.384 mm | 0.50 | 1.428× | < 10 nm |

The first closure curve turned two wall triangles past 90 degrees. Squaring the sine falloff at the corners resolved both. As a negative control, change both depths in wide.jsonl from 0.076 to 0.080. Full closure then penetrates by about 0.505 mm. The native test also checks a single deliberately misplaced globe and rejection of an undersized sphere.

This is sampled clearance against a static proxy. It does not ensure continuous contact, tear-line anatomy, lid self-collision avoidance, or a fit on unrelated topology. Review additional poses and views before accepting an asset.
