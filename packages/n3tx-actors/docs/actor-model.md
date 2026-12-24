# ActorModel: dispatch and enforcement

Subclass `n3tx_actors.models.actor_model.ActorModel` to receive TXs on a
ProtoModel. For CRUD, declare `__storable__ = True` and register storage.
Address the class by table name and put the row ID in `data`, for example
`TX("GET", "assistant", "tickets", {"id": 7}, {"user": caller})`.

## Dispatch contract

CRUD names are case-insensitive. The receiver's `handler_crud(tx)` can
also handle capability-specific messages. For other names, dispatch tries an
`@expose_route` method first, then a named `(data, tx)` handler.

| TX name | `data` | Result |
|---|---|---|
| `schema` | Empty | Schema dict |
| `create` | Model fields | Validated entity response; failed create 409 |
| `get` | Required truthy `id`; optional `populate`, `depth` | Entity response or 404 |
| `list` | Optional `limit`, `offset`, `populate`, `depth`, `order_asc`, `order_desc`, `where` | List or `{data, meta}` |
| `update` | Required `id` plus patch | Merged/validated entity response |
| `delete` | Required `id` | `{deleted: id}` |
| `DOCUMENT` | Only positive integer `id` and canonical local URL `doc` | `{ref: URL}` |

Pass `where` as a dict in TX or JSON query text in HTTP. LIST combines it
with policy SQL using AND before counting and paging. Choose one stored field
and one sort direction. Invalid filters or ordering return 422. UPDATE keeps
omitted fields and replaces supplied collections. The last write wins.

Exposed instance methods load a row from `data.id`. After action checks,
the handler materializes arguments and passes them by keyword, reserving `id`
and `user` for dispatch and caller injection.

Results: TX passes through; dict/list pass as reply data; BaseModel uses
`model_dump()`; JSON strings are decoded when possible; other values pass through.
Awaited actions raising `MethodError` return the declared error status via TX.
Async generators emit TX chunks then transport end; iteration failure emits an
error. Return an explicit `model_response()` dict when enriched identity is needed.

## Authorization: two tiers, not universal enforcement

```text
Generated actor HTTP LIST
  └─ NetworkAPI → auth interceptor → read SQL in meta.sql_filter
                                      │
Matrix LIST with meta.user ───────────▶ ActorModel LIST
                                        └─ list SQL AND extra SQL AND where
                                             └─ count and page
```

| Entry/boundary | Behavior |
|---|---|
| Generated actor HTTP | Supplies trusted `meta.user` (anonymous `{}`) and `meta.model_cls`; installs NetworkAPI auth interceptor |
| Boundary interceptor | Public schema; create gate; LIST SQL filter; class action policy; instance actions deferred |
| CRUD create/get/update/delete | Evaluate model rule, with fetched resource when applicable |
| CRUD LIST | Resolve `list` for `meta.user`, including anonymous `{}` |
| Exposed action | Resolve explicit access or model policy after loading any required row, before argument conversion |
| Internal DOCUMENT | Requires authenticated `meta.user` and a registered documentable class |
| Other internal TX | Missing/None caller bypasses handler policy; extra SQL still applies |

Direct HTTP, actor HTTP and caller-bound action TXs use the same
[precedence](../../n3tx-core/docs/authorization.md#architecture). An
inherited action uses the receiver's policy and exact Python method name.
Generated agent tools send the same caller-bound TX, not an access grant.

For Matrix and agent tools, authenticate the caller, restrict targets and
handlers, and set `meta.user` from that trusted identity, never the payload.
Raw Matrix skips the HTTP `read` gate. Declare a SQL-capable `list` policy;
missing rules fall back to the wildcard or AUTHENTICATED. Only server code
may supply `meta.sql_filter` as an additional bound SQL predicate. Use
`data.where` for public filters. Ordinary named handlers need their own checks.
Population does not independently authorize children.

### Internal document links

```python
reply = await root.request(TX(
    "DOCUMENT", root.addr, "tickets",
    {"id": 7, "doc": "https://app.test/Paper/3"}, {"user": caller},
))
if not reply.is_error:
    print(reply.data["ref"])
```

Address the registered table, not an actor instance. Inbox interceptors and
model handler restrictions still apply. `DocumentableMixin.handler_crud`
handles the exact name `DOCUMENT` and delegates other names to `super()`.
The name is not reserved on unrelated actors. The mixin loads the saved host
and calls `host.DOCUMENT(doc, user=caller)`, preserving application overrides.
The [native operation](../../../docs/MODELS.md#documenting-a-saved-record)
checks host permission, canonical local identity and source read access.
Only opted-in storable hosts support linking. Missing callers, extra fields
(including body `user`) and denied requests return correlated errors.
No HTTP route or SDK action is added.

### Caller arguments and protected fields

Body `user` is discarded before action materialization. Only an explicitly
named `user` parameter is injected from `tx.meta.user`:

| Annotation | Injected value |
|---|---|
| Concrete storable User class | `User.get(user_id)`; absent stored caller is 403 |
| Dict, union/optional model, other annotation | Detached identity dictionary |
| No named parameter (`**kwargs` alone included) | No caller argument |
| Missing authenticated `user_id` | `None` |

Identity is never inferred from TX source or action data. HTTP owner injection
and protected-field stripping are additional preprocessing: raw CRUD TX/Python
calls do not reproduce it.

## Lifecycle events

| Mutation | Publication |
|---|---|
| TX create | `after_create`, serialized entity |
| TX delete | `after_delete`, `{id}` |
| Shared StorableMixin update on ActorModel | `after_update`, including direct class/instance update |

Set `_subscribers` on each model to a list of actor addresses. Direct
create/delete skip the TX publication.

```text
TX mutation -> persist -> schedule one asyncio task per subscriber
                            ├─ caller path -> reply without waiting
                            ├─ task A -> LIFECYCLE {event, entity}
                            └─ task B -> LIFECYCLE {event, entity}
```

Delivery can lag the response or fail after commit.

Source and regression cases:
[actor_model.py](../src/n3tx_actors/models/actor_model.py),
[authorization](../src/n3tx_actors/tests/test_actormodel_auth.py),
[lifecycle](../src/n3tx_actors/tests/unit/test_actor_model_lifecycle.py).

## Changelog

- 2026-12-13: Document status propagation for awaited action errors.
- 2026-12-23: Trace actor HTTP and Matrix LIST policy intersection.
- 2026-12-23: Document internal DOCUMENT dispatch and authorization.
- 2026-12-23: Trace shared action checks before argument conversion.
- 2026-12-24: Describe capability-owned dispatch for internal document links.
