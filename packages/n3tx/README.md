# n3tx Meta-Package

Install `n3tx` when your app needs the full [package family](../../README.md#package-landscape).
It pulls in core, actors, UI, agents and files, with threads through agents.

## Installation

Python 3.10+ in a virtual environment:

```bash
python -m pip install n3tx
```

For an API/UI app, `python -m pip install n3tx-core n3tx-ui` is sufficient.
See the [tutorial](../../docs/GETTING_STARTED.md).

## Re-export Map

```text
pip install n3tx                      import n3tx_meta
  ├─ core, actors, files ──────────────→ re-exported
  ├─ agents ───────────────────────────→ skipped on ImportError
  │   └─ threads ──────────────────────→ import n3tx_threads directly
  └─ UI ───────────────────────────────→ import n3tx_ui directly
```

Use package-qualified imports to make required
capabilities available before model declaration:

```python
import n3tx_ui
from n3tx_core.app import create_app
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.authorize import ANYONE, OWNER
from n3tx_core.utils.decorators import expose_route
```

Import `n3tx_agents` before declaring `__agent__` models. For editable development
review [install-dev.sh](../../install-dev.sh). The root manifest and
[this package's dependencies](pyproject.toml) are separate.

## License

[MIT](../../LICENSE).
