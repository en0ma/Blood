# Sculpting a chin after rigging

The [two-view ear trial](outline.md) changed independent parts. Here
the edit touches the animated face itself. Both trials start from
[kite.json.gz](kite.json.gz) so you can inspect each change separately.

| Pose | Before | With the sculpt |
| --- | --- | --- |
| Front | ![Original front](after.png) | ![Revised front](chin-front.png) |
| Oblique | ![Original oblique](oblique.png) | ![Revised oblique](chin-side.png) |
| Smile | ![Original smile](front.png) | ![Revised smile](chin-smile.png) |

I chose vertex 0 on the front chin ring as a handle and used the same
camera registration as the ears. On the 1024 × 512 drawing I picked
(269,403) and (700,392) as approximate chin targets. The scarf partly
hides the chin. Reprojection of this handle measures a specific design
choice, not the accuracy of the whole visible outline.

The [requests](sculpt.jsonl) pin sideways movement. I tried brush radii
of 42, 52, 60, 68 and 75 mm. The 60 mm brush achieved the smallest
errors while respecting the 1.35 edge ratio limit. A larger radius
included more of the tightly spaced geometry near the protected mouth,
which restricted travel. The selected shape moved the handle 3.13 mm
down and 14 mm forward, reaching the allowed forward limit.

| Frame-zero measurement | Original | Sculpted |
| --- | ---: | ---: |
| Front handle error | 10.40 px | 2.18 px |
| Oblique handle error | 14.55 px | 5.19 px |

The change is most apparent in the contour and shading above the scarf.
Both views participated in the fit. The operation does not check scarf
intersections, and a closer pixel match does not establish a better design.

## Replay

After building Blood, run from the repository root. The first request
in the file is a preview. The second repeats the same inputs to commit
the correction at the same revision. When editing your own model,
review the preview before sending the commit.

```sh
work=$(mktemp -d)
folder=docs/trials/kite
gzip -dc "$folder/kite.json.gz" > "$work/face.json"
{
  printf '{"jsonrpc":"2.0","id":0,"method":"project.open_file","params":{"expected_revision":0,"path":"%s/face.json"}}\n' "$work"
  cat "$folder/sculpt.jsonl"
  printf '{"jsonrpc":"2.0","id":3,"method":"project.save_file","params":{"path":"%s/sculpted.json"}}\n' "$work"
} | ./app serve > "$work/results.jsonl"
jq 'select(.id == 1 or .id == 2)' "$work/results.jsonl"
```

The new shape is 7 on rig 0. Open the saved project in a fresh session
and use `rig.blend_weight` at revision 135 to compare weights 0 and 1.
Setting weight 0 restores the original output positions at frame zero.
The face, weights and animation tracks remain editable.

## Checks

Run `python3 tools/test_agent_alpha.py ServeTransport.test_reference_sculpt`.
At frame zero, 306 of 5,463 output vertices changed and all 96 tagged
rim vertices were preserved, including 32 inside the brush. A separate
vertex comparison at all 49 samples found the same 306 changed vertices
and 5,157 exact matches each time. The largest ratio of old to new edge length
or its reciprocal was 1.2991 or less. After reopening, 49 samples of the
animation retained positive eye clearance, full blinks at frames 19 and
20, 8.56 mm mouth opening at 14 and 3.5 mm lip corner lift at 32.
Peak stretch relative to bind stayed below 1.957×. No sample reported
a crossed pair or an opposed or degenerate triangle. These checks do
not cover the intervals between sample times.
