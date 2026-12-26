# Fluids, volumetrics and pyro (M23, issue #166)

Deterministic grid smoke/fire, PIC/FLIP liquid, SDF volumes and
volume rendering. Implementation: `fluids.blood` (+ `fluids2.blood` sparse/level-set
representations, `fluids3.blood` sparse stepping); protocol surface
in `protocol.blood`; coverage in `fluids_tests.blood`,
`fluids2_tests.blood`, `fluids3_tests.blood`.

## Smoke/fire solver

- **MAC grid**: face-centered velocities (`u`/`v`/`w` staggered),
  cell-centered density, temperature, fuel, pressure and solid SDF.
  Axes 2..64, at most 262,144 cells, fixed `dt` (0 < dt <= 1).
- **Tick order (exact)**: sources (smooth spherical falloff;
  emitted density accumulated by cell volume) → source velocity
  drive → combustion (fuel above ignition burns at a bounded rate,
  releasing heat and smoke yield) → buoyancy and smoke weight →
  vorticity confinement (curl + gradient of curl magnitude) → wind
  drag → boundary enforcement → semi-Lagrangian velocity advection
  → semi-Lagrangian scalar advection (solid cells cleared) →
  dissipation/cooling → boundary enforcement → pressure projection.
- **Projection**: Jacobi Poisson solve for scaled pressure with
  Neumann conditions at walls and solids; the reported `residual`
  is max |lap(q) − div| and `divergence` is the post-projection max
  |div| over fluid cells. Both are diagnostics, never hidden.
- **Substeps**: CFL-chosen from max current/source speed,
  `ceil(speed·dt / (0.5·cell))` clamped to 1..16, reported per tick.
- **Solids**: sphere/box SDFs rasterized into the cell mask; faces
  touching solid cells impose the solid velocity component. Moving
  a solid is an edit (re-rasterize), which invalidates the cache.
- **Failure**: a non-finite field restores the previous committed
  tick and rejects the step; the scene is untouched.

## Liquid (PIC/FLIP)

- Particles transfer velocity to the same MAC grid (trilinear,
  per-face weights), gravity applies to occupied faces, the shared
  projection runs, and grid velocity returns as a PIC/FLIP blend
  (`flip_blend` 0 = PIC, 1 = FLIP, default 0.95). Particles advect,
  clamp inside the domain, and push out of solids along the SDF
  gradient with inward normal velocity removed.
- At most 65,536 particles; initial state is a deterministic lattice
  fill (`fill_box`) or explicit particles. Particle count is
  conserved exactly; `volume_drift` reports reconstructed volume
  relative to the initial estimate.
- **Surface**: kernel-density field at grid nodes (radius 2 cells,
  quadratic falloff), iso-surface by marching tetrahedra with
  edge-key vertex welding — closed manifold meshes away from the
  domain boundary, wound outward. The scene asset binds the surface
  to a stable object ID rewritten on every step/seek/restore.

## SDF volumes

- Node-grid signed-distance volumes with union (min), subtract
  (`max(a, −b)`), intersect (max) and polynomial smooth union
  (bound: `min − k/4 ≤ smin ≤ min`). Incompatible grids reject.
- Mesh-to-volume: signed distance at nodes from closest triangle,
  sign from the geometric normal. Volume-to-mesh: marching
  tetrahedra at the zero level set. Sphere volume converges to the
  analytical value under refinement (tested 13³ → 25³).

## Volume rendering

- `Scene.render_image_volumes` composites every smoke grid over the
  surface render: per-pixel ray march at `cell · step_scale`
  (≤ 4096 steps, early-out at transmittance ≤ 0.001), Beer–Lambert
  absorption from density, ambient + directional single scatter with
  density-gradient shading, and temperature emission (blackbody-ish
  ramp). Marching stops at surface depth, so occluded volume never
  contributes. AOVs remain the surface AOVs.
- Protocol: `volumes: true` on `render.image` / `observe.buffers`
  (still path; not with `physical_camera`/`camera_id` yet) and on
  `render.sequence`. Listing a smoke system in a sequence implies
  volume compositing.

## Determinism, cache, seek, persistence

- Fixed `dt`, no wall-clock or sequential RNG: equal digests mean
  identical state. `seek(time)` restores the nearest baked cache
  frame at or before the target (or resets) and replays forward —
  sequential, chunked, scrubbed and cache-restarted runs agree
  bit-for-bit. Source/solid/physics edits invalidate the cache.
- Authored projects (`blood-project/1`) persist full restart state
  for smoke and liquid — config, sources, solids, fields/particles,
  initial particles, tick, solver version, divergence/residual/
  substeps, cache frames, volume settings and the liquid surface
  object ID — omitted when empty so fluid-free documents stay
  byte-identical. Continuation after reopen is bit-identical.
- Sequences seek smoke/liquid systems to each frame time on the
  pinned clone; cooperative `render.sequence` jobs chunk through
  the same path, so job and one-shot manifests match. Fluids in
  temporal (motion-blur/DoF) sequences reject for now.

## Slice 2 depth (#166)

- **Tile-sparse smoke storage** (`fluids2.blood`): the domain is
  partitioned into 4x4x4 tiles; only tiles whose scalars deviate
  from ambient defaults or whose face velocities are non-zero are
  stored. `SmokeGrid.sparse_tiles(epsilon)` reports active/total
  tiles, stored vs dense floats, memory bytes and savings ratio;
  `SparseSmoke.apply` reconstructs exactly at epsilon 0 (continuation
  digest-identical) and rejects duplicate/corrupt/mismatched tiles
  atomically. Epsilon above 0 prunes faint wisps by design. The
  solver itself still steps dense fields; sparse tiles are the
  storage/transport representation and the refinement substrate.
- **Solver rejection + adaptive pressure**: `set_solver_limits(
  divergence_limit, residual_limit, adaptive_max_iterations)` on
  smoke and liquid. With limits set, the Jacobi projection keeps
  sweeping past the base iteration count (true residual checked
  every 5 sweeps) up to the adaptive cap until both limits are met.
  A step that still exceeds a limit is rejected and rolled back to
  the previous committed tick (solids included); `rejected_steps`
  and `pressure_iterations_used` are reported in diagnostics and
  `fluid.inspect`. No limits = slice-1 fixed solve, byte-identical.
- **Two-way rigid coupling**: a `FluidSolid` with `mass > 0` is
  dynamic. Smoke flow near its surface transfers momentum to it
  (weighted by cell volume and density, delta clamped); liquid
  push-out transfers the positional-correction impulse scaled by
  `liquid_density`. Dynamic solids integrate and re-rasterize each
  substep; cache frames carry their state so seek/replay and
  authored save/open continue identically. Mass 0 stays kinematic.
  Coupling is impulse-based, not a constraint solve against the
  rigid-body world.
- **Narrow-band level-set liquid surface**: signed distance
  `phi = (iso - density) / |grad density|` at grid nodes, clamped
  to +/- `level_band` cells (default 2, range (0,8]). Negative
  inside, zero at the surface, saturated far field.
  `level_set_mesh` extracts the zero crossing, `level_set_volume`
  integrates the inside fraction, `level_set_sample` trilinearly
  samples phi, and band-node counts are reported.
- **Volume shadow march + multiple scattering**:
  `VolumeRenderSettings.shadow_steps` marches Beer-Lambert optical
  depth toward the light per sample so dense cores self-shadow;
  `multiple_scatter` adds an ambient fill strongest where direct
  light is extinguished but density is present. Both default off,
  preserving slice-1 renders exactly.
- **Adaptive refinement indicators**: per-tile levels (0/1/2) from
  density/temperature gradients and speed for smoke, particle
  crowding for liquid. These report where a sparse solver would
  refine; the dense solver does not yet refine.
- Authored `blood-project/1` records carry slice-2 state only when
  non-default (`slice2` object, solid `mass`, volume
  `shadow_steps`/`multiple_scatter`), so slice-1 documents stay
  byte-identical.

## Slice 3 depth (#166)

- **CG pressure solver**: preconditioned (Jacobi) conjugate
  gradient on `A q = -div`, `A = -lap` with Neumann walls/solids,
  warm-started from the previous pressure, mean-projected for the
  constant nullspace. Stops at residual <= 1e-9 (or the slice-2
  limits when set), at most `max(pressure_iterations,
  adaptive_max_iterations)` iterations; iterations used reported
  like Jacobi sweeps.
- **Geometric multigrid**: V-cycles with weighted-Jacobi smoothing
  (omega 0.8, 2 pre / 2 post), full-weighting-style average
  restriction of the residual, rediscretized coarse operators
  (coarse cell solid only when every child is solid), trilinear
  prolongation, 60-sweep coarse solve at <= 4 cells/axis. Same
  stopping/reporting contract as CG. Solver choice is
  `pressure_solver: jacobi|cg|multigrid` at creation (default
  jacobi, slice-1/2 behaviour byte-identical); inspect reports it.
- **Sparse active-region stepping** (`sparse_stepping: true`,
  smoke): tiles holding scalars/velocity above 1e-2, source tiles
  and moving/dynamic-solid tiles form the active set; the
  unchanged dense solver steps their bounding box plus a one-tile
  halo, and cells outside keep exact ambient state. The box edge
  is a Neumann wall for projection, so this is an active-region
  approximation of the global projection — `cells_stepped` and
  active-tile counts are reported so the work is never hidden.
  Wind drag toward a non-zero wind activates the whole domain;
  a full-domain box steps bit-identically to dense; an empty
  domain is a fixed point. Seek/cache replay stays deterministic.
- **Advected level set** (`advected_level_set: true`, liquid):
  phi is seeded from the particle-derived narrow-band field, then
  carried: semi-Lagrangian advection with the projected MAC
  velocity (velocity extension from the closest surface point for
  outside nodes, displacement clamped to one cell), fast-sweeping
  reinitialization toward `|grad phi| = 1` (interface nodes fixed,
  sign/band preserved, count reported), and a PLS-style particle
  correction blend (25% toward the derived field per substep) so
  advection mass loss cannot erode the surface away from the
  particles. `level_set_field/mesh/volume/sample/band_nodes` read
  the carried phi when enabled; `level_set_gradient_error`
  reports mean `||grad phi| - 1|` in the band. Phi persists in
  authored projects and cache frames; digest includes it.
- Authored `blood-project/1` records carry slice-3 state only
  when non-default (`slice3` object), so earlier documents stay
  byte-identical.


## Protocol

`fluid.create_smoke`, `fluid.create_liquid`, `fluid.step`,
`fluid.inspect` (mass/temperature/fuel or volume drift, divergence,
residual, substeps, digest), `fluid.seek`, `fluid.cache`
(bake/restore), `fluid.add_source` (add or edit by `source_id`),
`fluid.add_solid` (sphere/box, optional `mass` for two-way
coupling). Creation accepts solver limits, adaptive cap, coupling,
shadow march, multiple scattering, liquid density, level band,
`pressure_solver`, `sparse_stepping` (smoke) and
`advected_level_set` (liquid); inspect reports rejected steps,
pressure iterations used, sparse tile/work stats, solver choice
and level-set stats including reinitializations and gradient error. All mutations are revision-guarded
and atomic; rejections leave the scene unchanged.

## Limits and gaps

- Sparse stepping steps a bounding box, not per-tile sparse
  fields: two distant plumes step the box between them too, and
  the box edge is a Neumann wall for the projection. Authored
  restart state remains dense fields.
- CG/multigrid are CPU solvers on the dense grid; no GPU, no
  algebraic multigrid, multigrid coarsening is rediscretization
  (not Galerkin) and solid coarsening is majority-free (fluid if
  any child is fluid).
- Liquid is PIC/FLIP, not SPH; the advected level set needs its
  particle-correction blend to hold volume (pure advection +
  reinitialization erodes), and two-way coupling is impulse-based
  against fluid solids, not constraint-coupled to the rigid-body
  world.
- Volume rendering adds a shadow march and multiple-scatter fill
  to single-scatter gradient shading; no spectral transport, no
  GPU, refinement indicators do not yet drive adaptive grids.
- Grid caps (64/axis, 262,144 cells) and the 65,536-particle cap
  are unmeasured at the ceiling; see `docs/performance.md` for
  measured fixture costs. Dedicated-hardware p95 remains open
  under #169.

## Measured (shared VM, Blood v0.0.22 release build, via protocol)

- Smoke 32×48×32 (49,152 cells), buoyancy + vorticity: 60 steps in
  ~7.1 s (~119 ms/step); post-projection divergence ~9.5e-5.
- Volume-composited render 128×128 over that plume: ~124 ms.
- Liquid 24³ grid, 1,690 particles: 60 steps in ~0.76 s
  (~13 ms/step including surface remesh); volume drift +5.9% over
  the run. The absolute volume estimate over-reads the fill box
  (kernel-density iso level is not yet calibrated to particle
  spacing); drift is relative to the same estimator.
