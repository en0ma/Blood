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

The measurements describe a single rendered frame. They do not validate
colour perception, every frame of the performance or any grading applied
after the render.
