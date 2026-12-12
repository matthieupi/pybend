# n3tx-agents

Add a Pydantic AI loop to an ActorModel with Python 3.10+, core, actors,
threads and the [SDK dependencies](pyproject.toml).

1. Import `n3tx_agents` **before** declaring models with `__agent__`.
2. Register targets and tools with Matrix and storable models with storage.
   Native bootstrap adds `n3tx_threads.TTX` for agents, execution capture
   and explicit `NoteMixin` hosts.
3. Set the target's `AGENTIC` rule and guard its execution methods. Try a
   [provider-free turn](docs/ttx-history.md#native-execution) before enabling tools.

## Interfaces and ownership

```text
Application startup                         Per invocation
import n3tx_agents -> declare target ──────> target.run_config -> CallConfig
register actors with Matrix ───────────────> target dispatch + tool lookup
register TTX with storage ─────────────────> saved root + SDK checkpoints
```

| Interface | Reference |
|---|---|
| `AgentMixin`: context, policy, GENERATE, guarded execution | [Mixin](docs/mixin.md) |
| `AgentActor`, `AgentTool`, `provision_app_agent` | [Stored configuration](docs/agent-actor.md) |
| `Agent.create_history/get_history/authorize_history/chat_history` | [History policy and decoding](docs/ttx-history.md) |
| `Agent.invoke/invoke_stream/prepare/run/run_stream`, `CallConfig`, `PreparedCall`, `AgentDeps` | [Native execution](docs/ttx-history.md#native-execution) |
| Agent `ThreadedMixin`, `current_execution`, `invoke_threaded` | [Execution capture](docs/ttx-history.md#sdk-evidence-and-capture) |
| `ToolSpec`, `discover_tools`, `create_tool_function`, `make_tool` | [Tools](docs/tool-discovery.md) |
| `TTX`, User-DM kinds and `NoteMixin` | [Threads package](../n3tx-threads/README.md) |

## Cutover boundary

Convert legacy `n3tx_agents.Thread`, `TXRecord`, `NotesMixin` data and numeric
history handles offline before registering existing storage. Startup provides
no conversion or fallback. Use canonical TTX URLs for continuation;
`n3tx_threads.Thread` represents User DMs.
