# Keeping the freckles on Kite's cheeks

| Loose details | Bound before the same edit |
| --- | --- |
| ![Three buried spots](reg-front.png) | ![Six visible spots](follow-front.png) |
| ![Oblique before binding](reg-side.png) | ![Oblique after binding](follow-side.png) |
| ![Smile before binding](reg-smile.png) | ![Smile after binding](follow-smile.png) |

The [50 mm brush trial](region.md) improved silhouette accuracy but hid
three separate freckles. A smaller brush traded away some of that accuracy.
Here the head geometry stays identical to the 50 mm result. We instead
bind each freckle to the rig output before editing.

## How an agent can catch the problem

1. Pass [contacts.json](contacts.json) as the `contacts` field of the
   [regional preview](region.json), with both PNGs as in the cheek study.
   Objects 9, 10 and 11 have negative exposure of approximately −1.58,
   −4.63 and −3.79 mm. The guarded commit rejects this result at revision 133.
2. Bind the six details in the order listed, starting at revision 133.
   For each, send `deform.add` with that object ID, `kind: "surface"`,
   `target: 2`, `rate: 1` and the current revision. All meshes share a
   local coordinate frame. Binding after sculpting would record the wrong
   offsets. Each detail remains a separate editable object.
3. Repeat the guarded preview and commit at revision 139. The five accepted
   steps still affect 815 head vertices. Front and oblique RMS are 3.09
   and 5.28 pixels. Shape 7 is committed at revision 140.
4. Reopen the saved project and evaluate animation 0 from frame 0 through
   48 at 24 fps. After each evaluation call `deform.inspect` on object 2
   with the same contacts. Keep the aperture and stretch checks as well.

All 294 probes passed. The minimum exposure was 1.496 mm and the largest
signed gap was −2.319 mm. A negative gap here means the back of the spot
extends into the head along the probe line. The chosen 0.5 mm minimum
exposure and 0.1 mm maximum gap suit these small embedded details.

The probe follows the evaluated bounding box centre along world +Z toward
the viewer. It does not test every pixel or unrelated occluders. These
thresholds and this direction may be inappropriate for another asset
or pose. Review the images separately.

## Reproduce

Run `blood build` followed by
`python3 tools/test_agent_alpha.py ServeTransport.test_region_sculpt`.
The test loads the original project, compares guarded and unguarded
results, verifies atomic rejection, binds the details and checks the
reopened animation. Render with the [cheek trial cameras](region.md)
after reopening at revision 141.
