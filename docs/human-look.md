# Photorealistic human look development (#419, A26)

Editable, deterministic surface response for skin, eyes, teeth,
hair and shirt fabric on the #402 head proportions, in native
`human_look.blood` (`blood-human-look/1`). No identity, scan,
texture or reference image is baked in: every control is authored,
range-checked, and rejected rather than clamped when out of range.

## Controls

Skin: `melanin`, `hemoglobin` (albedo is monotonic in both),
`skin_roughness`, `oiliness`, `pore_scale_m`, `pore_depth`,
`displacement_m`, `sss_strength`, `sss_radius_m`. Eyes:
`iris_color`, `eye_roughness`, `eye_wetness`. Teeth:
`teeth_whiteness`, `teeth_roughness`. Hair: `hair_color`,
`hair_roughness`, `hair_anisotropy`, `groom_variation`. Fabric:
`fabric_color`, `fabric_weave_m`, `fabric_roughness`,
`fabric_sheen`. Colours are linear RGB.

## Model

- Skin: wrapped diffuse, GGX specular with Schlick fresnel
  (F0 0.028), and per-channel Beer–Lambert subsurface transmission
  through authored flesh thickness — red travels furthest, so a
  warm backlight glows through thin regions (nose/eye) far more
  than cheek. Pore detail is seam-periodic value noise at the
  authored pitch; displacement is region-scaled so detail cannot
  swallow eye/mouth features.
- Eye: pupil/iris/sclera zones, cornea highlight, and a wet
  meniscus band at the lid boundary that decays with distance
  from the lid and vanishes for a dry eye.
- Teeth: enamel-over-dentine albedo with a warm translucent edge.
- Hair: Kajiya–Kay primary plus shifted secondary highlight,
  backlit transmission, deterministic per-strand groom variation
  (same strand id, same colour, every reopen).
- Fabric: plain-weave warp/weft alternation at the authored
  pitch, weave-modulated roughness, grazing sheen.

## Portrait diagnostic

`human.portrait` evaluates skin over the actual head-cage
vertices under three setups — `neutral`, `warm_backlight`,
`overcast` — and reports diagnostic passes (mean scattering /
specular), shadow and highlight fractions, eye highlight, wet
boundary, teeth/hair/fabric luma, seam error (pore detail at
u=0 vs u=1, exact by construction), pore scale ratio against
head width, and a blink + camera-yaw temporal sweep whose
largest single-step luma change is compared against a tolerance
set before looking (0.25 in the native tests). `human.sample`
returns diffuse/scattering/specular/total passes for one surface
point. Both are read-only and reproducible: same inputs, same
digest, across processes.

## Revision isolation

`human.revise` changes only shirt fabric fields and relights.
Skin, eye/teeth and hair group digests and the head identity
digest are verified unchanged, the fabric digest must change,
and the encoded look (28 numbers) decodes back to a portrait
with the identical digest — the reopen evidence for an edited
look. Identity is head proportions only; relighting or
refabricing cannot drift who the character is.

## Limitations / remaining acceptance

- This is a controllable shading model with diagnostic passes,
  not photographic acceptance. No independent visual review
  against permitted references has happened; that checkbox, and
  L6/L7 evidence, stay open.
- Skin detail is procedural pore noise, not sculpted/scanned
  displacement or texture maps; scattering is a single
  transmission term, not a multi-layer diffusion profile.
- Eyes/teeth/hair/fabric are evaluated as surface samples and
  portrait diagnostics, not yet as separate groomed geometry in
  a rendered street shot; moving-character temporal evidence is
  the blink/camera sweep, not full facial-pose playback.
- Dedicated-hardware timing remains open.


## Skin/hair realism (R6, blood-skin-hair/1)

General renderer wiring, any character: `skin_layers` /
`hair_layers` turn look params into layered-BRDF channels —
skin BSSRDF subsurface (per-channel radius, red longest,
melanin absorbs), hemoglobin scatter colour, oil clearcoat,
pore displacement; hair anisotropic highlight, sheen, slight
subsurface. `skin_shade_graph` / `hair_shade_graph` attach to
any material; presets `skin` and `hair` join `material.presets`.
Visible assembly attaches these graphs to skin/lips/hair and
grooms hair in clumps. `skin_hair_inspect` reports groom clump
density/radius and defect flags (no SSS, coarse pores, sparse
groom, cap look, isotropic hair) from physical priors — no
reference image needed. Limits: strand shells are clumps not
simulated groom; SSS is the local BSSRDF factor, not full
path-traced diffusion; L6 visual review open.


