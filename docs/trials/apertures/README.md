# Facial loop trial · #535 and #537

Can a caller replace local patches of an existing head, close one opening independently, then articulate a smile and jaw without losing the surrounding mesh?

| Rest | One lid closed | Both closed, smile and jaw |
|---|---|---|
| ![Rest](rest.png) | ![Wink](wink.png) | ![Combined](combined.png) |

These are Blood production renders of the rig output. The source is hidden in step 3. The faceting, hollow interior and missing lid seam at closure are visible limitations. This is a topology and motion test, with no eyeballs, lid thickness, mouth lining, teeth or shading pass.

## Reproduce

From the repository root with the built engine, run

```sh
trial=docs/trials/apertures
./app serve < "$trial/face.jsonl"
for n in 4 6 11; do
  { head -n "$n" "$trial/face.jsonl"; cat "$trial/camera.jsonl"; } |
    ./app serve | tail -1 | jq -r .result.image_base64 | base64 -d > "/tmp/face-$n.png"
done
blood test -k A28
python3 tools/test_agent_alpha.py ServeTransport.test_apertures_fresh_process
```

## Author the guides

Use a local +Z facing triangular mesh without modifiers, subdivision or displacement. The limit is 16,384 vertices and 16,384 triangles. Pick one to four disjoint disks of at most 256 triangles each. Supply zero-based [first face, count] spans. On this default 48-sector head, a row r starting at 1 and sector s starting at 0 give face start 48 + 96(r−1) + 2s and vertex 1 + 48(r−1) + s. Split rows crossing the sector seam.

Choose the rightmost boundary vertex as anchor and check that the positive winding reaches top, left and bottom in quarter turns. Each boundary needs 8–128 edges divisible by four. Set local XY center and radii within the patch. Each of 1–8 bands (default 3) interpolates toward the ellipse and projects onto the selected triangles along −Z. The outer boundary stays shared with the surrounding faces. Reject misses and inverted bands at rest. Re-select patches after a topology change.

Use the returned shape IDs with rig.blend_weight. The close control moves paired rim vertices to their midpoint. The optional single lift control raises and widens the corners and supplies the lower jaw weighting. Set the local pivot and rotate the returned jaw joint around X with rig.pose. The original stays independent. The hidden bind and visible output are new objects. Rebuild UVs, materials, weights and selections as needed. To revise the guide, undo the operation or rebuild from the original.

## Measure

The fixture cuts 16, 16 and 24 edge rims. The native regression samples five synchronized blink weights, five smile weights and four jaw rotations from 0 to 0.10 radians. Require full closure below 10 nanometres, no vertically crossed pairs, no opposed or degenerate triangles, peak edge length below twice rest length and jaw opening above 13 mm at full rotation. These are regression limits for this geometry, chosen during development.

The first full closure had two opposed or collapsed triangles. Combined motion stretched one edge 2.94×. Connecting the inner corners to both outer neighbours and tapering jaw influence quadratically brought the worst ratio to 1.6272× across 100 poses. No sampled pair crossed and no triangle failed the normal test. Both closed gaps reached zero. Smile raised the corners 4 mm. Central mouth separation increased from 6.21 to 13.72 mm.

retopo.gaps measures the live output in bind-local units. Gap is Euclidean separation of paired samples. Crossings compare Y. The triangle test compares rest and posed normals, so a rigid turn of 90 degrees or more can also trigger it. None of these measures proves absence of self-intersections or eyeball collisions. Review additional views and poses before accepting a character.
