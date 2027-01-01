# Kite, an air-mail pilot

![Kite looks up, blinks and smiles](kite.gif)

Can a second character carry the [same performance](../performance/README.md)?
The key times and values are unchanged. This head needs different eye depth,
lid thickness, brow placement and lip spacing. The 48 frames in the loop
are Blood renders at 320 × 320 with four samples per pixel, encoded with
FFmpeg at 24 fps. The endpoint at frame 48 is measured separately.

See the [two-view ear study](outline.md) for a constrained edit of this saved project.
The [chin study](sculpt.md) edits a connected region of the rigged face.
The [cheek study](region.md) fits both silhouettes directly from two concept crops.
The [attachment study](contacts.md) keeps six freckles on the moving face.
The [visibility study](visibility.md) checks both cameras across the performance.
The [readability study](readability.md) checks the rendered colours of those details.

See the [portrait study](portrait/README.md) for the revised smile, eye direction, ears, materials and studio lights.

The [surface study](surface/README.md) rounds the cheeks on the animated portrait and tests face materials through subdivision.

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

## Revising the eyes against the drawing

| Original, frame 0 | Revised, frame 0 |
| --- | --- |
| ![Before](before.png) | ![After](after.png) |

I marked the four extremes of each eye opening on the front drawing at
1024 × 512. The image-right eye uses (378,292), (337,253), (296,292),
(337,329). The other uses (244,292), (202,253), (161,292), (202,329).
I aligned the facial centerline and nose height by hand and scaled by
0.86 using the approximate ear span. The mapping into the 512 × 512
render is `u = 256 + 0.86(x − 269)`, `v = 324 + 0.86(y − 329)`. These
are approximate artistic targets. I kept that alignment and the camera
fixed through both measurements. The frame-zero stills use the front
camera described above.

The [query](landmarks.jsonl) uses object 2, the evaluated face. Each rim
starts at its positive-X corner and has 32 samples. The four correspondences
per eye use offsets 0, 8, 16 and 24 from vertices 1971 and 2195. This works
because these revisions have identical connectivity. If you change ring
counts or topology, recover the new rim_start and count from retopo.apertures.

| Measurement | Original | Revised |
| --- | ---: | ---: |
| RMS over eight points | 20.29 px | 8.37 px |
| Largest distance | 30.33 px | 13.10 px |
| Points beyond 5 px | 6 | 6 |
| Open lid gap | 24 mm | 31.6 mm |
| Minimum globe clearance across the clip | 0.484 mm | 0.309 mm |
| Peak edge stretch | 1.922× | 1.956× |

The strongest residual was downward at both lower lids. I lowered the
socket centers 7 mm, widened the openings, increased globe radius and
reworked the cheek and brow sections to leave room for the blink.
The optional retopo.apertures socket parameter `lower_linear` ranges
from 0 (original easing) to 1 (uniform travel across the lower bands).
Kite uses 0.85. The rig stores the resulting blend shape. The clip keys
and upper-lid falloff did not change. A larger opening reduced clearance,
so check the entire motion before accepting an edit. Six points remain
outside tolerance. Projection alone cannot tell whether fur covers a lid
or whether a new expression reads well from another viewpoint.

From the repository root, compare the two saved models in separate sessions.

```sh
folder=docs/trials/kite
work=$(mktemp -d)
for version in before kite; do
  gzip -dc "$folder/$version.json.gz" > "$work/head.json"
  {
    printf '{"jsonrpc":"2.0","id":2,"method":"project.open_file","params":{"expected_revision":0,"path":"%s/head.json"}}\n' "$work"
    cat "$folder/landmarks.jsonl"
  } | ./app serve | tail -1 | jq '.result | {rms_px,max_px,outside,largest:.worst[0]}'
done
```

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

Run `python3 tools/test_agent_alpha.py ServeTransport.test_kite_reference_fit ServeTransport.test_facial_performance`.
The test opens the shipped project, evaluates the rig at 49 sample times
and renders the final pose. The observed minimum lid clearance was 0.309 mm.
Peak edge stretch was 1.9564× or less. Neither lid had a measurable gap
at frames 19 and 20 (tolerance 10⁻⁸ m). The mouth opened 8.56 mm at frame 14.
Mean lip corner lift reached 3.5 mm at frame 32. No sample reported crossed
pairs or opposed or degenerate triangles. These checks cover the measured
rig at sampled times. They do not certify all contacts between samples.
