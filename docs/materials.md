# Materials, node shading and textures (M15)

Production material authoring for agents: a typed shade graph over the
existing PBR `Material` (linear base color, roughness, metallic,
emission), procedural and image textures, presets as data, and
protocol operations. Implementation: `materials.blood`, tests:
`materials_tests.blood`.

## Shade graph

Every node outputs a `Vec3`; scalar channels read the x component, so
color, scalar and normal data share one evaluation rule. Node kinds
(stable codes 0–15, protocol names in parentheses):

- `constant` color, `scalar` replicated value
- `uv` context coordinates, `uv_transform` offset/scale/rotation
- `procedural` texture sample, `image` texture sample (wrap
  clamp/repeat/mirror, nearest/linear)
- `add`, `multiply`, `mix` (optional factor input), `clamp`, `power`,
  `invert`, `luminance`, `ramp` (low/high colors by luminance)
- `fresnel` Schlick factor from context normal/view (power, F0)
- `normal_perturb` tangent-space normal color + strength → perturbed
  world normal

Outputs map node indices onto base / roughness / metallic / emission /
normal; omitted channels keep the material's stored parameters. Base
is clamped to [0,1], roughness/metallic to [0,1], emission to ≥ 0, and
the result must satisfy `Material.valid()`.

Validation is whole-graph and atomic: unknown kinds, missing or
dangling inputs, cycles, non-finite or out-of-range parameters, bad
image/output indices all reject with an error code and the offending
node index (`ShadeGraph.validate`). A rejected graph never replaces
the material's previous graph and never moves the scene revision.
Limits: 512 nodes, 64 graph images.

Evaluation is deterministic (seeded integer hashing, no wall clock).
`ShadeGraph.compile` fixes the topological order for repeated
evaluation; `CompiledShadeGraph.evaluate_cached` recomputes only a
dirty set plus its dependents and reports `evaluated_nodes` as proof.

## Procedural textures

`ProceduralTexture` kinds: `checker` (exact cells, negative UVs
alternate), `noise` (seeded value-noise fBm, 1–8 octaves, smooth
interpolation, output in [0,1] mapped a→b), `gradient` (repeating
along an angle), `brick` (offset rows, mortar fraction, per-brick
seeded tint ±15%). `scale` is cells/rows per UV unit. Samples outside
the supported UV magnitude reject instead of wrapping the hash.

## Image textures

PPM import (`parse_ppm`): P3 ASCII and P6 binary, `#` header
comments, maxval 1–65535 scaled to [0,1], exact raster length
required, trailing junk rejects. The `srgb` tag decodes texels to
linear at import so shading always works in linear space; untagged
data is treated as already-linear. Sampling reuses `ImageTexture`
wrap modes (0 clamp, 1 repeat, 2 mirror) and nearest/linear
filtering. Bounds: ≤4096 per side, ≤16M texels, ≤64 MiB input.

## Presets

Presets are ordinary graphs built from the same node constructors —
data, not code paths: `matte_plastic`, `brushed_metal` (stretched
noise roughness), `glass`, `fabric` (checker weave + normal perturb),
`emissive_panel` (gradient emission), `ceramic`, `rubber`, `wood`
(stretched noise through a brown ramp).

## Scene integration

Graphs live parallel to scene materials. `Scene.set_material_graph`
(revision-guarded, validated, atomic), `Scene.add_preset_material`,
`Scene.import_material_texture` (append a PPM to a material's graph;
texture-first authoring on a graphless material is allowed),
`Scene.shaded_material` and `Scene.surface_shaded_material` (face
material + face UV; legacy map/pattern materials shade exactly as
before when no graph is present). Checkpoint/rollback covers graphs.

## Protocol

`material.create`, `material.assign` (object or single face),
`material.presets`, `material.preset`, `material.set_graph`
(nodes/outputs/images as JSON; `clear` removes), 
`material.import_texture` (P3 text or base64 PPM),
`material.evaluate`, `material.inspect`, `material.sample_procedural`.
Mutations require `expected_revision` and are checkpoint-atomic like
every other operation.

## Limitations (honest gaps)

- The `Material` model still has only base/roughness/metallic/
  emission: no clearcoat, sheen, transmission, subsurface or
  anisotropy channels yet. The glass preset is an appearance
  approximation (smooth dielectric + fresnel tint), not refraction.
- No displacement output or bounds; normal perturb is shading-only.
- Image import is PPM only (no PNG/JPEG/EXR), no UDIM tiles, no
  mip/trilinear selection inside graph image nodes (scene material
  maps keep their existing mip path).
- Graphs are not serialized by interchange formats yet (OBJ/glTF/
  scene JSON export evaluated/stored parameters only), and the
  evaluation graph does not yet track graph-node dirtiness.
- Node inputs are untyped Vec3 channels; there is no per-socket type
  checking beyond required-input presence.

## Execution boundaries

Sampled primary shading and center normals in render_image evaluate the
assigned graph. The separate TLAS and secondary hit paths still use legacy
materials. A failed graph sample retains the stored material and mapped
normal. Reuse a ShadeCache only for the same compiled graph and shading
context. Start a new cache when either changes. Dirty indices refer to
nodes in that graph. The cache does not detect a changed UV or view.

Scene assignment compiles the evaluation order once. Updating the graph
or its images replaces that plan. Image-only assets retain the stored
material until shading nodes are assigned. Node evaluation borrows the
intermediate value array. No measured rendering speedup is claimed.
