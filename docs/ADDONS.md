# Pages of your own

An add-on brings a page of its own to the display. It is not part of a release, and only root can install one. Several can stand side by side, each with its own key: at the bottom, or in the line at the top for one that [receives something itself](#what-it-consists-of).

| Add-on | What it shows |
| --- | --- |
| [Radio](../addons/radio/README.md) | the receivers of an amateur radio. It comes with the station: **Mesh setup**, **Add** |
| [Pager](../addons/sdr/README.md) | the pages of the radio amateurs' network DAPNET, with an RTL-SDR stick, in beta |
| [Satellites](../addons/satellites/README.md) | when amateur radio satellites pass over |

## What it consists of

Each add-on has a folder: `/etc/mesh-station/addons/NAME`. The name has at most 20 small letters, digits and hyphens, and begins with a letter.

| File | What it is |
| --- | --- |
| `addon.js` | the page |
| `addon.json` | what the page shows, up to you. Usually a link to a file in memory that your own program writes |
| `pictures` | only if the page shows pictures: a link to a folder with files that have a number of at most six digits as their name, each at most 1 MB |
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
- `render` gives back a list of elements. The helpers are `el`, `head`, `row` and `value`, as in `station/panel.js`, `steady(change)`, which keeps the focus of a keyboard while `change` puts new keys on the page (if your page draws by itself, wait while a finger is down, or its tap gets lost), and the addresses `data` and `ask` of this add-on, for a page that reads faster or has something to tap.
- `isActive(store)` is optional. While it says true, the display stays on this page, for example while a program is doing something that must not be interrupted.

- `fault(store)` is optional, for an add-on that hears something itself, like a radio. The light at the top then counts it like a mesh: `""` while all is well, else what is wrong in two or three words, for example `not connected`.
- `warning(store)` is optional and goes with `fault`: what needs somebody soon although all still works, for example `battery 27 %`, else `""`. The light at the top turns orange and says it, when nothing is broken.
- `label` is the name of the page, at most 16 signs. It can also be a function of `(store, helpers)`, if the name comes from your data.
- A list with the class `list` gets keys for up and down beside it as soon as it is longer than its place. With `node.dataset.count = ""`, they also tell which of how many lines are in sight.
- `source` is optional: one word for the kind, for example `"radio"`. The add-on then hears something itself, so it stands in the line at the top beside the meshes and has no key at the bottom. If it is the only source, its page is the first page. These go with it, all optional, and each gets `(store, helpers)`:

| Name | What it gives back |
| --- | --- |
| `card` | a list of elements for its card on the overview, at most four rows |
| `small` | the same for a small card, when the station has four sources or more: at most three lines of 31 pixels. Without it, the card shows what fits of `card` |
| `messages` | the page Messages while this add-on is chosen, as a list of elements. Without it, that page stays with the meshes |
| `news` | how many of its messages are new |
| `reset` | nothing. It goes back to its first page, because somebody has tapped Home or another source, or nobody has touched the display for two minutes |

- `layers(store)` is optional. It puts marks on the page Map, each layer with a key that switches it on and off:

```js
layers: ({ data }) => (data ? [{
  id: "huts", label: "Huts", word: "hut", shape: "square", on: false,
  marks: [{ id: 1, name: "North hut", east: 3.2, north: -1.4, note: "open", lines: [["State", "open"]], keys: [{ label: "Call", tap: () => {} }] }],
}] : []),
```

`east` and `north` are km from the node of the first mesh, the house on the map. Without any mesh on the map, the station itself is in the middle. Give no coordinates, and round to 0.1 km. The marks appear only when this place is known, and only while the owner has the map switched on. `shape` is `triangle` or `square`. Squares are always hollow and never join a group of stations. `ageS` in seconds makes a mark follow the choice of 1 h, 24 h or 7 d, and `blurKm` says how far off the place can be. At most two layers of an add-on and 500 marks of a layer are shown.

A picture comes from `/addons/NAME/pictures/1` as plain bytes, whatever is in the file, and the page draws it on a canvas. The display opens no picture files from an address. Other names, folders and links in that folder are not served.

To hand your program a wish, send a JSON object of at most 4 KB to `ask`:

```js
fetch(ask, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ do: "next" }) });
```

It arrives as the file `ask.json` in the folder behind the link. The station does not look at it, so your program has to check it.

## Rules

- **Only what root has installed.** A page can do on the display whatever the display itself can do. Install only what you trust.
- **Text from others** goes in with `textContent`, never as HTML.
- A page follows the [design rules](DESIGN.md), and a mistake in it does not take the other pages with it.
- At most six add-ons with a folder of their own are shown, in the order of their names. At the bottom, three of them have room. Those with `source` stand at the top and do not count there.
- A new add-on appears within ten seconds, and a removed one goes as fast. After you have changed an `addon.js`, restart the display: `sudo systemctl restart mesh-station-kiosk.service`.
- The folder `/etc/mesh-station/addon`, for one page without a name, works as before.
