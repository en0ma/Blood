# Visible posed assembly — Cyclist stage 2 (#421)

`blood-visible-assembly/1` (`visible_assembly.blood`) turns a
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
  crank rotated to the frame, five rider part objects
  (shirt/pants/skin/shoes/hair) with authored materials (skin
  albedo from the human-look model, #419), and an optional road
  strip whose dashes shift with travel distance so the world
  moves past the rider between frames. Returns every object ID,
  bounds, counts, contact measurements and a deterministic
  digest. The rear axle sits at the origin; measurements stay in
  solver world coordinates.

Both take the `interaction.solve` parameters (scenario
`ride_flat|ride_turn|ride_bump`, body/mechanism presets, frames,
fps, speeds, locks) plus `frame` (default 24) and `radial`
(segment shell tessellation, 6..24, default 12).
`interaction.assemble` adds `include_ground` (default true).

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
Hands curl around the grip bar; shoes sit sole-on-pedal with
heel behind and toe forward; the garment hem is a flared shell
to the solver's lagged hem point.

## Rendering frames

`tools/cyclist_stage2_frames.py` is an external client that uses
only the public protocol: for each requested frame it starts a
fresh engine process, calls `interaction.assemble`, then
`render.image` from side / three-quarter / front cameras, and
writes PNGs plus a contact sheet. Directional light `direction`
is **toward the source** (upward for a sun); passing a downward
direction puts the sun below the horizon and top faces render
black — that was the stage-1 proxy render's lighting defect, a
client error, not an engine one.

## Honest limits

Segment shells intersect at joints instead of forming one welded
skin. The head is an ellipsoid with a hair cap, not the #402
cage head with eyes, teeth and expressions. Hands are palm and
finger shells, not articulated digits. The garment is a flared
shell, not cloth simulation. Steering moves the grip anchors but
the frame/fork mesh is not yet steered as a separate object, so
in `ride_turn` the hands can sit slightly off the visible bar.
No street, buildings, traffic, vegetation, golden-hour look or
motion blur — stages 3–4. Rendered frames are evidence for
independent visual review (L6), which remains open; they are not
a substitute for it.
