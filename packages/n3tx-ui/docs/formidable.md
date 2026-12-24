# Formidable

Use `NTTItem` or `NTTMethod` for a bound editor. To build a custom one,
generate HTML from the runtime schema, read mounted controls on submit,
validate the merged values and send the patch.

## API

Import `{ Formidable }` from `/generators/form.js`. Pass an NTT entity or
`{schema, value, ref?, name?}` as `ntt`. Use `'edit'` for editable controls.

| Function | Result/purpose |
|---|---|
| `normalizeSchema(schema)` | Common properties shape for entity/method schemas |
| `getForm(ntt, mode='display', attachedMethods={})` | Header plus fields, HTML string |
| `getFields(ntt, mode='display', attachedMethods={})` | Fields only; preferred for method forms |
| `getInput(ntt, key, mode='display')` | One field |
| `getListInput(ntt, key, mode='display')` | Array through list widget / `ntx-list-field` |
| `renderGroupedFields(ntt, fields, groups, mode, attachedMethods={})` | Fieldsets and attached actions |
| `formatDisplayValue(def,key,value)` | Compact display representation; may contain markup |
| `readFormValue(root,ntt)` | Object of mounted field values; expands dotted paths and decodes list fields |
| `validateForm(ntt)` | Array of `{field,message}` errors |
| `validationAttrs(def,isRequired=false)` | HTML validation attribute string |
| `clearFieldErrors(root)` / `showFieldErrors(root,errors)` | Clear inline feedback or replace it with the supplied errors |
| `clearCache()` | Invalidate role-dependent layout cache |

## Custom form path

**Use trusted inputs for this example.** Formidable interpolates schema and
record values into HTML. Review sanitization before accepting untrusted data;
use [text nodes](components.md#full-dom-control) for plain display.

```text
schema + entity.value → getForm(..., 'edit') → HTML → mounted controls
                                                           │ submit
entity.value ──┐                     patch ← readFormValue(form, context)
               └─ merge for validation ─┘
                         │
                  validateForm()
                    ├─ errors → showFieldErrors → edit again
                    └─ valid  → send patch only → server policy + validation
```

After [permission initialization](../../../docs/frontend/ARCHITECTURE.md#1-bootstrap-through-the-native-app),
pass a container and a loaded entity to `mountEditor`:

```javascript
import { Formidable } from '/generators/form.js';
import { permissions } from '/utils/Permissions.js';

export function mountEditor(host, entity) {
  const context = {schema: entity.schema, value: entity.value, ref: entity.href};
  if (!permissions.canAction(context.schema.access, 'update', context.value)) {
    host.textContent = 'Editing is unavailable.';
    return;
  }
  const form = document.createElement('form');
  form.innerHTML = Formidable.getForm(context, 'edit');
  const save = document.createElement('button');
  save.type = 'submit';
  save.textContent = 'Save';
  form.append(save);
  form.addEventListener('submit', event => {
    event.preventDefault();
    const patch = Formidable.readFormValue(form, context);
    const errors = Formidable.validateForm({
      schema: context.schema, value: {...context.value, ...patch},
    });
    Formidable.showFieldErrors(form, errors);
    if (!errors.length) entity.call('UPDATE', patch);
  });
  host.replaceChildren(form);
}
```

`readFormValue` includes every rendered control, including unchanged values.
Confirm save status from the [reply](../../../docs/frontend/MESSAGE_PROTOCOL.md#writes-and-responses).
Preserve labels, keyboard access and same-tree ARIA references. Bind
[widget interactions](widgets.md) after insertion.

## Layout and method parameters

| Input | Behavior |
|---|---|
| `ui.field_order`, `ui.groups` | Ordered known fields / grouped fieldsets; remaining fields append |
| Entity header | The body skips `name`, `title`, `id`, `description`. Review header visibility separately: body filtering applies only to fields. |
| Body visibility | `ui.display` and view permissions filter fields. Edit mode skips `ui.protected` fields and renders other non-editable inputs as display. |
| Method `parameters` | All parameter names are eligible. `$ref` expands required fields to dotted keys, or all fields if none are required. |
| Nullable `anyOf` | Exactly one non-null alternative supported; multi-type union throws |
| Layout cache | Keyed by name/title, form kind, mode, role; call `clearCache()` when schema/auth changes |

To render the tutorial's `resolve` parameters, include `$defs` for reference expansion:

```javascript
// modelClass is an already-loaded NTT DynamicClass.
const method = modelClass.schema.methods.resolve;
const html = Formidable.getFields({
  schema: {...method, __name__: `${modelClass.name}.resolve`, $defs: modelClass.schema.$defs},
  value: {},
}, 'edit');
```

## Validation boundaries

`validateForm` checks required values, empty required arrays, string lengths
and patterns, inclusive and exclusive numeric bounds and registered widget
rules. It skips hidden, protected and `readOnly` fields and leaves object and
full collection validation to the server. Enforce policy and validate every
write there.

## Arrays and references

`getListInput()` delegates to `ntx-list-field`. The default visible count is 8;
`visible-count`, `ui.visible_count` or `ui.visibleCount` can override it. `all`/`none`
disable collapsing. Scalar edits emit composed, bubbling `field-change` events.

**Remove can delete the referenced row.** Use a domain action to unlink only.

```text
Editing references on a cached parent
  ├─ picker creates a row → separate write ──────────┐
  ├─ Remove → change membership + DELETE at ref URL ─┤
  └─ Cancel parent edit                              └→ no rollback
```

These effects can occur before parent save. A [parent patch](../../../docs/API_CRUD_ENDPOINTS.md#update-resource)
replaces each supplied collection in full.

## Sources and verification

[Formidable source](../src/n3tx_ui/static/generators/form.js),
[list-field source](../src/n3tx_ui/static/components/ntx-list-field.js),
[generator tests](../../../tests/frontend/tests/generators/),
[form/entity integration](../../../tests/frontend/tests/integration/form-entity-binding.test.js).
