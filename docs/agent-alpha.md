# Agent alpha: install and connect (M12, #115)

An external agent can install Blood and start building scenes today,
through the typed operation registry (`protocol.discover` is the source
of truth; this page is the on-ramp).

## Install

Linux x86_64, needs Clang 16+, Python 3, curl:

```sh
git clone https://github.com/en0ma/Blood.git
cd Blood
sh install.sh            # or sh install.sh /opt/blood
export PATH="$HOME/.local/bin:$PATH"
blood-engine discover   # operation registry as JSON
blood-agent script ~/.local/share/blood/examples/district.jsonl
```

`install.sh` downloads the pinned Blood v0.0.22 toolchain (SHA-256
verified, same pin as CI), builds the engine, and installs
`blood-engine`, `blood-mcp` and `blood-agent`. Other platforms: install
Blood v0.0.22 manually, `blood build`, use `./app` as the engine binary
and `tools/*.py` as the adapters (`BLOOD_ENGINE=/path/to/app`).

## Connect an agent

### MCP (recommended)

`blood-mcp` is a zero-dependency Python stdlib MCP stdio server. Tools
are generated dynamically from `protocol.discover` (22 operations at
alpha: create/duplicate/transform/visibility/reparent/inspect,
`boolean.create`, modeling fill/collapse/simplify/repair, UV
unwrap/report, MoGraph cloner/effector/evaluate/inspect, raycast,
atomic `transaction.batch`, discovery).

```json
{ "mcpServers": { "blood": { "command": "/home/you/.local/bin/blood-mcp" } } }
```

Mutating tools accept `expected_revision`; omit it and the adapter
fills in the current revision (the engine still rejects on a race).

### Raw JSON-RPC over stdio

```sh
blood-engine serve
{"jsonrpc":"2.0","id":1,"method":"protocol.discover","params":{"limit":100}}
{"jsonrpc":"2.0","id":2,"method":"object.create_box","params":{"expected_revision":0,"size":[2,2,2]}}
{"jsonrpc":"2.0","id":3,"method":"scene.describe"}
{"jsonrpc":"2.0","id":4,"method":"server.shutdown"}
```

Line-delimited JSON-RPC 2.0, one persistent scene per process.
Notifications get no response; malformed lines return `-32700` and the
session continues; EOF or `server.shutdown` exits 0. `server.info`
reports version/revision/counters. Semantics (revision guards,
atomicity, error codes, limits) are in `docs/agent-protocol.md`.

### CLI

```sh
blood-engine request '{"jsonrpc":"2.0","id":1,"method":"scene.describe"}'
blood-engine script examples/product.jsonl   # one session, exit 1 on any error
blood-agent discover                          # Python client, same surface
```

## Examples

`examples/` holds runnable request files with golden outputs
(`*.expected.jsonl`, asserted by `tools/test_agent_alpha.py`):

- `district.jsonl` — ground + two houses in one atomic batch, Boolean
  window cut, raycast through the opening.
- `product.jsonl` — device body, screen cut, UV unwrap + report.
- `array.jsonl` — 4×4 cube grid via duplicate+transform batch
  (duplicate+transform pattern; MoGraph cloners: mograph.create_cloner).

## Honest alpha limits

- No render/observe protocol operations yet: observe via
  `scene.describe`, `object.inspect`, `query.raycast`, `uv.report`.
  `blood-engine` with no arguments renders the reference scene
  (PPM/CSV artifacts) — that is not yet agent-driven.
- No object delete (`object.set_visible(false)` is removal), no
  scene persistence/save-load, no multi-scene routing, no auth —
  stdio is a local trust boundary, do not expose it to a network.
- One scene per process; checkpoint-per-mutation is a full clone, so
  very large scenes will be slow before they are wrong.
- Pre-alpha engine: capabilities beyond the registry (animation,
  rigging, simulation, production rendering) are roadmap items
  (M06–M14 and the M15+ extension), not hidden features.
