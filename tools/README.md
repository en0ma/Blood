# Clients and production trials

Blood's native executable accepts JSON-RPC on standard input. After
`blood build`, try a request directly from the repository root.

```sh
echo '{"jsonrpc":"2.0","id":1,"method":"protocol.discover","params":{"limit":8}}' | ./app serve
```

Any agent that can launch a process and exchange JSON lines can use
this interface. The scripts here use Python for several different jobs.

| Role | Examples | What runs here |
| --- | --- | --- |
| Agent connections | [CLI](blood_agent.py), [MCP](blood_mcp.py), [HTTP](blood_http.py) | Start the engine, translate requests, manage transport and expose operations. These clients require Python. |
| Build and testing | [Build wrapper](blood_check.py), [integration tests](test_agent_alpha.py) | Manage compiler resources and exercise a real engine process from outside it. |
| Measurement | [Agent benchmark](agent_benchmark.py), [render timings](render_speed_measure.py) | Replay tasks, gather costs and compare results. |
| Creative trials | [Character](character_short.py), [Kite](kite_surface.py), [SOLA](sola_reveal.py) | Choose scene content and camera keys, issue commands, inspect results and test revisions. |

## What belongs in the engine?

Keep a particular character's proportions, poses and camera direction in
the trial. When several projects need the same geometric operation,
simulation, material behavior or diagnostic, expose it through Blood's
native registry with validation and an unrelated regression scene.

Kite supplies six brush strokes and the name of a mask marking each
eye. Blood finds the connected eye surfaces, protects the aperture rims,
calculates offsets and checks the posed mesh before installing a shape.

SOLA supplies a tint and reference thickness in a [material request](../docs/trials/sola/amber.jsonl).
The engine measures the ray's path through the material, computes attenuation
and saves the setting. Any client can issue the same operation.

See [agent setup](../docs/agent-alpha.md) and the
[benchmark responsibility breakdown](../docs/agent-benchmark.md#native-vs-python-split).

## Creative operations found in trials

| Trial and operation | What Blood provides today | Next proof or missing operation |
| --- | --- | --- |
| [Rider material detail](pbr_detail_feedback.py), measuring a close-up | `render.image.region_stats` replaces the client PPM parser, luma loop and gradient sort. The client chooses the crop and acceptance thresholds. | Compare identical crops before and after changing detail. Repeat on a product label. A gradient alone cannot distinguish texture from noise. |
| [Kite cheek edits](kite_surface.py) | Preview and commit several strokes together. The agent selects the silhouette and falloff. | A separate rigged box test protects a seam and exercises rejection and undo. |
| [Walk and smile](character_short.py) | Bind the joint and expression tracks together. Evaluate one walk animation before each simulation step. | Compare saved and reopened frame digests, ankle positions and cloth diagnostics. The two-joint regression checks batch rollback. |
| [Product reveal](sola_reveal.py) | Bind three camera tracks, then receive PNGs from one pinned sequence. | Compare with independent stills using the same shutter. The character trial also compares a restarted window to the full shot. |

### Sculpting several strokes

Pass these parameters to `rig.sculpt_preview`, inspect the response and
send the same parameters to `rig.sculpt_commit` at the same revision.
Use a rig with current bind topology. Commit adds one blend shape at
weight one. It rejects flipped faces, moved pins, excessive edge stretch
or failed optional contact probes.

```json
{"expected_revision":5,"rig":0,"max_edge_ratio":1.3,"lock_masks":["seam"],
 "strokes":[{"center":[0,1,0],"radii":[0.2,0.1,0],"delta":[0,0,0.01]}]}
```

Each of 1–32 strokes adds a bind-space displacement in metres multiplied
by exp(−Σ((position − center)/radii)²). A zero radius ignores that axis.
Optional `fade_from` and `fade_to` vectors define clamped ramps on each
axis. Equal endpoints disable that ramp. Each `fade_power` component
is 1 or 2 (default 2). The three ramps multiply.

A scalar vertex attribute marks membership wherever it has an authored
value, including zero. Use `mask` to restrict the edit, `lock_masks` to
exclude tagged vertices, `lock_components` to exclude whole connected
components reached from a tag and `protect` to pin individual IDs.
Inspect `affected`, `protected`, `peak_m`, `edge_ratio` and `within_limit`.
Edge measurements use the posed cage before subdivision.

### Binding multiple channels

Use `animate.bind` with `expected_revision`, `animation` and a `tracks`
array of 1–128 ordinary bindings. Each needs `channel`, `target` and
`layers`. Joint channels also need `joint`. The batch advances one
revision per track and returns the first binding index and total binding
count. Read the returned revision before the next edit. A failed track
leaves the whole batch unapplied.

### Retrieving sequence frames

```json
{"start_frame":8,"frame_count":3,"fps_num":8,"fps_den":1,"width":96,"height":120,"png_frames":true}
```

Synchronous `render.sequence` returns `png_frames[i]` as base64 alongside
`frames[i]` with its frame number and manifest digest. This works on
direct, temporal and GI paths. Omit the flag for the original manifest
response. The limit per request is 1,048,576 output pixels across all
frames. The engine holds the encoded window until the response is ready.

For camera-only shots, pin `expected_revision` across windows and resume
at the next absolute frame. Stop between windows to cancel. A fresh
window does not restore simulation or temporal denoiser history. Use
the existing job API for interruptible manifest work. PNGs are not
included in jobs or streams.

### Measuring a crop

Add this field to the parameters of `render.image` for PNG or PPM.

```json
{"region_stats":{"x":8,"y":4,"width":32,"height":16,"report_only":true}}
```

Coordinates start at the top left of the final display image. Width must
be at least two pixels and height at least one. The crop must fit.
Omit `report_only` to receive the image too. Use a separate request for
`readability`. Blood still renders the full frame.

The result contains pixel and horizontal pair counts, mean RGB in byte
units, and Rec. 709 weighted display luma mean and population standard
deviation in unit range. `grad_p50` and `grad_p90` select zero-based ranks
floor(0.5 N) and floor(0.9 N) of the N absolute horizontal luma differences.
No pair spans a row. Compare with exposure, sampling and camera fixed.
