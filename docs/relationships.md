# Mechanical relationships (B18, #411)

Persistent relationships between stable anchors on scene objects,
authored on the scene and serialized in `blood-project/1`
(omitted when empty, so older documents stay byte-identical).
Units are metres and radians, world space, right-handed.
Authored constraints are separate from evaluated transforms:
evaluation is a pure function of the authored scene plus drive
inputs, so sequential playback, random-access scrubbing and a
reopened project agree bit-for-bit. Preview never mutates.

## Kinds

- **hinge** — the follower rotates about the driver anchor axis
  line by the drive angle (radians from the rest pose captured at
  add time), clamped to `[min_angle, max_angle]`. A translated
  driver carries the hinge point and follower with it. Door
  hinges and steering pivots are this kind.
- **distance** — the follower translates along the anchor line so
  the anchor separation equals `rest_distance`. A moving driver
  drags the follower at fixed separation (linkage rods, tethers).

Anchors are `{object, point, axis}` in object-local space, so
relationships survive hierarchy edits and generated instances
whose object IDs are stable.

## Evaluation reports

`relationship.evaluate` returns one report per relationship:
`status` (0 ok, 1 missing driver, 2 missing follower,
3 priority conflict, 4 disabled, 5 cycle, 6 degenerate),
`residual_m` (`|separation − rest|` after evaluation),
`applied_angle_rad`, `clamped`, `affected_object`,
`within_tolerance` and the evaluated follower origin.
Higher `priority` wins a follower; losers are not applied and
report their residual against the evaluated pose. Cycles in the
follower→driver graph apply nothing. Deleted targets report
missing until deliberately rebound with `relationship.rebind`,
which recaptures rest state.

## Operations

`relationship.add`, `relationship.evaluate` (preview),
`relationship.commit` (one revision step, returns previous
locals for undo), `relationship.inspect`, `relationship.rebind`,
`relationship.remove`. Mutations require `expected_revision`;
stale writes reject atomically.

## Limitations

- Hinge axis reorientation is not transported: rotation is about
  the current driver axis from the captured rest pose (translated
  to the current hinge point). Residuals expose any separation
  drift this causes.
- Distance evaluation translates only; it does not orient the
  follower or solve multi-link closure beyond priority ordering.
- No dynamics: relationships are kinematic constraints, not
  forces. Independent visual review and dedicated-hardware
  timing remain open (L6/L7 evidence).

