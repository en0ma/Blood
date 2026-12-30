# Realism feedback without a reference (`blood-realism/1`)

Blood's correctness feedback (visibility, contact, faceting,
deltas) passes proxy geometry: a box tree is visible, grounded
and unchanged by unrelated edits, and still reads as a box.
`realism.priors` and `realism.inspect` are the missing sense —
built-in priors about how real things are proportioned,
detailed, coloured and lit, usable on any scene with no
reference image. A reference can refine judgement; priors are
what steer when there is none.

## Priors

`realism.priors {kind}` returns the table for `generic`,
`human`, `vegetation`, `architecture` or `vehicle`: named
ranges with units and rationale — detail density (evaluated
faces per m² of bounds surface), silhouette complexity
(distinct face-normal directions), flat-region fraction,
faceting, flat material, albedo luminance/saturation,
roughness, cloned look, palette monotony, lighting
intensity/colour, ground contact, and kind proportions
(human height and width/depth ratios, vegetation aspect,
architecture height, vehicle length/height). Organic kinds
demand more detail and fewer axis-aligned faces than
architecture. Ranges are generous real-world envelopes:
stylisation inside them passes, proxy geometry falls outside.

## Inspect

`realism.inspect {objects?, kind?, disabled?, max_defects?}`
measures a bounded set (default: all live visible objects,
512 cap) and returns severity-sorted defects (3 = wrong at a
glance, 1 = polish), each with `measured`, `prior_lo/hi` and a
`hint` naming the repairing tool (`surface.smooth`, material
detail, generator density, calibrated sky lighting, …), plus
`conformance` in [0,1], `detail_density`, `flat_fraction`,
`distinct_normals` and `group_height`. Output is bounded;
`truncated` and `defects_total` report what was cut.

Loop: inspect → repair the worst defect → re-inspect. The
score is prior conformance, not beauty: it counts measured
things inside real-world ranges and says nothing about taste.
Intentional departures are expressible per check via
`disabled` codes (for example `no_lighting` when rendering
with a sky preset that supplies light at render time, or
`flat_regions` for deliberate hard-surface design); disabled
checks neither defect nor count.

## Limits

Priors are envelopes, not art direction: a scene can conform
and still be dull, and a deliberate stylisation can violate
priors well. Group proportions use bounds, so part-level
anatomy (head-to-body ratio inside a figure) needs the
character tools' own landmarks. Detail density uses bounds
surface area, an approximation for concave forms. Lighting
checks read authored scene lights, not render-time sky
presets. Independent visual review remains the acceptance
gate; this tool exists so agents detect and repair the
low-poly read before a human has to.
