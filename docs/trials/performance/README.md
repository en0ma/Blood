# Reaction · a two-second facial performance

![Blood render of the glance, blink and smile](reaction.gif)

The character notices movement, looks over, opens their mouth, blinks and smiles. The source is the [independent OBJ blockout](../socket/README.md). The eyelids, brow strips, jaw and lip controls deform in the same rig. All 48 frames were rendered separately in Blood at 192 × 192 and 24 fps. FFmpeg encoded the silent preview. The endpoint at frame 48 is tested but omitted from the loop.

## Start with the editable clip

[reaction.json.gz](reaction.json.gz) contains a compressed Blood project with one animation and 12 editable tracks, saved at frame zero. [reaction.jsonl](reaction.jsonl) builds the same rig and clip from the embedded mesh. Use a build that supports rig.shape.N. The camera and lights are supplied by [camera.jsonl](camera.jsonl).

To render the surprise pose from the repository root after building Blood, run

```sh
trial=docs/trials/performance
{
  cat "$trial/reaction.jsonl"
  echo '{"jsonrpc":"2.0","id":17,"method":"animate.evaluate","params":{"expected_revision":36,"animation":0,"time":0.5833333333333334}}'
  echo '{"jsonrpc":"2.0","id":18,"method":"retopo.gaps","params":{"rig":0}}'
  cat "$trial/camera.jsonl"
} | ./app serve | tail -1 | jq -r .result.image_base64 | base64 -d > /tmp/reaction.png
```

For the saved project, decompress it with `gzip -dc "$trial/reaction.json.gz" > /tmp/reaction.json`. Use project.open_file on that path with expected_revision 0 in a fresh session. Read the new revision before evaluating any frame. Use animate.inspect to locate the tracks, animate.sample to preview weights, animate.evaluate to pose the rig and retopo.gaps to inspect the actual result.

## Author the controls

Set performance to true on retopo.apertures. A fitted socket returns a brow_shape and the lift patch adds seal_shape and round_shape. A weight of 1 closes the resting lip gap when the jaw is neutral. Rounding narrows the lips and moves them forward. The original shape IDs control the blink or smile. Use IDs from the operation result for each new cage.

| This clip | Target | Motion |
|---|---|---|
| rig.rotation.y and rig.rotation.x | Rig 0, joints 2 and 3 | Timed glance and return |
| rig.rotation.x | Rig 0, joint 1 | Jaw opening in radians |
| rig.shape.0 and rig.shape.2 | Rig 0 | Independent blinks |
| rig.shape.1 and rig.shape.3 | Rig 0 | Staggered brow raise |
| rig.shape.4 | Rig 0 | Smile |
| rig.shape.5 | Rig 0 | Lip seal |
| rig.shape.6 | Rig 0 | Lip rounding |

The new shape channel works on existing blend shapes too. N is a zero-based shape ID on the target rig. Omit joint for these tracks. Evaluation applies all weights and joint poses before skinning each affected rig once. Values outside the engine's existing −4 to 4 range reject the whole evaluation. The example uses mostly 0–1 with a brief negative brow weight.

## Evidence and limits

The regression evaluates frames 0–48 and reopens the project in a new process to seek to 32, 7, 19, 14, 48 and 0. IDs and counts must match exactly. Floating-point comparisons allow 1e-12 for joint rotation conversion.

| Frame | Observed result |
|---|---|
| 0 and 48 | Sealed lips, eyes open |
| 14 | Central mouth separation 16.82 mm |
| 19–20 | Both lids closed within 10 nm |
| 32 | Lip corners lifted 4 mm, central gap 10.11 mm |

The smallest sampled globe clearance was 0.375 mm. Maximum edge stretch was 1.87× at frame 19. No sampled triangle failed the normal check and no paired edges crossed. These checks cover one head and discrete poses. The eyes and brow timing make the glance easier to read, but the face is faceted and the mouth is an opening without teeth, tongue or detailed lip anatomy. No independent viewer study or speech synchronization was performed.

```sh
blood test -k A30
python3 tools/test_agent_alpha.py ServeTransport.test_facial_performance
```
