# n3tx-threads

Register each model independently. History, User DMs and host notes share
an envelope, not storage, public IDs or access grants. Split older packed
records offline before activation; registration does not move data.

Requires Python 3.10+, Pydantic 2.11–2.x, core and actors. No LLM SDK is needed.

```text
_Envelope (private, not registered)
  ├─ TTX     ttx        /TTX/1        execution history and decisions
  ├─ Thread  threads    /Thread/1     latest = embedded Message snapshot
  ├─ Message messages   /Message/1    desc, target = threads/1
  └─ Note    notes      /Note/1       desc, target = host address
```

`Thread`, `Message` and `Note` are no longer `TTX` subclasses. Check the
concrete model instead of using `isinstance(record, TTX)` for the family.
Only TTX has execution graph operations and review routes.

| Export | Purpose |
|---|---|
| `TTX` | Stored execution envelope, history, attachment and reviews |
| `Note` | `NOTE` content with nonblank text in `desc` |
| `Message` | `MESSAGE` content with nonblank text in `desc` |
| `Thread` | User-DM root with an embedded `latest` snapshot |
| `NoteMixin` | Explicit host `NOTE` / `NOTES` actions |
| `ThreadedMixin` | User receiver `MESSAGE` and owner-local `THREADS` actions |

In trusted Python, create a Note and check its public identity:

```python
from n3tx_threads import Note

# After registering Note against application storage:
saved = Note.create(Note(source="users/1", target="emails/42", desc="Hello"))
saved = Note.update(saved.id, {"desc": "Updated"})
assert saved.model_response()["$id"].endswith(f"/Note/{saved.id}")
```

## Reference

- [Storage, archive selection and sending](docs/thread.md#representation-and-persistence)
- [User direct messaging](docs/thread.md#explicit-local-messaging-actions)
- [Notes and caller propagation](docs/thread.md#notes-and-caller-propagation)
- [Schema metadata](docs/thread.md#schema-registration)
- [Agent history policy and execution capture](../n3tx-agents/docs/ttx-history.md)

Import `ThreadedMixin` from `n3tx_threads` for User messaging. The similarly
named mixin in `n3tx_agents.threaded_mixin` records execution. Agent history
permissions give no access to User DMs.

<!-- Changelog
- 2026-12-23: Separate execution, direct messaging and host note identities.
- 2026-12-23: Describe sibling models and the execution-only type boundary. -->
