# AgentActor: stored native configuration

Use `AgentActor` for profiles editable through model CRUD. Register it
(`agents`) and `AgentTool` (`agent_tools`) with storage. Save tool rows
first, then link them in discovery order.

| Model / field | Type and default |
|---|---|
| AgentActor `system_key` | `str = ""`; provisioning identity |
| `name` | Required string, 1–200 characters |
| `prompt` | `str = ""` |
| `tools` | `list[AgentTool] = []`; ordered local relationships |
| `llm` | `str = "ollama:llama3.1"` |
| `constraints` | `dict = {}` |
| AgentTool `target` | Required nonempty actor address string |
| AgentTool `description` | `str = ""` |

`agent.tool_addrs()` returns unique targets in first-seen order.
`agent.run_config(task: str, **kwargs) -> CallConfig` starts with stored
settings. Trusted [call options](mixin.md#policy-and-execution) override prompt,
tools and LLM, including empty prompts and tool lists. Constraints merge
stored values then call values, skipping global defaults.

## Execution boundary

Enable `agentic` and `agentic_stream` with explicit AGENTIC policy and fresh
checks in `run` and `run_stream`. Restrict who can edit provider, prompt and
tool settings. Expose a guarded browser action: instances have no stock
`/agentic` or `/agentic_stream` routes. `AgentActor.run_config` needs an
instance. Class [GENERATE](mixin.md#generate) requires class-level configuration.

The native UI renderer is `ntx-agent`. Event DTOs (`TextChunk`, `ThinkingChunk`,
`ToolCallEvent`, `ToolResultEvent`, `DoneChunk`) describe the
[stream shapes](mixin.md#streaming); DoneChunk includes canonical `ttx_ref`.

## app_agent startup configuration

`create_app(app_agent=...)` calls
`provision_app_agent(app_agent: dict, registered_models: dict)`, returning the
saved AgentActor without running a provider. Register AgentActor, AgentTool and
every tool target first.

| Key | Contract |
|---|---|
| `key`, `name` | Required nonempty values; `key` becomes `system_key` |
| `prompt`, `llm` | Optional strings, default `""` |
| `constraints` | Optional mapping, default `{}` |
| `tools` | Optional list, default `[]`; each entry has a nonempty registered **table-name** `target` and optional `description=""` |

Bootstrap fragment, assuming the application's `Ticket` model is declared:

```python
from n3tx_core.app import create_app
from n3tx_agents.actor import AgentActor
from n3tx_agents.tool_model import AgentTool

app = create_app(
    models=[Ticket, AgentTool, AgentActor],
    storage="sqlite:///assistant-demo.db",
    static_dir=None,
    app_agent={
        "key": "app-assistant", "name": "Assistant",
        "prompt": "Help with tickets.", "llm": "",
        "constraints": {"max_iterations": 3},
        "tools": [{"target": "tickets", "description": "Ticket operations"}],
    },
)
```

```text
app_agent on startup
  ├─ system_key match -> update that profile
  └─ no match -> name match?
                   ├─ yes -> update that profile
                   └─ no  -> create profile

Omitted llm
  ├─ AgentActor constructor -> "ollama:llama3.1"
  └─ startup provisioning   -> ""  (also replaces a saved value)
```

Each start replaces the ordered links and resets omitted options to the
defaults above, overwriting UI edits. Verify provider availability separately.

Tool rows are reused by target. Editing a shared description affects every
linked agent. Removing a link leaves the tool row in storage.
