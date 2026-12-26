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
