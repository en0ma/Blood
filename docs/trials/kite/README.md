# Kite, an air-mail pilot

![Kite looks up, blinks and smiles](kite.gif)

Can a second character carry the [same performance](../performance/README.md)?
The key times and values are unchanged. This head needs different eye depth,
lid thickness, brow placement and lip spacing. The 48 frames in the loop
are Blood renders at 320 × 320 with four samples per pixel, encoded with
FFmpeg at 24 fps. The endpoint at frame 48 is measured separately.

## Design and result

![Original generated design reference](concept.jpg)

The generated concept above guided the silhouette, two-tone ears, goggles
and winged envelope. The scene contains no image planes or reference textures.
[Kite's native source](kite.blood.in) lofts 24 head sections, projects the
muzzle and replaces three patches with connected eyelid and mouth loops.
The eye highlights use material assignments on the rotating globes. The
goggle streaks are curved strips. The scarf, pin, ears, freckles and nose are
static geometry. The [camera request](camera.jsonl) supplies the three lights.

| Smile, frame 32 | Surprise, frame 14 |
| --- | --- |
| ![Front](front.png) | ![Oblique](turn.png) |

Both stills use the loop camera with width and height set to 512. Eye X
is 0 for the front and 0.38 m for the oblique view. Compared with the board,
the muzzle is wider and flatter, the eye openings are smaller and the cheek
markings have a sharper edge. The scarf rolls still intersect. This is a
facial study. It does not test moving accessories, a full-body rig, fur,
high-resolution sculpt transfer or identity after a post-rig edit.

## Open the animated project

Run from the repository root after building Blood. The [project](kite.json.gz)
has 42 objects including the hidden source and bind meshes, 25 materials
and 12 editable tracks. This renders the closed blink on frame 19.

```sh
folder=docs/trials/kite
work=$(mktemp -d)
gzip -dc "$folder/kite.json.gz" > "$work/kite.json"
{
  printf '{"jsonrpc":"2.0","id":2,"method":"project.open_file","params":{"expected_revision":0,"path":"%s/kite.json"}}\n' "$work"
  echo '{"jsonrpc":"2.0","id":3,"method":"animate.evaluate","params":{"expected_revision":133,"animation":0,"time":0.7916666666666666}}'
  echo '{"jsonrpc":"2.0","id":4,"method":"retopo.gaps","params":{"rig":0}}'
  cat "$folder/camera.jsonl"
} | ./app serve > "$work/response.jsonl"
tail -1 "$work/response.jsonl" | jq -r .result.image_base64 | base64 -d > "$work/blink.png"
```

## Rebuild from the model

Blood discovers source recursively. The two templates become a separate
entry point in a temporary directory so the main CLI stays intact.
Run the following from the repository root with Blood on PATH. The model
saves at revision 117. Opening it in a fresh session gives revision 118,
where [the clip](reaction.jsonl) starts. If edits change the revision count,
use the returned revisions for subsequent writes.

```sh
set -e
build=$(mktemp -d)
cp *.blood "$build/"
cp docs/trials/kite/main.blood.in "$build/main.blood"
cp docs/trials/kite/kite.blood.in "$build/kite.blood"
(cd "$build" && blood build && ./app)
{
  printf '{"jsonrpc":"2.0","id":1,"method":"project.open_file","params":{"expected_revision":0,"path":"%s/kite.json"}}\n' "$build"
  cat docs/trials/kite/reaction.jsonl
  echo '{"jsonrpc":"2.0","id":17,"method":"animate.evaluate","params":{"expected_revision":131,"animation":0,"time":0}}'
  printf '{"jsonrpc":"2.0","id":18,"method":"project.save_file","params":{"path":"%s/animated.json"}}\n' "$build"
} | ./app serve > "$build/replies.jsonl"
tail -1 "$build/replies.jsonl"
gzip -9nc "$build/animated.json" > "$build/kite.json.gz"
```

## Checks

Run `python3 tools/test_agent_alpha.py ServeTransport.test_facial_performance`.
The test opens the shipped project, evaluates the rig at 49 sample times
and renders the final pose. The observed minimum lid clearance was 0.484 mm.
Peak edge stretch was 1.9221× or less. Neither lid had a measurable gap
at frames 19 and 20 (tolerance 10⁻⁸ m). The mouth opened 8.56 mm at frame 14.
Mean lip corner lift reached 3.5 mm at frame 32. No sample reported crossed
pairs or opposed or degenerate triangles. These checks cover the measured
rig at sampled times. They do not certify all contacts between samples.
