# Fitted garment shells (`blood-garment-fit/1`)

`garment_fit.blood` fits shirt and trousers to any solved
interaction frame (ride, seated reach, gait) as lofted cloth
shells — a general garment tool, not a cyclist shortcut. It
replaces the intersecting segment cones of the first stage-2
rider render.

## What is fitted

- **Shirt torso**: elliptical loft through authored profile
  rings — hem, waist, chest, shoulder slope, neck — wider than
  deep and tapered at the waist.
- **Sleeves**: single shell shoulder → elbow with a radius
  profile, so the elbow is a continuous bend, not two cones
  intersecting at the joint. Cuff band at the sleeve end.
- **Trousers**: waist loft with waistband, and single-shell
  legs hip → knee → ankle with thigh/knee/calf/ankle radius
  profile and ankle cuffs.
- **Wrinkles**: radial displacement on the loft rings,
  strongest where cloth creases — waist, inner elbow, behind
  the knee, ankle stacking (`wrinkle_amp_m`, default 6 mm).
- **Seams**: raised piping along side seams, shoulder seams,
  sleeve seams, trouser outseams and front creases (10 seams).
- **Bands**: collar, sleeve cuffs, waistband and ankle cuffs
  are elliptical annuli with inner and outer walls (6 bands).

## Joint clearance feedback

Opposing-shell clearance (leg/leg, sleeve/sleeve, sleeve/leg)
is measured for the frame, and the fit iterates ease
(1.0 → 0.3 scale) until clearance meets the authored
`joint_clearance_m` target or the tightest fit is reached.
The report states iterations, final ease scale, achieved
clearance and worst pair — a frame that cannot meet the
target is visible in the report, never hidden.

- `garment.fit` (read-only): fit one frame; counts, seams,
  bands, clearance, iterations, digest. Bounded, no vertices.
- `garment.clearance` (read-only): fitted clearance over a
  whole interval; minimum, worst frame/pair, and only the
  exception intervals below target.

Pair these with `measure.surroundings` and
`animate.exceptions` on the assembled scene
(`tools/garment_feedback_loop.py`): fit → assemble → measure
shirt/pants clearance in the scene → scan exceptions →
tighten ease and repeat.

`interaction.assemble` / `posed_body_parts` now dress the
rider with these fitted shells, so every posed body benefits.

## Honest limits

Fitted shells with authored wrinkle structure, not cloth
simulation (`garment.create`/`garment.step` own XPBD). Seams
are piping geometry in the garment material, not stitching
texture. No buttons, pockets or placket yet. Clearance is
sampled segment distance minus shell radii, not exact
surface distance. Independent visual review (L6) and
dedicated-hardware timing remain open.




