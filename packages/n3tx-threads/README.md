# n3tx-threads

Store messages and notes in one `ttx` table. Register **only `TTX`** with
storage and Matrix for these records. Use typed classes to validate content;
every kind returns a canonical `/TTX/<id>` identity.

Requires Python 3.10+, Pydantic 2.11–2.x, core and actors. No LLM SDK is needed.

```text
Note      ─┐                 one table             public identity
Message   ─┼─ pack fields -> ttx (kind, data, …) -> /TTX/<id>
Thread    ─┘                   │
                               └─ .value -> typed content if kind is known
```

| Export | Purpose |
|---|---|
| `TTX` | Stored envelope, typed projections, direct history and internal attachment |
| `Note` | `NOTE` content with nonblank text in `desc` |
| `Message` | `MESSAGE` content with nonblank text in `desc` |
| `Thread` | User-DM root with an embedded `latest` snapshot |
| `NoteMixin` | Explicit host `NOTE` / `NOTES` actions |
| `ThreadedMixin` | User receiver `MESSAGE` and owner-local `THREADS` actions |

In trusted Python, create a Note and check its public identity:

```python
from n3tx_threads import Note

# After registering TTX against application storage:
saved = Note.create(Note(source="users/1", target="emails/42", desc="Hello"))
saved = Note.update(saved.id, {"desc": "Updated"})
assert saved.model_response()["$id"].endswith(f"/TTX/{saved.id}")
```

## Reference

- [Storage, projection, archive selection and sending](docs/thread.md#representation-and-persistence)
- [User direct messaging](docs/thread.md#explicit-local-messaging-actions)
- [Notes and caller propagation](docs/thread.md#notes-and-caller-propagation)
- [Schema metadata](docs/thread.md#schema-registration)
- [Agent history policy and execution capture](../n3tx-agents/docs/ttx-history.md)

Import `ThreadedMixin` from `n3tx_threads` for User messaging. The similarly
named mixin in `n3tx_agents.threaded_mixin` records execution. Agent history
permissions give no access to User DMs.
