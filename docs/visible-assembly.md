# Visible posed assembly — Cyclist stage 2 (#421)

`blood-visible-assembly/2` (`visible_assembly.blood`) turns a
solved interaction frame (#414) into visible, editable scene
geometry. Stage 1 was numbers only; stage 2 is the first thing a
human or an agent can look at: a posed rider on an editable
bicycle, hands on grips, shoes on pedals, over a road strip.

It is general tooling, not a cyclist shortcut. The posed-body
builder works for any solved interaction frame (ride, seated
reach, gait); the assembly combines it with any mechanism
assembly (#412 bicycle or cargo tricycle) and any authored body
proportions (#413). The Cyclist film is the exam that exercises
these tools together, not a special case inside them.

## Operations

- `interaction.posed` (read-only) — solve one ride frame and
  build the posed rider part meshes without touching the scene.
  Returns part names with vertex/face counts, head/pelvis
  positions at the assembly origin, contact measurements
  (pedal slip, grip drift, reach, joint violation, penetration),
  and the signed wheel/crank angles. Bounded: no vertex arrays.
- `interaction.assemble` (mutating, revision-guarded) — build
  the assembly in the scene: mechanism objects with wheels and
  crank rotated to the frame, nine rider part objects
  (shirt/pants/skin/shoes/hair/eyes/iris/teeth/lips) with
  materials from the human-look model (#419: skin albedo and
  roughness, hair colour, iris, teeth whiteness, lip tint,
  fabric) carrying procedural PBR detail (fabric/skin/hair/paint/
  rubber/metal/asphalt/foliage/concrete, `docs/pbr-detail.md`),
  and an optional road
  strip whose dashes shift with travel distance so the world
  moves past the rider between frames. Returns every object and
  material ID,
  bounds, counts, contact measurements and a deterministic
  digest. The rear axle sits at the origin; measurements stay in
  solver world coordinates.

Both take the `interaction.solve` parameters (scenario
`ride_flat|ride_turn|ride_bump`, body/mechanism presets, frames,
fps, speeds, locks) plus `frame` (default 24) and `radial`
(segment shell tessellation, 6..24, default 12).
`interaction.assemble` adds `include_ground` (default true).
Head/face/hair controls on both: `blink` 0..1, `smile` -1..1,
`jaw` 0..1 (expression deltas on the #402 cage), `melanin`
0..1, `hair_length` 0..1, `hair_strands` 0..720 (default 360) (groomed strand
shells), `gaze_yaw_deg` -45..45. Responses add `head_faces`,
`hair_strands`, `eyelid_gap_m`, `lip_gap_m` and
`identity_digest` (look revisions preserve it). Out-of-range
values reject; nothing is clamped silently.

## Conventions

Metres, x forward, y up, z lateral. Forward rolling/pedalling is
clockwise about +Z, so wheel and crank angles are **negative**
for forward travel: a pedal at the top moves forward, a pedal at
the front moves down. Stage 1 established this by rendering
proxy frames (the rider was pedalling backwards); this slice
brings `mechanism.evaluate` and the interaction solver onto the
same signed convention, so mechanism, interaction, proxy ride
and the visible assembly all agree. Reverse travel gives
positive angles. Gear-shift continuity preserves the signed
wheel angle.

The rider is translated by the frame's travel distance so the
assembly is framed at the origin at any frame; the road dashes
carry the travel instead. Head centre follows the torso lean.
Hands wrap the grip bar (palm, four curled fingers, thumb);
shoes sit sole-on-pedal with heel behind and toe forward.
Clothing follows the body: shirt torso with flattened chest
volume, trouser legs to the ankle. An earlier garment cone to
the solver's hem point rendered as a cloak covering seat and
rear wheel and was removed; the hem stays a measured diagnostic.
The head is the #402 parametric cage (landmarks, eye/mouth
loops, brow/cheek/nose/chin displacements, blink/smile/jaw
expression deltas) oriented by a basis blending world up with
the torso lean, with ears, sclera eyeballs, iris/pupil along
the gaze direction, lid arcs with lash lines that drop with
blink, brow arcs, mouth cavity, upper/lower teeth arcs and
lips that follow smile/jaw. Hair is a scalp shell cut at the
hairline (high forehead, lower nape) plus deterministic
groomed strand shells swept back and down, varied by the #419
groom control. Ground dressing includes sidewalk, hedge
row and windowed building masses behind the rider.

## Rendering frames

`tools/cyclist_stage2_frames.py` is an external client that uses
only the public protocol: for each requested frame it starts a
fresh engine process, calls `interaction.assemble`, then
`render.image` from side / three-quarter / front cameras, and
writes PNGs plus a contact sheet. Directional light `direction`
is **toward the source** (upward for a sun); passing a downward
direction puts the sun below the horizon and top faces render
black. Intensity matters as much as direction: at sun 3.2 the
rider rendered near-black (shirt pixel ~9,46,64) through the
BRDF 1/pi factor and was misread as inverted normals; the
frames tool uses sun 7.5 + sky fill + rim.

## Feedback loop

`tools/cyclist_feedback_loop.py` interrogates the assembly with
the engine's own tools, not pixels alone: observation
snapshot/overview, preview/pick, mask/witnesses, surroundings/
ratio measurement, composition, constraint preview, delta
isolation of a one-part edit, render.compare exactness,
tracking plan, animate.exceptions and quality.compare with
fault injection. 14 checks; failures are the repair list.
Latest evidence: pedal slip ~1e-16 m, grip drift 0, mask visible
fractions shirt 0.82 / pants 0.74 / skin 0.73, pick hits shirt,
delta changed exactly the edited part, render.compare exact.

## Honest limits

Segment shells intersect at joints instead of forming one welded
skin (surroundings clearance 0 between shirt/pants/skin/frame).
The cage head is a parametric surface with authored feature
displacements, not a sculpted scan; skin/hair response is the
#419 model approximated by authored materials (no SSS or pore
displacement in the renderer yet). Hair strands are groomed
shells, not simulated groom. Hands are palm and finger shells,
not articulated digits. Clothing is shaped shells, not cloth
simulation. Steering moves the grip anchors but
the frame/fork mesh is not yet steered as a separate object, so
in `ride_turn` the hands can sit slightly off the visible bar.
Street dressing is masses and hedges, not the #415 architecture
assembly; no traffic, vegetation, golden-hour look or motion
blur — stages 3–4. Rendered frames are evidence for
independent visual review (L6), which remains open; they are not
a substitute for it.



## Smooth surfaces (PQ1)

`surface.inspect` measures faceting: subdivision level,
smooth-shading state and adjacent-face normal angles
(mean/p95/max, sharp fraction) per object. `surface.smooth`
applies subdivision level 0..2 plus a smoothing angle to a
bounded object set and returns the post-edit measurement.
Detect faceting, repair, re-inspect. Rider parts and hedges
ship subdivided and smooth-shaded; mechanism tubing is
12-sided (6 for thin spokes) and smooth-shaded.
