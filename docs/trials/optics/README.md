# Reflection and transmission trials

All images below are native PNGs. Send each JSONL replay to a fresh
`./app serve` after `blood build`. Decode the last result's
`image_base64`. Camera, lights and display settings are in each request.

## SOLA · changing one control at a time

| Lathe resolution | Flat | Smooth, 36° crease threshold |
| --- | --- | --- |
| 40 | ![Flat 40](flat40.png) | ![Smooth 40](smooth40.png) |
| 96 | ![Flat 96](flat96.png) | ![Smooth 96](smooth96.png) |

Replay [studio.jsonl](studio.jsonl) at 160 × 200 with one camera sample,
seed 19 and no area_grid override. Set all five generator resolutions to
40 or 96. Omit the penultimate surface.smooth request for the flat pair.
Resolution controls both profile sampling and ring segments. Level zero
keeps the triangles fixed while switching shading.

RGB byte RMSE between 40 and 96 measures sensitivity to tessellation.
The cap crop uses x in [60,100) and y in [25,57), measured from top left.

| Shading | Cap crop | Whole frame |
| --- | ---: | ---: |
| Flat | 16.446 | 19.492 |
| Smooth on [766617f](https://github.com/en0ma/Blood/commit/766617f8c5d6f4f5941eb354c28ceaba263a124f) | 0.606 | 14.884 |
| Smooth with corner-angle weighting | 0.271 | 15.538 |

Most of the gain comes from enabling smooth shading. The new weighting
reduces the effect of unequal profile spacing and triangulation on the cap.
Whole-frame sensitivity increased slightly versus the previous smooth
implementation. Silhouette and refracted background shifts remain visible.
These differences measure repeatability, not physical accuracy.

| Prior [SOLA](../sola/) proof | 96 segments and smooth normals |
| --- | --- |
| ![Prior](../sola/grid4.png) | ![New](studio.png) |

Both use 432 × 540, four camera samples and area_grid 4. The fixture has
an air gap between the inner wall and the liquid. It cannot by itself
verify a glass-to-liquid index transition.

## TIDE · glass containing a coloured inclusion

![TIDE front elevation and cross section](tide.svg)

This original study calls for a 100 mm clear body, a centred teal core
and a brass foot. The core is entirely inside the solid outer mesh.
[The comparison replay](tide.jsonl) is identical on both builds.

| Main | Updated renderer |
| --- | --- |
| ![Previous transmission](tide-before.png) | ![Nested transmission](tide.png) |

The new render restores a wider clear rim and reduces the dark blue bands
at the sides. The teal core still magnifies through the outer surface.
[The refined study](tide-final.jsonl) uses curved profile interpolation,
a lighter studio and higher sampling. It is an art-direction pass and
is excluded from the matched comparison.

![TIDE studio study](tide-final.png)

## Agent controls and limits

Use `surface.smooth` with level 0 and an angle threshold on lathed assets
before increasing mesh density. The primary, secondary and GI paths share
interpolated normals. Keep the geometric normal for side classification.
Use closed, outward-facing boundaries for nested media. Specify each
material's index, tint and attenuation distance in scene units.

A transmitted path tracks the current object, index and absorption.
Crossing a child pauses parent absorption until exit. Reflection retains
the active medium. A farther boundary in the parent acceleration structure
distinguishes an enclosed hit from an open sheet. This is a ray test,
not a manifold proof. Intersecting or coincident boundaries, cameras
starting inside a medium and refracted shadow paths need separate work.
Direct rendering still approximates secondary Fresnel reflections.

## Full-frame cost

[Direct](large-direct.jsonl) and [GI](large-gi.jsonl) replay the same
864 × 1080 SOLA setup with seed 19 and one camera sample. GI requests
one path and up to six bounces. Run direct on main then candidate and GI
in reverse order. Time fresh processes from launch through JSON response,
including scene setup and PNG delivery. These are workload probes.
The low sample count is unsuitable for judging final GI noise. Compare
builds within each path. Direct rendering traces a separate glossy fan,
so its time and GI's reported ray count do not represent the same work.
