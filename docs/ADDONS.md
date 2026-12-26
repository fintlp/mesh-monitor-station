# Pages of your own

An add-on brings a page of its own to the display. It is not part of a release, and only root can install one. Several can stand side by side, each with its own tab.

| Add-on | What it shows |
| --- | --- |
| [Radio](../addons/radio/README.md) | the receivers of an amateur radio, in trial |
| [Satellites](../addons/satellites/README.md) | when amateur radio satellites pass over, in trial |

## What it consists of

Each add-on has a folder: `/etc/mesh-station/addons/NAME`. The name has at most 20 small letters, digits and hyphens, and begins with a letter.

| File | What it is |
| --- | --- |
| `addon.js` | the page |
| `addon.json` | what the page shows, up to you. Usually a link to a file in memory that your own program writes |
| `ask` | only if the page has something to tap: a link to a folder in memory that belongs to your program |

`addon.js` hands the page to the display:

```js
"use strict";
statusPanelAddon({
  label: "Example",
  render: (store, { el, head }) => [
    head("Example", null),
    el("p", "text", store.data ? store.data.text : "One moment."),
  ],
});
```

- `store` is `{ ageS, data }`: the content of `addon.json`, and how many seconds ago it was written. The display reads it every two seconds.
- `render` gives back a list of elements. The helpers are `el`, `head`, `row` and `value`, as in `station/panel.js`, and the addresses `data` and `ask` of this add-on, for a page that reads faster or has something to tap.
- `isActive(store)` is optional. While it says true, the display stays on this page, for example while a program is doing something that must not be interrupted.

To hand your program a wish, send a JSON object of at most 4 KB to `ask`:

```js
fetch(ask, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ do: "next" }) });
```

It arrives as the file `ask.json` in the folder behind the link. The station does not look at it, so your program has to check it.

## Rules

- **Only what root has installed.** A page can do on the display whatever the display itself can do. Install only what you trust.
- **Text from others** goes in with `textContent`, never as HTML.
- A page follows the [design rules](DESIGN.md), and a mistake in it does not take the other pages with it.
- At most three pages have room, in the order of their names.
- A new add-on appears within ten seconds, and a removed one goes as fast. After you have changed an `addon.js`, restart the display: `sudo systemctl restart mesh-station-kiosk.service`.
- The folder `/etc/mesh-station/addon`, for one page without a name, works as before.
