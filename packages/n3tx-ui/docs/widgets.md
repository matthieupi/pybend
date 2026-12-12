# Field widgets

Choose a built-in widget in the Python field declaration. For example, to
format a nonnegative amount and edit it with a number input:

```python
from pydantic import Field

price: float = Field(
    ge=0,
    json_schema_extra={'ui': {'widget': 'currency', 'config': {'symbol': 'EUR'}}},
)
```

`ge=0` enforces the model constraint. `ui.config` changes presentation.

## Selection and API

Import `/widgets/index.js` to register built-ins and access `Widget`,
`registerWidget(name,instance)`, `hasWidget(name)` and `getWidgetForField(schema)`.
Registering a name replaces its previous instance.

`getWidgetForField` returns `{widget, config, name}` using the first match:

1. Registered `ui.widget` with `ui.config` (default `{}`).
2. `type: 'boolean'` selects `bool`.
3. `x-ref` selects `reference` with `{model: schema['x-ref']}`.
4. `{widget:null, config:{}, name:null}` lets Formidable render by type.

| Widget method | Return | Use |
|---|---|---|
| `display(value,config,schema)` | DOM Node | Detail/display |
| `edit(value,config,schema,onChange)` | Native control or element wrapping one | Editing |
| `list(value,config,schema)` | String, potentially HTML | Compact cells; escape untrusted text |
| `validate(value,config,schema)` | Error string or null | Client validation |
| `escape(text)`, `truncate(text,maxLen=80)`, `el(tag,attrs={},children=[])` | Utilities | Text escaping/DOM assembly |

```text
Native table display
  NTTRow.render() → NTTItem.row() → Formidable.formatDisplayValue()
                                      ├─ widget → list() → cell markup
                                      └─ fallback formatting by type

Reference value changes → NTTItem.update() declines the text patch
                        → render row again to mount live reference markup
```

## A serialization-safe custom widget

Save this as `static/widgets/code-widget.js`. Import `/widgets/code-widget.js`
in the shell before the first form renders:

```javascript
import { Widget, registerWidget } from '/widgets/index.js';

class CodeWidget extends Widget {
  display(value) {
    const node = document.createElement('code');
    node.textContent = String(value ?? '');
    return node;
  }
  edit(value) {
    const input = document.createElement('input');
    input.type = 'text';
    input.setAttribute('aria-label', 'Code');
    input.setAttribute('value', String(value ?? ''));
    return input;
  }
  list(value) {
    return this.escape(String(value ?? ''));
  }
}
registerWidget('code', new CodeWidget());
```

Select the registered name on the model field:

```python
from pydantic import Field

code: str = Field(default='', json_schema_extra={'ui': {'widget': 'code'}})
```

### Mounted controls

```text
widget.edit() → original control
  ├─ listeners and onChange → stay on original nodes
  └─ markup and attributes → Formidable serializes wrapper.outerHTML
       └─ insert HTML → new nodes → bind handlers → edits → readFormValue
```

| Task | Implementation |
|---|---|
| Preserve initial values | Set `value`, `checked` or `selected` attributes, or textarea text |
| Read edits | Formidable stamps `data-key` and `data-type` on the first input, textarea or select, falling back to the returned element. Keep its value readable by `readFormValue`. |
| Add interactions | Bind after insertion or register a custom element that binds on connection and cleans up on disconnect |
| Style the widget | Put selectors in the consuming shadow root; theme tokens inherit |

## Built-ins

| Name | Display/edit behavior |
|---|---|
| `url` | Link / URL input |
| `email` | Mail link / email input |
| `date`, `datetime` | Formatted date / date or datetime-local input |
| `markdown` | Markdown HTML / textarea; vendor/runtime behavior requires review for untrusted input |
| `console` | Console text/ANSI rendering / readonly textarea |
| `reference` | Link to the entity / `type="url"` input for the complete entity URL |
| `currency` | Formatted amount / number input; `ui.config.symbol` customizes symbol |
| `textarea` | Block text / textarea |
| `bool` | Read-only checkbox presentation / editable checkbox |
| `list` | `ntx-list-field` array component |

Insert text with `textContent` and escape compact output. Validate URL schemes
and review CSS, Markdown and SVG separately. See
[Formidable HTML limits](formidable.md#custom-form-path) and [shadow styles](styling.md#shadow-dom-styles).

## Verification

Mount the serialized HTML, edit with the keyboard and check the accessible
label, `readFormValue` result and compact output. The
[BoolWidget tests](../../../tests/frontend/tests/widgets/BoolWidget.test.js)
demonstrate attribute serialization checks; [ReferenceWidget tests](../../../tests/frontend/tests/widgets/ReferenceWidget.test.js)
cover link targets and full-URL editing. Source:
[registry](../src/n3tx_ui/static/widgets/registry.js),
[Widget](../src/n3tx_ui/static/widgets/Widget.js),
[built-in registration](../src/n3tx_ui/static/widgets/index.js).
