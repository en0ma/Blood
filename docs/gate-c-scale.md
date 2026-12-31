# Gate C scale/delivery fixture (#169/#170)

Gate C asks for scale and delivery evidence: 10k shared
instances and 10M evaluated triangles, color-managed HDR
passes/camera/animation verified in an independent consumer,
published budgets/actuals/losses, and the #169 targets (warm
edit+evaluation p95 < 100 ms, first useful 512px preview
< 1 s, 2x faster median accepted revision than a
quality-matched Cinema 4D workflow). This slice lands the
measurement protocol and a runnable independent consumer; it
does not close any #169/#170 checkbox — dedicated-hardware
p95 and the matched C4D comparison remain open.

## Native statistics (`gate_c.blood`, `blood-gate-c/1`)

- `gate_c_percentile`: nearest-rank percentile over a bounded
  finite sample set; empty/oversized/negative/non-finite
  samples and out-of-range percentiles reject.
- `gate_c_summarize`: min/median (p50)/p95/max/mean plus
  `p95_is_protocol_grade` (30+ repetitions, the Gate C
  protocol minimum) so a five-sample "p95" cannot masquerade
  as a protocol result.
- `gate_c_budget`: one verdict per declared budget
  (`gate_c_warm_edit_budget_ms` 100, `gate_c_preview_budget_ms`
  1000). `within_budget` and `protocol_grade` are separate
  fields; a miss is reported as a miss.
- `gate_c_hdr_stats`: linear channel means, peak component and
  HDR fraction (pixels with any component above 1.0) over
  decoded pixels — the cross-check an independent consumer
  runs against its own decode to prove the export was not
  tone-mapped or clamped.
- `gate_c_scale_report`: deterministic counters for the two
  gate fixtures (10,001 objects / 10,000 linked instances /
  1 geometry owner; 501 objects / 10,020,000 evaluated
  triangles; authored project bytes at 10k).

## Independent consumer (`tools/gate_c_scale.py`)

External-agent style, generic protocol ops only, with its own
Radiance HDR and OpenEXR decoders (no engine code):

1. Build a 10,000-clone grid cloner sharing one box geometry.
2. Warm repetitions (default 30): transform edit + cloner
   re-evaluation, and 512x288 1-sample preview renders;
   nearest-rank median/p95 against the declared budgets.
3. Animated scene: 8-frame `render.sequence` manifest, all
   frame digests distinct.
4. HDR delivery: GI render exported as Radiance `.hdr` and
   OpenEXR, decoded independently, checked for dimensions,
   finite linear range above 1.0, EXR R/G/B channels and
   cross-format mean agreement within 5%.
5. Authored `project.save` at gate scale; byte size reported.

Usage: `python3 tools/gate_c_scale.py --engine ./app --json`.
Exit 0 only when every deterministic assertion passes; budget
verdicts are in the JSON either way.

## Honest limits

- Timings are shared-hardware evidence, not dedicated-hardware
  p95; run-to-run variance is large and other lanes share the
  VM. Publish misses and revise budgets explicitly rather
  than rounding them into passes.
- The 10M-triangle fixture is counter-verified natively and
  preview-measured in `docs/performance.md` slice 2; this
  consumer times the 10k-instance scene, not a 10M-triangle
  render.
- No matched Cinema 4D comparison has been run; the 2x target
  stays unverified.
- HDR proof covers Radiance/EXR stills plus a sequence
  manifest; per-frame HDR sequence delivery and an external
  compositor round-trip remain open.

## First consumer run (31 Dec 2026, main 59d014d base)

Shared VM under parallel-lane load, 30 warm repetitions,
10,000 clones / 10,001 objects, project 1,503,236 B:

| Operation | Median | p95 | Budget | Verdict |
| --- | ---: | ---: | ---: | --- |
| Warm edit + cloner evaluation | 109.2 ms | 168.1 ms | 100 ms | **Miss** |
| 512x288 preview, 1 spp, env 4 | 1142.5 ms | 2286.9 ms | 1000 ms | **Miss** |

HDR/EXR independent decode passed (max component ~4.27/4.25,
HDR fraction 0.089, cross-format means within 5%); 8-frame
sequence digests all distinct. The budget misses are the
finding: earlier slice medians (~10 ms warm edit, ~0.89 s
preview) do not hold as p95 under load through the protocol
surface. Dedicated-hardware repetition decides whether the
budgets or the implementation move; neither is claimed here.
