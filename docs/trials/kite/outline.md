# Fitting Kite’s ears in two views

Can an agent improve the drawn silhouette from two fixed cameras without
moving the roots or changing the facial performance? This trial starts
from [the eye revision](kite.json.gz). The first view looks straight at
Kite. The second moves the camera 0.38 m along X while leaving the
target, focal length and 512 × 512 frame unchanged.

| View | Start | Fitted |
| --- | --- | --- |
| Front | ![Original front](after.png) | ![Fitted front](fit-front.png) |
| Oblique | ![Original oblique](oblique.png) | ![Fitted oblique](fit-oblique.png) |

## Reference and constraints

I marked the visible edges and tips by hand on the
[concept board](concept.jpg), measured at 1024 × 512. The front uses
the [eye trial registration](README.md). For the oblique view I used
the nose and approximate head width to map board positions to
`u = 192 + 0.82(x − 666)`, `v = 312 + 0.82(y − 329)`. These are drawing
guides, not calibrated photographs. Neither alignment is fitted during
the search. Both views contribute to the objective, so this is not a
held-out test.

The [replay](outline.jsonl) contains every retained target. For each ear,
vertex 1 is the tip landmark. The other rows compare the projected outer
edge of that ear in isolation. The starting far ear did not intersect
the row at board y = 34 or the column at x = 725. The command rejected
that request. I excluded those two samples from both versions of the
oblique comparison. The remaining eight far-ear samples include the
tip. Other ear and view pairs use ten samples each.

Both ears are leaf objects. I pinned evaluated vertex 0 at the base of
each ear, constrained local X and Y scale changes to ±14% and ±15%,
locked Z scale and limited displacement along Z to 0.25 times the
distance along Y from the pivot. The anchor protects one point. It does
not guarantee that the entire attachment stays fixed.

## Measured result

Each entry is RMS distance in pixels over the same retained samples.
For the scale-only comparison I removed the optional shear parameter
and repeated each preview on the original project.

| Object and view | Start | Scale only | Scale and shear |
| --- | ---: | ---: | ---: |
| 19, front right | 12.17 | 12.11 | 8.26 |
| 19, oblique near | 20.99 | 14.68 | 11.66 |
| 8, front left | 7.16 | 7.08 | 7.14 |
| 8, oblique far | 51.65 | 48.46 | 42.34 |

The right ear gained about 11% in height and tilted back. The other ear
gained about 6% in height. Its front error barely changed. Its oblique
top contour is still about 83 pixels below one guide, even after fitting.
This could reflect a different camera, a stylized change between drawings,
or an ear shape the allowed edits cannot reach. A lower RMS alone does
not resolve those possibilities. Inspect the reference and attachment
from another angle before accepting the silhouette.

## Replay

Build Blood and run from the repository root. The first and third
requests preview each edit. The second and fourth apply the returned
transform with its original revision guard. For a different asset, use
the live preview's set_transform payload and inspect the discrepancies
before deciding to commit.

```sh
folder=docs/trials/kite
work=$(mktemp -d)
gzip -dc "$folder/kite.json.gz" > "$work/head.json"
{
  printf '{"jsonrpc":"2.0","id":0,"method":"project.open_file","params":{"expected_revision":0,"path":"%s/head.json"}}\n' "$work"
  cat "$folder/outline.jsonl"
  printf '{"jsonrpc":"2.0","id":5,"method":"project.save_file","params":{"path":"%s/fitted.json"}}\n' "$work"
} | ./app serve > "$work/results.jsonl"
jq 'select(.id == 1 or .id == 3) | .result | {scale,shear,views}' "$work/results.jsonl"
```

Run `python3 tools/test_agent_alpha.py ServeTransport.test_multiview_ear_fit`.
This compares previews with committed and reopened geometry, verifies
both pivots, checks scene records outside the two local transforms and
compares facial deformation reports at 49 sample times.
