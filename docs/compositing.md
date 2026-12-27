# Advanced compositing and finishing (M38, #277)

Reusable image-sequence finishing over versioned image sockets,
extending the style graph (#201) with AOV passes (#159), HDR
delivery (#170) and shot-manifest handoff (#282). Lighting and
geometry passes stay independently inspectable: every pass is a
declared socket, and depth / object-ID / motion channels ride
through color nodes untouched.

## Asset descriptor

A comp asset is stateless, like the M35 loop asset. `comp.bind`
compiles and validates it and pins a digest; `comp.render`
finishes one frame; `comp.inspect` verifies probes, sequences,
shots and regrades. Nothing is stored in the scene.

```json
{
  "width": 1920, "height": 1080,
  "data_window": [-16, -16, 1952, 1112],
  "fps_num": 24, "fps_den": 1,
  "start_frame": 1001, "frame_count": 120,
  "transfer": "linear", "primaries": "acescg",
  "alpha": "premultiplied",
  "passes": [
    {"name": "beauty", "kind": "beauty", "required": true},
    {"name": "depth", "kind": "depth", "required": false},
    {"name": "id", "kind": "id", "required": false}
  ],
  "nodes": [
    {"name": "src", "kind": "source", "pass": "beauty"},
    {"name": "bg", "kind": "constant", "color": [0.02, 0.03, 0.05, 1]},
    {"name": "comp", "kind": "over", "inputs": ["src", "bg"]},
    {"name": "graded", "kind": "grade", "inputs": ["comp"],
     "p": [0.0, 1.1, 1.05, 1.1, 1.05, 0.18]}
  ],
  "output": "graded",
  "cuts": [1049]
}
```

- **Sockets.** Each pass declares a kind (`beauty`, `diffuse`,
  `specular`, `depth`, `normal`, `id`, `motion`, `mask`,
  `custom`) which fixes its socket kind. Node inputs are checked
  against expected sockets (`color`, `mask`, `matte`, `depth`,
  `id`, `motion`, `normal`): a color image cannot silently stand
  in for depth, while depth/ID/motion sources may feed color
  nodes explicitly for visualization.
- **Data window** must contain the display window; overscan is
  where spatial nodes sample from. Pass data is sized to the data
  window; output is cropped to the display window.
- **Frame identity** is `start_frame .. start_frame+frame_count-1`
  at a rational fps. A render stating a different fps rejects as
  a mixed timebase.
- **Transfer** `linear|srgb|rec709|pq|hlg`, **primaries**
  `rec709|rec2020|p3|acescg` (converted through CIE XYZ D65),
  **alpha** `premultiplied|straight|none`. Straight input is
  premultiplied at source nodes; all working math is
  scene-linear premultiplied.

## Nodes

Parameters ride in `p[]`; `color` holds an RGB(A) value; `mode`
carries variants.

| kind | inputs | p slots |
| --- | --- | --- |
| `source` | 0 (`pass`) | — |
| `constant` | 0 (`color` straight RGBA) | depth, id |
| `over` | front, back | — |
| `merge` | a, b (`mode` add/multiply/screen/max/difference) | amount (add) |
| `mask_apply` | color, mask | invert (0/1) |
| `matte_key` | color (`color` = key) | tolerance, softness |
| `id_matte` | color | id value, tolerance |
| `luma_matte` | color | low, high |
| `depth_matte` | color | near, far, softness |
| `grade` | color [, mask] | lift, gamma, gain, saturation, contrast, pivot |
| `lut` | color | domain min, domain max, amount |
| `grain` | color (`seed`) | amount |
| `blur` | color | radius (integer) |
| `glow` | color | threshold, radius, amount |
| `dof` | color | focus depth, range, max radius |
| `depth_fog` | color [, depth] (`color` = fog) | near, far, density |
| `lens` | color | vignette, chromatic, distortion |
| `convert` | color (`mode` = `transfer:primaries`) | exposure stops |
| `temporal` | color | history weight, motion limit, depth limit |
| `clamp` | color | min, max |
| `alpha_convert` | color (`mode` straight/premultiplied) | — |
| `shuffle` | color (`mode` e.g. `bgra`, channels r/g/b/a/0/1) | — |

Invariants:

- **Zero alpha is zero color**, enforced at the single pixel
  write point and in `over` for invalid premultiplied input.
- **IDs, depth and motion are preserved** through color nodes;
  merges take auxiliary channels from the visible layer.
- **HDR is preserved** end to end. Only an explicit `clamp` node,
  a LUT domain, or a display transfer encode limits values.
- **Temporal history never crosses a cut** (asset `cuts`), a
  frame gap, or a disoccluded pixel (ID change, depth jump
  beyond the limit, or motion beyond the limit). Rejection is
  reported by reason with invalid-pixel counts.
- **Corrupt LUTs reject at bind**: a table must hold exactly
  `lut_size^3` finite RGB triples (size 2..17) or
  `lut_identity: true` generates the identity table. Sampling is
  trilinear over the declared domain.
- Grain is seeded by absolute pixel coordinates and frame, so
  tiled and full-frame renders agree bit for bit.

## Tiling and cache

`comp.render` with `tile_size` evaluates padded tiles (pad =
sum of spatial node radii) and compares against full-frame
evaluation, reporting `tile_max_diff`. Edge replication in
source cropping makes tile interiors match full-frame spatial
behavior exactly. Each tile gets a cache key from the asset
digest, pass digests, frame, tile rect and pad; pass
`known_cache_keys` to get hit accounting. Checkpoint ranges and
atomic sequence publication are verified in `comp.inspect`: a
sequence is publishable only when every frame is present with
matching transfer/primaries/size metadata, checkpoints cover
the range without overlap, and all checkpoints are complete.

## Shot handoff (#282)

`comp.inspect` with `shots` consumes a shot manifest
(`shot`, `start`, `end`, `handles`, `grade_digest`, `mean`,
`alpha_coverage`): frame numbering must be contiguous and cover
the asset range, alpha coverage must be in [0, 1], and mean
color continuity across each cut is measured against a
tolerance. With `changed_cut_frame`, only shots touching the
cut (expanded by transition handles) are listed for selective
re-render; source shots and grade overrides elsewhere are
preserved. `asset_b` compares a reopened/regraded asset:
nodes whose digest and upstream digests are unchanged reuse
cached tiles, so a regrade does not retrace unchanged passes.

## Limits

- Descriptor is not yet a persisted authored asset; pass data is
  supplied per render (bounded: display/data windows within
  512x512 and 65536 pixels, 64 nodes, 16 passes).
- Blur/glow/DOF are box-filter based; DOF mixes sharp and
  blurred by circle-of-confusion factor rather than gathering
  per-pixel kernels. Lens distortion is a radial warp with
  bilinear sampling; chromatic aberration is a radial channel
  shift.
- HLG is the BT.2100 OETF approximation; PQ maps scene 1.0 to
  10000 nits before exposure. Primaries conversion is a matrix
  transform (no gamut mapping).
- Temporal blending aligns history without motion-vector
  warping; validity gating is per-pixel.
- Independent visual review of finished broadcast/commercial
  packages and dedicated-hardware timing remain open for #277
  acceptance; no checkbox is closed by this slice.


