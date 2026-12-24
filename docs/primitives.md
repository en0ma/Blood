# Granular primitives
All entries are backlog unless verified by CI. Public Maxon C++ and Python SDKs are behavioral references, not implementation dependencies. Map BaseDocument/BaseObject, PolygonObject, SplineObject, CTrack/CCurve/CKey, materials, generators, deformers and scene hooks to independent typed operations. Maintain operation-level parity tests.

- Math: vector, matrix, quaternion, affine composition/inverse, bounds, rays, robust predicates.
- Topology: stable vertex/edge/face IDs, adjacency, manifold checks, winding, triangulation, split/collapse/weld, extrude/inset/bevel/bridge, normals, UVs, subdivision, boolean operations.
- Curves: control points, Bezier/B-spline evaluation, tangent, arc length, sweep, loft, revolve.
- Scene: entity IDs, hierarchy, local/world transforms, instances, dependency evaluation, revisions, transactions.
- Animation: timebase, typed channels, keyframes, interpolation, tangent editing, constraints, IK/FK, skinning, drivers, baking.
- Physics: mass/inertia, forces/impulses, integration, broad/narrow phase, contacts, friction, joints, constraints, cloth, soft bodies, fluids.
- Materials: typed shader graph, textures, sampling, UVs, BSDFs, emission, transmission, layering, displacement.
- Lighting/rendering: camera models, emitters, visibility, acceleration structures, sampling, light transport, color management, RGB/depth/normal/ID/motion outputs.
- Perception: metric bounds, ray hits, topology defects, proximity, occlusion, contact, projected coverage, temporal continuity; return revision and units.

## Vehicle benchmark
Build body from curves and mesh edits, inspect curvature and panel gaps, assign layered materials, rig wheels and hinges, simulate contact and steering, animate camera, render and verify. Do not substitute a hardcoded car generator for general primitives.

## Current slice
Vector arithmetic, perspective projection/unprojection, camera rays and triangle intersection source committed. Ray parameter equals axial depth for camera rays (not Euclidean distance); general rays need not be normalized. Triangle normal is unnormalized. Intersection currently uses a fixed determinant epsilon; robust scale-aware predicates and nonfinite validation remain outstanding. No mesh editor, renderer or physics solver yet.
