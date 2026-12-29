# Full-body anatomy (A20, #413)

Native Blood (`body.blood`, `blood-body/1`) constructs an editable
full body from a proportion specification — height, head units,
shoulder/hip width, torso depth, limb radius, hand/foot scale and
asymmetry — instead of baked vertices. Two presets ship
(`athletic` 1.85 m / 7.5 heads, `compact` 1.58 m / 6.5 heads);
every parameter is range-validated and intentional asymmetry is
supported.

- **Landmarks:** a shared 24-landmark vocabulary (crown, chin,
  neck, shoulders, elbows, wrists, fingertips, pelvis, knees,
  ankles, toes, …) identical across proportions, so revisions and
  retargeting compare like with like.
- **Joint regions:** 12 regions (neck, shoulders, elbows, wrists,
  hips, knees, ankles) with deformation-loop radii and flex limits.
- **Mesh:** head ellipsoid, torso, arms with five-finger hands,
  legs with feet, built as tapered segment shells in one `Mesh`
  with measured volume, area and silhouette. Segment shells
  intersect at joints; this is not yet one welded skin.
- **Pose stress:** grip, seated and extended poses report max
  segment stretch, volume ratio, capsule intersections and
  penetration against declared tolerances. Intersections are
  capsule approximations, not triangle-exact.
- **Revision:** changing physique reports facial-identity
  preservation (head height within 2%), landmark remapping,
  volume ratio and weight-transfer change.
- **Persistence:** specs encode to a flat authored record and
  decode exactly (digest-stable), so a body reopens as parameters.
- **Views:** front/profile/three-quarter silhouette extents for
  clay review; independent visual review (L6) remains open.

Protocol (read-only, scene unchanged, registry 296 → 299):
`body.build`, `body.stress`, `body.revise`. Smoke exit 234.
Tests: `body_tests.blood` (9) plus alpha `BodyA20`.

Gaps: welded continuous skin, sculpted hands/face, retopology and
weight transfer onto arbitrary meshes, garment/hair coupling
(#419), independent visual review.



