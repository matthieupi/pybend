# Tool discovery and execution boundaries

Pass registered actor addresses to `discover_tools` and inspect the resulting
`ToolSpec` objects before exposing operations to Pydantic AI. Use only trusted
schemas: the wrapper generator runs `exec()` on schema-derived text.

## Discovery reference

| API | Contract |
|---|---|
| `discover_tools(actor_addrs: list, root, caller_addr: str = None) -> list[ToolSpec]` | Exact Matrix child lookup; missing children/schemas are warned and skipped |
| `ToolSpec(actor_addr, method_name, tool_name, description, parameters, stream=False)` | Tool address, operation, SDK name, description and parameter schema |
| `create_tool_function(spec: ToolSpec)` | Typed async callable returning tool-result JSON text |
| `make_tool(spec: ToolSpec)` | Pydantic AI Tool with `takes_ctx=True` |

Discovery names tools `{tablename}_{method}`. StorableMixin models contribute
CRUD and exposed schema methods contribute actions. Two exclusions matter:

- The caller address must match exactly to skip a target. `agents/1` still
  allows discovery on `agents`.
- On agent-enabled models, discovery skips `agentic`, `agentic_stream`, `run`,
  `run_stream` and `GENERATE`. Other exposed methods remain eligible.

| Generated input | Contract |
|---|---|
| List | Optional `limit`, `offset` only |
| Get/delete | Required `id` |
| Create | Schema-visible writable fields and their required keys |
| Update | Required `id`; supplied fields form a patch |
| Writable fields | Omit `id`, `ui.protected` and `ui.display=False` fields |
| Instance action | Add required `id` |
| Caller | Remove `user`; it is supplied as trusted metadata |
| Required action parameters | Schema required list; empty/missing list falls back to all parameters |
| Types | Primitive Python string/int/float/bool/list/dict mappings, not full JSON Schema |
| Optional `None` | Omitted before TX dispatch; required `None` is retained |

Generated identifiers normalize hyphens and, for tool names, dots. Invalid
parameter names are skipped. With a registered `tickets` actor on `root`:

```python
from n3tx_agents.tools import discover_tools, make_tool

specs = discover_tools(["tickets"], root, caller_addr="assistant")
sdk_tools = [make_tool(spec) for spec in specs]
```

## Execution and security limits

Run tools inside an active `current_execution` TTX.

```text
ToolSpec -> make_tool -> SDK calls wrapper with arguments
                           │
                           ├─ current_execution -> TX.source = ttx/<id>
                           ├─ ctx.deps.user     -> TX.meta.user
                           └─ arguments         -> TX.data
                                                  ↓
                                      Actor.root() -> target
                                        ├─ success -> JSON text to SDK
                                        └─ error TX -> ModelRetry
```

An SDK retry can repeat a write.

Matrix calls bypass NetworkAPI's boundary interceptor. The
[ActorModel authorization table](../../n3tx-actors/docs/actor-model.md#authorization-two-tiers-not-universal-enforcement)
applies: raw LIST does not derive row filters, missing/None callers retain trusted
semantics, and raw writes do not reproduce HTTP protected-field preprocessing.
Discovery is not permission. Use caller-authorized domain actions for private
collections/history; never offer generic TTX collection tools.

## Streaming tools

The server buffers `Matrix.stream()` in memory and returns one JSON string.
It prefers application `done.data`, then concatenated text as `{answer}`,
then a single payload or `{events: [...]}`. Transport and application errors
raise `ModelRetry`. Bound output at the source.

## Schema context

The `agent` schema stage publishes enabled status, safe config keys
(`self_tools`, `neighbors`, `neighbor_depth`) and Python method names.
`neighbor_depth` metadata does not add recursive discovery. The `llm` pipeline
removes UI/identity noise, `$defs`, hidden/protected schema properties and selected
method metadata. It does not perform caller-aware redaction of instance values.
