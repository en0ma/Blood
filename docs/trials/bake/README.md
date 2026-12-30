# Sculpt detail transfer on the Sentry tail

Refs #536, #539 and #540. This is a deterministic replay of an existing
production cage. It tests detail projection, not automated retopology.

Start with the [original Sentry project](../tail/A/sentry.json.gz).
The [fixture](tail.jsonl) checks the existing UVs, duplicates the hidden
bind mesh, subdivides the copy once, then sculpts a 3 mm grab with a
35 mm brush. Source 3 has 15,536 evaluated triangles. Target 0 keeps
its 3,884 triangles, UVs and rig. Visibility of the two meshes is irrelevant.

## Reproduce

Run from the repository root after building Blood.

```sh
work=$(mktemp -d)
gzip -dc docs/trials/tail/A/sentry.json.gz > "$work/tail.json"
./app project open "$work/tail.json" docs/trials/bake/tail.jsonl > "$work/results.jsonl"
blood test -k A29
python3 tools/test_agent_alpha.py ServeTransport.test_tail_bake_fresh_process
```

The CLI test saves the sculpt, reopens it in a fresh process, repeats the
projection and compares both PNGs and the evidence record with the first
run. It uses file transport because the sculpt project exceeds 1 MiB.
The native tests cover a calibrated plane, a mirrored sloped surface,
overlap, reversed faces, two sheets, stale reads, sculpt invalidation
and undo. The plane tolerance is 1e-9 m. The transfer criterion here is
one unambiguous hit for every covered texel, with no missing pixels.

## Result at 128 × 128

| Half distance | Covered | Hits | Misses | Multiple surfaces | Response bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.5 mm | 13,268 | 13,148 | 120 | 0 | 451 |
| 7 mm | 13,268 | 13,079 | 6 | 183 | 573 |
| 1.5 mm, retry misses at 7 mm | 13,268 | 13,262 | 6 | 0 | 57,905 |

The last response includes both maps. Counts include the JSON-RPC
envelope and newline. The wider pass recovered 114 misses. Six remain,
so the transfer fails the coverage criterion. The first missing sample
is at column 91, row 94 on target face 3229. Check the thorn and cage
alignment before approving any rebake. Increasing distance globally can
pick up the opposite side of the tail.

| Tangent normals | Packed displacement and validity |
| --- | --- |
| ![Tangent normals](normal.png) | ![Packed displacement](displacement.png) |

## Public operation

```json
{"jsonrpc":"2.0","id":9,"method":"uv.bake","params":{"source":3,"object":0,"size":128,"distance":0.0015,"retry_distance":0.007,"x":91,"y":94,"expected_revision":7200}}
```

The reader uses the evaluated source alone. It rasterizes the current
unsubdivided target UVs at pixel centers, with V increasing upward and
pixel rows increasing downward. Coordinates are zero-based. Supply both
x and y for one correspondence, including face IDs and barycentric
weights in triangle vertex order on a hit. The query recomputes the map.
The default report omits dense data and gives the first witness per
failure type. Set maps to true for base64 RGB8 PNGs.

- **normal_png** uses linear data. Decode XYZ as 2 × channel / 255 − 1
  and normalize. The frame uses geometric face normals, tangent along
  increasing U and bitangent oriented toward increasing V. No smoothing,
  MikkTSpace matching, seam padding or color conversion is applied.
- **displacement_png** stores signed world metres as
  (256 × R + G − 32768) × range_m / 32767. Positive is outward.
  The blue byte is 255 for a hit, 0 for unused, 1 for a miss, 2 for UV
  overlap, 3 for separate intersections and 4 for a reversed source.
  Ignore both map values where blue is not 255.
- **workflow_bake** can be passed as bake to workflow.inspect with the
  same target and profile. Keep it alongside the files. The map digest
  is FNV-1a 64 over the normal PNG bytes followed by the displacement
  PNG bytes. Update it after external changes. A matching record can
  still describe an incomplete projection. Always check complete.
  The record is omitted if the workflow fingerprint budget is exceeded.

Projection uses a symmetric interval along the target face normal.
The first intersections from opposite ends must agree within 1e-9 m.
Retry applies only to misses, never to known conflicts. It sets the
encoding range for the entire map. The test cannot distinguish coincident
layers or guarantee the intended surface when only one sheet is in range.
Coverage is sampled, so subpixel geometry and overlaps can be missed.
Bounds are 1–256 pixels per side, 262,144 evaluated triangles per mesh,
8,388,608 candidate pixels across target UV boxes, one UV tile and
1e-6–1000 m half distance. No persistent correspondence cache, custom
cage, exclusion masks, selective rebake or lit playback comparison yet.
