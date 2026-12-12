# Getting Started with N3TX

Build an issue tracker, sign in as Alice and resolve a private issue. Then use
a second account to check that labels are public but Alice's issues stay private.
The app uses SQLite, generated HTTP routes and native browser components.

**Use trusted local test content.** Formidable interpolates some names/titles into
HTML. The example's name alphabet limits those inputs but does not sanitize other
fields or schema text. Keep the demo private:
[HTML safety limits](../packages/n3tx-ui/docs/formidable.md#custom-form-path).

## Prerequisites

Start in a new directory with Python 3.10+ and disposable storage. Create the
asset directory now so it is present when the server starts.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install n3tx-core n3tx-ui
mkdir static
```

For an [editable install](../README.md#installation), run the replacement pip
command from the N3TX root, then return to the app directory. Keep the virtual
environment active.

## Configuration

Set these before importing N3TX:

```bash
export N3TX_DEBUG=false
export N3TX_API_URL=http://localhost:5000
export N3TX_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
```

Reuse this shell for restarts. Generating a new secret invalidates existing
tokens; keep it outside Git. Set DEBUG before import because
[DEBUG registration grants admin](AUTHORIZATION.md#authentication-jwt).

## Your First API

Save this as `main.py`. Importing `n3tx_ui` first enables the models' UI
settings. `OWNER` protects both the issue list and individual rows.

```text
Alice (User 1) ── owns ──→ Issue 1 ── labels ──→ Label 1 ("bug")
                              │                    ↑ public, reusable
                              └─ related → URL     │
Bob   (User 2) ── owns ──→ Issue 2 ── labels ──────┘
```

<!-- tutorial: main.py -->
```python
import n3tx_ui
from pathlib import Path
from typing import Literal
from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError
from n3tx_core import config
from n3tx_core.app import create_app
from n3tx_core.authorize import ANYONE, AUTHENTICATED, NEVER, OWNER, ROLE
from n3tx_core.models.base_user import BaseUser
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.models.ref import Ref
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError


class User(BaseUser):
    __tablename__ = 'users'
    __abstract__ = False
    __access__ = {'*': NEVER, 'read': OWNER, 'list': OWNER}


class Label(ProtoModel):
    __tablename__ = 'labels'
    __storable__ = True
    __access__ = {
        '*': NEVER, 'read': ANYONE, 'list': ANYONE,
        'create': AUTHENTICATED, 'update': ROLE('admin'), 'delete': ROLE('admin'),
    }
    __ui__ = {'field_order': ['name']}
    name: str = Field(min_length=1, max_length=40, pattern=r'^[A-Za-z0-9 _-]+$')


class Issue(ProtoModel):
    __tablename__ = 'issues'
    __storable__ = True
    __owner_field__ = 'user_owner'
    __protected_fields__ = {'user_owner'}
    __access__ = {
        '*': NEVER, 'create': AUTHENTICATED,
        'read': OWNER, 'list': OWNER, 'update': OWNER, 'delete': OWNER,
    }
    __ui__ = {
        'field_order': ['name', 'status', 'resolution', 'labels', 'related'],
        'renderer': {'list': 'ntx-list', 'item': 'ntx-item'},
    }
    name: str = Field(min_length=1, max_length=200, pattern=r'^[A-Za-z0-9 _-]+$')
    status: Literal['open', 'closed'] = 'open'
    resolution: str = Field(default='', max_length=2000,
                            json_schema_extra={'ui': {'widget': 'textarea'}})
    user_owner: int = 0
    labels: list[Label] = Field(default_factory=list)
    related: list[Ref[Label]] = Field(default_factory=list)

    @model_validator(mode='after')
    def valid_resolution(self):
        if self.status == 'closed' and not self.resolution.strip():
            raise PydanticCustomError('resolution_required', 'Closed issues require a resolution')
        return self

    @expose_route('/resolve', methods=['POST'], access=OWNER)
    def resolve(self, resolution: str, user: dict = None) -> dict:
        if self.status == 'closed':
            raise MethodError('Issue is already closed', status_code=409)
        if not resolution.strip() or len(resolution) > 2000:
            raise MethodError('Provide a resolution of 1–2000 characters', status_code=400)
        updated = self.update({'status': 'closed', 'resolution': resolution.strip()})
        return {'issue': updated.model_response(), 'resolved_by': user['user_id']}


app = create_app(
    models=[User, Label, Issue],
    storage='sqlite:///issues.db',
    static_dir=str(Path(__file__).parent / 'static'),
    jwt_secret=config.JWT_SECRET,
    debug=False,
    ssr='off',
    name='Issue tracker',
)
```

Keep `name` for the editable header on a new item. The model validator runs
even on ordinary edits, so an issue cannot close with a blank resolution.
`PydanticCustomError` keeps its HTTP error details JSON-safe. The User wildcard
blocks generic writes; inherited login and registration explicitly allow anyone.

### Run Your API

```bash
python -m uvicorn main:app --host 127.0.0.1 --port 5000
```

The server binds to loopback. Visit `/Issue` for schema and `/openapi.json` for
routes; `/docs` is disabled with DEBUG false.

## Test Your API

Open a second terminal in the same directory. Keep it open so later requests
can reuse `TOKEN`.

### Register and log in

```bash
curl -i http://localhost:5000/users/register \
  -H 'Content-Type: application/json' \
  -d '{"name":"Alice","email":"alice@example.com","password":"tutorial-only-password"}'

TOKEN=$(curl -fsS http://localhost:5000/users/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"alice@example.com","password":"tutorial-only-password"}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["token"])')
```

Both return 200 with `{token, user}` and role `user`. Wrong credentials return 401;
duplicate registration returns 409. Requests authenticate through `x-access-token`.

### Create a label and an issue

Create the label first. On a fresh database both IDs are 1. Otherwise replace
the label ID in `labels` and use the returned issue ID in later URLs.

```bash
curl -i http://localhost:5000/labels \
  -H "x-access-token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"bug"}'

curl -i http://localhost:5000/issues \
  -H "x-access-token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"Fix keyboard navigation","labels":[1],"related":["https://example.invalid/Label/42"]}'
```

Creation returns 201. The issue response has `$schema` ending in `/Issue`, `$id`
ending in `/Issue/1`, and the authenticated user's ID in `user_owner`.

| Field | SQLite representation | Response |
|---|---|---|
| `labels: list[Label]` | Ordered local ID array | Hydrated Label objects; GET responses enrich them with flat `/Label/{id}` identity |
| `related: list[Ref[Label]]` | URL array | URL strings; no remote fetch on ordinary reads |

Expect child `$schema` and `$id` on GET; writes may omit them. The `.invalid`
URL illustrates a [pointer](MODELS.md#references) that never needs to resolve here.

### List, read and update

```bash
curl -i 'http://localhost:5000/issues?limit=20&offset=0' -H "x-access-token: $TOKEN"
curl -i http://localhost:5000/Issue/1 -H "x-access-token: $TOKEN"
curl -i -X PUT http://localhost:5000/issues/1 \
  -H "x-access-token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"Fix keyboard focus order"}'
```

The paginated list is `{data: [...], meta: {total, limit, offset, has_more}}`.
Without `limit`, it is an array. A PUT is a patch: omitted fields remain unchanged;
supplied lists or dictionaries replace the entire field. `{"labels":[]}` clears
the association list, not the Label rows.

### Add custom logic

While the issue is still open, try `PUT /issues/1` with `{"status":"closed"}`.
Expect 422. Then call `resolve` to save both fields together:

```bash
curl -i http://localhost:5000/issues/1/resolve \
  -H "x-access-token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"resolution":"Tab order now follows the visible controls"}'
```

Check `issue.status` for `closed` and `resolved_by` for Alice's ID. The server
injects `user`; only `resolution` appears in the method inputs. A repeat call
returns 409. Concurrent calls can still race, and a valid PUT can also close an issue.

### Check denied and invalid requests

| Check | Expected in this app |
|---|---|
| Anonymous `GET /Issue` | 200, public schema |
| Anonymous `GET /issues` | 200 with `[]`, OWNER SQL filtering |
| Anonymous create with a valid body | 403 |
| Anonymous read of an existing issue | 403 |
| Another registered user's list | Does not include Alice's issue |
| Another user's read/update/resolve/delete of Alice's issue | 403 |
| PUT empty name | 422 |
| PUT `status=closed` without a resolution on an open issue | 422 |
| Action with missing resolution | 400 |
| Invalid token | 401 |

Check these through HTTP; direct Python CRUD skips route policy.

## Open the Native UI

Save `static/index.html` beside the app as shown below. Restart the server in
the original shell so bootstrap registers the new file. The server exposes app,
UI and core assets together. The shell waits for identity before mounting the list.

<!-- tutorial: static/index.html -->
```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Issue tracker — local demo</title>
  <link rel="stylesheet" href="/theme-base.css">
  <link rel="stylesheet" href="/light-theme.css">
</head>
<body>
  <p>Trusted-input local demo. <a href="/login.html">Log in</a></p>
  <main id="app">Loading identity…</main>
  <script type="module">
    import { permissions } from '/utils/Permissions.js';
    await permissions.init();
    // No protected elements exist or upgrade before identity is ready.
    await import('/core/NTT.js');
    await import('/components/ntx-item.js');
    await import('/components/ntx-list.js');
    await import('/components/ntx-router.js');
    document.getElementById('app').innerHTML = `
      <ntx-router name="main">
        <ntx-list model="Issue" allow-create></ntx-list>
      </ntx-router>`;
  </script>
</body>
</html>
```

Log in as Alice at `http://localhost:5000/login.html`, then open
`http://localhost:5000/index.html`. Create a **new** issue, edit and save its
name, and resolve it with a nonempty explanation. Reload to check persistence.
In a separate browser session, sign in as another registered user. Alice's
issues should disappear from the list and direct reads should return 403.

Use `index.html` for editing. Generated `/Issue/@`, `/Issue/1/@`, `/Label/@`
shells do not initialize Permissions, and collection shells lack `allow-create`.
A stored token alone does not initialize the new page's permission singleton.
The public shell's data requests still enforce API policy.
Extensions: [frontend architecture](frontend/ARCHITECTURE.md).

## Persistence and Cleanup

Restart with the same directory and secret; confirm persisted name/resolution
with GET. Delete the issue:

```bash
curl -i -X DELETE http://localhost:5000/issues/1 -H "x-access-token: $TOKEN"
```

Deletion returns 200 and `{"message":"Deleted successfully"}`; the next read is
404. Labels remain. To reset, stop the server and remove only the disposable
database/sidecars, or start in a new directory.

## Next Steps

| Capability | Native path |
|---|---|
| Actor routing | [Actors](ACTORS.md), then [bootstrap](../packages/n3tx-core/docs/app-bootstrap.md); use ActorModel and verify the selected transport |
| File uploads | [File guide](../packages/n3tx-files/docs/file.md); metadata and bytes have separate storage |
| Agent execution | [Agents](AGENTS.md); use explicit tool scope and provider-free tests first |
| Streaming actions | [Custom endpoints](API_CUSTOM_ENDPOINTS.md#streaming-endpoints); terminal/error behavior is transport-specific |
| Deployment | [Operations](OPERATIONS.md); address list policies, CORS, backups and migrations before exposure |

The [documentation verifier](../.project/documentation-overhaul/verify_tutorial.py)
extracts the marked `main.py` block for isolated HTTP checks. Exercise the HTML
shell separately in a browser.
