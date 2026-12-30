# Guided retopology on an open tail segment

Refs #535, #536 and #540. The agent specifies a centerline, a loop budget
and a projection radius. Blood constructs new topology directly from the
evaluated sculpt. It leaves the original object and its rig alone.

| Rest | 30° bend |
| --- | --- |
| ![Untextured cage at rest](17.png) | ![Untextured cage after posing joint 2](19.png) |

These are Blood renders of the newly weighted segment, losslessly
recompressed. The open ends are intentional attachment boundaries.
Faceting is visible around the bend. The base, tip and much of the leaf
are outside the segment. These images do not establish whole-tail quality.

## Try it

Run from the repository root with the pinned Blood compiler.

```sh
blood build
work=$(mktemp -d)
gzip -dc docs/trials/tail/A/sentry.json.gz > "$work/source.json"
for trial in coarse tail
do
  ./app project open "$work/source.json" "docs/trials/cage/$trial.jsonl" > "$work/$trial.jsonl"
done
blood test -k A28
python3 tools/test_agent_alpha.py ServeTransport.test_guided_cage_fresh_process
```

[Coarse recipe](coarse.jsonl) · [Refined recipe and rig](tail.jsonl).
Both start from the archived Sentry project and reproduce the 15,536
triangle sculpt from [the bake experiment](../bake/README.md). The old
cage supplies the starting shape. No original vertex IDs, source skin
weights or UV coordinates drive the new layout. This is a scripted
regression, separate from the independent authoring trial.

## Author and verify

1. Call `retopo.preview` with a source and an ordered guide of world-space
   interior points. Use a tube-like region where every outward ray exits
   the surface once. Set radius in metres beyond the farthest intended hit.
   The first preview in the fixture deliberately uses 12 mm and misses
   every spoke. At 180 mm all spokes resolve. Move guide points inside
   the surface or shorten the radius if several layers are encountered.
2. Choose the first spoke using up. The default +Y must be nonparallel to
   the initial tangent. Blood transports the orientation along the guide.
   Supply axis for parallel cross sections, as in the example with +X.
   Each span must advance along that axis. Use cuts for extra loops per
   interval. Insertion interpolates the frames between existing stations
   without changing the original boundary positions. Set sides to sample
   the circumference. Each ring is sampled independently, with no imposed
   bilateral symmetry.
3. Submit the same parameters to `retopo.create` with the preview revision
   as expected_revision. Projection failures or reversed triangles reject
   the entire edit. A successful call creates an ordinary world-space
   mesh with two open boundaries. Each logical quad is split on one
   diagonal. The strip UV seam follows spoke zero. U advances around the
   ring and V advances by ring index. High area distortion can remain.
   Rebind weights and reauthor material assignments and selections.
4. Query `retopo.inspect` with source, object and vertex. For ring i and
   spoke j the vertex is i × sides + j. In the refined run, vertex 640
   projects onto source face 7876. The three weights are in triangle
   vertex order. The source face and two barycentric coordinates persist
   in scalar vertex attributes. The face channel name includes geometry
   fingerprints of both surfaces. A changed surface, missing record or
   failed world position reconstruction returns `stale_or_missing`.
   Rebuild on a branch after shape edits. Inspection returns one witness
   but recomputes both fingerprints.

## What the comparison showed

Seven hand-selected centers and 15 interpolated rings give 22 loops.
The comparison is exploratory. Settings were tuned on this same asset.
All variants below used the same 128 × 128 UV grid with 9 mm retry.
A hit is an accepted projection under the [baker's rules](../bake/README.md).

| Sides | Rings | Triangles | Initial distance | Unresolved pixels |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 22 | 672 | 3 mm | 56 |
| 16 | 26 | 800 | 3 mm | 96 |
| 32 | 22 | 1,344 | 3 mm | 2 |
| 64 | 22 | 2,688 | 3 mm | 1 |
| 64 | 22 | 2,688 | 6 mm | 0 |

The second row adds four cuts to the final span. Increase max_faces to
accommodate each candidate. Counts compare different UV layouts, so they
are not a surface-distance metric. The refined run projected all 1,408
vertices. All 2,688 faces received UVs, with zero reported overlaps,
mirrors or degeneracies. Peak UV anisotropy was 6.734. Three pixels
required retry. This is a new, smaller region and does not resolve the
six misses on the earlier full-tail map.

The refined fixture binds five new joints using automatic weights and
dual quaternion skinning. A 16-step sweep on joint 2 reported zero flips,
1.225× peak stretch, 0.807× minimum edge ratio and 0.804 peak weight
gradient. The reported volume ratio ranges from 1.000 to 1.038. The
surface is open, so this ratio cannot certify enclosed volume. The CLI
test saves the posed project and repeats correspondence, UV inspection
and bake analysis in a new process.

## Limits

Guides accept 2–256 stations, 3–128 spokes and 0–64 extra rings per span.
The triangle budget defaults to 8,192 and caps at 32,768. Each source
is limited to 262,144 evaluated vertices and triangles. Ray intersections
from both ends must agree within 1e-8 m. The same tolerance applies to
reconstructing a stored witness. Coincident surfaces and off-ray folds
can evade the check. The preview reports at most four failure locations.
It cannot certify global self-intersection, silhouettes, deformation or
artistic quality. Arbitrary patches, branch junctions, eyelids, protected
loops on an existing mesh, localized weight transfer and an equal-budget
simplification comparison remain open.
