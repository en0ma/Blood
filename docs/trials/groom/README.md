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
three simulation steps. A translated plane tests pinned roots.

## Transfer to a rigged creature tail

[The original tail pilot](../tail/README.md) provides an independently
authored rig and a 36° bend. This is a scripted reuse of that asset.
The same 4,096 guides, two segments per guide, material, lighting and
camera are used in both frames.

| Snapshot after bending | Bound groom after refresh |
| --- | --- |
| ![Detached strands](detached.png) | ![Strands following the bend](attached.png) |

Decompress [sentry.json.gz](../tail/A/sentry.json.gz) and open with
`project.open_file` at revision zero in a fresh server for each replay.
Send [static.jsonl](static.jsonl) for the failed control or
[follow.jsonl](follow.jsonl) for the bound version. Decode image responses
5, 8 and 27 in the latter. The first reproduces the static control
byte for byte. Before refresh, 3,878 strands were stale and the maximum
root gap was 0.479936 m. A zero-step refresh reduced both to zero.
The next poses at 24°, 12°, 0°, 12°, 24° and 36° each measured zero
gap after refresh. The final PNG matched response 8 byte for byte.

Run `blood test -k "surface follow"` for save/reopen, frame rotation,
child attachment, solver velocity, nonrigid edits and invalidation on
subdivision. Automatic timeline updates, remeshing correspondence,
penetration and flicker review on a full animal remain open under #165.
