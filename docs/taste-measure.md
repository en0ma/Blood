# Taste measurement (`blood-taste-measure/1`)

`measure.properties` returns named continuous properties of a
bounded object set (default all live visible): value
mean/min/max/range, contrast stops, saturation, hue spread,
detail density, distinct normals, flat fraction, silhouette
aspect, proportions, cloned fraction, roughness/metallic,
light count/ratio stops, and optional motion
speed/spacing/jerk from position samples at a declared fps.

Declare an art bible as `ranges: [{code, lo, hi}]`; violations
return measured value and signed distance outside the range.
Unknown codes reject. No presets and no beauty score — the
agent declares taste, Blood measures exactly, pairing with
`solve.light/palette/material` to repair.

