# Visible details can lose contrast

The [camera sweep](visibility.md) showed that all six surface-bound
freckles were geometrically visible. Do their colours separate from the
cheeks under the actual lights? For this trial we chose a display-luma
difference of 0.10 across at least half of each spot's boundary pairs
and a minimum of eight centre-ray pixels. These thresholds are specific
to this shot.

| Original material | Darker material candidate |
| --- | --- |
| ![Six surface-bound spots](follow-front.png) | ![Darker spots on the same face](readable.png) |

| Object | Pixels in both versions | Original passing pairs | Darker passing pairs |
| --- | ---: | ---: | ---: |
| 9 | 31 | 83% | 92% |
| 10 | 25 | 86% | 95% |
| 11 | 29 | 71% | 92% |
| 20 | 25 | 36% | 91% |
| 21 | 25 | 75% | 88% |
| 22 | 22 | 45% | 82% |

The two weak spots are on the viewer's right. Their mean absolute luma
differences were already above 0.10. A few high-contrast edges can raise
a mean while most of the boundary is difficult to distinguish. Counting
passing pairs reveals this difference. The darker version changes the
character's look, so compare both images before approving a direction.

## Replay

1. Reopen the [bound sculpt](contacts.md) at revision 141. Use frame
   zero with the front eye at [0, 0.035, 0.67] in [camera.jsonl](camera.jsonl),
   width and height 512, four samples and exposure 1.
2. Add the contents of [readability.json](readability.json) as the
   `readability` parameter to `render.image`. The same render produces
   the pixels and measurements. Set `report_only` to true inside the
   request's readability object for a smaller reply during iteration.
3. On a copy issue the following edit, then repeat the same render
   at revision 142. The six spots share material 22. Its new linear
   base colour scales the original by 0.28. Geometry, lighting, camera
   and roughness stay fixed.

```json
{"jsonrpc":"2.0","id":1,"method":"material.update","params":{"expected_revision":141,"material":22,"base":[0.1512,0.02548,0.0042]}}
```

## Other failure modes

With the original material at exposure 0.01, all six spots kept their
pixel counts but none of their pairs passed. The low values on both
sides prompted a fill-light check. Exposure was the known cause in this
control. Treat suggestions as experiments and compare the results.

For a separate moving box, run
`python3 tools/test_agent_alpha.py ServeTransport.test_render_readability`
after `blood build`. At a 0.4 s shutter the centre mask still covered
16 pixels, but none of 16 boundary pairs reached the test's 0.18 threshold.
At 0.02 s all 16 did. Average shutter displacement fell from 19.10 to
0.95 pixels. The test also checks the weakest pair against actual PPM
bytes and compares a row-chunked job with a one-shot render.

## Check the material through the performance

Run `python3 tools/kite_readability.py` from the repository root after
`blood build` with Python 3.10 or newer. The script rebuilds the bound
sculpt from the shipped project and cheek guides in a temporary directory.
It opens a fresh copy for each material and evaluates animation 0 at 24 fps.
Both runs use the front camera and lighting above. Each pose uses a full
512 × 512 render at four samples per pixel. Report-only mode keeps the
replies small but still shades the image.

Pass frame numbers to narrow the check, for example
`python3 tools/kite_readability.py 14 19`. To test all 49 samples including
the loop endpoint, use `python3 tools/kite_readability.py $(seq 0 48)`.
This costs two renders per frame.

The JSON lists failures by material and frame. Each sample gives the
original and darker counts of passing pairs for one object. Divide by
`edge_pairs` for the fraction when a boundary exists. Check the status
first because a missing or undersized spot can also fail. The comparison
stops if object order, covered pixel counts or boundary counts differ
between materials.

### Five sampled poses

| Frame | Pose | Original failing objects | Lowest passing fraction with darker material |
| ---: | --- | --- | --- |
| 0 | Start | 20, 22 | 18/22 (object 22) |
| 14 | Open jaw | 20 | 18/22 (object 22) |
| 19 | Blink | 20, 22 | 23/32 (object 11) |
| 32 | Smile | 20, 22 | 14/26 (object 22) |
| 48 | Loop endpoint | 20, 22 | 18/22 (object 22) |

The original had 9 weak boundaries in 30 object-frame checks. The darker
candidate had zero. Pixel and boundary counts matched between versions
for every check. At frame 32, object 22 cleared the required 13 pairs by
just one pair. Review the surrounding smile frames before approving the
whole shot. These samples leave 44 frames unchecked and cannot establish
perceptual quality or predict contrast after external grading.
