# Procedural architecture and environmental detailing (A22, #415)

`blood-architecture/1` generates an editable city block of distinct
storefront plots with a connected sidewalk, as nested modules in
native Blood (`architecture.blood`). It is a general block generator,
not a shot fixture: plot count, width, depth, floor heights, sidewalk
width, weathering, variation seed and per-plot overrides all drive the
same module system. Units are metres; the facade plane is `z = 0`,
buildings extend to negative `z`, the sidewalk runs `z = 0..sidewalk_w`
and the street beyond it.

## Modules

Nesting is plot → facade → storefront / windows / door / sign band /
blade sign / awning → mullions and sills, plus cornice, parapet,
gutter and downpipe, glazed interiors (counter, shelves, ceiling
lights behind the storefront), sidewalk paving slabs whose edges land
on plot boundaries (so the sidewalk is continuous across plots), curb,
door step, and street furniture (lamps on even plots, one seeded
bench / planter / bike rack / bin per plot) kept in the curb zone so
the walking band stays clear. Catenary cables (parabola approximation,
exact at both anchors, 8 segments per span) run between neighbouring
facade anchors above the signs.

Every module carries kind, plot, parent, nesting depth, centre, size,
support code (ground / facade / roof / interior floor / suspended),
detail tier (0 silhouette … 3 microdetail), a weathering mask value
(exposure-driven: ground splash, gutter streaking, sheltered
interiors, bleached parapets), a seeded variation value and its seed.
A plot's seeded stream depends only on `(seed, plot, stream)`, so
editing one plot cannot reshuffle its neighbours.

## Public interface

All three operations are read-only and return bounded summaries;
module arrays stay in-engine.

- `architecture.build` — spec params (`seed`, `plots` 1..16,
  `plot_width_m`, `depth_m`, `storefront_h_m`, `storey_h_m`,
  `sidewalk_w_m`, `weathering`, `variation`, per-plot `overrides`
  `{plot, floors?, weathering?, sign_h_m?, awning? 0|1|2, hue?}`).
  Returns block digest, module count, width and per-plot
  floors / height / module count / digest. Out-of-range values and
  duplicate override plots reject; nothing is clamped silently.
- `architecture.inspect` — same spec; returns module counts by
  family, scale readings (door height, clear sidewalk width, sign
  letter height), floating / unsupported fixture counts, AABB
  intersection count (parent–child and paving contacts excluded),
  repeated vs distinct facade digests, weathering mean/max, detail
  included at walking (8 m), tracking (25 m) and overhead (80 m)
  distances (projected-size thresholds per tier), and estimated
  triangles / bytes / work units.
- `architecture.revise` — base spec plus `edit` override for one
  plot. Regenerates and verifies: edited plot digest changed, every
  neighbour digest bit-identical, unrelated overrides preserved, and
  the encoded spec (`architecture_encode` / `architecture_decode`)
  reopening to the same block digest.

## Evidence and limits

Native tests (`architecture_tests.blood`, 10 tests) cover all module
families and nesting, determinism and seed sensitivity, zero-variation
uniformity, weathering exposure ordering and per-plot override
isolation, cable anchor/sag exactness, scale/support/LOD inspection,
fault injection (a lifted bench must be reported floating), one-plot
revision with stable neighbours and exact reopen, a plot/width
property sweep, the rejection matrix, and the protocol surface.
Tolerances are stated in the test file before comparison.

Limits, plainly: modules are boxes with authored dimensions — no
bevelled profiles, pitched roofs, bay windows or curved facades yet;
interiors are three furniture families behind glazing, not fitted
rooms; weathering is a per-module mask value, not a texture;
intersections are AABB-based; detail tiers use projected size, not
occlusion. No close/wide views have been published and no independent
visual review exists, so no acceptance checkbox is closed. Evidence
is L1–L3; L4–L7 (external-agent build, cross-system workflow,
professional visual acceptance, unfamiliar-brief repeat) remain open,
as do dedicated-hardware timing and memory measurements beyond the
in-engine estimates.

## Renderable assembly

`architecture.assemble` (mutating, revision-guarded) turns the
module block into editable scene objects: one merged mesh per
material family — facade and accent per plot (seeded hues,
weathering-darkened), reflective/transmissive glass, lit windows
and raised sign letters, trim/metal, paving, curb, interior,
emissive lamp heads, furniture, grime and foliage — plus an
optional world `offset`. The facade assembles as piers and
spandrels around real openings: storefront glazing recesses
0.38 m behind the facade plane with reveal depth, mullion grid,
transom, stallriser and display plinths, interior counter/
shelves/lights visible through transmissive glass; upper
windows recess with reveals, lintels, cross mullions, deep
sills and grime streaks below; sign bands carry raised seeded
letter blocks; awnings are sloped striped canopies with a front
valance; pilasters, string courses and cornice dentils break
the flat wall; lamps get arms, heads and bases; bench/planter/
bike-rack/bin get slats, foliage, hoops and lids. Every family
carries procedural PBR detail (concrete/paint/metal/foliage)
so no surface renders as flat clay, and weathering authors
grime-streak modules (none at zero weathering). It returns
object/material IDs, modules rendered/skipped, face count,
block digest, width and bounds, so agents can render, mask,
pick and measure the street with the usual feedback tools
(`tools/architecture_feedback_loop.py`). Geometry is still
box-module stylised, not photoreal; independent visual review
remains open.
