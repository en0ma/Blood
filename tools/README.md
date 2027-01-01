# Clients and production trials

Blood's native executable accepts JSON-RPC on standard input. After
`blood build`, try a request directly from the repository root.

```sh
echo '{"jsonrpc":"2.0","id":1,"method":"protocol.discover","params":{"limit":8}}' | ./app serve
```

Any agent that can launch a process and exchange JSON lines can use
this interface. The scripts here use Python for several different jobs.

| Role | Examples | What runs here |
| --- | --- | --- |
| Agent connections | [CLI](blood_agent.py), [MCP](blood_mcp.py), [HTTP](blood_http.py) | Start the engine, translate requests, manage transport and expose operations. These clients require Python. |
| Build and testing | [Build wrapper](blood_check.py), [integration tests](test_agent_alpha.py) | Manage compiler resources and exercise a real engine process from outside it. |
| Measurement | [Agent benchmark](agent_benchmark.py), [render timings](render_speed_measure.py) | Replay tasks, gather costs and compare results. |
| Creative trials | [Character](character_short.py), [Kite](kite_surface.py), [SOLA](sola_reveal.py) | Choose scene content and camera keys, issue commands, inspect results and test revisions. |

## What belongs in the engine?

Keep a particular character's proportions, poses and camera direction in
the trial. When several projects need the same geometric operation,
simulation, material behavior or diagnostic, expose it through Blood's
native registry with validation and an unrelated regression scene.

For example, Kite's cheek offsets are calculated in Python from the bind
vertices. That calculation is specific to the portrait. A general
falloff brush that accepts a region, preserves boundaries and reports
the displacement would belong in Blood.

SOLA supplies a tint and reference thickness in a [material request](../docs/trials/sola/amber.jsonl).
The engine measures the ray's path through the material, computes attenuation
and saves the setting. Any client can issue the same operation.

See [agent setup](../docs/agent-alpha.md) and the
[benchmark responsibility breakdown](../docs/agent-benchmark.md#native-vs-python-split).
