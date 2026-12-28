# Plugin evaluators, isolation and recovery (M13, issue #116)

Plugin records (`plugin.register/list/inspect/remove/data`) persist in
`blood-project/1` with a declared capability allowlist
(`read_scene|mutate_scene|render|observe|io_export|io_import|jobs|stream`);
unknown capabilities reject at registration and on project open. A record
may also carry a **declarative evaluator** in its bounded data under the
reserved `evaluator` key. There is no host code execution, no IO and no
scene mutation: an evaluator is a pure, bounded expression program that
external agents can ship inside a project and the engine can run safely.

## Evaluator format

```json
{"format": "blood-plugin-evaluator/1", "schema": 1,
 "inputs":  {"gain": {"type": "number", "required": true, "min": 0, "max": 4},
             "mode": {"type": "string", "default": "flat", "enum": ["flat", "deep"]}},
 "outputs": {"scaled": {"type": "number", "min": 0,
             "expr": {"op": "mul", "args": [{"op": "input", "name": "gain"},
                                            {"op": "scene", "field": "object_count"}]}}}}
```

- Field types: `number|integer|boolean|string|vec3`, with optional
  `min`/`max` (numeric), `enum`/`max_len` (string), `required` and
  `default` (inputs). Unknown inputs, missing required inputs and
  schema violations reject before any evaluation.
- Expression ops: `const`, `input`, `scene`, `add|sub|mul|div|pow|min|max`,
  `neg|abs|sqrt|floor|ceil`, `lt|le|gt|ge|eq|ne`, `and|or|not`,
  `clamp`, `select` (only the taken branch evaluates), `vec3`,
  `component`, `length`, and `fail` (explicit plugin failure).
- Scene reads (`object_count`, `material_count`, `light_count`,
  `cloner_count`, `animation_count`, `camera_count`, `rig_count`,
  `plugin_count`, `revision`) require the record's declared
  `read_scene` capability; undeclared reads fault with
  `capability_denied`.
- Bounds fail closed: fuel (default 10,000 steps, max 100,000),
  depth 64, 4,096 nodes, 64 input/output fields, finite results only.

`plugin.validate` statically checks a definition (schema shape, known
ops/inputs/scene fields, bounds, capability requirement) without
running it. Registration and `plugin.data` validate a carried
evaluator the same way, so a definition that registers is exactly the
definition that runs. `plugin.evaluate` runs it in isolation: faults
(type errors, division by zero, non-finite results, schema violations,
capability denial, unsupported schema, fuel exhaustion, explicit
`fail`) return a structured `{kind, path, message}` error and never
mutate the scene — revision included — so one bad plugin cannot take
down the session.

## Dependency tracking

Evaluation reports exactly which inputs and scene fields were read
(`dependencies`, e.g. `input.gain`, `scene.object_count`) plus a
`dependency_digest` over their resolved values. Re-evaluating with
`expected_dependency_digest` reports `dependencies_changed`, the
invalidation signal an agent needs before trusting a cached output.

## Schema migration and unsupported-record recovery

- **Migration**: schema-0 plugin records (the pre-capability shape: no
  capabilities/data) migrate to schema 1 on open with empty
  capabilities and data; the open result reports `migrated` count and a
  named diagnostic per record. Version-0 project documents migrate as
  before (see `docs/project.md`).
- **Strict open** (default): an unsupported plugin record (future
  schema, unknown capability, duplicate name, malformed evaluator,
  oversize data) or an unknown scene record collection rejects the
  whole document atomically, with the record path and reason in
  `diagnostics`; the live scene is untouched.
- **Recovery open** (`project.open` with `recovery: true`, native
  `Scene.project_open_recovery`): those records quarantine — skipped
  with named diagnostics and a `quarantined` count — while everything
  this reader understands loads normally. Structural corruption
  (digest mismatch, broken references, invalid geometry) still
  rejects atomically in both modes. Recovery is an explicit one-way
  salvage: a later save writes only what loaded.

## Limitations

- Evaluators are declarative expressions only: no loops, no host
  functions, no geometry construction, no mutation. A plugin that
  needs to change the scene returns values for the agent to apply
  through ordinary revision-guarded operations.
- Only evaluator/plugin schema 1 is supported; newer schemas
  quarantine in recovery mode rather than guess.
- No signing, marketplace or external-process isolation yet; the
  sandbox is the bounded interpreter above.
- Independent review and dedicated-hardware timing remain open for
  M13 acceptance.
