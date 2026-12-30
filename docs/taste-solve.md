# Taste solvers (`blood-taste-solve/1`)

Studios declare taste as numbers in an art bible — key:fill
ratios in stops, palette harmony, material ranges — and
lookdev hits them measurably. Agents guessing those numbers
land measurably off. These granular solvers close that gap:
the agent declares an objective plus constraints, Blood
returns the exact solution, a residual per constraint
(measured − target, in the constraint's unit), a `feasible`
flag, and the inverse edit, so every solve is reversible.
Infeasible constraints are reported, never silently relaxed.
No presets, no domain packs: the same primitives serve a
commercial, a game level or a film shot; only the declared
numbers differ.

## `solve.light`

`{current:[powers], stops:[ratios], total?, lo?, hi?}` solves
powers with `log2(p[i]/p[0]) == stops[i]` exactly, preserving
the current total (or `total`). Per-light bounds are honoured
by water-filling: pinned lights sit on their bound and the
remaining total redistributes among free lights in the
declared ratios. Returns `powers`, `multipliers`,
`inverse_multipliers`, `total`, `residuals` (stops/power),
`feasible`, `max_abs_residual`. Read-only: apply the powers
through your lighting design, undo with the inverse.

## `solve.palette`

`{colors:[[r,g,b]...], offsets_deg:[...], anchor_hue_deg?,
sat_lo?, sat_hi?, val_lo?, val_hi?}` rotates each hue to
anchor + offset (anchor defaults to colour 0's hue) and
projects saturation/value into the declared ranges. Returns
solved `colors`, `inverse_colors`, `hue_rotations_deg`,
residuals in degrees/ratio. Achromatic colours have no hue
to rotate: they are left alone and the hue residual reports
unsatisfied with `feasible:false` instead of inventing one.

## `solve.material`

`{base:[r,g,b], roughness?, metallic?, lum_lo?, lum_hi?,
sat_hi?, rough_lo?, rough_hi?, metal_lo?, metal_hi?}`
projects a material into declared physical ranges (defaults
are the realism priors: luminance 0.02–0.92, saturation
≤0.85, roughness ≥0.05), preserving hue. Luminance moves by
uniform scale; if scaling would clip, the colour desaturates
toward grey at the target luminance. Returns solved values,
inverse values, residuals, `feasible`. Apply via
`material.update`; revert with the inverse fields.

## Limits

Solvers hit declared numbers exactly; they do not choose
the numbers — art direction stays with the agent/human.
Palette work is HSV on linear RGB (not a perceptual space);
material projection is range enforcement, not lookdev.
Visual acceptance still requires rendering and judgement.
