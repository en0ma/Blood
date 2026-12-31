# Animated LODs and game delivery (#538)

`blood-animated-lod/1` derives editable animated LOD chains from a
rig bind mesh and verifies what an independent game runtime
reports after loading the export. Partial delivery, Refs #538; no
acceptance checkbox is closed by this slice.

## Derivation

Native `animated_lod_derive(mesh, weights, joint_count,
face_materials, face_uvs, config)` and protocol `lod.derive`
(read-only, bounded evidence summary; derived geometry stays
inside the engine as editable native data):

- **Protected-aware collapse.** Caller-protected and landmark
  vertices, boundary vertices, material-boundary vertices, UV-seam
  vertices, and vertices in high weight-gradient (deforming)
  regions are never collapse endpoints, so their positions survive
  exactly. Remaining edges collapse cheapest-first (length scaled
  by weight gradient, so deforming regions collapse last) under
  the existing `collapse_edge` validity checks, with deterministic
  tie-breaking.
- **Budgets** per level: triangles, influences per vertex, texture
  bytes (mip halving from the declared source texture size), and
  an estimated runtime memory footprint (position/normal/tangent/
  UV/influence slots per vertex, indices per face, texture bytes).
  A budget protection makes unreachable is reported as
  `budget_met: false` with the shortfall counted in
  `unsupported_transfers` — never silently relaxed.
- **Transfer.** Skin weights (pruned to the influence budget),
  face materials and face UVs transfer through the composed
  correspondence remap, which is returned per level. Missing UVs,
  unassigned UV faces and unresolved weight targets are counted
  as unsupported transfers. Material ID preservation, landmark
  preservation, protected preservation, measured max surface
  error (source vertices to derived surface) and bounds-diagonal
  error are reported per level with a replay digest.

## Camera transition sweep

`animated_lod_sweep` / `lod.derive` with `distances` (near to
far), `focal_px`, `max_error_px`, `max_popping_px`:

- At each distance the coarsest level whose projected surface
  error fits the budget is selected; selection is monotone.
- Transition popping is the projected-error jump at each
  selection change; shading deviation is measured on
  corresponding faces; posed deformation error skins source and
  levels with the same skeleton pose and compares correspondence
  vertices.
- A close-up distance where even the finest level exceeds the
  error budget sets `closeup_fails` — insufficient geometry is
  named, not smoothed over. Thresholds are declared by the
  caller; `clean` requires all of them.

## Game delivery verification

`game_delivery_verify(expected, actual, scale_tolerance)`
compares an independent runtime's manifest — scale, tangent
handedness, joint/clip/material/LOD/triangle counts, digest —
against expectations and names every loss (`scale`,
`tangent_basis`, `skeleton`, `clips`, `materials`, `lod_chain`,
`triangles`, `digest`). `verified` only when the list is empty.

## Limits

- Derivation is capped at 8192 source vertices/faces
  (modeling-scale, quadratic collapse search); streaming-scale
  derivation and named-hardware performance numbers remain open.
- No independent game runtime has loaded an export yet; the
  manifest verifier is the contract that load must satisfy, and
  the late-shape-change before/after evidence remains open.
- Texture budget fit is mip halving of the declared source size,
  not a re-bake; map re-baking through #536 correspondence is
  future work.
- L6 visual review and L7 unfamiliar-brief evidence remain open.
