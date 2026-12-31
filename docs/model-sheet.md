# Model-sheet fidelity (`blood-model-sheet/1`, #525)

`model_sheet.compare` measures design fidelity across approved
reference views. Front/profile drawings are construction views;
a three-quarter drawing can be marked `held_out` and used for
evaluation only, never fitted.

Each view registers a source `digest` (with optional
`expected_digest` — a mismatch flags the view
`stale_mapping` and its residuals must not drive an edit), a
`pose`, an optional calibrated `scale_m_per_px`, silhouette
mask areas, and landmarks with reference and rendered anchors.

Residual honesty:

- **Occluded** landmarks (the far ear in profile) are excluded
  from residuals and reported as occluded — never a geometry
  defect, never silently dropped. An occluded landmark that
  still carries a rendered anchor is flagged
  `occluded_rendered`.
- **Unmatched guides** — a guide landmark with no rendered
  anchor and no occlusion or approved view-dependent
  `exception` — are named `unmatched_guide` defects, not
  averaged away.
- Supplied (`annotated`) landmarks are counted separately from
  inferred ones. Duplicate names in one view are
  `inconsistent_landmark`.
- World distances (`mean_world_m`) are reported only with a
  calibrated scale; otherwise they are `null`.
- Per-region mean/max/RMS residuals, silhouette IoU, and a
  drill-down `crop` around over-tolerance anchors are returned
  under a bounded defect queue (`max_defects`, truncation
  reported).

Classification distinguishes the injected cases: a localized
region residual (jaw too wide, eyes clean) is
`geometry_defect` with `worst_region` named; anchors shifting
coherently is `camera_mismatch` — refit the camera, do not
distort geometry. Clean construction views with a failing
held-out view classify `held_out_mismatch`; everything inside
the declared tolerance with no unmatched guides and silhouette
IoU ≥ 0.9 is `within_tolerance`; anything else is
`needs_more_evidence`. No beauty score.

Limits: anchors and mask areas are caller-supplied (projected
from rendered views by the agent); automatic landmark
detection, overlay rendering, identity review and task-cost
measurement remain open under #525. No checkbox is closed by
this slice.
