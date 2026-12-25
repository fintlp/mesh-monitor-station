/* The page APRS: which stations the radio hears. It only shows. aprs.py reads the radio and cleans every text. */
"use strict";
{
  const OLD_S = 60;
  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);

  const ago = (seconds) => (seconds < 90 ? "now" : seconds < 3600 ? `${Math.round(seconds / 60)} min` : `${Math.round(seconds / 3600)} h`);

  const measured = ({ warmth, humidity, pressure }) =>
    [[warmth, "°C"], [humidity, "%"], [pressure, "hPa"]].filter(([value]) => isNumber(value)).map(([value, unit]) => `${value} ${unit}`).join(", ");

  /** The light at the top, and what to do when there is nothing to show. */
  function state({ ageS, data }) {
    if (!data || !isNumber(ageS) || ageS > OLD_S) return ["No data", "The program that reads the radio does not answer. Restart the station."];
    if (data.state === "waiting") return ["No radio", "Connect the radio with its USB cable and switch it on."];
    if (data.state !== "listening") return ["No access", "The station cannot read this USB device. Is another program using it?"];
    return ["", "Nothing heard yet. On the radio, KISS must be on, and its port must be the cable."];
  }

  window.statusPanelAddon({
    label: "APRS",
    render(store, { el, head }) {
      const said = (text) => el("bdi", "", text);
      const [trouble, hint] = state(store);
      const { stations = [], place = false, packets1h = 0 } = store.data || {};
      const title = head("APRS", trouble ? el("span", "state off", trouble) : el("span", "state", "Listening"));
      if (stations.length === 0) return [title, el("p", "hint", hint)];
      const line = (s) => el("div", "row who",
        el("span", "name", el("span", "", el("b", "", said(s.name)), el("br"), el("small", "", said([s.weather ? measured(s.weather) : "", s.text, s.by ? `from ${s.by}` : ""].filter(Boolean).join(", ") || "–")))),
        el("span", "kind", s.kind || "–"),
        place ? el("span", "", isNumber(s.km) ? `${s.km} km ${s.wind}` : "–") : null,
        el("span", "kind", said(s.via)),
        el("span", "", ago(s.ageS + (store.ageS || 0))));
      return [title,
        el("div", "who titles", el("span", "name", "Station"), el("span", "kind", "Kind"), place ? el("span", "", "Away") : null, el("span", "kind", "Via"), el("span", "", "Last")),
        el("div", "list", stations.map(line)),
        el("p", "note", `${stations.length} station${stations.length === 1 ? "" : "s"} in 24 hours, ${packets1h} packet${packets1h === 1 ? "" : "s"} in the last hour${trouble ? `. ${trouble}, so this is old` : ""}`)];
    },
  });
}
