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
  scale, LINEAR; material/light channels are reported as loss, not
  exported). `export_gltf_external` (protocol `gltf_external`) returns
  the JSON plus a `scene.bin` buffer payload. Import
  (`import_gltf_resources`, protocol `resources: {name: base64}`)
  resolves external buffers/images by URI or basename, rejecting
  absolute/`..`/scheme/backslash URIs, and applies cameras, textures,
  skins (inverse-bind validated against the skeleton rest pose;
  bind-pose mismatch rejects) and LINEAR/STEP animation
  (CUBICSPLINE rejects). Import is staged-clone atomic: any failure
  leaves the scene bit-identical.
- **USDA subset.** `export_usda`/`import_usda` (protocol `usda`):
  `#usda 1.0`, metres, Y-up, Material/UsdPreviewSurface, Xform+Mesh
  with `primvars:st`, visibility, material binding and Camera
  (focal/aperture in USD tenths-of-mm). Unknown prim types and
  non-Y upAxis reject; unknown attributes are ignored. No
  timeSamples/authored curves yet.
- **Sampled cache.** `blood-cache/1` (`export_cache`,
  `import_cache_frame`, protocol `cache`): evaluated positions and
  per-frame origin sampled on a staged clone (live revision
  untouched), topology/materials stored once; a chosen frame
  materializes as objects. Frame import only — no baked per-vertex
  animation asset yet.
- **Binary PLY** (`export_ply_binary`/`import_ply_binary`, protocol
  `ply_binary`): little-endian export; import accepts LE/BE and all
  scalar types, exact-consumption checked, malformed input atomic.
- **STL welding** (`import_stl_welded(epsilon)`, protocol
  `stl_welded`): exact or grid-quantized vertex welding (cell-boundary
  approximation documented in code); degenerate faces drop, empty
  results reject.
- **EXR channel IO** (`exr_encode_channels`/`exr_decode_channels`):
  uncompressed scanline, arbitrary channel names/order, half/float/
  uint, alpha and ID channels, data-window offsets. Compressed EXR
  is not read.
- **PNG subset** (`png_encode_rgb`/`png_decode_rgb`): stored-zlib
  encode; decode of 8-bit gray/RGB/RGBA non-interlaced with all five
  filters and CRC verification. Compressed IDAT from other encoders
  rejects explicitly.
- **Asset library and packaging.** `AssetLibrary` registry with
  FNV-1a64 digests (`asset_digest`), safe-name validation, dedupe on
  name+version+digest with conflict rejection, PNG-signature-checked
  thumbnails (digest stored; no render-generated thumbnail yet),
  deterministic dependency closure (missing/cyclic rejects), and
  `blood-package/1` manifests verified by digest/size/dependency
  closure. `Scene.package_project` externalizes image payloads and a
  `bindings.json` dependency because `blood-project/1` rejects scene
  images; re-importing a package as a whole is not yet supported.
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
