# Agents: model policy, stored configuration, and execution

Call `target.agentic(...)` to answer a task. Call `Model.GENERATE(...)`
when the intended result is a **new stored row**. Both use Matrix, Pydantic AI
and TTX history.

## Choose the capability

| Need | Mechanism | Reference |
|---|---|---|
| Reason about a model or record | `__agent__` / AgentMixin | [Policy and signatures](../packages/n3tx-agents/docs/mixin.md) |
| Extract and create a record | Authenticated `GENERATE` | [Generate](../packages/n3tx-agents/docs/mixin.md#generate) |
| Store agent configuration | `AgentActor`, `AgentTool` | [Stored agents](../packages/n3tx-agents/docs/agent-actor.md) |
| Expose a tool | ActorModel `@expose_route` | [Discovery and execution](../packages/n3tx-agents/docs/tool-discovery.md) |
| Continue an agent conversation | Canonical `ttx_ref` | [History and invocation](../packages/n3tx-agents/docs/ttx-history.md) |
| Record selected action execution | Agent package `ThreadedMixin` | [Capture](../packages/n3tx-agents/docs/ttx-history.md#sdk-evidence-and-capture) |
| User direct messages or model Notes | `n3tx_threads` capabilities | [TTX package](../packages/n3tx-threads/README.md) |

```text
agentic(task)  -> guarded agent turn -> answer + usage + ttx_ref
                                                         └─ resume history
GENERATE(data) -> guarded agent turn -> extracted model?
                                         ├─ no  -> insufficient evidence
                                         └─ yes -> Matrix CREATE -> row or error
```

After [package setup](../packages/n3tx-agents/README.md), declare an explicit
`__access__["AGENTIC"]` rule. Check business permissions again in `run` and
`run_stream`, including on continuation. [History access](../packages/n3tx-agents/docs/ttx-history.md#one-storage-and-policy-owner)
only authorizes the conversation.

## Provider-free how-to

Try the [two-turn example](../packages/n3tx-agents/docs/ttx-history.md#native-execution)
with disposable storage. `llm="test"` selects TestModel without tool calls.
It still writes history. Before selecting a real provider, configure credentials,
restrict disclosure and set spending limits.

## app_agent startup configuration

Use [`create_app(app_agent=...)`](../packages/n3tx-agents/docs/agent-actor.md#app_agent-startup-configuration)
to write a stored profile without invoking it. Each start reapplies the fields.

## Streaming

Read the answer and `ttx_ref` from the [application `done` event](../packages/n3tx-agents/docs/mixin.md#streaming)
inside the TX/SSE frame. Transport completion alone cannot confirm
[history persistence](../packages/n3tx-agents/docs/ttx-history.md#sdk-evidence-and-capture).
