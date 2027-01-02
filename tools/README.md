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

For example, Kite's cheek offsets are calculated in Python from the bind
vertices. That calculation is specific to the portrait. A general
falloff brush that accepts a region, preserves boundaries and reports
the displacement would belong in Blood.

SOLA supplies a tint and reference thickness in a [material request](../docs/trials/sola/amber.jsonl).
The engine measures the ray's path through the material, computes attenuation
and saves the setting. Any client can issue the same operation.

See [agent setup](../docs/agent-alpha.md) and the
[benchmark responsibility breakdown](../docs/agent-benchmark.md#native-vs-python-split).

## Creative operations found in trials

| Trial and operation | What Blood provides today | Next proof or missing operation |
| --- | --- | --- |
| [Rider material detail](pbr_detail_feedback.py), measuring a close-up | `render.image.region_stats` replaces the client PPM parser, luma loop and gradient sort. The client chooses the crop and acceptance thresholds. | Compare identical crops before and after changing detail. Repeat on a product label. A gradient alone cannot distinguish texture from noise. |
| [Kite cheek edits](kite_surface.py), applying several masked falloffs | `head.cheek_edit` targets one topology. `rig.sculpt_preview` supports a protected brush or silhouette fit. | Extend preview and commit to accept a list of anisotropic brush strokes on named masks. Report moved and protected vertex counts, maximum displacement and edge stretch. Prove the same strokes can shape a padded prop while preserving its seam. Keep the cheek design in the trial. |
| [Walk and smile](character_short.py), issuing joint poses per frame | `animate.bind` already supports rig channels and shape weights. | Bake the authored gait into tracks and compare joint positions, smile and garment contacts at fixed frames on two rigs. Measure authoring cost before adding a batch track operation. Keep timing and acting choices in the client. |
| [Product reveal](sola_reveal.py), rebuilding a scene per output frame | `render.sequence` evaluates a pinned scene and returns manifests. A client can also reuse one serve session for multiple image requests. | Test session reuse first. For long shots, expose bounded frame retrieval from a pinned sequence with frame index and digest. Match individual PNGs on a turntable and a character shot, including cancellation and resume. |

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
