# Character head construction (#402, A06)

Reusable native modeling controls in `head.blood` turn a simple
parametric cage into an editable head mesh. Character design stays
with the external artist/agent: parameters are proportions and
feature strengths, never a baked identity or supplied asset.

## Cage parameters (metres, +Y up, +Z face front)

`width`, `height`, `depth` (0.04–0.60 m); `jaw_width`, `cheek`,
`brow`, `nose`, `chin`, `eye_spacing`, `mouth_width` (0–1);
`asymmetry` (−1–1, intentional left/right cheek difference).
Invalid values reject; nothing is clamped silently.

The cage is a 32-segment × 24-ring deformed sphere profile:
cranium round, jaw taper, neck narrowing, nose/brow/cheek/chin
gaussian feature displacement, eye-socket and mouth insets.
Topology is fixed across proportions, so two distinct heads share
vertex/face counts and landmark IDs — revisions and weight
transfer stay meaningful.

## Landmarks, loops, regions, weights

22 named landmarks (crown, forehead, brows, eyes, upper/lower
eyelids, nose bridge/tip, cheeks, mouth corners, lips, jaw,
chin, neck) resolve to stable vertex IDs with positions.
Eye loops (10 vertices each) and mouth loop (12) are ordered by
polar angle around their centres. Every vertex carries an
anatomical region code (cranium/forehead/brow/eye/nose/cheek/
mouth/jaw/chin/neck) and a jaw-bone skin weight; head weight is
`1 − jaw`, a partition of unity by construction.

## Expressions

`express` applies blink (eyelid-region vertices toward the eye
centre line), smile/frown (mouth corners up/out or down, cheek
lift) and jaw opening (jaw-weighted rotation about the jaw
pivot) to a copy, reporting eyelid gap, lip gap, maximum edge
stretch versus rest (surface-continuity evidence), worst weight
error and moved-vertex count. Weights outside blink/jaw 0–1 or
smile −1–1 reject.

## Protected cheek edit

`cheek_edit` applies a gaussian cheek displacement whose mask is
exactly zero at eye, eyelid, lip, mouth-corner and nose-tip
landmarks (smoothstep inside 0.9 × radius), so editing cheek
shape after rigging cannot drift identity features;
`protected_drift` is reported and must be 0. Through the
protocol (`head.cheek_edit`) the edit writes into the scene
object vertex-by-vertex under revision guards, after verifying
topology and that protected landmarks still sit at cage
positions; the edited mesh persists in `blood-project/1`.

## Inspection views

`views` reports front width/height, profile depth, three-quarter
width, front silhouette area, wireframe edge count and clay
evidence (mean front-facing normal z), plus proportion ratios
(height/width, eye spacing, mouth, jaw). These are measurements
for an agent to judge front/profile/three-quarter/clay/
silhouette/wireframe, not rendered images.

## Protocol

`head.create` (mutating; returns object ID, landmarks, loops,
view measurements), `head.inspect`, `head.expression`
(non-mutating previews), `head.cheek_edit` (mutating).

## Limitations / remaining acceptance

- Cage topology is a fixed lat/long grid: no authored edge-flow
  retopology, no separate eyeball/teeth/tongue geometry, eyelids
  are region vertices, not shells with thickness.
- Expressions are analytic deltas, not corrective shapes solved
  against a rig; contact is gap measurement, not collision.
- Head only: body proportions/reach extend later (#413).
- No independent visual review against an unfamiliar brief yet;
  scripted tests here cannot establish original character
  creation. That acceptance item stays open.






