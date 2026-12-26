# Character short fixture — M29 domain evidence (#172)

One of the six M29 creative-domain fixtures. An external agent
builds a rigged character with garment cloth and groomed hair
through generic protocol operations only, drives a 48-frame /
24 fps walk cycle, saves mid-sequence, reopens in a fresh process,
repairs an injected defect on a preview branch, and proves foot
contact locking and IK/FK reach. This slice does not close any
#172 checkbox — independent/human visual review, retargeted-contact
review at production quality, and the remaining domain fixtures
stay open (gaps below).

## Fixture (`tools/character_short.py`)

Two engine processes, generic ops only, 751 assertions / 1141 ops:

1. Build: ground/backdrop, segmented-box humanoid body generated
   in-tool and imported via `io.import` (OBJ, 180 vertices,
   explicit per-vertex skin weights, torso rings blend spine/chest),
   17-joint skeleton (pelvis/spine/chest/neck/head, shoulder/elbow/
   wrist x2, hip/knee/ankle x2) with dual-quaternion skinning;
   source bind mesh hidden, skinned output is the character.
   Facial smile blend shape (neck-driven) + elbow corrective.
   Cape garment (7x9 grid, pinned shoulder row, torso box mesh
   collider), hair groom (4 guides, 44 strands, clump/curl/noise).
   Physical camera take; camera animation with a layered eye.x arc
   (override + additive bob layer), clip-mapped target.y
   (smoothstep ease, fades, mask weight), driver eye.y
   (`1.55 + 0.12 sin(pi t)`), and a contact marker.
2. Walk frames 0-23: joint poses are not animation channels, so
   the agent poses the rig per frame (hip swing, knee bend on
   swing-through, ankle flattening, counter-swinging lowered arms,
   root bob/sway), steps garment and hair at 24 fps, evaluates the
   camera animation, renders 96x54, and records ankle/head world
   positions, garment stretch, and hair root drift into its own
   manifest. Ankle height ranges over contact (~0.08 m) to lift
   (~0.28 m); all frame digests distinct; object-ID AOV presence
   checked for character/garment/hair at frames 0/24/47.
3. Authored `project.save` at frame 24 (274,908-byte document),
   process exit. Fresh process `project.open`: stable object IDs
   0-5, rig (17 joints, 2 blend shapes), garment and hair solver
   times restored at 1.0 s, frame-23 render byte-identical to the
   pre-save render. Walk continues frames 24-47 with the smile
   weight ramping in; 48/48 distinct digests.
4. Defect/repair: hair object hidden — frame digest changes, hair
   absent from the object-ID AOV while the character remains,
   `scene.describe` names the hidden object. Repair on a preview
   branch restores the exact baseline digest; commit preserves all
   IDs and the mainline digest.
5. Contact/IK proofs: point-constraint foot lock on ankle L
   (residual 0); root then moves/rotates and the planted ankle
   drifts 3.1e-17 m. IK/FK arm reach error 0.063 at blend 0.5,
   ~0 at blend 1. A 24-frame `render.sequence` camera-move
   manifest over the final pose has 24 distinct digests
   (1 hierarchy build, 215 refits).

Native matrix: `character_short_tests.blood` (8 tests) pins the
same behaviours at engine level — walk-cycle ankle contact/lift
and determinism, counter-swing sign, foot-lock drift, IK/FK blend
reach, facial/corrective shapes, cape-vs-torso-collider with
snapshot replay, hair root-drift bound and root repair, and a
protocol build + authored round-trip. `character_short_smoke` in
`main.blood` (exit 169) wires the protocol surface into the
production binary; `tools/test_agent_alpha.py` runs the harness.

## Measurements (shared VM, release build, via protocol)

Not dedicated-hardware p95. Per-frame cost (15 rig poses + garment
step + hair step + animation evaluate + 96x54 render + 3 inspects,
~22 ops) median ~145 ms, max ~232 ms. Phase wall times: build
~0.70 s (34 ops), first half + save ~3.4 s (530 ops), reopen +
second half ~3.7 s (560 ops), defect/repair ~0.33 s (10 ops),
contact/IK + camera sequence ~7.1 s (7 ops, dominated by the
24-frame sequence render). The per-frame op count is the honest
cost driver: posing is one revision-guarded op per joint.

## Gap audit

- **No rig-pose animation channels.** Walk posing is agent-driven
  per frame (~15 `rig.pose` ops/frame); `render.sequence` cannot
  evaluate joint poses, so sequence manifests cover camera motion
  only. Owning capability: M25 (#168) joint channels or a pose
  track asset.
- **Treadmill walk.** Root translation is bob/sway only: garment
  attachments are constant-velocity anchors and hair scalp motion
  is a fixed velocity, neither bound to evaluated character
  transforms, so a travelling walk would leave cape/hair behind.
  Foot slide is therefore unmeasured. Owning: M22 (#165)
  attachment binding.
- **Stylized segmented body.** Overlapping box shells report
  `inspect.defects` self-intersections/disconnected components on
  the source/output, and the open garment sheet / hair tubes report
  boundary edges (512 records total, the reporting cap); no flipped
  faces, stage geometry clean. A
  production character needs a single watertight skinned mesh with
  painted/geodesic weights and corrective sculpting. Owning:
  M24 (#167) character templates / weight painting.
- **Facial performance is one driven shape.** No lip-sync, eye
  rig, or expression library; smile is a neck-driven delta ramp.
  Owning: M24 (#167).
- **Contact is a point lock, not contact intervals.** No
  ground-contact detection, toe roll, or pressure; ankle height
  is measured, not solved against the floor. Owning: M24 (#167).
- **Hair/garment do not follow the rig.** Cape pins and scalp are
  world-space; head/torso motion does not carry them (small at
  this bob amplitude, wrong in general). Owning: M22 (#165).
- **No independent visual review** of the 48 frames, and no
  retargeted-performance comparison; both are #172 acceptance
  requirements, not fixture-internal checks.
