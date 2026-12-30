# XPBD cloth drape (`blood-cloth-drape/1`)

General cloth drape for any brief (Refs #421), replacing
authored wrinkle displacement at the garment hem with cloth
behaviour: gravity sag, folds that form where cloth is
compressed, and contact with the body.

## Model

- Particle grid (flat panel or closed ring) with structural,
  shear and bending distance constraints solved with XPBD
  compliance, so stiffness does not depend on timestep.
- Gravity plus optional wind acceleration, damping, pinned
  rows.
- Capsule colliders with a cloth-thickness margin. Body
  segments are capsules, so the same solver drapes a shirt
  hem over hips, a coat over shoulders, a curtain over a rail
  or a cloth over a table edge.
- `excess` is the fraction of extra cloth around the ring or
  across the panel. Excess cloth buckles into folds instead of
  shrinking onto the surface.

## Feedback (no reference needed)

Every drape returns a bounded report an agent can repair
from: `contacts`, `min_clearance_m`, `worst_collider`,
`max_stretch` / `mean_stretch`, `fold_count` at the hem,
`hem_sag_m`, `residual_speed_mps` and a deterministic
`digest`. Penetration is reported, never hidden.

## Protocol

`garment.drape` (read-only) drapes the shirt-hem ring over
one solved interaction frame (any scenario/body/frame) and
returns the report. Parameters: `cols` 8..64, `rows` 2..16,
`steps` 1..480, `excess` 0..0.8, `gravity_mps2` 0..30,
`wind_x` / `wind_z`. Invalid values reject; nothing is
clamped.

The visible assembly (`interaction.assemble` /
`interaction.posed`) wears the draped hem on the fitted
shirt by default.

## Limits

Single-layer cloth, capsule (not mesh) collision, no
self-collision, no tearing (`garment.create` / `garment.step`
own tearing garments). Independent visual review remains
open; no production-quality claim is made from these numbers.



