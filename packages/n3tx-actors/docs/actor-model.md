# ActorModel: dispatch and enforcement

Subclass `n3tx_actors.models.actor_model.ActorModel` to receive TXs on a
ProtoModel. For CRUD, declare `__storable__ = True` and register storage.
Address the class by table name and put the row ID in `data`, for example
`TX("GET", "assistant", "tickets", {"id": 7}, {"user": caller})`.

## Dispatch contract

CRUD names are case-insensitive. For other names, dispatch tries an
`@expose_route` method first, then a named `(data, tx)` handler.

| TX name | `data` | Result |
|---|---|---|
| `schema` | Empty | Schema dict |
| `create` | Model fields | Validated entity response; failed create 409 |
| `get` | Required truthy `id`; optional `populate`, `depth` | Entity response or 404 |
| `list` | Optional `limit`, `offset`, `populate`, `depth`, `order_asc`, `order_desc`, `where` | List or `{data, meta}` |
| `update` | Required `id` plus patch | Merged/validated entity response |
| `delete` | Required `id` | `{deleted: id}` |

Pass `where` as a dict in TX or JSON query text in HTTP. LIST combines it
with policy SQL using AND before counting and paging. Choose one stored field
and one sort direction. Invalid filters or ordering return 422. UPDATE keeps
omitted fields and replaces supplied collections. The last write wins.

Only exposed instance methods load a row from `data.id`. After action checks,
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
  └─ NetworkAPI -> auth interceptor -> policy SQL in meta.sql_filter
                                        ↓
Internal Matrix LIST ──────────────> ActorModel LIST
  (supply authorized filter)            └─ filter AND where -> count/page
```

| Entry/boundary | Behavior |
|---|---|
| Generated actor HTTP | Supplies trusted `meta.user` (anonymous `{}`) and `meta.model_cls`; installs NetworkAPI auth interceptor |
| Boundary interceptor | Public schema; create gate; LIST SQL filter; prechecks before resource-dependent checks; default authenticated custom-action gate |
| CRUD create/get/update/delete | Evaluate model rule, with fetched resource when applicable |
| CRUD LIST | Consume `meta.sql_filter`; no independent authorization/filter derivation |
| Exposed action | Evaluate explicit decorator `access=` with resolved resource when caller is not None |
| Internal TX | Missing/None caller bypasses handler policy; absent model policy also passes CRUD |

For Matrix and agent tools, authenticate the caller, restrict targets and
handlers, and supply authorized LIST filters upstream. These calls bypass
NetworkAPI's interceptor: even a valid caller alone gets no row filtering.
Ordinary named handlers need their own checks.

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
