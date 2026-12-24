# Custom Endpoints

Use `@expose_route` for an operation such as resolving an issue. For a field
edit, send a [partial PUT](API_CRUD_ENDPOINTS.md#update-resource).

## Overview

```python
from n3tx_core.authorize import OWNER
from n3tx_core.utils.decorators import expose_route

# Inside a storable model with an owner:
@expose_route('/preview', access=OWNER)
def preview(self, lines: int | list[int], title: str | None = None) -> dict:
    return {'lines': lines, 'title': title}
```

`expose_route(route, methods=['POST'], access=None, stream=False, events=None)`
publishes the method in the schema and generates HTTP routes. `access=None`
uses the model policy for the Python method name. Plan for retries and concurrent
calls when the method writes data: the decorator supplies neither a transaction
nor duplicate suppression.

## Endpoint URL Patterns

| Declaration | Schema scope | requires_instance | Suffix |
|---|---|---:|---|
| `def resolve(self, ...)` | instancemethod | true | `/{id}{route}` |
| `@classmethod def action(cls, ...)` | classmethod | false | `{route}` |
| `@staticmethod def action(...)` | staticmethod | false | `{route}` |
| Service function without self/cls | actormethod | false | `{route}` |

Append the suffix to either prefix (`/issues` or `/Issue`). Use the literal
`route` from the schema: `/Issue/1/resolve` invokes the action; `/Issue/1/@resolve`
opens its view where available.

Put `@classmethod` or `@staticmethod` above `@expose_route`. Only an instance
action loads a row (404 if missing) for owner or attribute checks. Authorize
additional resources in the method body.

## Automatic User Injection

Declare `user` to receive the authenticated caller. The direct handler ignores
body-supplied `user` and omits it from the published inputs.

| Annotation | Injected value |
|---|---|
| Concrete StorableMixin subclass, e.g. `User` | `User.get(user_id)` |
| `dict` or unrecognized annotation | JWT identity dictionary |
| No authenticated identity | No argument; use a `None` default |

Use `user: User = None` for an optional model lookup. `user: User | None = None`
receives the identity dictionary instead. A missing lookup leaves the argument
unset. Check [caller propagation](AUTHORIZATION.md#architecture) separately for actors and tools.

## Request Format

POST a JSON object keyed by argument name. After authorization the direct handler
parses declared arguments only. With no required arguments, send `{}` or omit
the body. Parameterized GET actions also read a body, which browser Fetch forbids.

### Current direct-parser limits

```text
After access approval, for each declared body argument:
  ├─ omitted
  │   ├─ Python default → leave unset for the call
  │   └─ no default → 400
  ├─ explicit null → 400 (even with a default)
  └─ other value → materialize → convert by annotation
                                 └─ union or typed list → strict adapter
```

| POST to the example's `/preview` route | Result |
|---|---|
| `{"lines":[1,3]}` | 200, `{"lines":[1,3],"title":null}`; Python supplies the omitted default |
| `{"lines":2,"title":"Draft"}` | 200, same object |
| `{}` | 400, missing `lines` |
| `{"lines":2,"title":null}` | 400, explicit null is treated as missing even for a nullable annotation |
| `{"lines":["1"]}` | 422, strict union/list validation rejects a numeric string |

After [materialization](#type-driven-file-materialization), concrete Pydantic
models validate object input. Unions and typed lists use a strict Pydantic
adapter. Other annotations are called with the raw value (`str` if unannotated).
Send real JSON booleans: `bool("false")` is true. Conversion errors usually return 422.

## Response Format

FastAPI validates the result against the declared response model when configured.
To retain entity identities, return a dictionary such as
`{'issue': updated.model_response()}` with a compatible return annotation.
Global DEBUG wraps synchronous results as `{data, _debug}`.

### Explicit interaction storage

```text
Direct instance action → load target → authorize → parse and inject caller
  ├─ ordinary method → call Python → result or SSE
  └─ method in __thread_roots__
      └─ invoke_threaded(instance, method, parsed_args, user=identity)
          ├─ TX success → return response.data
          └─ TX error → raise MethodError
```

The threaded bridge requires a Matrix root and participating actor/capture
capability.

Canonical TTX capture and Notes: [history guide](../packages/n3tx-agents/docs/ttx-history.md).
Business effects and evidence are not one atomic write; capture supplies no replay.

## Error Handling

Use `MethodError(message, status_code=400)` for domain rejection. Ordinary
ValueError from a method body is not universally translated to 400.
[HTTP statuses](API_OVERVIEW.md#error-handling).

## Discovering Custom Endpoints

Read `methods` from `GET /Issue`. Each Python method name maps to `route`,
`methods`, `scope`, `requires_instance`, `parameters`, `required` and `returns`.
Explicit access and stream/event declarations add metadata. `events=` describes
event schemas without validating each yield.

For `preview`, `required` is `["lines"]`. Both parameters use `anyOf`; `title`
has string and null branches. **Use `required` to decide what to omit.** The
schema describes the annotation, while the direct parser rejects top-level null
arguments before validation.

## Type-Driven File Materialization

Import `n3tx_files` to materialize exact `File` arguments from a canonical
local URL or a record carrying `$id`. The materializer ignores supplied
metadata, reloads the stored file and checks its parent's read rule. Ordinary
strings stay strings. See the [file contract](../packages/n3tx-files/docs/file.md).

## Streaming Endpoints

For SSE, expose an async generator. This example reports five steps:

```python
import asyncio
from n3tx_core.authorize import OWNER
from n3tx_core.utils.decorators import expose_route
# Inside the model:
@expose_route('/progress', stream=True, access=OWNER)
async def progress(self):
    for index in range(5):
        await asyncio.sleep(0)
        yield {'name': 'progress', 'data': {'completed': index + 1}}
```

Direct SSE sends each dictionary as the data of `event: chunk` and wraps other
values in `{"chunk": value}`. Here `progress` is inside that data. Expect
`event: done` with `{}` on normal completion. The server adds padding and
anti-buffering headers.

Generator bodies execute after headers may be sent. Iteration exceptions can
disconnect without a synthesized error event or `done`; clients must detect
incomplete streams. Actor streams use their own
[TX/error protocol](../packages/n3tx-actors/docs/network-adapters.md).
Native HTTP stream clients return a cancellation handle; `<ntx-stream>` manages
its lifecycle. Cancellation does not roll back completed effects.

## Troubleshooting

For a 404, check the prefix, instance ID and literal route. For a 403, check
explicit method access first, then the model rule. Reproduce with DEBUG false.

## Changelog

- 2026-12-13: Clarify File argument identity and parent authorization.
