# Hero detail (`blood-hero-detail/1`)

Granular authored-detail operators agents compose on any
character, garment or mechanism — not a preset pack, not
cyclist-specific. Parametric cage heads, groom shells, garment
shells and mechanism tubes read stylised because secondary form
is missing; these operators add it as ordinary editable mesh
geometry appended to part meshes the caller owns.

## Spec

`HeroDetailSpec { detail, seed, asymmetry, fold_depth,
groom_locks }` — `detail` 0..1 (0 appends nothing, exact
identity), deterministic in `seed`. `hero_detail_inspect`
reports planned feature/face counts so agents budget render
cost before building. Default detail 0.85, 96 groom locks.

## Operators

- `hero_face_detail` — nose bridge/tip/nostril wings, cheek
  planes, jaw line, nasolabial folds, eyelid creases, temple
  planes, philtrum, chin over a parametric cage, in cage local
  frame (x lateral, y up, z front), asymmetry seeded per side.
- `hero_groom_locks` — clumped curved tapered locks swept
  back/down with flyaways and sideburns over strand groom.
- `hero_cloth_detail` — placket + buttons, chest pocket,
  waistband loops, cuff stitch rings, elbow/knee fold arcs,
  trouser front creases, from any solved frame's joints.
- `hero_mechanism_detail` — segmented chain runs, rear cog,
  derailleur, shaped saddle + seatpost, stem, grips, brake
  levers and cables, bottle cage, mudguard arcs, from authored
  `MechanismSpec` anchors (bicycle and tricycle alike).
- Primitives `hero_tube` / `hero_curve` / `hero_ellipsoid`
  compose further authored detail.

## Wiring

Posed assembly (`posed_body_parts_with_head`) applies face,
groom and cloth detail; `mechanism_frame_mesh` applies
mechanism detail. No new protocol operations; existing
`interaction.posed` / `interaction.assemble` / `mechanism.*`
results simply carry the richer geometry.

## Limits

Authored secondary form, not a sculpted scan or simulated
groom/cloth; folds are proud geometry, not displacement;
independent visual review (L6) remains the gate — no
production-quality claim.
