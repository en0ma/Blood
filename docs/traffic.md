# Traffic, navigation and crowd simulation (A24, #417)

Editable directed **lane and pedestrian networks**: nodes, directed
edges (vehicle lane or pedestrian path, width, speed limit, optional
signal group), and agents authored by origin/destination node.
Routes are found in-engine with Dijkstra over kind-matching edges.
An agent with no route is reported **unreachable** and never
spawned or teleported.

The default network is a signalised crossing: east-west and
north-south vehicle lanes (right-hand traffic), a pedestrian
crossing over each road, signalised crosswalks where sidewalks
cross the north-south road, and sidewalks. Densities are `sparse`
(the crossing with two vehicles and two pedestrians), `medium`
and `dense`.

## Signals

Each signal group cycles with a period and green duration; groups
are offset by half a period. Vehicles get green, then amber
(braking for amber when stopping is feasible, otherwise the amber
entry is counted), then red. Pedestrians crossing the same group
get green only after a clearance interval, so a crossing and its
traffic are never green together. Entering a signalised edge on
red is counted as a signal violation.

## Movement and avoidance

Fixed-step deterministic simulation. Seeded per-agent variation
(speed factor, departure jitter, lateral offset, gait stride and
phase) is hashed from `(seed, agent id)` only, so editing an
isolated route cannot change another agent's variation.

- Car-following and crossing conflicts use oriented clearance in
  each agent's heading frame, with a conservative braking curve.
  The lower-priority agent yields; same-lane leaders and head-on
  traffic are always yielded to; an agent merely beside a lane,
  moving parallel, does not block it, but one moving laterally
  into the lane (a pedestrian entering a crosswalk) does.
- Pedestrians pass each other laterally instead of stopping face
  to face.
- Wait-for cycles among stopped agents are detected as
  **deadlocks**, counted after a declared duration, reported as
  intervals, and held — never resolved by driving through.
- Spawn is delayed while the origin is occupied; arrival is
  **despawn**, with spawn/despawn times per agent.

## Cue timing, gait, detail budgets

`traffic.cue` times a vehicle crossing of an authored cue point
to an authored cue time by shifting departure by the estimated
route travel time, then simulates and measures the actual error.
Infeasible cues (departure before zero, or the cue instant is red
for that agent) are named, never silently retimed.

Pedestrian feet are planted by distance-based gait phase; planted
foot slip is measured from world foot positions. Detail budgets
classify agents full / instanced / impostor by camera distance
with a hard cap on full-detail agents per frame (farthest demoted
first) and instance-batch counts by kind and detail. Camera
changes never move an agent: trajectory digest is camera
independent, detail digest is not.

Reports carry active/waiting/arrived/unreachable counts, collision
pair-frames with first occurrence, minimum clearance, signal
violations and amber entries, deadlock events, foot slip, planted
frames, continuity error, cue error, work counters and an
estimated memory figure. Conflicts return as compact intervals
against tolerances declared in the spec. The authored record
encodes to a flat record and decodes exactly, so seek, scrub and
reopen reproduce the same digest. `traffic.revise` changes one
agent's route and verifies unrelated trajectories are preserved
bit-for-bit when the changed agent does not interact with them.

## Protocol

- `traffic.simulate` — density, seed, frames/fps, variation,
  detail budget, optional authored `agents` on the default
  network, `include_frames`.
- `traffic.cue` — cue agent/time plus the same density/seed/agents.
- `traffic.revise` — agent, new origin/destination.

All three are read-only. Custom networks use the native authored
record (`traffic_encode`/`traffic_decode`).

## Honest limits

Agents are oriented rectangles on a ground-plane network: no lane
changing, turning radius or vehicle dynamics, and avoidance is
braking-only (plus pedestrian lateral passing). Memory is a
documented estimate and frame cost is work counters, not
wall-clock time; dedicated-hardware p95 stays with #169.
Independent visual review on an unfamiliar brief (L6) remains
open; no acceptance checkbox is closed by this slice.




