# Themes and component styling

Change the page palette with `--ntx-*` variables. They inherit through shadow
roots. Put selectors for a component's internal layout in its own stylesheet.

## Page setup

Follow the [shell's head example](../../../docs/frontend/ARCHITECTURE.md#1-bootstrap-through-the-native-app):
load `theme-base.css` for structure, then `dark-theme.css` and `light-theme.css`
for tokens. Set `window.NTX_THEME_CONFIG` before importing `/utils/theme.js`.
The module applies the selected theme on import and exports these functions:

| Runtime function | Behavior |
|---|---|
| `getTheme()` | Stored `ntx-theme`, otherwise first configured theme (default dark) |
| `getConfiguredThemes()` | Trimmed, deduplicated configured names; defaults dark/light |
| `getNextTheme(currentTheme=getTheme())` | Next configured name; unknown names fall back to first |
| `setTheme(theme)` | Returns normalized name, stores it, sets `html.dataset.theme`, emits document `theme-change` with `{theme}` |
| `toggleTheme()` | Selects/returns next configured theme |

A saved theme takes precedence even on pages missing its CSS. Load matching
palettes on login, app and standalone pages.

## Controls are explicit

Import `/components/ntx-topbar.js` and `/components/ntx-theme-button.js`:

```html
<ntx-topbar brand="Issues">
  <ntx-theme-button slot="user-menu"></ntx-theme-button>
</ntx-topbar>
```

The topbar shows `user-menu` after login. For the sidebar use `slot="footer"`.
Buttons stay in sync through `theme-change`.

## Custom theme

To add Ocean, create `static/ocean-theme.css`:

```css
html[data-theme="ocean"] {
  color-scheme: dark;
  --ntx-color-accent: #70d6ff;
  --ntx-color-accent-strong: #38bdf8;
  --ntx-color-accent-text: #bae6fd;
  --ntx-card-bg: #102334;
}
```

Link `/ocean-theme.css` after the framework styles and set
`window.NTX_THEME_CONFIG = {themes: ['dark', 'light', 'ocean']}`.
Other tokens retain the dark root defaults. Full palettes:
[dark](../src/n3tx_ui/static/dark-theme.css), [light](../src/n3tx_ui/static/light-theme.css).

| Token family | Examples |
|---|---|
| Typography | `--ntx-font-body`, `--ntx-font-display`, `--ntx-font-mono` |
| Geometry | `--ntx-space-4`, `--ntx-radius-md`, `--ntx-layout-sidebar-width` |
| Colors | `--ntx-color-text`, `--ntx-color-text-muted`, `--ntx-color-surface-1` |
| Components | `--ntx-card-bg`, `--ntx-input-bg`, `--ntx-button-primary-bg` |
| Status | `--ntx-status-error-fg/bg/border`, corresponding success/warning/accent tokens |
| Motion/shadow | `--ntx-duration-fast`, `--ntx-ease`, `--ntx-shadow-md` |
| Native icon | `--icon-stroke-width` |

`ntx-icon` inherits `--icon-stroke-width`, falling back to registry `strokeWidth`
or 2. Explicit path widths win. In a button with an accessible name, use
`<ntx-icon value="search" decorative></ntx-icon>`.

## Shadow DOM styles

```text
html[data-theme="ocean"] sets --ntx-color-accent
  └─ <issue-card> inherits the token
       │  Page selectors stop at the shadow boundary.
       └─ #shadow-root
            ├─ adopted issue-card.css → can target .issue-title
            └─ .issue-title → can use var(--ntx-color-accent)
```

Add this getter inside the [IssueCard subclass](components.md#custom-item-renderer)
to keep inherited CSS and load a sibling stylesheet:

```javascript
get styles() {
  const parent = super.styles;
  return [
    ...(Array.isArray(parent) ? parent : parent ? [parent] : []),
    new URL('./issue-card.css', import.meta.url).href,
  ];
}
```

```css
/* static/components/issue-card.css */
:host { display: block; }
.issue-title {
  color: var(--ntx-color-text-strong);
  font-family: var(--ntx-font-display);
  margin-block: 0 var(--ntx-space-4);
}
```

`styles` accepts a URL, URL array or `null`. Component fetches and adopts
shared constructable stylesheets. They remain attached when markup changes.

## Verification

Use [unit tests](../../../tests/frontend/README.md) for persistence and cycling.
In a browser check computed colors, contrast, focus and overflow at narrow
and forced display sizes in each theme.

Sources: [theme runtime](../../n3tx-core/src/n3tx_core/static/utils/theme.js),
[base CSS](../src/n3tx_ui/static/theme-base.css),
[theme button](../src/n3tx_ui/static/components/ntx-theme-button.js).
