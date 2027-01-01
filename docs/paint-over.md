# Paint-over plan (`blood-paint-over/1`, #526)

Turn an annotated drawing over a rendered frame into a
reversible, localized edit plan — without the drawing ever
editing the scene or the approved reference directly.

## Operation

`paint_over.plan` (read-only) registers the exact frame the
drawing was made over and previews alternative scoped
deformations at declared strengths:

- `frame`: `{digest, expected_digest?, revision,
  expected_revision?, camera_id, width, height,
  crop:[x0,y0,x1,y1], scale_m_per_px?}`. A stale digest or
  revision rejects the plan; re-render and re-register.
- `samples`: annotated stroke samples mapped through visible
  picking to authored regions:
  `[{name, region, object_id, point:[x,y], target:[x,y],
  depth_m?, has_depth?, visible?, ambiguous?, protected?,
  weight?}]` (1..4096). Ambiguous-boundary, disoccluded and
  missing-depth samples are counted and excluded, never
  mapped by guess.
- `protected_checks`: independent-camera protected profile
  checks `[{name, before_px, after_full_px, limit_px,
  exception?}]`. Residuals interpolate per alternative; a
  single-view gain that violates a protected profile is
  rejected unless that check carries an explicit scoped
  exception.
- `strengths`: declared alternatives in (0, 2], unique
  (default `[0.5, 1]`).
- `limits`: `{max_displacement_px, max_protected_px,
  min_improvement_px}` declared before comparison and never
  silently relaxed.
- `preserved_object_ids`: unrelated IDs the plan must not
  touch; overlap with an edited object rejects.

## Result

Per alternative: feasibility with reason, mean/max contour
residual before/after, improvement, max displacement,
protected maximum, violations and exceptions used. The
selected alternative (best feasible improvement) carries a
per-region plan — mean displacement in pixels, and in metres
only when a calibrated `scale_m_per_px` was supplied —
preserved IDs, the exact inverse mean displacement, and a
deterministic `plan_digest` over frame revision, samples and
selected strength.

An impossible correction (displacement beyond the declared
limit, protected features in the way, no mappable samples)
returns `feasible: false` with an actionable reason and an
empty region plan, so a failed plan cannot be mistaken for a
committable edit.

## Commit path and gaps

Commit stays with the existing isolated-branch,
constrained-edit and region-sculpt operations using the
selected plan; undo uses the inverse plan and fresh-process
replay verifies it. This slice is L1–L3 evidence: native
matrix (jaw correction, stale rejection, ambiguous/
disoccluded/missing-depth accounting, protected-sample and
independent-camera bounds, impossible correction,
non-character prop, invalid-input rejection, determinism),
protocol alpha, smoke wiring. Still open for #526: automatic
stroke-to-sample extraction from a drawn image, before/after
overlay rendering from source and independent cameras,
atomic commit of a selected alternative with fresh-process
replay proof, and independent visual review (L6/L7).
