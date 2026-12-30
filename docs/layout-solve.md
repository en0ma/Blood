# Layout, support and framing solvers (`blood-layout-solve/1`)

General granular taste primitives (T4): the agent declares
blocking/support/framing constraints, Blood returns the exact
solution, a residual per constraint and the inverse edit.
Read-only; nothing is silently relaxed. No presets.

## `solve.layout`
Separate axis-aligned boxes (`centers`, `half` extents) to at
least `gap` clearance, inside optional `bounds_lo/hi`, never
moving `locked` items. Iterative projection along the
least-penetration axis. Returns solved `centers`,
`displacements`, `inverse_displacements`, per-pair
`layout_gap` shortfall and `layout_bounds` violation
residuals (metres), `feasible`, `iterations`. Locked or
too-small-bounds layouts report `feasible: false` with the
shortfall named.

## `solve.support`
Rest each box exactly `clearance` above the ground plane
(`ground_y`, supporter `-1`) or its supporter box's top face
(chains allowed, cycles/self-support rejected). x/z unchanged;
locked items keep y and report their `support_gap` residual.

## `solve.framing`
Move the camera along its current ray from the subject to the
distance where the subject sphere (`radius`) fills
`1 - margin` of the tighter frame dimension (`fov_y_deg`,
`aspect`), and aim so the subject centre lands at NDC
(`ndc_x`, `ndc_y`) — rule-of-thirds/headroom are declared
values, not presets. Returns `camera`, `target`,
`inverse_camera/target`, `distance`, `subject_fraction`,
residuals, `feasible`.

Limits: AABB layout (not mesh collision), spherical subject
framing, solvers hit declared numbers — they do not choose
them. L6 visual review remains the quality gate.
