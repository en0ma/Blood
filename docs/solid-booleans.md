# Solid Boolean authoring

Modes: 0 union, 1 intersection, 2 difference A minus B. GeometryPacket.boolean_solid works in a shared coordinate space. Scene.preview_boolean takes an expected revision and evaluates operands in world space without mutating the scene. The preview packet retains UV and source face attribution. Scene.create_boolean recomputes at the guarded revision and installs a new root object, leaving operands unchanged. Empty results are rejected at installation; preview remains available. Installed objects retain per-face provenance and live face-material bindings (below). The current implementation covers the fixture matrix below (rotated, axis-aligned, nested, disjoint, touching, coplanar, thin, concave/concave) with analytical volumes, manifold/provenance checks and atomic rejection, but does not guarantee unrestricted general crossing-solid success: exact-predicate corefinement is not yet integrated into the arrangement, pinched (point/edge-touching) results reject, and large-mesh scaling is unmeasured. Unsupported contacts fail closed. Issue #104 tracks production acceptance.

## Convex intersection
Mode 1 attempts outward-oriented convex halfspace clipping before general fragmentation. Each new cap receives planar UVs and representative supporting-face provenance, not exact opposing triangle UVs. Convexity is checked against all vertices and supporting planes. Empty or lower-dimensional intersections return an empty packet. The crossing-box fixture expects volume 3.375; CI must verify this. General union and difference are unchanged.

## Convex partition
`GeometryPacket.partition_convex` returns the intersection and disjoint-interior closed exterior cells of A relative to B. Each split is attributed and convexity checked. The exterior cells retain internal shared boundaries; they are not a single manifold difference mesh. The crossing-box fixture expects three exterior cells with total volume 4.625 and intersection volume 3.375. Caps retain representative plane provenance and planar UVs.

## Convex boundary reconstruction
Modes 0 and 2 attempt original-surface clipping, patch selection, cavity winding reversal and T-junction reconciliation before general fragmentation. Coplanar surface ownership is rejected by this path. Original corner UV interpolation and face provenance are retained. Results must pass closed-edge and self-contact checks. Surface partition area and crossing union/difference volumes are covered by regression.

The overlapping 2m cube fixture offset by (0.5,0.5,0.5) passed all three unified Boolean volume regressions at 95bd82c (CI 51819406916): union 12.625, intersection 3.375, difference 4.625. Nested provenance is preserved by prioritizing noncrossing evaluation. Executable preview, guarded installation, rotated and coplanar fixtures are covered below.

## Coplanar ownership
The convex fallback separates strictly interior, exterior, aligned and opposed surface fragments. Union retains one aligned owner and cancels opposed contact patches; difference retains opposed A patches and reverses strictly interior B patches. Coincident union rejection remains the existing contract. Aligned overlap and face-touching volume fixtures plus scene preview smoke are covered by regression. This path is tolerance-based; the general arrangement below handles the coplanar concave matrix.

Coplanar aligned overlap and face touching passed CI 51819815167 and merged at dcb4537. The rotated fixture uses centered 2m square cross sections at 45 degrees, overlap area 8 sqrt(2)-8, and axial overlap 1.75m. All three modes in both operand orders must match analytical volumes and preserve manifold topology and attribution. Rotated acceptance awaits CI.

Rotated acceptance passed CI 51820287046 and merged at a2f9a9e.

## Diagnostics
`boolean_report` distinguishes invalid request (0), invalid input topology (1), unresolved operation (2), successful empty (3), and successful solid (4), with signed volumes, face count and optional packet. `Scene.inspect_boolean` adds revision and operand guards. State 2 does not diagnose the exact solver failure.

## Installed provenance
Installed packets retain historical face origins, exposed through `Scene.packet_face_origin` and subsequent geometry packet extraction while topology revision and face count match. Linked instances and subdivided results do not expose this stored mapping. Topology edits invalidate rather than guess attribution; duplicate objects do not inherit historical provenance.

## Authenticated undo/redo journal and face materials

`commit_boolean` and `commit_boolean_batch` append a scene-held journal entry and return a receipt referencing it by a private token+generation pair. Receipts cannot be forged by constructing a struct or guessing object/revision values, and a tampered clone (edited object list, revision or active flag) fails the journal match without mutation. `Scene.undo(expected)` / `Scene.redo(expected)` navigate the journal stack (`undo_depth` / `redo_depth` report its shape); only the newest applied entry can undo and only the oldest undone entry can redo, a new commit truncates the redo tail, and checkpoint rollback clears the journal and advances its generation so pre-rollback receipts die. Undo hides the transaction's result objects and redo shows them again — identities, provenance and face materials are retained, and unrelated scene edits between commit and undo do not stale a receipt. Manually changing a result object's visibility breaks journal state and undo/redo then refuse rather than guess. `create_boolean` is not journaled. This is visibility undo of Boolean transactions, not deletion or general document undo: other mutations are not journaled, hidden objects remain addressable, and tokens are per-scene-lineage counters, not cryptographic capabilities against a caller who can clone a genuine receipt.

Face materials are live per-face bindings, independent of historical provenance. `Scene.assign_face_material(expected, object, face, material)` authors one face (materializing current effective bindings for the rest), `Scene.face_materials(object)` snapshots them, `Scene.clear_face_materials` drops them, and object-level `assign_material` clears them. Bindings are keyed to the evaluated face count; a topology change that alters that count invalidates them to the object material rather than guessing. Boolean results propagate bindings through topology: split faces inherit their parent face's material, and new intersection/cavity faces take the supporting operand face's material, so a result face's material always equals the material of the operand object its origin names unless a face was explicitly re-authored. Duplicates copy live face bindings (not historical provenance). Subdivision and linked instances do not yet propagate face bindings to evaluated faces.

## Concave-convex fallback
For exactly one certified convex operand, clip the concave surface against convex halfspaces and partition the convex surface by the opposing triangle supporting planes. Classify fragments, select by Boolean mode, reconcile seams and validate manifold/self-contact. Reject coplanar/unknown fragments and arrangements exceeding 20,000 faces. This is an exhaustive bounded fallback, not a general two-concave solver. Analytical all-mode fixture awaits CI.

Concave-convex all-mode fixture passed CI 51821179017 and merged at 3acd58b.

The two-concave transverse fallback partitions both surfaces against opposing supporting planes, classifies, reconstructs and validates. Coplanar/unknown fragments and excessive arrangements remain rejected. The analytical four-cube fixture tests all modes; CI pending. This is not exact-predicate corefinement.

Two-concave transverse fixture passed CI 51824093768 at 2893051 after prepared solid classifier reuse. Coplanar arrangement fragments now attempt ownership using two-sided normal probes at eight epsilon; aligned patches are retained once for union/intersection, opposed A patches for difference. Ambiguous probes reject. Coincident concave fixture pending CI; partial coplanar overlaps and thin features are not certified.

Coincident concave ownership passed CI 51825219382, merged at 504d3d3. General arrangement now accepts mixed convexity as a fallback. Partial coplanar regression uses translated overlapping cube unions, checks all modes, manifoldness and both operand provenance. CI pending; exact corefinement and thin-feature robustness remain open.

Partial coplanar acceptance passed CI 51825477216, merged at 1255653. Boolean command batches stage on a private scene clone and publish only after every command succeeds. Commands may reference earlier appended IDs. Batch receipt undo/redo stages visibility changes atomically; published IDs are never recycled. Snapshot copying cost, receipt authentication, mixed materials and physical deletion remain limitations. CI pending.

Atomic Boolean batches merged at 69dcba1, CI 51828669510 passed. Installed packets now retain live face material bindings separately from historical origins, reject invalid material IDs before mutation, and resolve face materials in shading, normal maps and observation pixels. Explicit object material assignment clears face bindings. Topology changes, subdivision, linked instances and duplication do not yet propagate face bindings; CI and render fixture validation pending.

Mixed-material installation merged at edb11b6 (CI 51829209487 passed). The executable now exercises a two-material Boolean union with source visibility disabled, compares reference and TLAS pixel validity, object identity, axial depth and material IDs, and requires both materials to be observed. This fixture uses disjoint solids; crossing-material and texture/normal-map visual comparisons remain outstanding.

PR #133 merged at 49fb168 (CI 51830165646 passed). Cross-mesh intersection discovery now builds a face-order bounds hierarchy over valid B triangles, rejects whole ranges and retains lexicographic contact order. `rejected_bounds` counts excluded valid pairs, `node_tests` counts traversal work. A 64-by-64 separated-pair fixture requires 64 exact tests, 4032 rejected pairs and fewer than 1024 node tests. These are operation-count assertions, not measured wall-clock speedups; adversarial face order and dense overlaps can still be quadratic. CI pending.

PR #134 merged at d9c39c9 (CI 51831530110 passed). Refinement now preserves unchanged corner attributes exactly and searches only modified original faces for appended children. This assumes the mesh insertion routines preserve existing face IDs and vertex positions; overlapping unchanged source faces are no longer considered candidate parents. Noncrossing certification uses the cross-contact hierarchy and rejects unknown or unresolved contacts. Full mesh cloning and seam vertex scans remain; no wall-clock speedup claimed. CI pending.

PR #135 merged at f57961c (CI 51832628261 passed). Seam reconciliation now returns already closed welded packets immediately, restricts candidate vertices to initial open boundary endpoints, and splits only currently open edges. This targets T-junction repair, not arbitrary interior intersections. Existing crossing fixtures and a closed-packet regression cover the change. Full face scans for boundary vertices and quadratic weld/topology work remain; no measured speedup claimed. CI pending.

CI 51832952084: 150/151 passed; two-concave analytical arrangement exceeded 30 seconds. Rather than relax timeout, replace vertex-pair/face scans in problem_edges and closed_manifold_edges with actual oriented edge accumulation. Closed validation now uses one accumulation pass, problem edges retain lexicographic ordering. Linear edge lookup remains quadratic in face count; no wall-clock result yet. Reference parity regression covers boundary, nonmanifold and winding conflict. Revised CI pending.

## M01 acceptance audit
PR #136 merged at 1cbd5aa, CI 51833465405 passed without changing the 30-second case timeout. Existing analytical fixtures cover rotated, axis-aligned, nested, disjoint, touching, concave and partial coplanar solids; scene fixtures cover provenance, mixed materials, atomic batches and reference/TLAS observations. The new unified API matrix checks all three modes at scales 0.1, 1 and 10 with translated coordinates and scale-relative tolerance. CI pending. Operation counts and the recovered timeout are evidence of bounded fixture execution, not production throughput benchmarks. General constrained triangulation, thin features and arbitrary coplanar overlap remain limitations; authenticated undo and topology-propagated materials have since landed (below). Do not claim unrestricted production robustness.

PR #137 merged at ca07828 (CI 51833883104 passed): nine scale/translation Boolean cases verified. The topology index now emits three oriented records per triangle, bottom-up merge sorts by canonical endpoint pair and reduces adjacent equal keys. Construction O(F log F), auxiliary O(F), deterministic order without a second quadratic sort. A 64x64 grid fixture exercises 8192 faces and 12416 unique edges. This is algorithmic complexity and fixture evidence, not measured throughput; CI pending.

PR #138 merged at f7513dd (CI 51834326215 passed), including 8192-face topology fixture. Connectivity now reuses sorted unique edges and builds compressed vertex-face incidence by counting, prefix sums and scatter in O(V+F) after edge sorting. Face adjacency uses local incidence and retains ascending face IDs. Connectivity snapshots must correspond to the queried mesh. Vertex neighbor scans and BFS remain unoptimized; no wall-clock benchmark claimed. CI pending.

PR #139 merged at 3a40231 (CI 51834791679 passed). MeshConnectivity now builds compressed symmetric vertex adjacency from sorted unique edges, preserving ascending neighbor order. Neighbor enumeration O(degree), BFS and all-component labeling O(V+E), additional storage O(V+E). Existing public query methods remain; direct struct construction now requires the private index and callers should use Mesh.connectivity. Large grid plus isolated vertex regression checks distance, path and components. CI pending; no measured throughput claim.

PR #140 merged at 4e7ab81 (CI 51835786614 passed). Coincident convex operands now use the existing aligned/opposed boundary ownership rules rather than blanket rejection: union/intersection retain one boundary, difference returns an empty packet. Distinct coincident objects and identical packet operands are regression cases. Scene same-object guard and empty-install rejection remain unchanged. Tolerance-based ownership is not exact arithmetic. CI pending.

PR #141 merged at 6ac9a7d (CI 51838162258 passed). Unified Boolean dispatch now checks positive finite signed volume and hierarchical nonadjacent self-contact before solver selection; diagnostics state 1 includes these invalid inputs. Regression rejects reversed solids and intersecting closed shells for all modes. Adjacent-face overlap, vertex-link manifoldness and individual nested-shell orientation are not certified by this check. Diagnostic path repeats validation; CI pending.

PR #142 merged at 861bd2f (CI 51838380567 passed). Closed vertex manifold validation now checks each incident triangle fan forms one connected degree-two cycle; isolated vertices and pinched shells are rejected. Unified Boolean dispatch applies the same conservative input validation to nonempty outputs from every solver. Vertex fan checking costs sum of squared incident degrees; adjacent geometric overlap and nested shell orientation remain uncertified. Point-touching results may be rejected rather than returned as nonmanifold solids. CI pending.

PR #142 merged at 861bd2f (CI 51838380567 passed); PR #143 merged at b767127 (CI 51838685425 passed). Unified Boolean outputs now additionally enforce operation-specific signed volume bounds with tolerance epsilon times combined surface area. Cross-mode conservation regression checks union plus intersection equals operand sum and difference plus intersection equals A. Bounds are necessary, not sufficient, and do not certify exact geometry. CI pending.

PR #144 merged at e25a840 (CI 51838883550 passed). Unified solid validation now examines adjacent contacts as well as nonadjacent contacts: coplanar area overlap is rejected and contact points must lie on the shared vertex or edge within tolerance. Unknown contact extraction is conservatively rejected. This can reject near-degenerate valid meshes; no exact predicate or throughput guarantee. CI pending.

PR #145 merged at 1d6ee37 (CI 51839745055 passed). Solid validation now checks each connected shell orientation against containment depth: even depth outward, odd depth inward. Unknown or boundary classifications reject. Single shell fast path; multiple shells use pairwise point classification after shared-feature contact validation. Regression distinguishes redundant outward nested shells from a valid cavity of volume 56. This assumes disjoint nonintersecting shell boundaries and remains tolerance-based; CI pending.

PR #146 merged at 6dd5c1d (CI 51840488069 and 51840491695 passed): nested shell orientation certification is on main.

## Scene checkpoint rollback

`Scene.checkpoint` captures the full scene state (objects, materials, lights, hierarchy, provenance, bindings); `Scene.rollback(expected, checkpoint)` atomically restores it. This is physical rollback, not visibility toggling: objects created after the checkpoint cease to exist, their IDs may be reused by later appends, and Boolean receipts issued before the rollback become stale. Rollback requires the current revision and a checkpoint from the current checkpoint generation; success advances the generation, so cloned or older checkpoints cannot roll back again. Revision numbers remain monotonic — the restored scene receives a fresh revision above every previously issued one — and acceleration caches are dropped rather than restored. Checkpoint cost is a full scene clone; there is no incremental journal, no checkpoint persistence/serialization, and no redo stack.

## Measured wall-clock throughput (M01 benchmarks)

Benchmarks live in `boolean_benchmarks.blood` as native `bench_*` functions;
run them with `blood bench -k boolean` and `blood bench -k topology`
(`--samples N` controls sample count, `--json` adds allocation stats).
Fixture construction is setup outside the timed loop; each timed step runs
the full public `GeometryPacket.boolean_solid` operation (including input
and output validation) on identical deterministic inputs and folds result
face count and signed volume into a checksum. A regression test asserts the
analytical volume of every benchmark fixture, so a fixture that starts
failing closed is caught by `blood test`, not silently timed. A CI
`blood bench --samples 10` smoke step is prepared but not yet landed: the
GitHub App lacks the `workflows` permission, so `.github/workflows/ci.yml`
cannot be updated through the connector yet. Benchmarks run manually with
`blood bench` meanwhile; there are no timing assertions anywhere.

Measured 25 Dec 2026 on a 4-vCPU Linux x86_64 VM (AMD EPYC 9D25 host),
Blood v0.0.22, `blood bench --samples 30` (-O3), three consecutive runs.
Median ms per operation, shown as the range across the three runs;
allocations and heap churn are per operation from the `--json` run.

| Fixture | Union | Intersection | Difference | Allocs/op | Heap/op |
|---|---|---|---|---|---|
| Crossing convex boxes (2m, offset 0.5) | 2.20–2.49 ms | 0.48–0.49 ms | 1.20–1.22 ms | 6k–15k | 1.8–4.7 MiB |
| Concave solid vs convex box | 30.7–32.6 ms | 22.8–23.8 ms | 27.9–29.4 ms | 60k–98k | 22–36 MiB |
| Partially coplanar concave pair | 39.8–42.2 ms | 37.6–39.2 ms | 33.9–34.8 ms | 71k–105k | 28–42 MiB |
| Two concave operands (transverse) | 108–123 ms | 94–106 ms | 103–118 ms | 238k–329k | 92–123 MiB |
| 8192-face grid connectivity index | 1.71–1.74 ms | — | — | 16.7k | 36 MiB |
| 8192-face grid topology edge index | 1.29–1.51 ms | — | — | 8.4k | 34 MiB |

Allocation reduction (26 Dec 2026, same VM/toolchain/fixtures/method):
arrangement partitioning no longer extracts and re-validates a packet per
face or rebuilds the surface for supporting planes that cross nothing;
face append/clip write directly into the output packet with fixed-storage
polygons; classification prepares each solid once (bounds-rejected
boundary checks, precomputed rays); contact SAT exits on the first
separating axis and adjacent-contact validation reuses known contact
results; boundary reconciliation scans with cached face boxes and inserts
T-junction points in place with candidate-only attribute snapshots.
Geometry, provenance, determinism and rejection semantics are unchanged
(the dedicated matrix in `composition_tests.blood` covers analytical
volumes, offset/scale sweeps, thin/coplanar fixtures, provenance,
determinism and rejection cases).

| Fixture | Union | Intersection | Difference | Allocs/op | Heap/op |
|---|---|---|---|---|---|
| Crossing convex boxes (2m, offset 0.5) | 1.31–1.38 ms | 0.31 ms | 0.69–0.70 ms | 2.6k–3.9k | 1.5–3.5 MiB |
| Concave solid vs convex box | 20.5–20.7 ms | 14.8–15.0 ms | 18.2–18.7 ms | 9.6k–13.7k | 12–21 MiB |
| Partially coplanar concave pair | 25.2–25.6 ms | 23.3–23.4 ms | 20.8–30.0 ms | 10.8k–14.1k | 15–24 MiB |
| Two concave operands (transverse) | 66.6–67.7 ms | 58.9–60.4 ms | 62.6–64.4 ms | 22k–28k | 35–55 MiB |

Two-concave allocations fell roughly 12x (329k to 28k per union) and heap
churn roughly 2.4x (123 to 52 MiB); wall-clock improved about 1.6x despite
the shared VM. Remaining cost is classification ray parity, adjacent
contact validation and boundary reconciliation compute, not allocation.

Robustness fixes landed with the allocation work: boundary fragments that
are slivers at a seam crossing (samples within epsilon of the other
surface edge, not coplanar with it) are now decided by ray parity at the
centroid instead of rejecting the operation, genuine coplanar ownership
is decided from face-normal alignment, and dispatch validates each solver
candidate and falls through to the next solver instead of failing when an
earlier candidate is invalid. The two gaps recorded here previously
(two-concave operands at diagonal offset 1.2, and rotated
convex-vs-concave intersection/difference at 45 degrees) were closed by
the thin/coplanar robustness work below; their tests in
`composition_tests.blood` now assert full volume identities.

Reading of the numbers, honestly bounded:

- Convex crossing Booleans are interactive (sub-ms to ~1.4 ms). Concave
  arrangement paths cost one to two orders of magnitude more; two-concave
  transverse is ~60 ms per operation at -O3 on these tiny fixtures.
- The 8192-face topology/connectivity index builds in ~1.3–1.7 ms, so
  indexed topology is not the limiting factor at this scale; its heap churn
  (34–36 MiB per build) is still large relative to the 12416-edge result.
- Limitations: fixtures are tiny (12-face boxes; concave operands are
  two-box unions), setup/scene-commit costs are excluded, numbers come from
  one shared VM, and there is no large-mesh Boolean scaling curve yet.
  These are measured fixture throughputs, not a production performance
  guarantee. Scaling fixtures (subdivided operands) are the follow-up.

## Constrained planar triangulation

`planar_constrained_triangles(rings, points, segments, epsilon)` generalizes
the conservative planar domain triangulation used for capped sections: outer
ring, hole rings, interior points and mandatory constraint segments
(endpoints indexed by combined ring-then-point vertex order). Constraints
must lie inside the domain and must not cross ring edges, other constraints
or vertices; crossing/hole/boundary violations reject. Candidate diagonals
never cross mandatory or accepted edges, and a result is returned only when
triangle count (Euler), total area and edge incidence certify a complete
triangulation — otherwise `.None`, never a partial triangulation.
`clip_capped` now collects vertices lying in the cap plane inside a section
(T-junctions from touching features, e.g. a crater apex) and connects them
into the cap through this path, falling back to the previous ear/annulus/
domain paths when there are none or certification fails.

Limitations: this is a conservative visible-edge construction, not a
Delaunay/CDT corefinement with exact predicates. It rejects vertices lying
on constraint segments (callers must split segments there), constraints
touching holes, and configurations whose greedy diagonal set does not
certify. Complexity is quartic in vertex count in the worst case
(all-pairs diagonals, all-triples extraction), so it is bounded to cap
sections and similarly small domains, not large-mesh retriangulation.
Exact orientation predicates now exist (below); integrating them into arrangement sign decisions remains open.

## Thin-feature and coplanar robustness

`robustness_tests.blood` is the dedicated fixture matrix: thin slabs
(thickness down to 1e-5 at epsilon 1e-6) through boxes and concave
operands, thin walls left by near-flush differences, partial coplanar
overlap flush on one/two/three sides, opposed face contact, nested thin
cavities and slots, near-coplanar offsets, determinism, scene material
provenance, and pinched edge/vertex-touching rejection. Axis-aligned
fixtures assert closed-form volumes in all modes and both operand
orders, plus validity, closed manifold edges and provenance
completeness.

Root causes fixed to pass it: `Triangle.contact` used a separating-axis
test that false-positived on near-touching thin features (vertex against
edge interior) and on near-parallel sliver faces; it now decides
transverse pairs by plane-intersection interval overlap, coplanar pairs
by 2D separating axes, and near-parallel pairs by projected overlap.
Coplanar intersection clipping dropped its spurious epsilon wedge beyond
sliver apexes. Adjacent/self-contact validation now accepts T-junction
touches along edges of both triangles within one shell (still rejecting
crossings, area overlaps beyond epsilon times edge length, duplicate
faces and touching between separate shells, so pinched unions reject
with report state 2). Face-point insertion picks the closest edge on
sliver triangles. Coplanar ownership in the convex solver applies only
within epsilon/100 of the plane, so sub-epsilon offsets are decided by
signed distance. Boundary-fragment classification samples barycentric
interior points when the centroid lies on a solid edge plane.

Limits, honestly bounded: offsets at or below epsilon (1e-6 in the
fixtures) are ambiguous; operations there either succeed with the
analytical volume (regularized) or reject cleanly with report state 2,
never returning an invalid or wrong-volume solid, and the matrix pins
that contract. Offsets of at least 2 epsilon, thin features down to
10 epsilon, and exact coplanar contact succeed in all modes. This is
still tolerance-based geometry, not exact-predicate corefinement;
arbitrary coplanar overlap between general concave operands and
features below epsilon remain uncertified.

## Exact orientation predicates

`orient2d_sign(a,b,c)` and `orient3d_sign(a,b,c,d)` return the exact sign
(1, 0 or -1) of the orientation determinant for finite f64 inputs, or
`.None` for non-finite input. A floating-point filter with a conservative
error bound decides well-separated cases; near-degenerate cases fall back
to expansion arithmetic (error-free two-sum/two-product transformations),
so the sign is mathematically exact barring overflow/underflow in
intermediate products. Regression covers Cassini near-degenerate cases
whose determinant is +-1 with products beyond 2^53, exact coplanarity,
dyadic 2^-40 lifts, large dyadic translation, and a 200-case integer
sweep checked against exact i64 determinants. This is groundwork:
existing epsilon contact/classification paths keep their tolerance
semantics, and arrangement sign decisions have not yet been migrated to
exact predicates, so corefinement robustness is improved in capability,
not yet in the Boolean pipeline itself.

## Coplanar concave matrix and pinched differences

Beyond the thin/coplanar matrix, `robustness_tests.blood` covers the
two-box concave operand against itself at offsets where constituent
faces are flush in one or two planes ((0.5,0,0) permutations, two-axis
flush, notch-aligned (1,0.5,0), (-0.5,0.25,0), opposed flush
(0.5,1.5,0)). Union and intersection satisfy volume identities with
closed manifold edges, adjacent-contact validity and complete
provenance in every case. At those offsets the exact difference is two
components touching at a single vertex — a pinched, non-manifold solid —
so difference rejects cleanly with report state 2 in both operand orders
under the current contract. Supporting point-touching multi-shell
results would require a deliberate contract change across vertex-link,
shell-orientation and adjacent-contact validation; it is not silently
accepted.

## M01 acceptance audit (closure review)

Against issue #104's criteria, on merged main through PR #157 plus this
work: (1) fixture coverage — rotated and axis-aligned, nested, disjoint,
touching, coplanar (including general concave flush matrix), thin
features, expected volumes, closed manifold/winding, UV/provenance,
atomic rejection, scene undo/rollback and checkpoint rollback are all
regression-covered; the known exceptions are pinched results (clean
rejection, above) and unrestricted general geometry. (2) Native Blood
public APIs and scene lifecycle: done (checkbox already closed).
(3) Regression and executable coverage with numerical/performance
evidence: dedicated matrices (`composition_tests.blood`,
`boolean_scene_tests.blood`, `robustness_tests.blood`,
`geometry_tests.blood` predicates), executable smoke in `main.blood`,
measured benchmarks with allocation counts; no CI bench step (GitHub App
lacks `workflows` permission) and no large-mesh scaling curve.
(4) Documentation/limitations: this file; historical per-PR notes above
record CI state at the time and are superseded by later sections where
they conflict. Remaining before unrestricted production claims:
exact-predicate integration into arrangement/corefinement, pinched
multi-shell contract decision, large-mesh scaling evidence, and the CI
benchmark smoke step.

## Foundation depth: exact arrangement signs and pinched multi-shell contract

Exact Shewchuk predicates are now integrated into arrangement
classification. `Triangle.exact_side_signs` reports the exact sign of
each vertex against the other triangle's plane plus a classification
(0 disjoint-by-plane, 1 transverse straddle, 2 exactly coplanar,
3 one-sided straddle/touching, 4 on-plane vertex only), decided by
`orient3d_sign` with no epsilon. `Triangle.contact` and the
intersection-segment construction consult exact signs when coordinate
scale makes the absolute epsilon unreliable (scale > 1e4) and a vertex
is near the other plane — exact on-plane vertices become segment
endpoints and exact straddles count as crossings — while ordinary-scale
pairs keep the fast epsilon path (exact expansion arithmetic on every
flush pair measured ~100x slower on concave Booleans).
`Mesh.corefinement_report` runs the BVH candidate search and censuses
candidate pairs by exact class (transverse / coplanar / touching /
unresolved / unknown faces), which is the auditable input to Boolean
dispatch decisions.

Pinched (point-touching) multi-shell solids are a supported contract,
not a rejection. `Mesh.shells()` splits a mesh into face components
across shared edges (not vertices), reporting per-shell faces,
vertices, signed volume, area, closed/manifold state, pinch vertices
(shared with another shell) and Euler characteristic.
`Mesh.multi_shell_valid(epsilon)` is the contract: every edge in
exactly two faces, each shell closed, vertex-manifold and nonzero
volume, containment-depth orientation alternation (outer shells
positive, cavity shells negative, probed geometrically), and distinct
shells contacting only at pinch points (transverse contacts must be
points, coplanar overlap at most a point). Edge-pinched and
face-contacting shells still reject. `GeometryPacket.split_shells()`
materializes shells as packets preserving UVs and face origins, and
`GeometryPacket.boolean_solid_multi` runs union/intersection/
difference over shell decompositions: union absorbs only shells that
actually interact (exact-contact census or containment) and appends
disjoint/pinch-touching shells unchanged, intersection distributes
over shell pairs, difference subtracts shell by shell. Scene
`preview_boolean`/`create_boolean` use the multi-shell path, so
pinched operands and results work through the protocol. Remaining
limits: the arrangement fragmentation itself still uses floating-point
segment construction (exact signs decide classification, not vertex
placement), edge-pinched results reject, and large-mesh Boolean
scaling is bounded by the BVH candidate search rather than a
published curve; see `foundation_benchmarks.blood` for the
near-linear hot-path fixtures (seam edges, distortion overlap,
duplicate faces, shells, conformal unwrap).

## Foundation acceptance depth: near-degenerate placement and edge pinch

Vertex placement near degeneracy is regression-covered across the
contact epsilon: overlap slabs of thickness 1e-4 down to 1e-9,
gaps above/at/below epsilon, exact face contact, vertex contact
and edge contact, in all three modes with analytical volume
bounds, operand-order agreement and determinism at the epsilon
boundary (`foundation3_tests.blood`).

Touching and near-touching operand pairs with no transverse or
coplanar interaction (gap below epsilon, point contact) are
constructed from containment under the pinched multi-shell
contract (`GeometryPacket.boolean_touching`, reached from
`boolean_solid_multi` when the arrangement solvers reject):
union appends disjoint shells with UVs and provenance exact,
intersection of disjoint operands is empty, difference keeps the
untouched operand, and a nested difference appends the reversed
cavity. The contact gate judges geometry at epsilon x 1e-6, not
the contact search radius, so collinear-but-disjoint edges across
a sub-epsilon gap are not misread as edge contact.

Edge pinch remains a rejection, documented as such: two solids
meeting along an edge (or one mesh whose shells share an edge)
form a non-manifold edge, the union rejects atomically at packet,
scene and protocol level (revision and object count unchanged),
and `Mesh.degeneracy_report(epsilon)` — also returned by
`modeling.shells` — classifies it 2 with the offending edges
named, ahead of invalid (4), near-degenerate features at epsilon
(3: short edges / tiny faces), pinched-but-valid (1) and clean
(0). Difference and intersection of edge-touching operands stay
well-defined. Vertex pinch is the supported counterpart: the
union succeeds as two shells under the contract.

Signed volume (mesh and per-shell) is measured relative to a
vertex on the solid, so it is translation-invariant in floating
point: a 2 m box at 1e8 keeps volume 8 exactly, and crossing
Booleans far from the origin pass their analytical volume bounds
in all modes. Small (2 mm, epsilon 1e-9) and large (2 km,
epsilon 1e-3) scales are covered with proportional epsilon.

The Gate A editable cut round-trips through `blood-project/1`:
volume, winding (closed, positive), UV assignment and per-source
provenance counts compare identical after reopen (per-face
origins persist in the document), and editing the cutter source afterwards
re-cuts with the new analytical volume while the earlier result
keeps its identity and volume. Remaining limits: arrangement
fragmentation still places vertices in floating point (exact
signs decide classification), gaps below epsilon x 1e-6 are
indistinguishable from contact, edge-pinched results reject by
contract, and large-mesh scaling / dedicated-hardware timing /
independent review remain acceptance work.

