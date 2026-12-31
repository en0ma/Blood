# Integrated demonstration (#103)

`tools/integrated_demo.py` is the roadmap's first integrated
demonstration as one recorded external-client trial, public
protocol only. Setup builds a small district
(`architecture.assemble`), a posed character
(`interaction.assemble`) partially occluded by a planter, a nearer
comparison object and a protected object. The agent logic then:

1. progressive discovery for exactly the task operations;
2. `observation.snapshot` overview flags the center-occluded
   character part, one `observe.mask` confirms partial occlusion;
3. `measure.ratio` distinguishes physical from apparent size
   (the farther character part projects smaller);
4. `observe.preview` crop + `observe.pick` through the crop from
   a second camera identifies the picked instance;
5. `branch.create`, edit only that instance on the branch,
   `delta.pin`/`delta.read` proves only it changed,
   `branch.commit`, and a stale-replay edit is rejected;
6. `scene.undo`/`scene.redo` verified by delta;
7. `project.save`, fresh-process `project.open`, unrelated IDs
   preserved and the render digest identical.

Wire calls/bytes are measured per phase and compared with the
#403 baseline (34 calls / 366,319 bytes) and identical-task repeat
(21 / 72,962) for context; this is a larger scene, so the
comparison is reported, not gated. The client is scripted:
model, tokens and reviewer judgment are `null`, never estimated.
A passing run is L2/L3 evidence for this tested path only — not
L4 (independent agent), L6 (visual acceptance) or L7 (unfamiliar
brief repeat), and no checkbox closes on it.

District glass and vegetation alpha cutouts exposed a persistence
gap while building this demo: `blood-project/1` now persists
material `transmission` and `alpha_cutout` records (omitted when
absent, so older documents reopen byte-identically; invalid
records reject the open atomically), covered by
`integrated_demo_tests.blood`.

Run: `python3 tools/integrated_demo.py --engine ./app [--json]`
