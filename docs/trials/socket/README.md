# Guided eye socket trial

The OBJ embedded in the first request of [grid.jsonl](grid.jsonl) is an independent head blockout. Twenty cross sections use hand-authored facial depth rows, a separate rounded back, alternating triangle diagonals and two cap fans. It has no dependency on head.create. Blood's modeling.shells reports one closed vertex-manifold shell, 722 vertices, 1,440 triangles and no pinch vertices. The same OBJ is in [broad.jsonl](broad.jsonl) with a wider selection. [base.jsonl](base.jsonl) uses head.create as a control.

## Look at the corner as well as the boundary

| Input | Straight | Profile | Straight closed | Profile closed |
|---|---|---|---|---|
| Imported, 24 edges | ![Rest](gridold4.png) | ![Rest](gridnew4.png) | ![Closed](gridold10.png) | ![Closed](gridnew10.png) |
| Imported, 28 edges | ![Rest](broad_gridold4.png) | ![Rest](broad_gridnew4.png) | ![Closed](broad_gridold10.png) | ![Closed](broad_gridnew10.png) |
| Default, 16 edges | ![Rest](baseold4.png) | ![Rest](basenew4.png) | ![Closed](baseold10.png) | ![Closed](basenew10.png) |

All close-ups use the same Blood camera and lighting. On the imported head I prefer the wider guide. Moving the inner border from 15 to 8 mm off the midline gives the lid more room to meet the nose. The narrower guide has a better average boundary angle but a sharp triangular pinch inside the patch. The default head still has a deep shadow near the nose. None of these simple blockouts demonstrates final character quality.

## Author and revise

Start with [a fitted globe](../lids/README.md). Use four to eight rings. The example uses six and adds this field to each close patch.

```json
{"socket":{"brow":0.00085,"fold":0.00045,"lower":0.0006}}
```

All three parameters are local metres in [0, radius/4]. The brow raises the upper orbital ridge, fold recesses the upper lid crease and lower lifts the lower roll toward +Z. The profile follows the original surface near the boundary and eases into the margin. At closure a fourth-power sine taper limits excess upper lid travel near the corners. Omit socket to retain the straight bands and original motion.

For new fitted lids, retopo.gaps reports boundary_mean_deg and boundary_peak_deg. These are the unweighted mean and largest angle between the two posed triangle normals incident to each preserved patch edge. Older saved rigs without boundary tags omit these fields. Inspect both numbers, globe clearance, normal failures, stretch and close-ups. If the corner pinches, undo and widen the spans before increasing the fold. Large offsets can drive the lid through the eye.

## Sampled results

The transport test compares both eyes at 21 weights per selection. The two angle columns give the largest observed per-eye mean and peak, in degrees. Arrows compare straight bands with the profile using the same guide and ring count.

| Selection | Mean | Peak | Minimum profile clearance | Peak edge stretch |
|---|---:|---:|---:|---:|
| Imported, 24 | 17.56 → 8.48 | 52.10 → 33.53 | 0.358 mm | 1.48× → 1.62× |
| Imported, 28 | 17.01 → 10.56 | 41.78 → 33.04 | 0.377 mm | 1.48× → 1.62× |
| Default, 16 | 32.37 → 17.45 | 66.20 → 51.02 | 0.269 mm | 1.45× → 1.58× |

Both imported straight guides had two opposed wall triangles at closure. All three profiles reached a gap below 10 nm with zero opposed or collapsed triangles, crossed pairs or detected globe penetration at the sampled poses. The profile increased peak stretch. The checks cover supplied frontal patches on two mesh layouts and a static sphere. They do not establish collision freedom between samples, general fitting on arbitrary sculpts or detailed canthus anatomy.

## Replay from the repository root

```sh
trial=docs/trials/socket
./app serve < "$trial/broad.jsonl"
head -1 "$trial/grid.jsonl" | jq -r .params.data > /tmp/socket-head.obj
for n in 4 10; do
  { head -n "$n" "$trial/broad.jsonl"; cat "$trial/camera.jsonl"; } |
    ./app serve | tail -1 | jq -r .result.image_base64 | base64 -d > "/tmp/socket-$n.png"
done
jq -c 'if .method=="retopo.apertures" then del(.params.patches[].socket) else . end' "$trial/broad.jsonl" | ./app serve
blood test -k A28
python3 tools/test_agent_alpha.py ServeTransport.test_socket_profiles
```
