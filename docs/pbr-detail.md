# Procedural PBR surface detail (`blood-pbr-detail/1`)

Flat authored colours read as clay. This layer gives every material
deterministic micro-structure — albedo variation, roughness variation
and normal detail — evaluated in world or object space (`anchor: "world"|"object"`;
object-anchored detail travels with the object transform
instead of sliding through world space), triplanar where planar
structure matters, so it needs no UVs and is identical in the still
renderer, GI, previews and `render.compare`. Implementation:
`pbr_detail.blood`, tests: `pbr_detail_tests.blood`, feedback loop:
`tools/pbr_detail_feedback.py`. Issues #419/#421.

## Kinds

| kind | structure |
|---|---|
| `skin` | pore pits, hemoglobin mottling, oily-patch roughness |
| `fabric` | triplanar plain weave (over-under), fibre fuzz |
| `asphalt` | aggregate in binder, tar-patch rectangles, oil darkening, cracks |
| `paint` | orange peel, sparse metallic flake, colour flop |
| `metal` | brushed lines, sparse scratches |
| `hair` | strand clumps, per-clump tint/roughness spread |
| `rubber` | mould grain, scuff patches |
| `concrete` | aggregate, air pores, form streaks, staining |
| `foliage` | leaf clumps, deep shadow gaps, warm sunlit tips |
| `bark` | furrow plates, dark cracks, fibre grain |
| `masonry` | running-bond brick courses, recessed mortar, per-brick tint, weathering streaks |
| `none` | flat legacy material (exact identity) |

Each kind is sampled at three scales at once (low-frequency
mottling, mid structure, micro grain), seeded by integer hashing:
same seed + world point = same surface across frames, processes and
save/reopen; different seeds never share a pattern.

## Authoring

```json
{"method": "material.create", "params": {
  "expected_revision": 0, "base": [0.02, 0.42, 0.58],
  "roughness": 0.85,
  "detail": {"kind": "fabric", "seed": 17}}}
```

`detail` fields: `kind`, `scale` (micro features per metre, 1..20000;
weave pitch is `1/scale` metres), `seed`, `albedo_amount`,
`roughness_amount`, `normal_amount` (0..1; 0 disables that channel
exactly), `anchor` (`world` default, or `object`), plus mask
shading `wear_amount`/`dirt_amount`/`panel_amount`,
`panel_spacing`/`panel_width`, `height_lo`/`height_hi`
(see field-detail.md). Omitted fields take the kind preset; on `material.update`
omitted fields keep the current detail when the kind is unchanged,
and `{"kind": "none"}` clears it. `material.inspect` reports the
stored detail. Invalid kind/amounts reject with the scene unchanged.

The visible assembly (`interaction.assemble`) assigns detail to all
19 materials (fabric shirt/pants/shoes, skin, hair, paint frame,
rubber wheels, metal crank, asphalt road, foliage verge/hedge, paint
dashes/windows, concrete sidewalk, masonry buildings) with per-part seeds, and
reports `materials` IDs for inspection.

Detail layers over everything else: image maps, UV patterns and
shade graphs all resolve first, then detail modulates albedo and
roughness and perturbs the shading normal (composing with normal /
height maps). It persists in `blood-project/1` (omitted when `none`,
so older documents are byte-identical) and participates in the
evaluation stamp, so a detail edit dirties exactly its material.

## Measuring instead of eyeballing

- `pbr_detail_spread(detail)` (native) reports albedo / roughness /
  height spread over a deterministic grid — a flat surface measures 0.
- `tools/pbr_detail_feedback.py ENGINE` assembles the rider, inspects
  every material's detail through the protocol, renders close-ups
  (PPM), measures per-region pixel variance, and runs
  `render.compare` + `quality.compare` (identical passes, injected
  faults fail). Flat regions fail the loop; that failure list is the
  repair list for the next iteration.

## Limits

Procedural micro-structure, not scanned texture: extreme close-ups
will not match a photograph of a specific sample. World-anchored detail is a function of world position; author
`anchor: "object"` so a moving object carries its pattern with
it (evaluated local space, so deformation still moves it). Independent visual review (L6) remains
open — rendered frames are evidence for that review, not a
substitute.

