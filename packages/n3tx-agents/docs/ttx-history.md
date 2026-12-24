# Canonical TTX agent history

Save `result["ttx_ref"]` after a turn. To continue, reload that exact URL with
`Agent.get_history(..., action="update")` and pass the returned TTX to
`target.agentic`. Register only `n3tx_threads.TTX` for history storage.

## One storage and policy owner

Import `Agent` from `n3tx_agents.agent`.

| Signature | Contract |
|---|---|
| `Agent.create_history(target, *, user, scope: Ref \| None = None) -> TTX` | Create declared root for the actual executing actor |
| `Agent.get_history(ttx_ref: str, *, user, action="read") -> TTX` | Require an exact canonical local `/TTX/<id>` URL, reload and authorize |
| `Agent.authorize_history(ttx: TTX, *, user, action="read", scope=None) -> TTX` | Reload root and authorize; non-null scope asserts equality |
| `Agent.chat_history(ttx: TTX) -> list` | Decode active SDK records; caller must authorize first |

An agent root has protected `meta.agent_history=True`, explicitly present
`data.scope` (canonical local Ref or `None`) and `user_owner` attribution.
Creation uses the active TTX as source, otherwise `users/<caller-id>`, otherwise
Matrix for internal calls. No business scope is inferred.

```text
Turn 1 -> result["ttx_ref"]
            ↓
          Agent.get_history(url, user=caller, action="update")
            ├─ find active ID or, on miss, try archived ID
            └─ validate root and authorize caller -> owner

Turn 2 -> agentic(..., ttx=owner, user=caller) -> recheck access
```

`get_history` and `authorize_history` both use this active-first lookup.
They validate the saved declaration and scope and apply
`OWNER | ROLE("admin")` for `read`, `update`, `delete` and `list`. Reserve
`user=None` for trusted internal calls. Protect the declaration, owner and scope
from generic edits. This admin grant excludes User DMs.

Each call loads its own fresh root. Matrix `AGENTIC` checks the command
scope against the root it just authorized, before running configuration.
SDK preparation independently rechecks history access.

Scope binds a conversation to a reference without granting business access.
History policy still applies after deletion of the source row. A non-null
scope must match the saved value. Passing `None` skips that comparison;
check `owner.data["scope"] is None` to require an unscoped root. Recheck
[execution permission](mixin.md#execution-and-caller-boundaries) on each turn.

## Native execution

| Signature | Purpose |
|---|---|
| `await Agent.invoke(target, call: CallConfig, *, ttx: TTX) -> dict` | Matrix AGENTIC invocation; error TX raises MethodError |
| `Agent.invoke_stream(target, call: CallConfig, *, ttx: TTX)` | Async iterator of application events through Matrix |
| `await Agent.prepare(target, call: CallConfig, *, ttx: TTX) -> PreparedCall` | Authorize, decode history, resolve provider and tools |
| `await Agent.run(prepared: PreparedCall, task: str) -> dict` | Execute one SDK loop |
| `Agent.run_stream(prepared: PreparedCall, task: str)` | SDK streaming iterator |

Runtime containers are imported from `n3tx_agents.agent`:

| Type | Fields |
|---|---|
| `CallConfig` (frozen dataclass) | Required `task`, `prompt`, `tools`, `user`, `constraints`; optional `result_type=None`, `llm=None`, `has_llm_override=False`, `scope=None` |
| `PreparedCall` (frozen dataclass) | `root`, `agent_addr`, `message_history`, `ai_agent`, `deps`, `usage_limits`, `ttx` |
| `AgentDeps` | `user`, `agent_addr`, mandatory `ttx` |

`CallConfig.runtime_args()` forwards runtime options, including `llm` only when
`has_llm_override` is true. Configuration stays in task-local Python state and
is never command metadata or persisted evidence.

Inside an async action, with a trusted `caller`, initialized Matrix, registered
target and TTX storage, and an explicit AGENTIC AccessRule on the target:

```python
from n3tx_agents.agent import Agent

owner = Agent.create_history(target, user=caller, scope=None)
call = target.run_config(
    "Summarize", user=caller, llm="test", tools=[],
    constraints={"max_iterations": 2, "tool_retries": 0, "output_retries": 0},
)
result = await Agent.invoke(target, call, ttx=owner)
owner = Agent.get_history(result["ttx_ref"], user=caller, action="update")
continued = await target.agentic("Continue", ttx=owner, user=caller,
                                llm="test", tools=[])
```

For a new conversation, `agentic(..., ttx=None)` handles root creation and
invocation together. Matrix calls the target's guarded `run` or `run_stream`.

A raw AGENTIC command requires a nonblank `task` and canonical `ttx_ref`.
Optional fields are a positive instance `id`, nullable `scope` and boolean
`stream` (default false). Body `user` is ignored; other fields are rejected.
The target resolves policy unless a trusted `CallConfig` matches the target,
root, task, caller and scope.

Results and event shapes are defined in the [mixin reference](mixin.md).
`prepare/run` are trusted engine seams rather than ingress authorization.

## SDK evidence and capture

Each checkpoint uses `ModelMessagesTypeAdapter` to serialize newly finalized
SDK messages to full JSON dictionaries. `ATTACH` saves them under the root
with `meta.codec="pydantic-ai/v1"`. Even for an archived root, `chat_history`
decodes only **active direct incoming** rows with that codec, in ascending
row-ID order. For example, after authorizing root 40:

```text
Stored row -> target   Content        Agent.chat_history(owner)
41 -> ttx/40           active SDK     decode first
42 -> ttx/40           archived SDK   skip
43 -> ttx/40           RETURN         skip (no SDK codec)
44 -> ttx/41           active SDK     skip (indirect)
45 -> ttx/40           active SDK     decode second
```

Malformed matching data raises. Provider-context repairs affect only a
detached copy.

If an append is uncertain, earlier rows remain and checkpointing stops for
that run. The failure is logged, but inference can still succeed. Check stored
history before assuming a complete turn. Never replay provider or tool calls
to fill a gap.

Execution capture is explicit:

```python
from n3tx_agents.threaded_mixin import ThreadedMixin
from n3tx_actors.models.actor_model import ActorModel

class Worker(ThreadedMixin, ActorModel):
    __thread_roots__ = frozenset({"process"})
    # Define the exposed process action and its authorization here.
```

`current_execution: ContextVar[TTX | None]` carries the active saved frame and
restores the parent context after dispatch. Declared root actions and nested
participating destinations create frames before execution; agent commands reuse
their authorized root. Nested frames and SDK tool TXs use the active TTX source.
Final replies attach RETURN evidence; agent RETURN is recorded after guarded
execution and omits the separately journaled SDK message list.

```text
current_execution during a nested captured action
  outer frame A -> invoke participating destination
                    └─ save frame B (source ttx/<A>)
                         └─ run with B active -> attach RETURN to B
  restore A <────────────── leave nested dispatch
```

`await invoke_threaded(model, method, arguments, *, user) -> TX` bridges an
already-authorized HTTP action into Matrix; it removes body `user` and supplies
trusted caller metadata. Matrix/TTX, schema/login/register traffic, errors and
response messages are excluded from new capture. Capture keeps correlation,
stream, error and kind metadata; RETURN adds `reply_name` for domain replies.
Never compose capture onto credential-bearing actors:
ordinary action arguments and results are recorded.

Serialize concurrent turns on one root and coordinate business writes
separately. Capture neither deduplicates UUIDs nor derives ancestry or access
from graph links. Consume SDK streams to completion: early close is unsupported
and can leave partial history. Cancellation leaves completed tool effects intact.

## Cutover boundary

See the [package cutover contract](../README.md#cutover-boundary) before using
existing storage.

<!-- Changelog
- 2026-12-23: Clarify fresh history checks and command scope admission. -->
