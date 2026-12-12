# n3tx-core

Build a FastAPI service from Python models with SQLite, access rules and
generated schemas. Core also includes the non-visual JavaScript runtime and
works without other N3TX packages.

## Installation

In a Python 3.10+ virtual environment:

```bash
python -m pip install n3tx-core
```

For development, run `python -m pip install -e 'packages/n3tx-core[dev]'` from
the repository root. Install `n3tx-ui` separately for native visual components.

## Quick Start

Save this catalog as `main.py` in a new directory. The API allows public reads
and lists. The wildcard denies writes.

```python
from n3tx_core.app import create_app
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.authorize import ANYONE, NEVER

class Entry(ProtoModel):
    __storable__ = True
    __tablename__ = 'entries'
    __access__ = {'*': NEVER, 'read': ANYONE, 'list': ANYONE}
    name: str

app = create_app(models=[Entry], storage='sqlite:///catalog.db', debug=False)
```

Start on loopback with a disposable database and a fresh signing key:

```sh
export N3TX_DEBUG=false N3TX_API_URL=http://localhost:5000
export N3TX_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python -m uvicorn main:app --host 127.0.0.1 --port 5000
```

Registration creates `catalog.db`. In another terminal, try
`curl http://localhost:5000/Entry` and `curl http://localhost:5000/entries`.

```text
Fresh catalog, no token
  ├─ GET /Entry → schema (look for properties.name)
  ├─ GET /entries → list: ANYONE → 200 []
  └─ POST /entries {"name":"Pen"} → create falls back to *: NEVER → 403
```

For writes, users, relationships and UI, follow the
[issue tracker tutorial](../../docs/GETTING_STARTED.md).

## API Reference

[Python imports](../../docs/API_REFERENCE.md) · [Model signatures](../../docs/MODELS.md) ·
[HTTP routes](../../docs/API_INDEX.md) · [Enforcement boundaries](../../docs/AUTHORIZATION.md)

## Deep Dives

| Guide | Scope |
|---|---|
| [App bootstrap](docs/app-bootstrap.md) | Factory, builder, raw setup and static assets |
| [Storage](docs/storage.md) | Updates, hydration, JSON, population and migrations |
| [Schema pipeline](docs/schema-pipeline.md) | Stages, cache and package extensions |
| [Authorization](docs/authorization.md) | Rules, context and resolver API |
| [Operations](../../docs/OPERATIONS.md) | Deployment defaults and known limits |
