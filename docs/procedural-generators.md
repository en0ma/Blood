# Procedural generators (B17, #410)

An external agent can define a reusable generator as data and let
the engine expand it into ordinary editable scene objects. The
recipe is a versioned, typed document; expansion is deterministic,
bounded and pure — no ambient filesystem, network, process or
environment access, and recipes naming such capabilities are
rejected at validation.

## Recipe: `blood-generator/1`

```json
{
  "format": "blood-generator/1", "schema": 1,
  "name": "crate", "version": "2.0.0", "seed": 7, "units": "m",
  "provenance": {"author": "agent", "source": "brief-12"},
  "dependencies": [], "outputs": ["body"],
  "parameters": [
    {"name": "w", "type": "number", "unit": "m",
     "default": 1.0, "min": 0.1, "max": 5.0}
  ],
  "parts": [
    {"id": "body", "kind": "box", "role": "body",
     "size": [{"param": "w"}, 1, 1], "at": [0, 0.5, 0]}
  ]
}
```

- Parameters are typed (`number|integer|boolean|string`), declare
  a unit, and may declare `min`/`max`/`default`. Unknown,
  mistyped or out-of-range values reject atomically.
- Part kinds: `box`, `plane`, and `generator` (nested recipe by
  name, with its own parameter values and placement offset).
- Size/placement are bounded expressions: literals,
  `{"param": name}`, `add|sub|mul|div|min|max`, and deterministic
  `seed_jitter`. Expression depth ≤ 16.
- Repetition: `linear` (count + step), `ring` (count + radius,
  tangent rotation — spokes, rim segments), `grid` (cols × rows).
- Parts may declare `depends_on`; unknown targets and cycles
  reject. Nested generators are cycle-checked by name chain.
- Schema 0 recipes (parameters as a name→default object) migrate
  to schema 1; newer schemas reject with the supported version
  named.

Built-ins: `wheel` (radius/width/spokes/hub_radius; tire ring,
spokes, hub) and `facade` (width/height/cols/floors; wall,
window grid, door, cornice) — deliberately unrelated shapes
proving the contract is general, not wheel-shaped.

## Operations

| Operation | Mutates | Purpose |
| --- | --- | --- |
| `generator.discover` | no | Built-in + stored recipes, typed parameters, bounds |
| `generator.validate` | no | Schema/type/range/cycle/ambient checks + bounded expansion |
| `generator.preview` | no | Bounded entity list, bounds, work/memory, cost |
| `generator.instantiate` | yes | Create editable objects; persist recipe + instance |
| `generator.inspect` | no | Params, seed, overrides, provenance, live part mapping |
| `generator.revise` | yes | Regenerate only affected parts, preserve IDs/overrides |

Bounds: ≤32 parameters, ≤64 parts, ≤512 generated entities,
≤100,000 work steps, ≤16 MiB estimated memory, recursion
depth ≤4. Budget exhaustion rejects before any mutation.

## Persistence, revise, undo

Recipes and instances are stored as plugin records
(`recipe.<name>`, `gen.<instance>`), so they persist inside
`blood-project/1` and reopen in a fresh process with the same
part→object mapping. `generator.revise` merges new parameter
values over the stored ones, re-expands, and compares per-entity
digests: changed parts rebuild in place (`Scene.replace_mesh`,
same object ID), unchanged parts are untouched, added parts
create, removed parts hide. Per-part overrides
(`{visible, offset}`) survive revision. Instantiate and revise
are single protocol mutations, so session undo/redo and branch
commit treat each as one step.

## Cost vs primitive edits and the #403 baseline

Preview/instantiate/revise report `generator_calls: 1` against
`primitive_calls_equivalent: 2 × entities + 1` (create +
transform per part, plus bookkeeping) and payload estimates for
both paths. The #403 scripted baseline (34 calls, 366,319 bytes,
discovery-dominated) is carried in every cost report so repeated
generator use can be compared against it directly; a 17-entity
wheel is 1 call instead of 35 primitive calls.

## Evidence and limitations

L1: analytical expansion tests (ring/grid counts, bounds,
determinism, seed jitter) in `procedural_tests.blood`.
L2: instantiate/inspect/revise with ID and override preservation,
added/removed parts, atomic budget rejection.
L3: six discoverable protocol operations with bounded results.
L4–L7 remain open: no independent agent has yet authored a
recipe from an unfamiliar brief, and no visual/professional
review exists. Known limits: box/plane part geometry only (no
cylinders/torus/lathe parts yet), removed parts hide rather than
tombstone-delete, overrides are per-part (not per-entity), and
recipe/instance records share the 64 KiB plugin-data bound.


