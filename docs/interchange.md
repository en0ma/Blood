# Interchange and scene persistence (M13, issue #116)

Implemented in `interchange.blood`, exposed natively on `Scene` and through
the agent protocol as `io.export` / `io.import`.

## Formats

| Format | Export | Import | Preserves |
| --- | --- | --- | --- |
| OBJ + MTL | `export_obj`, `export_mtl` | `import_obj(text, mtl)` | groups/object names, per-face materials, corner UVs, vertex normals |
| glTF 2.0 | `export_gltf` | `import_gltf` | node hierarchy, local matrices/TRS, PBR materials, per-face materials (primitive groups), UVs |
| STL ASCII/binary | `export_stl_ascii`, `export_stl_binary` | `import_stl(bytes)` (auto-detect) | triangle soup |
| PLY ASCII | `export_ply` | `import_ply` | merged vertices/faces, vertex normals |
| Native scene JSON | `export_scene_json` | `import_scene_json` | everything evaluated: materials, lights, hierarchy, local transforms, visibility, per-face materials, UVs |

## Semantics

- **Export reads evaluated geometry.** Modifiers, subdivision and
  instances are baked; the authored stack is not serialized. OBJ/STL/PLY
  have no hierarchy, so world transforms bake into positions (normals via
  the cofactor normal matrix). glTF and scene JSON keep local transforms
  and parent links.
- **Import appends.** New materials/objects receive fresh stable IDs;
  hierarchy parents and material references are remapped by the append
  offset (`IoReport.first_object` / `first_material`). Loading into an
  empty scene reproduces the original IDs exactly. There is no replace
  mode; hide or discard the old scene if replacement is wanted.
- **Failure isolation.** Every input is fully parsed and validated
  (counts, indices, finiteness, material validity, parent ordering)
  before the first mutation. A malformed file returns `.None` / a
  protocol rejection and leaves the scene bit-identical, revision
  included.
- **Deterministic output.** Object/material/face order follows scene
  IDs; floats use the shortest round-trip form. Export → import →
  export is byte-stable for OBJ, PLY, STL ASCII and scene JSON. glTF and
  STL binary quantize positions to f32 as their specs require.
- **Bounds.** Inputs over 8 MiB, 4096 objects, or 2M vertices/faces
  reject. Protocol exports over 4 MiB reject with a pointer to the
  native API; `stl_binary` travels base64-encoded.

## Format notes and limitations

- OBJ: polygon faces fan-triangulate; negative (relative) indices are
  accepted; `usemtl none` means no material. MTL reads `Kd`, `Ke`, `Pr`,
  `Pm`, and `Ns` (converted to roughness); texture maps are ignored.
  Unknown `usemtl` names create a default material. Smoothing groups
  are ignored; shading normals are recomputed.
- glTF: one embedded base64 buffer only — external `.bin` buffers,
  sparse accessors, skins, animation, cameras and textures reject or
  are not yet supported (M24/M25/M27). Primitives must be triangles
  (`mode` 4 or absent). Node `matrix` and TRS (quaternion rotation)
  are both accepted; every node becomes an object, mesh-less nodes
  included, so hierarchy survives.
- STL: import is triangle soup (3 vertices per facet, no welding).
  Binary detection is by exact size layout.
- PLY: ASCII only; binary PLY rejects explicitly. Extra vertex
  properties are skipped by name; polygon faces fan-triangulate.
- Scene JSON is versioned (`"format":"blood-scene/1"`); other versions
  reject rather than guess. It is a persistence format for evaluated
  state, not a full authored-document format: modifier stacks,
  generators, cloners, physics/simulation assets, selections and
  textures are not yet serialized (asset registry / plugin schemas /
  sandboxing from #116 remain open, as does USD/Alembic/EXR in M27).

## Evidence

`interchange_tests.blood` (15 tests): RFC 4648 vectors, per-format
round-trips on a two-object scene with hierarchy, per-face materials,
UVs and a light; external fixtures (polygon + negative-index OBJ with
MTL `Ns`, TRS glTF with indexed primitive, PLY with extra property and
quad face); malformed-input matrix asserting scene/revision untouched;
append ID remapping; determinism across all formats; 40-object
analytical counts; protocol `io.export`/`io.import` end to end with
stale-revision and unknown-format rejection.

## M27 depth (issue #170)

Implemented in `interchange_depth.blood`, wired into the protocol
(`io.export`/`io.import`/`io.losses`) and the `main.blood` smoke.

- **glTF depth.** Export (`export_gltf_depth`, protocol `gltf`) adds
  physical cameras, base-colour textures (embedded PNG bufferViews +
  samplers), skins (joint nodes, inverse-bind matrices,
  `JOINTS_0`/`WEIGHTS_0`) and node animation (translation/rotation/
  scale, LINEAR; material/light channels via KHR_animation_pointer in slice 2). `export_gltf_external` (protocol `gltf_external`) returns
  the JSON plus a `scene.bin` buffer payload. Import
  (`import_gltf_resources`, protocol `resources: {name: base64}`)
  resolves external buffers/images by URI or basename, rejecting
  absolute/`..`/scheme/backslash URIs, and applies cameras, textures,
  skins (inverse-bind validated against the skeleton rest pose;
  bind-pose mismatch rejects) and LINEAR/STEP animation
  (CUBICSPLINE and material/light pointer channels in slice 2). Import is staged-clone atomic: any failure
  leaves the scene bit-identical.
- **USDA subset.** `export_usda`/`import_usda` (protocol `usda`):
  `#usda 1.0`, metres, Y-up, Material/UsdPreviewSurface, Xform+Mesh
  with `primvars:st`, visibility, material binding and Camera
  (focal/aperture in USD tenths-of-mm). Unknown prim types and
  non-Y upAxis reject; unknown attributes are ignored. timeSamples in slice 2; authored curves still bake to samples.
- **Sampled cache.** `blood-cache/1` (`export_cache`,
  `import_cache_frame`, protocol `cache`): evaluated positions and
  per-frame origin sampled on a staged clone (live revision
  untouched), topology/materials stored once; a chosen frame
  materializes as objects. Baked cache assets in slice 2.
- **Binary PLY** (`export_ply_binary`/`import_ply_binary`, protocol
  `ply_binary`): little-endian export; import accepts LE/BE and all
  scalar types, exact-consumption checked, malformed input atomic.
- **STL welding** (`import_stl_welded(epsilon)`, protocol
  `stl_welded`): exact or grid-quantized vertex welding (cell-boundary
  approximation documented in code); degenerate faces drop, empty
  results reject.
- **EXR channel IO** (`exr_encode_channels`/`exr_decode_channels`):
  uncompressed scanline, arbitrary channel names/order, half/float/
  uint, alpha and ID channels, data-window offsets. ZIP/ZIPS compressed EXR in slice 2.
- **PNG subset** (`png_encode_rgb`/`png_decode_rgb`): stored-zlib
  encode; decode of gray/RGB/RGBA/palette/gray+alpha, 8/16-bit, interlaced or not, with all five
  filters and CRC verification. Compressed IDAT in slice 2.
- **Asset library and packaging.** `AssetLibrary` registry with
  FNV-1a64 digests (`asset_digest`), safe-name validation, dedupe on
  name+version+digest with conflict rejection, thumbnails (render-generated in slice 2),
  deterministic dependency closure (missing/cyclic rejects), and
  `blood-package/1` manifests verified by digest/size/dependency
  closure. `Scene.package_project` externalizes image payloads and a
  `bindings.json` dependency because `blood-project/1` rejects scene
  images; whole-package re-import in slice 2.
- **Loss report and strict mode.** `io_loss_report(format)` (protocol
  `io.losses`) lists per-format losses; `io_strict_ok` is true only
  for `scene_json` and `blood-cache`. FBX import (`import_fbx`)
  rejects explicitly: it is a proprietary SDK format, so the
  documented strategy is glTF/USD interchange instead.

Evidence: `interchange_depth_tests.blood` (14 tests) — asset
library/package clean-directory verification, loss report + FBX
rejection, binary PLY round-trip + big-endian fixture, STL welding,
EXR channels, PNG subset, glTF external buffer + unsafe-URI
rejection, glTF camera/animation/texture/skin round-trips, USDA
round-trip, sampled cache, protocol formats/losses; malformed inputs
assert the scene is untouched.

## M27 slice 2 (issue #170)

Implemented in `interchange2.blood` plus extensions to the slice-1
glTF/USDA/PNG/EXR paths, wired into the protocol and the
`main.blood` smoke (exit 176).

- **Whole-package re-import.** `Scene.import_package(expected,
  manifest, names, payloads)` verifies the `blood-package/1`
  manifest (digests, sizes, dependency closure), opens the root
  `blood-project/1` document staged, then restores externalized
  images (PPM payloads) and `bindings.json` texture bindings.
  Images without a bindings record reject rather than drop.
  Failure leaves the live scene bit-identical. Protocol:
  `io.export` format `package` (manifest + base64 `resources`,
  optional thumbnail width/height), `io.import` format `package`.
- **Render-generated thumbnails.** `Scene.render_thumbnail(w, h)`
  frames the evaluated scene bounds from a fixed three-quarter
  view, renders with key/fill lights and encodes compressed PNG;
  deterministic bytes for a given scene.
  `AssetLibrary.set_thumbnail_render` attaches the digest;
  `Scene.package_project_thumbnail(w, h)` adds a `thumbnail.png`
  asset and records it as the root thumbnail digest. Protocol:
  `io.export` format `thumbnail`.
- **Baked cache assets.** A `blood-cache/1` document held as a
  named scene asset (`Scene.bake_cache_asset` from an animation,
  `Scene.add_cache_asset` from text; unique names, identical bytes
  dedupe, conflicts reject). `Scene.cache_asset_sample` linearly
  interpolates origin/positions at any time (clamped);
  `Scene.materialize_cache_asset` appends one frame as objects.
  Assets persist verbatim, digest-checked, in `blood-project/1`
  (omitted when empty, so older documents stay byte-identical).
  Protocol: `io.import` format `cache` with `asset_name`.
- **glTF CUBICSPLINE + material/light animation.** Import accepts
  CUBICSPLINE triplets (in-tangent/value/out-tangent) for node
  translation/rotation/scale, mapping tangents onto cubic Hermite
  keys (Euler tangents for rotation are the numeric derivative of
  the Euler extraction). `KHR_animation_pointer` channels animate
  material roughness/metallic/baseColorFactor/emissiveFactor and
  punctual light intensity; unknown pointers reject atomically.
  `KHR_lights_punctual` lights import (directional/point; spot
  cones import as point, the legacy Light form has no cone) and
  export as extra root nodes shining along -Z. Export groups
  material/light bindings into pointer channels and emits
  CUBICSPLINE (finite-difference tangents) when authored keys are
  cubic; `extensionsUsed` is declared. Layered/clip/driver
  animation still bakes to sampled channels (loss-reported).
- **USDA timeSamples.** `Scene.export_usda_animated(animation,
  fps, times)` writes stage start/end/timeCodesPerSecond plus
  `points.timeSamples`, `xformOp:transform.timeSamples` and
  material input timeSamples sampled on a staged clone. Import
  turns transform samples into position/scale/rotation bindings,
  material samples into material bindings, and points samples
  into a baked cache asset (`usda_points`); multi-line
  timeSamples statements are joined. Sampled objects must share
  frame times.
- **Compressed PNG/EXR.** In-repo DEFLATE compressor (fixed
  Huffman, greedy LZ77 hash chains, deterministic) behind
  `zlib_compress`/`zlib_decompress`. PNG encode gains per-row
  filter choice (`png_encode_rgb_compressed`, `png_encode_rgb8`);
  decode accepts compressed IDAT (`png_decode_rgb`, and
  `png_decode_any` adds palette, gray+alpha and 16-bit;
  interlaced Adam7 included via the materials parser). EXR gains ZIP (16 lines/chunk)
  and ZIPS decode in `exr_decode_channels` (raw-chunk fallback
  accepted) and `exr_encode_channels_compressed` encode with the
  OpenEXR even/odd split + delta predictor transform.

Evidence: `interchange2_tests.blood` (10 tests) — zlib round-trip/
compression/corruption, compressed + palette PNG, EXR ZIP
round-trip, package re-import with images/bindings/thumbnail and
tamper rejection, thumbnail determinism, cache asset
bake/sample/materialize/authored round-trip, glTF cubic +
pointer + punctual round-trip and external CUBICSPLINE fixture,
USDA timeSamples round-trip, protocol package/thumbnail/cache/
animated-USDA. No acceptance checkbox closed: independent/human
visual review, dedicated-hardware budgets (#169) and the
cross-domain gap audit remain.

## M27 slice 3 (issue #170)

- **Authored animation document.** `blood-animation/1`
  (`Scene.export_animation_authored` /
  `Scene.import_animation_authored`) carries the full authored
  animation — layer stacks with keys, tangents, interpolation and
  extrapolation, clip maps, drivers, constraints, markers, takes
  and captured bases — using the same record encoding as
  `blood-project/1`, so the formats cannot drift. Import is
  staged-clone atomic, takes per-kind target offsets (object /
  material / light / camera / rig) for appended scenes, remaps
  binding, driver, expression-dependency and constraint targets,
  and range-checks every slot against the receiving scene;
  malformed or out-of-range documents leave the scene untouched.
  Protocol: `io.export`/`io.import` format `animation`.
- **Layered animation beyond sampled export.** Sampled glTF/USDA
  channels are still written for other tools, but when every
  animation is embeddable the authored records ride along:
  glTF root `extras.blood_animations` (object/material/light/
  camera slots) and animated-USDA `custom string blood:animation`
  (object/material/camera slots; USDA carries no lights). Import
  prefers the authored records and skips sampled binding creation;
  malformed embedded data rejects the whole import rather than
  silently falling back. Rig-channel animation never embeds —
  containers do not reconstruct rig identity — and stays sampled
  (loss-reported). Camera channels, which sampled glTF drops,
  survive through the extras.
- **Animated USDA cameras.** `export_usda_animated` now writes
  Camera prims with static lens fields plus `xformOp:transform`,
  `focalLength`, `fStop`, `focusDistance`, `blood:iso`,
  `blood:shiftX/Y` and `blood:target` timeSamples. Static USDA
  cameras gain `fStop`, `focusDistance`, `blood:iso`,
  `blood:shiftX/Y`, `blood:target` and `blood:up` for exact
  round-trip. Import accepts camera timeSamples with or without
  the authored block (transform origin → eye channels, focal ×10
  to mm), attribute order inside a Camera prim no longer matters,
  and constant aperture/clipping samples fold into the static
  camera while varying ones reject — no animation channel carries
  sensor size or clipping. Distortion/DoF extras (bokeh, chromatic
  aberration, flare, vignette, anamorphic, tilt, rolling shutter)
  do not transfer in USDA/glTF camera prims.
- **Named-attribute export.** USDA meshes carry named attributes
  as primvars: scalar → `float[] primvars:<name>`, color →
  `color3f[] primvars:<name>`, interpolation vertex / faceVarying
  / uniform for vertex / corner / face domains. The exact name,
  kind and authored mask (when any element is unauthored; values
  zero-filled) ride in `blood:attr_*` / `blood:attr_kind_*` /
  `blood:authored_*` metadata, so names needing sanitization and
  `.None` holes round-trip exactly; `st` is reserved for UVs.
  Attributes whose domain size differs from the evaluated
  geometry are omitted and loss-reported, never resampled. Import
  also accepts external primvars without metadata (domain from
  interpolation, or inferred by element count), and rejects
  constant interpolation, count mismatches, kind mismatches and
  duplicate name+kind atomically. glTF `_NAME` custom attributes,
  PLY named properties and scene-JSON attributes remain open.

Evidence: `interchange3_tests.blood` (12 tests) — authored
document round-trip with layers/clip/driver/marker/take and
evaluation sweep, import offsets and malformed atomicity,
animated USDA camera prims with authored embed, external sampled
camera timeSamples, aperture-sample fold/reject, primvar
round-trip with masks and sanitized names, external primvars and
bad-shape rejection, glTF extras beside sampled channels,
malformed-extras rejection, light-channel embed rules, static
camera lens round-trip, protocol animation export/import/losses.
Production smoke: `interchange3_smoke` (exit 191). No acceptance
checkbox closed: independent/human visual review and
dedicated-hardware budgets (#169) remain.
