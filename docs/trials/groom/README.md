# Short fur and textile pile

This development trial uses [Kite's sheet](../kite/concept.jpg), the
[portrait project](../kite/portrait/portrait.json.gz) from #648 and an
independent 65 × 44 mm textile swatch. Keep the shape of the ear and
goggles, comb short fibres toward the tip and reverse the nap on the
swatch without changing its root distribution. These are scripted
checks, with no independent animal brief or artistic sign-off yet.

## What blocked the first attempt

On main at 5cf1878, creating a plane and then requesting
`hair.create` with `surface_object: 0`, `count: 64` and `length: 0.02`
returned error -32602, unknown parameter surface_object. The public
tool constructed a box even though native guides already accepted
triangle roots. See the [extended operation](../../cloth-hair.md).

A second failure emerged after adding surface roots. The triangles
in the existing ribbon renderer faced away from the requested view.

| Inverted ribbon winding | Corrected winding |
| --- | --- |
| ![Dark specks](inverted.png) | ![Lit ribbons](ear.png) |

Both use [ear.jsonl](ear.jsonl) with 4 mm guides and two camera samples.
In the inner ear crop (zero-based x 85–134 and y 80–149 inclusive), the
number of pixels with all three 8-bit channels below 16 fell from 221
to zero. The native test checks the orientation of every generated
triangle on a controlled plane. The inverted image records the
intermediate implementation before the orientation fix.

## Shorter fibres and transfer

| Original ear | 2.5 mm fibres |
| --- | --- |
| ![Bare ear](control.png) | ![Short fur](short.png) |

The matched eight-sample renders use [control.jsonl](control.jsonl)
and [short.jsonl](short.jsonl). The latter distributes 4,096 roots over
0.05327 m² of evaluated ear surface. Individual highlights still look
sparse near the tip. The single material does not follow the painted
colour beneath each root.

| Positive X comb | Negative X comb |
| --- | --- |
| ![Forward pile](nap.png) | ![Reversed pile](reverse.png) |

[nap.jsonl](nap.jsonl) and [reverse.jsonl](reverse.jsonl) scatter 4,096
guides over 0.00286 m² with the same seed. Only the X component of the
comb changes. Each swatch has 8,192 curve segments and uses 12 samples
per pixel. Both trials create a fresh groom for each direction.

## Replay and limits

Build with `blood build`. From the repository root, pipe either swatch
file into `./app serve` in a new process. For each ear file, first
decompress the portrait and send `project.open_file` with its absolute
path and expected revision 0 in the same session. Decode the final
response's `result.image_base64` as a PNG.

Run `blood test -k "surface groom"` for distribution, direction, face
selection, malformed and stale requests, and project reopen followed by
three simulation steps. A translated plane tests pinned roots. The
scalp is a world-space snapshot. Following a deforming source, editing
a comb in place, and measuring penetration and flicker during an
animal performance remain open under #165.
