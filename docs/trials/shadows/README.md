# Direct rectangular light shadows

At four samples per pixel, each camera ray still tests four points on
each rectangular light. The four camera rays now cover 16 distinct
locations together away from the emitter plane. Within one coarse cell of that plane, offsets fade smoothly back to midpoint sampling to limit inverse-square spikes. The previous sampler visited the same four locations
four times. Existing agents get the change through `render.image` with
no scene edits or new options.

| Scene | Before | After |
| --- | --- | --- |
| Plane blocking a light above a wall | ![Stepped shadow](wall-before.png) | ![Soft transition](wall-after.png) |
| Kite with the original #648 camera, materials and lights | ![Repeated shadows inside ears](../kite/portrait/front.png) | ![Smoother ear shadows](kite-after.png) |

## Reproduce

From the repository root, build with `blood build` and run
`./app serve < docs/trials/shadows/wall.jsonl`. Decode the final response's
`result.image_base64` as PNG. For the portrait, decompress
[the project](../kite/portrait/portrait.json.gz), open it with
`project.open_file` at revision zero and send [the front request](../kite/portrait/front.jsonl)
in the same session. The before portrait is the checked-in #648 image.

On the wall, average the 8-bit red channel over rows 48 through 79 for
each column from 88 through 201 inclusive, using zero-based coordinates.
The largest absolute difference between adjacent column averages drops
from 175.28 to 19.88 levels. This measures visible steps on this fixture.
Grain remains near the dark edge and inside the ears at four samples.

Run `blood test -k 'area light'` for the geometric check. For the same
wall geometry, the mean absolute error between sampled visibility and
the analytically visible fraction must stay below 0.04. The test also
checks 16 visibility decisions per pixel, agreement with reference
tracing on lit counts, and exact RGB parity across row jobs.

## Scope

Square sample counts stratify both light axes and the two-dimensional
grid. Other counts use a rotated Halton sequence. One sample retains
the original midpoint rule. Pixel coordinates, seed and light index
determine the pattern. This change covers direct area lighting including
physical cameras, panoramas, joint temporal samples and adaptive renders.
It leaves separate indirect lighting algorithms unchanged. Equal ray
counts do not guarantee equal render times.
