# Mechanical assemblies and kinematics (A19, #412)

Editable assemblies built from authored dimensions in native Blood
(`mechanism.blood`), with exact rolling/drive kinematics. This is
the mechanical foundation for The Cyclist (#421): a general-purpose
assembly, not a cyclist-specific shortcut.

## Coordinates and assumptions

Metres, x forward, y up, z lateral, ground plane `y = 0`. Axles ride
at exactly wheel radius, so pivot drift is zero by construction and
reported. Kinematics assume **no-slip rolling** and an **engaged
drive**; when authored crank travel disagrees with ground travel the
disagreement is returned as `slip_residual_rad`, never hidden.
Declared tolerance: exact relations hold to 1e-9 in native tests.

## Authored spec

`MechanismSpec`: wheel radius, wheelbase, crank length, chainring and
base cog teeth, steering limit, frame (seat) height, handlebar width,
tire width, spoke count. Validation rejects out-of-range dimensions
and a bottom bracket that would strike the ground at crank bottom.
Defaults: kind 0 bicycle (0.35 m wheels, 44/16 gearing), kind 1 cargo
tricycle (0.26 m wheels, 1.35 m base, 36/24 gearing, cargo bed, twin
rear wheels) — a second assembly with different geometry.

Gears 0..7 step to smaller cogs from the authored base cog.
`mechanism_shift` keeps wheel angle continuous across a gear change,
rescales crank angle by the ratio change, and reports the cadence
factor for the same road speed.

## Geometry

`mechanism_build_scene` adds separate editable objects —
`[frame, rear wheel(s), front wheel, crank]` — so parts can be
selected, posed and revised independently. Frame/fork/stays/
handlebar/seat are hexagonal-prism tubes between authored anchor
points (rear/front axle, bottom bracket, seat top, head top,
handlebar centre); wheels are segmented tire and rim rings with
individual spoke tubes alternating hub-flange side; the crankset has
a chainring, opposed crank arms, pedal spindles and pedal bodies.
All of it is ordinary mesh geometry in `blood-project/1`, so it
saves, reopens and renders like any other object.

`mechanism_revise_scene` replaces an assembly with a revised spec
(e.g. a new wheel radius): new objects are built, old IDs are hidden
(never recycled), unrelated geometry and animation are untouched,
and invalid old IDs reject before any mutation as failed anchors.

## Protocol

- `mechanism.build` (mutates) — authored spec fields optional;
  returns object IDs, face total and axle/bottom-bracket anchors.
- `mechanism.evaluate` (read-only) — distance/crank/steering/gear in;
  drive ratio, wheel and expected wheel angle, slip residual,
  development (metres per crank revolution), steering clamp and
  within-limit flag, pivot drift, pedal positions, stationary flag.
- `mechanism.revise` (mutates) — old object IDs plus revised spec;
  returns new IDs, anchor drift and failed-anchor count.

Registry 278 → 281 operations, smoke exit 229.

## Evidence and limitations

L1: native `mechanism_tests.blood` (10 tests) — no-slip identity,
stationary/reverse, gear-shift continuity, steering clamp, pedal
opposition, spec rejection, bicycle/tricycle geometry and counts,
radius revision preserving an unrelated object, determinism.
L2/L3: scene objects through the public protocol plus an alpha
end-to-end class. Open: rider coordination (#414), persistent
relationship constraints (#411), chain/belt geometry as a simulated
loop, steering geometry coupling the front wheel object pose to the
steering angle, independent visual review and dedicated-hardware
timing. No acceptance checkbox is closed by this slice.
