# Character anatomy depth (blood-anatomy/2)

General tools for any character brief, not one scene:

- **Proportion priors without a reference** (`anatomy.inspect`):
  canonical adult ratios (head units, shoulder/hip/torso/limb/
  hand/foot, asymmetry) measured and reported with violations,
  worst prior and score. Stylised briefs may exceed them
  deliberately; nothing is silently clamped.
- **Enforcement on request** (`anatomy.correct`): out-of-band
  fields move to the nearest band edge, height unchanged.
- **Sculpted segment profiles**: muscle/fat/definition drive
  deltoid/biceps/forearm/thigh/calf peaks along each segment;
  head width/depth profile gives jaw/cheek/forehead forms.
- **Corrective joint shapes**: flex grows outer bulge, deepens
  inner crease and preserves volume vs a plain bend collapse.
- **Articulated hands and feet**: palm, five fingers x three
  phalanges with knuckles and opposed thumb, curl parameter;
  heel/arch/forefoot/five toes. Visible assembly uses these
  plus profiled forearms for any solved interaction frame.
- **Sculpted full-body build** from a body spec + anatomy spec.

Limits: parametric sculpt, not a scanned body; no skin
micro-detail, simulated soft tissue or cloth; independent
visual review (L6) remains open.
