# ViewableMixin and model UI hints

Import `n3tx_ui` **before declaring the model**. Set `__viewable__ = True` or
provide a nonempty `__ui__` to add HTML routes. The mixin is injected at
class definition time.

## Declaration

Register this `Issue` in `create_app(models=[...])`. Its policy allows public
reads and authenticated writes. See the [tutorial](../../../docs/GETTING_STARTED.md)
for login setup.

```python
import n3tx_ui
from pydantic import Field
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.authorize import ANYONE, AUTHENTICATED

class Issue(ProtoModel):
    __tablename__ = 'issues'
    __storable__ = True
    __access__ = {'read': ANYONE, 'create': AUTHENTICATED,
                  'update': AUTHENTICATED, 'delete': AUTHENTICATED}
    __ui__ = {
        'field_order': ['name', 'description'],
        'renderer': {'item': 'ntx-item', 'list': 'ntx-list'},
    }
    name: str = Field(min_length=1)
    description: str = Field(default='', json_schema_extra={'ui': {'widget': 'textarea'}})
```

## UI hints and consumers

After core `ui`, the `viewable` schema stage copies `__ui__` into `ui` and
related `$defs`. It maps `__ui__['methods'][name]` to `methods[name].ui`.

| Hint | Consumer/effect |
|---|---|
| `field_order`, `groups` | Formidable ordering and fieldsets |
| `renderer.item`, `renderer.detail` | Default entity tag selection |
| `renderer.page`, `renderer.list`, named keys | Collection/default/named route views |
| `icon` | Shared icon token resolver |
| `description`, `create_label` | Default collection header copy |
| `populate.depth` | List/entity read depth hint |
| `methods[name].layout` | `fieldset`, `inline`, `button` method presentation |
| `methods[name].attach_to` | Place the action after the named field |
| `methods[name].icon`, `count_field`, `button_label`, `placeholder`, `widget` | Method control presentation |

Use field `json_schema_extra` for [widget selection](widgets.md) (`ui.widget`,
`ui.config`), `ui.display`, `ui.placeholder` and [form access hints](formidable.md#layout-and-method-parameters).
Enforce access through backend policies.

## HTML view routes

| GET route | Mount |
|---|---|
| `/Issue/@` | Default collection: `renderer.page -> renderer.list -> ntx-list` |
| `/Issue/@table` | `renderer.table`, otherwise `ntx-table` |
| `/Issue/1/@` | Default member: `renderer.detail -> renderer.item -> ntx-item` |
| `/Issue/1/@detail` | Declared detail/item fallback |
| `/Issue/1/@chat` | Declared chat tag, otherwise `ntx-chat` (requires agents assets) |

Named views resolve `renderer[view]` then known fallbacks (collection list/table;
member item/detail/chat); unknown names return 400. Tokens match
`[A-Za-z0-9][A-Za-z0-9_-]*`, tags `[a-z][a-z0-9]*(-[a-z0-9]+)+`.

```text
Where does the renderer get selected?
  #Issue/1/@  → browser Router in the existing app shell
  /Issue/1/@  → server resolves member tag → new HTML shell
                                              │
                                     browser mounts the tag
                                              ↓
                         GET /Issue/1 on cache miss → check record access
```

These routes sit outside OpenAPI. Each returns a minimal shell that imports
`/core/NTT.js`, the base renderer and `/components/{resolved-tag}.js`. Ship
that module with its dependencies. Record lookup and authorization happen on
the subsequent data request. To reuse app navigation, themes and permission
initialization, link to [the hash route](../../../docs/frontend/COMPONENTS.md#routing)
`#Issue/@`.

## Reference

```text
get_static_dir() -> Path
ViewableMixin.register_view_routes(router, *, tag: str) -> None
resolve_collection_view_tag(model_class: type, view: str | None = None) -> str
resolve_member_view_tag(model_class: type, view: str | None = None) -> str
```

[Registration source](../src/n3tx_ui/__init__.py) ·
[Mixin, schema stage and route helpers](../src/n3tx_ui/mixin.py) ·
[Application bootstrap](../../n3tx-core/docs/app-bootstrap.md).
