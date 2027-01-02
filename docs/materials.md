# Materials, node shading and textures (M15)

Production material authoring for agents: a typed shade graph over the
existing PBR `Material` (linear base color, roughness, metallic,
emission), procedural and image textures, presets as data, and
protocol operations. Implementation: `materials.blood`, tests:
`materials_tests.blood`, `materials_depth_tests.blood`,
`materials2_tests.blood`, `materials3.blood` /
`materials3_tests.blood`.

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

## Layered closures (M15 depth, #158)

Graphs may also drive layered outputs: `clearcoat` /
`clearcoat_roughness`, `sheen` (color) / `sheen_roughness`,
`transmission` / `ior` / `transmission_tint`, `subsurface` /
`subsurface_color` / `subsurface_radius`, `anisotropy` /
`anisotropy_rotation`, and `displacement`. Evaluation returns them as
`MaterialLayers` beside the legacy `Material`; scalar channels clamp
like roughness, colors clamp to [0,1]. A graph driving none of them
shades byte-identically to the legacy renderer (pinned in tests,
including a clearcoat-0 graph rendering identically to graphless).

`layered_brdf_components` splits diffuse/specular for GI AOVs:
clearcoat is a second GGX lobe (F0 0.04) attenuating the base by
(1 − clearcoat·F(view)); sheen is a grazing retroreflective lobe added
to diffuse; subsurface is a normalized-diffusion BSSRDF
(Christensen & Burley profile `R(r) = albedo·(e^(−r/d)+e^(−r/3d))/(8πdr)`,
integrating over the plane to exactly the albedo, with per-channel
diffusion scale `d` from `subsurface_radius`/`subsurface_color` —
`bssrdf_profile`/`bssrdf_pdf`/`bssrdf_cdf`/`bssrdf_sample_radius`).
The local BRDF factor is the profile's directional falloff
`exp(−(1−n·l)/(2·radius))`, positive for backlit light (n·l < 0), so
thin geometry transmits: `layered_brdf_components` returns the
transmission share for backlit directions and `illuminate_layered`
lights the front face from behind (thin-surface approximation, no
shadow test on the transmitted share). Diffuse blends toward
subsurface_color/π · factor;
anisotropy stretches GGX alpha along the (rotated) tangent with
isotropic Smith G. Transmission is not a BRDF term: it derives the
authored `Transmission` record, so still rendering composites it and
GI samples reflection and refraction. A positive graph transmission
takes precedence over a material record in all three paths.

Set `attenuation_distance` in metres on `material.set_graph`. The
default is 1. For a closed slab, a channel with tint 0.5 at 40 mm
transmits 0.25 over an 80 mm segment before interface losses. Direct,
GI and straight shadow rays use the distance between actual hits,
excluding numerical origin offsets. GI retains the entry tint and
reference distance through internal reflections. A sheet without a
matching exit uses one tint. Straight shadows approximate Fresnel loss
at normal incidence per crossing and stop tracing after eight hits.
Use separated shells. Overlapping media, bent shadow rays and caustic
focusing remain outside this model. See the [SOLA comparison](trials/sola/README.md).

Displacement is a signed height in world units with a declared
`displacement_bound` (default 1). Evaluation beyond the bound rejects
instead of clamping. `material.displace` /
`Scene.apply_graph_displacement` bakes per-vertex heights along vertex
normals into the object's modifier stack (geometry owner,
unsubdivided, UV-assigned; heights averaged over incident faces).
`material.displace` with `tessellation` 0–2 (or
`Scene.apply_graph_displacement_tessellated`) first subdivides the
object to that level — corner UVs subdivided with it — then bakes at
the refined vertex count as a sculpt-delta layer bound to the level.
The bake is staged on a clone: failure leaves the scene
byte-identical, success is one revision step, and the authored
project round-trips subdivision plus delta layer. Changing the
level afterwards makes the layer fail closed until removed.

## Texture formats and UDIM

`material.import_texture` / `parse_texture` dispatch by magic bytes:
PNG (in-repo inflate; 8/16-bit, gray/RGB/RGBA/palette/gray+alpha,
interlaced Adam7 or not), baseline JPEG
(Huffman DCT, 4:4:4/4:2:2/4:2:0), OpenEXR scanline (half/float/uint,
HDR texels preserved above 1), and PPM P3/P6. Input is bounded at
64 MiB; malformed or truncated files reject atomically with the scene
unchanged. `srgb` (default true) decodes texels to linear at import;
EXR is always linear.

Images may carry UDIM tile numbers (1001–1999) via the `tile`
parameter or graph image `tile` field. When any image is tiled, image
nodes resolve the tile from the sample UV (tile = 1001 + floor(u) +
10·floor(v)) and a missing tile rejects evaluation — never a silent
substitute. Duplicate tiles reject at import.

Graph serialization in `blood-project/1` emits layered outputs, UDIM
tiles and a non-default displacement bound only when driven, so legacy
documents stay byte-identical.

## Mip selection, KHR interchange (M15 slice 2)

Graph image nodes honor the shading context mip level:
`ShadeContext.lod` (0–32) and `trilinear`, exposed as
`material.evaluate` `lod`/`trilinear` parameters. lod 0 without
trilinear is the legacy base-level sample byte-for-byte; any
positive lod samples the box-filter mip chain (nearest level, or
blended between levels when trilinear), including UDIM tiles. The
chain is built per evaluation — correct at agent shading rates,
documented rather than cached across graph edits.

Layered channels travel through glTF as standard KHR extensions
(`export_gltf_depth` / `import_gltf_resources`, so `io.export` /
`io.import` inherit it): clearcoat → `KHR_materials_clearcoat`,
sheen → `KHR_materials_sheen`, transmission → `KHR_materials_transmission`
+ `KHR_materials_ior`, transmission tint → `KHR_materials_volume`
attenuationColor, subsurface → `KHR_materials_diffuse_transmission`
with the BSSRDF radius as volume thicknessFactor, anisotropy →
`KHR_materials_anisotropy` (strength = |anisotropy|; a negative
stretch folds into a quarter-turn rotation). Export evaluates the
graph at UV (0,0), normal/view +z, like base color. Import builds a
constant-output shade graph per material carrying extensions, so
layered channels shade and round-trip; out-of-range factors and
texture fields inside these extensions reject the import atomically.
Displacement has no KHR form and is a documented export loss (bake
it with `material.displace` first).


## Liquid through glass and labels (M15 slice 3)

A filled bottle is not a surface closure: light crosses glass,
travels through an absorbing liquid, and crosses glass again,
while a paper label occludes part of the wall. `materials3.blood`
models that stack directly:

- `VolumeMedium` is a per-channel absorption coefficient sigma
  with Beer-Lambert transmittance `exp(-sigma * distance)`, built
  from the KHR-style attenuation color + distance pair
  (`sigma = -ln(color) / distance`; a zero channel rejects rather
  than becoming infinite sigma).
- `medium_stack_evaluate` crosses a sequence of medium layers in
  air at a given incidence cosine. Each interface uses the exact
  dielectric Fresnel reflectance, the ray refracts by Snell's law
  between layers, absorption uses the slanted path, total
  internal reflection is reported, and reflected + absorbed +
  transmitted energy sums to exactly one per channel. Multiple
  internal reflections between interfaces are neglected.
- `LabelBand` is a cylindrical label (height range, angular wrap
  in turns with seam handling, feathered edges) with alpha, UV
  (rejecting outside the band instead of clamping) and area.
  `label_composite` layers a label material over glass:
  base/roughness/metallic/emission mix by coverage, transmission
  is suppressed by `1 - alpha`, and an optional laminate
  clearcoat replaces the glass coat where covered.
- `BottleProfile` is a lathe profile of radius/height points.
  Segments are conical frusta, so enclosed volume, volume below
  a fill height, lateral area and centroid height are exact for
  the profile as authored; the inner profile offsets by the wall
  thickness and `liquid_chord` gives the head-on liquid path at
  any height/offset.
- `product_evaluate` / protocol `material.product` (read-only,
  registry 261 → 262) is the profiled commercial-asset fixture:
  outer/liquid/glass volumes and masses, fill fraction, combined
  centroid, label coverage against the lateral wall, and
  glass-liquid-glass transmittance at the axis and at 80% of the
  inner radius. The edge ray crosses less liquid and transmits
  more — the bright rim of a real bottle. Defaults are a 230 mm
  amber-filled labeled bottle in metres; every input is
  overridable and invalid profiles/fills/labels reject atomically
  with the scene untouched.

Honest gaps: the stack is a single-pass model (no multiple
internal reflections, no scattering inside the liquid, no
meniscus curvature or bubbles), the label is a cylindrical band
(not a free-form decal projection), the wall is uniform
thickness, and the report is analytic — it does not replace
rendering the asset through the GI path, which still uses the
authored/graph transmission record rather than volume sigma.

## Limitations (honest gaps)

- Subsurface uses the normalized-diffusion profile with a local
  directional factor, not a full multi-scatter BSSRDF integration
  over entry points; sheen/clearcoat use documented lobe
  approximations with isotropic Smith G under anisotropy.
- Displacement bakes to the modifier stack (optionally after
  subdivision refinement to level 2); no render-time tessellation
  or vector displacement.
- JPEG is baseline DCT only (no progressive/arithmetic); EXR is
  uncompressed scanline only in the materials parser. Graph image
  mip chains are rebuilt per evaluation, not cached.
- Interchange carries evaluated layered channels via KHR glTF
  extensions (constant graphs on import); the node graph itself is
  not serialized by interchange formats (OBJ/scene JSON export
  evaluated/stored parameters only), and the evaluation graph does
  not yet track graph-node dirtiness.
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
