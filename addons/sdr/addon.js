/* The page Pager: what the radio amateurs' network DAPNET sends, received with an RTL-SDR stick. sdr.py does the work and cleans every text. */
"use strict";
{
  const OLD_S = 30;
  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);
  const MUTED = { fontSize: "15px", color: "var(--muted)" };
  const ago = (seconds) => (seconds < 60 ? "now" : seconds < 3600 ? `${Math.round(seconds / 60)} min ago` : `${Math.round(seconds / 3600)} h ago`);
  const mhz = (hertz) => (hertz / 1e6).toFixed(4).replace(/0$/, "");
  const called = ({ data }) => String((data && data.name) || "Pager");
  const old = ({ ageS, data }) => !data || !isNumber(ageS) || ageS > OLD_S;

  /** What is wrong, in a few words for the top, and what to do about it. */
  function trouble(store) {
    if (old(store)) return ["no data", "The program that reads the stick does not answer. Restart the station."];
    return { unplugged: ["not connected", "Plug in the RTL-SDR stick. The station looks for it every ten seconds."],
      failed: ["no access", "The station cannot read the stick. Pull it out and plug it in again. If that does not help, run the installer of this page again."] }[store.data.state] || null;
  }

  function box(el, style, ...children) {
    const node = el("div", "", ...children);
    Object.assign(node.style, style);
    return node;
  }

  const page = ({ el }, one) => box(el, { display: "flex", gap: "14px", padding: "9px 0", borderBottom: "1px solid var(--line)", fontSize: "17px", lineHeight: "1.35" },
    box(el, { flex: "1", minWidth: "0", overflowWrap: "anywhere" }, el("bdi", "", one.text)), box(el, { ...MUTED, flex: "none", width: "72px", textAlign: "right" }, String(one.number)),
    box(el, { ...MUTED, flex: "none", width: "88px", textAlign: "right" }, ago(one.ageS)));

  function key({ el, ask }, label, wish) {
    const button = el("button", "key small", label);
    button.addEventListener("click", () => {
      button.disabled = true;
      fetch(ask, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(wish) }).catch(() => {}); // the next look shows that nothing has changed
    });
    return button;
  }

  window.statusPanelAddon({
    label: called,
    source: "pager",
    fault: (store) => (trouble(store) || [""])[0],
    card: ({ data }, { el, row, value }) => (data ? [row("MHz", value(mhz(data.frequency))), row("Pages 24 h", value(data.pages.length)),
      data.pages.length ? box(el, { fontSize: "16px", padding: "10px 0", lineHeight: "1.35", maxHeight: "5.4em", overflow: "hidden", overflowWrap: "anywhere" }, el("bdi", "", data.pages[0].text)) : null] : []),
    small: ({ data }, { el }) => (data ? [el("div", "row", el("div", "k", `${mhz(data.frequency)} MHz`), el("div", "k", `${data.pages.length} in 24 h`)),
      data.pages.length ? box(el, { fontSize: "15px", paddingTop: "7px", lineHeight: "1.35", maxHeight: "4.5em", overflow: "hidden", overflowWrap: "anywhere" }, el("bdi", "", data.pages[0].text)) : null] : []),
    render(store, helpers) {
      const { el, head } = helpers;
      const wrong = trouble(store);
      if (wrong) return [head(called(store), el("span", "state off", wrong[0][0].toUpperCase() + wrong[0].slice(1))), el("p", "hint", wrong[1])];
      const { state, frequency, searching, offset, hears, pages } = store.data;
      const word = state !== "listening" ? "Starting" : hears ? "Receives" : "Quiet";
      return [head(called(store), el("div", "buttons", el("span", hears ? "state" : "state unknown", word), searching ? null : key(helpers, "Adjust again", { do: "search" }))),
        box(el, { ...MUTED, padding: "8px 0" }, `${mhz(frequency)} MHz. ${searching ? "The station is still finding out how far the stick is off its frequency. That is done with the first page." : `The stick is ${Math.abs(offset / 1000).toFixed(1)} kHz off, and the station makes up for it.`}`),
        pages.length ? el("div", "list", pages.map((one) => page(helpers, one)))
          : el("p", "hint", "No page yet. Here you see what the radio amateurs' paging network DAPNET sends. It can take some minutes until a transmitter near you has something to say.")];
    },
  });
}
