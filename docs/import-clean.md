# Import-clean (`blood-import-clean/1`)

Library/generator assets arrive dirty. Clean on import, before
lookdev, with exact reported steps — for any imported object
(glTF, USDA, OBJ, generated), no presets.

## `import.inspect` (read-only)

Reports duplicate vertices/faces, degenerate faces,
non-manifold and boundary edges, UV assignment and area,
world area, texel density at a declared `texture_size`
(`texture_size * sqrt(uv_area / world_area)` px/m), and
material fields outside physical ranges.

## `import.clean` (mutating, revision-guarded, atomic)

Steps in order, each reported before/after:

1. **Weld** vertices within `weld_epsilon` (spatial grid hash,
   earliest vertex wins; face materials/UVs follow survivors).
2. **Repair** degenerate/duplicate faces and winding.
3. **Retopo** simplify toward `target_faces` budget
   (0 = no budget; partial progress reported via counts).
4. **UV** box-unwrap and pack islands when assignment is
   incomplete or `force_uv`, with declared `uv_padding`.
5. **Material normalise**: albedo into [0.02, 0.95],
   roughness into [0.03, 1], metallic into [0, 1],
   emission floored at 0. Fields actually moved are counted.

Any rejection (stale revision, invalid epsilon/budget/padding,
unknown object, non-manifold repair failure) leaves the scene
exactly as it was.

Limits: box unwrap is not conformal seam-cut unwrap (use
`uv.unwrap_conformal` for hero UVs); simplify is greedy
shortest-edge, not quadric; weld clears selections/regions/
attributes on the object rather than remapping them.

