# Can a coding agent deliver a rigged tail?

[Preregistered plan and exact brief](../tail-plan.md) · [Creature #540](https://github.com/en0ma/Blood/issues/540) · [External pilot #403](https://github.com/en0ma/Blood/issues/403)

Two fresh-context Codex sessions (GPT-6 family, exact snapshot and client build unavailable) worked from the same public docs and Blood binary in separate folders. Neither received production steps, feedback on aesthetics or fixes. The only follow-up was the held-back change. Access was instruction-based, not a security sandbox. The trial used the locally built engine matching main 8504318, executable SHA-256 `3df9297b96175898025ae23ae6f9ccb6b318427a53651bbec9e6ccc7b6e7c787`. The plan was committed locally before dispatch and mirrored to GitHub during the run.

## First delivery

| Pose | A · workflow available | B · standard discovery |
| --- | --- | --- |
| Rest, side | ![A side](A/rest-side.png) | ![B side](B/rest-side.png) |
| Rest, above | ![A top](A/rest-top.png) | ![B top](B/rest-top.png) |
| Raised, side | ![A bend](A/raised-side.png) | ![B bend](B/raised-side.png) |
| Raised, above | ![A raised top](A/raised-top.png) | ![B raised top](B/raised-top.png) |

Both agents made original geometry, authored skin weights and used dual quaternion rigs. A generated an inline OBJ from equations, imported it into Blood and used five joints. B lofted 67 profiles inside Blood, used eight joints and authored a one-second animation. Each chose a teal palette and false eye unprompted. No imported artwork, image generation or shared conversation. Both used Python clients for procedural authoring. These are external attempts, separate from the native regression.

## Revision

| Raised | A | B |
| --- | --- | --- |
| Side | ![A longer](A/revised-side.png) | ![B longer](B/revised-side.png) |
| Above | ![A longer top](A/revised-top.png) | ![B longer top](B/revised-top.png) |

**A passed the segment checks.** The original and revision reopened. The agent measured 281.829 to 352.287 mm along the leaf, with the first 1,704 vertices including the thorn unchanged. See [comparison](A/revision_check.json), [initial sweep](A/audit.json) and [revised sweep](A/longleaf_audit.json). I independently reopened the rest asset and checked OBJ output before and after rotating joint 1 by 36°. All 24 root vertices and eight marker vertices matched exactly. The original was preserved. The joint sweep passed with zero flips. Blood still flagged visual acceptance, delivery and bake freshness for review.

**B failed the direct handoff in both stages.** The original and final raised snapshot passed manifest inspection but failed staged opening. The agent recovered by opening a profiles-only project in another process and rebuilding the loft, materials and rig. It reported 302.733 to 378.416 mm on its design curve, 51 unchanged rings and an unchanged marker. The rebuild changed object IDs. The original remained available. A reconstruction does not satisfy direct reopening and no accepted revision time is recorded.

**Review.** Both sets show a continuous bend, readable taper and S curve from the side. The broad flattened tip and barb are clearer from above. A has a pronounced crease near the root when raised. B's markings break into jagged triangles. Neither shows a visible tear in these views. Both placed the thorn toward +Z because they interpreted left/right from opposite directions. The brief omitted a frame of reference. Treat laterality as unresolved and pin the forward axis and view in future briefs. Neither delivery demonstrates sculpt-to-cage transfer, production UVs, baked detail, or game runtime acceptance.

## Measurements on the pinned build

| Arm | Stage | Reported s | Last event s | RPCs | Errors | Request B | Output B | Discovery B | Image response B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | Initial | 169 | 169.602 | 62 | 0 | 3610054 | 10441104 | 37303 | 7643243 |
| A | Revision | 68 | 59.809 | 22 | 0 | 2350662 | 4001644 | 7662 | 1911827 |
| B | Initial | 206 | 183.258 | 187 | 2 | 2895422 | 10068825 | 42846 | 5651249 |
| B | Revision | 111 | 96.885 | 57 | 9 | 1062330 | 8435920 | 0 | 1278060 |

[A events](A/events.jsonl) and [B events](B/events.jsonl) contain one array per response in the order stage, elapsed seconds, method, request bytes, response bytes, RPC error, image field count. Time starts just before dispatch, with integer-second resolution for the participant reports. Use the later timestamp if rounding differs. Each arm has one initial and one revision attempt including all retries. No corrective prompts or human interventions. A used workflow.inspect four times and never called workflow.discover. B used neither. B encountered rig.create and material.set_graph errors, then nine project.open_file failures. Counts treat a batch as one RPC. Output includes help and CLI discovery. CLI argument bytes, documentation reads, local scripts, files outside RPC, model tokens, billing, and internal operations inside batches are not measured. Image and discovery columns are subsets of output. Each participant stayed within 250 RPCs and 32 MiB total output. Dispatch, assessment and post-fix reruns are separate. No blind rating, artist/novice study, other DCC, or causal speed claim. The agents chose different modeling paths and hit different engine code.

## Reproduce the file handoff

From the repository root with a built engine, run the following. The compressed files contain editable Blood project JSON. The PNGs are losslessly recompressed Blood renders.

```sh
d=docs/trials/tail
work=$(mktemp -d)
for f in "$d"/*/*.json.gz
do
  name=$(basename "$f" .json.gz)
  case "$name" in raised) name=a-raised ;; Raised) name=b-Raised ;; esac
  gzip -dc "$f" > "$work/$name"
done
./app project open "$work/sentry" "$d/A/bend.jsonl" > "$work/a.jsonl"
./app project open "$work/Vigil" "$d/B/bend.jsonl" > "$work/b.jsonl"
./app project open "$work/longleaf"
./app project open "$work/a-raised"
./app project open "$work/b-Raised"
blood test -k 'loft project'
```

A/raised and B/Raised are separate snapshots. Each bend script exports OBJ before and after posing. Inspect the second response for a successful pose and compare vertex lines in object_1 and object_2 across exports. Use file transport because Vigil exceeds the 1 MiB JSON-RPC line limit.

**After the trial** I isolated the first failure to adding a loft after the splines. Generator sources index splines. The loader compared their IDs to the object count. The native regression uses three profiles and one object. After correcting the bound, all six archived documents opened directly. On the original B asset, evaluating animation 0 at one second produced the authored net 36° rotation. All 56 vertices of the first two rings and the eight marker vertices matched exactly. This result is excluded from the trial scores.
