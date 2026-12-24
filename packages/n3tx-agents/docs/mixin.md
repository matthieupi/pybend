# AgentMixin reference

Import `n3tx_agents` first. Set `__agent__ = True` or a nonempty policy dict
on an ActorModel. Call `await target.agentic("Summarize", user=caller)` on
the class for schema context or a record to include its values. Configure
[execution access](#execution-and-caller-boundaries) before either call.

## Policy and execution

| Bound signature | Result / purpose |
|---|---|
| `ctx() -> str` | LLM schema, model prompt prefix and optional instance `model_dump()` |
| `tools() -> list` | Ordered unique self, local list-neighbor and configured actor addresses |
| `run_config(task: str, **kwargs) -> CallConfig` | Resolve trusted runtime policy |
| `await agentic(task: str, *, ttx: TTX \| None = None, **kwargs) -> dict` | Authorize/create history and invoke Matrix |
| `agentic_stream(task: str, *, ttx: TTX \| None = None, **kwargs)` | Async application-event iterator through Matrix |
| `await run(task, prompt, tools, user=None, constraints=None, result_type=None, scope=None, *, ttx: TTX, **kwargs) -> dict` | Trusted preparation/SDK seam |
| `run_stream(task, prompt, tools, user=None, constraints=None, result_type=None, scope=None, *, ttx: TTX, **kwargs)` | Trusted SDK event iterator |

`run_config` and `agentic`/`agentic_stream` accept only `prompt`, `tools`, `user`,
`constraints`, `result_type`, `llm`, `scope` as extra options. `run`/`run_stream`
accept only `llm` in `kwargs`. Unknown options raise TypeError.

| Setting | Resolution |
|---|---|
| Prompt | Truthy call override, otherwise `ctx()`; model `prompt` prefixes context |
| Tools | Explicit list, including `[]`; otherwise `tools()` |
| Model tool selection | `self_tools=True`, `neighbors=True` by default; append model `tools` |
| Constraints | `config.AGENT_DEFAULTS["constraints"]`, model constraints, call constraints |
| LLM | Explicit call override; otherwise model `llm`, target `llm`, global default |
| Output type | Truthy call `result_type`, otherwise model `result_type` |
| Caller/scope | Call inputs; scope is not inferred |

`max_iterations` sets the SDK model-request limit when truthy.
`tool_retries` and `output_retries` set SDK retry bounds, preserving zero.
These are not cost, token or elapsed-time budgets. `llm="test"` uses TestModel
with no tool calls; `ollama:<model>` uses `OLLAMA_BASE_URL`; other strings or
SDK model objects pass to Pydantic AI. A missing model raises.

Review instance values as well as tools before disclosure: schema cleanup
leaves the instance dump unfiltered by caller permissions.

### Execution and caller boundaries

`__access__["AGENTIC"]` must be an explicit native AccessRule; a wildcard rule
alone does not enable execution. Admission occurs before context/provider
preparation, and Matrix rechecks it. History uses the separate
[root policy](ttx-history.md#one-storage-and-policy-owner).

```text
target.agentic(task, user=caller) -> check callee AGENTIC rule
  ├─ no ttx -> create history root
  └─ ttx supplied -> reload and authorize update, check asserted scope

After admission: run_config -> Agent.invoke -> Matrix AGENTIC
                                                 ↓
                            recheck caller, root and execution policy
                                                 ↓
                            guarded target.run -> prepare -> SDK loop
```

Override `run` and `run_stream` to recheck business rules and save results.
Keep both internal. Use authenticated metadata for `user`; body identities
are ignored. Reserve `user=None` for trusted code. Matrix carries runtime
options in task-local `CallConfig`; clients cannot set the prompt, provider,
tools, output type or retries in a raw AGENTIC command.

The nonstream result is:

```text
{answer, usage: {input_tokens, output_tokens, requests},
 messages: [SDK objects...], message_count, ttx_ref}
```

`answer` retains the structured SDK output. `messages` contains the raw loaded
history followed by newly finalized messages; only the SDK's working copy is
repaired. See [history](ttx-history.md) for persistence and continuation.

## Generate

`await Model.GENERATE(data, instructions=None, tools=None, user=None, scope=None)`
returns `Self | None`: the extracted model or `None`. Direct HTTP serializes
the supplied non-null fields, not model defaults or computed properties.
`generation_prompt(instructions)` combines the model context, native
extraction instructions and optional additional instructions.
Optional `scope` binds the canonical
source reference to history; it does not authorize source access.
With direct HTTP, POST to `/<table>/generate` or
`/<ClassName>/generate`. For Matrix, send `GENERATE` to the class with the
same fields in `tx.data`. Both inject `user` from trusted caller metadata.

```json
{"data":{"name":"Ada"},"instructions":"Use only the supplied facts","tools":[]}
```

Only `data` is required: text or a JSON object. `instructions` appends text
to the extraction prompt. `tools` defaults to no tools; supply a list of
addresses from `Model.tools()` to opt in. Omit unused options rather than
sending null. Actor HTTP's [argument parser](../../n3tx-actors/docs/network-adapters.md#networkapi)
can reject the `data` union before dispatch; use direct HTTP or native TX.

HTTP and caller-bound Matrix resolve `__access__["GENERATE"]`, then `"*"`,
then `AUTHENTICATED`. A deny-by-default model must opt in explicitly.
Even with a public wildcard or a direct Python call, generation requires
a caller ID and separate AGENTIC admission. `GENERATE` does not issue
CREATE. The caller decides whether to persist the result in a separate action.

```text
GENERATE(data, instructions, tools, scope=scope) + trusted caller
  ├─ tools omitted or [] -> disable tools
  └─ tools supplied -> reject any address outside Model.tools()

JSON-encode data -> agentic(task, result_type=Model | None, scope=scope)
                      ├─ None  -> HTTP null or empty Matrix reply {}
                      └─ Model -> HTTP or Matrix object
```

TTX history is still recorded. Custom `run` implementations and selected tools
can have their own side effects.

Direct HTTP returns 403 for missing callers, 400 for unapproved tools or
missing/null inputs, and 422 for invalid unions or typed lists.
A native `Matrix.request` can raise `MethodError` during async
dispatch; handle exceptions as well as error replies.

## Streaming

Events are `{name, data, meta}`; `meta` contains `stream=True` and increasing
`seq`. `done` adds `stream_end=True`; `error` adds `error=True`.

| Name | Data |
|---|---|
| `text`, `thinking` | `{text}` |
| `tool_call` | `{tool, args, call_id}` |
| `tool_result` | `{tool, result: str, call_id}` |
| `done` | `{answer: str, usage, tool_calls, ttx_ref}` |
| `error` | `{message, code}` |

Read `done.data.answer` as a string even for structured output. ActorModel
wraps events in TX chunks and ends the transport after iteration. HTTP adds
SSE framing. See [checkpoints and cancellation](ttx-history.md#sdk-evidence-and-capture).

<!-- Changelog
- 2026-12-23: Document model-specific GENERATE policy and caller checks. -->
