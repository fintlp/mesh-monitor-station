/* The page Radio: three receivers side by side, what was heard on them, the APRS stations, and tuning. It cannot transmit: radio.py has no way to.
   radio.py talks to the radio and cleans every text. This page only shows it, and hands over what somebody taps. */
"use strict";
{
  const OLD_S = 30;
  const LOOK_MS = 500; // while the page is open, so that the signal moves
  const HOURS = 3;
  const S9 = -93; // dBm, above 30 MHz
  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);
  const root = document.createElement("div");
  root.style.display = "contents";
  let tools = null;
  let store = { ageS: null, data: null };
  let view = "slots"; // or "tune", "type", "log", "aprs"
  let receiver = 0;
  let typed = "";
  let touching = false;

  root.addEventListener("pointerdown", () => { touching = true; });
  for (const end of ["pointerup", "pointercancel"]) window.addEventListener(end, () => setTimeout(() => { touching = false; }, 60));

  const mhz = (frequency) => {
    if (!isNumber(frequency)) return "–";
    const [whole, rest] = (frequency / 1e6).toFixed(5).split(".");
    return `${whole}.${rest.slice(0, 3)}${rest.slice(3).replace(/0+$/, "")}`;
  };
  const ago = (seconds) => (seconds < 60 ? "now" : seconds < 3600 ? `${Math.round(seconds / 60)} min ago` : `${Math.round(seconds / 3600)} h ago`);
  const long = (seconds) => (seconds < 60 ? `${Math.max(1, Math.round(seconds))} s` : `${Math.round(seconds / 60)} min`);
  const strength = (dbm) => (dbm >= S9 + 10 ? `S9+${Math.floor((dbm - S9) / 10) * 10}` : `S${Math.min(9, Math.max(0, Math.floor((dbm - S9) / 6) + 9))}`);

  const box = (style, ...children) => {
    const node = tools.el("div", "", ...children);
    Object.assign(node.style, style);
    return node;
  };
  const styled = (node, style) => { Object.assign(node.style, style); return node; };
  const said = (text) => tools.el("bdi", "", text);

  function key(label, action, className = "", off = false) {
    const button = tools.el("button", `key ${className}`.trim(), label);
    button.disabled = off;
    button.addEventListener("click", action);
    return button;
  }

  async function ask(wish) {
    try {
      await fetch("/addon", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(wish) });
    } catch {
      // the next look shows that nothing has changed
    }
  }

  const go = (next) => () => { view = next; typed = ""; paint(true); };
  const receivers = () => store.data.receivers || [];
  const chosen = () => receivers().find((s) => s.number === receiver);

  /** One or two words for the top, and what to do when there is nothing to show. */
  function trouble() {
    const { ageS, data } = store;
    if (!data || !isNumber(ageS) || ageS > OLD_S) return ["No data", "The program that reads the radio does not answer. Restart the station."];
    return {
      unplugged: ["No radio", "Connect the radio with its programming cable."],
      failed: ["No access", "The station cannot open this USB device. Is another program using it?"],
      silent: ["No answer", data.can.help],
      other: ["Wrong version", "The firmware of the radio speaks another version of its language. The station has to learn it first."],
      resting: ["Let go", `The station leaves the radio alone. ${data.can.rest || ""}`],
    }[data.state] || (receivers().length ? null : ["Connecting", "One moment."]);
  }

  function title(name, ...buttons) {
    return tools.head(name, tools.el("div", "buttons", ...buttons));
  }

  const word = (s) => (s.off ? "off" : s.sends ? "sends" : s.scans ? "scanning" : s.open ? "receives" : s.muted ? "muted" : "quiet");

  /** The bar goes from S0 to S9+30. The word beside it says the same. */
  function meter(s) {
    const part = s.open && isNumber(s.signal) ? Math.min(1, Math.max(0.03, (s.signal - (S9 - 54)) / 84)) : 0;
    return box({ display: "flex", alignItems: "center", gap: "10px", marginTop: "8px" },
      box({ flex: "1", height: "10px", background: "var(--line)", borderRadius: "5px", overflow: "hidden" },
        box({ width: `${part * 100}%`, height: "100%", background: "var(--fine, var(--accent))" })),
      box({ width: "52px", fontWeight: "500", fontSize: "15px" }, s.open && isNumber(s.signal) ? strength(s.signal) : "–"));
  }

  const fits = (text, large, room) => `${Math.min(large, Math.floor(room / (text.length * 0.58)))}px`;

  const cut = { whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" };

  function card(s, compact = false) {
    const own = receivers().length > 1 && store.data.radio.active === s.number;
    const frequency = mhz(s.frequency);
    const node = box({ background: "var(--panel)", border: `2px solid ${s.open || s.sends ? "var(--fine, var(--accent))" : "var(--line)"}`, borderRadius: "9px", padding: "10px 14px 12px", minWidth: "0", cursor: "pointer", opacity: s.off ? ".5" : "1" },
      box({ display: "flex", justifyContent: "space-between", fontSize: "15px", color: "var(--muted)" },
        tools.el("span", "", styled(tools.el("b", "", s.label), { color: "var(--ink)", fontSize: "19px" }), own ? "  selected" : ""), tools.el("span", s.sends ? "warn" : "", word(s))),
      box({ fontWeight: "600", lineHeight: "1.2", fontSize: fits(frequency, 40, 200), margin: "6px 0 2px", whiteSpace: "nowrap" }, frequency),
      box({ display: compact ? "flex" : "block", gap: "10px", alignItems: "baseline" },
        box({ fontSize: "17px", ...cut, minHeight: "22px" }, s.name ? said(s.name) : s.use || "no channel"),
        box({ fontSize: "15px", color: "var(--muted)", ...cut }, [s.mode, s.zoneName].filter(Boolean).join(", "))),
      meter(s));
    node.addEventListener("click", () => { receiver = s.number; ask({ do: "zone-list", zone: s.zone }); go("tune")(); });
    return node;
  }

  /** One line for each receiver, the last hours from left to right. */
  function times() {
    const all = HOURS * 3600;
    const lane = (number) => box({ position: "relative", height: "21px", background: "var(--panel)", borderBottom: "1px solid var(--line)" },
      ...store.data.heard.filter((c) => c.receiver === number && c.ageS < all).map((c) => box({ position: "absolute", top: "3px", bottom: "3px", right: `${(c.ageS / all) * 100}%`, width: `max(3px, ${(Math.min(c.lastS, all - c.ageS) / all) * 100}%)`,
        background: c.on ? "var(--fine, var(--accent))" : "var(--ink)", opacity: c.on ? "1" : ".7", borderRadius: "2px" })));
    return box({ display: "grid", gridTemplateColumns: "20px minmax(0, 1fr)", gap: "2px 6px", alignItems: "center", marginTop: "9px", cursor: "pointer" },
      ...receivers().flatMap((s) => [box({ fontSize: "15px", color: "var(--muted)" }, s.label), lane(s.number)]),
      tools.el("span", ""), box({ display: "flex", justifyContent: "space-between", fontSize: "14px", color: "var(--muted)" }, tools.el("span", "", `${HOURS} h ago`), tools.el("span", "", "who was heard, tap for the list"), tools.el("span", "", "now")));
  }

  function overview() {
    const { radio } = store.data;
    const upright = root.parentElement && root.parentElement.clientWidth < 600;
    const lanes = times();
    lanes.addEventListener("click", go("log"));
    const last = store.data.heard[0];
    return [title("Radio", styled(tools.el("span", "state", radio.sends ? "Transmits" : "Listening"), { marginRight: "14px" }),
      store.data.aprs ? styled(key("APRS", go("aprs"), "small"), { marginRight: "10px" }) : "", store.data.can.rest ? key("Let go", () => ask({ do: "rest", on: true }), "small") : ""),
      box({ display: "grid", gridTemplateColumns: upright ? "minmax(0, 1fr)" : `repeat(${receivers().length}, minmax(0, 1fr))`, gap: "10px", marginTop: "12px" }, ...receivers().map((s) => card(s, upright))),
      lanes,
      tools.el("p", "note", last ? [last.on ? "Now: " : `${ago(last.ageS)}: `, said(last.name || `${mhz(last.frequency)} MHz`), ` on ${last.label}, ${long(last.lastS)}`] : "Nothing heard yet",
        isNumber(radio.percent) ? tools.el("span", radio.low ? "warn" : "", `. Battery of the radio ${radio.percent} %${radio.low ? ", low" : ""}`) : "")];
  }

  function log() {
    const line = (c) => tools.el("div", "row who", tools.el("span", "name", tools.el("span", "", said(c.name || `${mhz(c.frequency)} MHz`))),
      styled(tools.el("span", "", c.label), { flexBasis: "30px" }), tools.el("span", "kind", mhz(c.frequency)), tools.el("span", "", isNumber(c.signal) ? strength(c.signal) : "–"),
      tools.el("span", "", long(c.lastS)), styled(tools.el("span", "", c.on ? "now" : ago(c.ageS)), { flexBasis: "96px" }));
    return [title("Heard", key("Back", go("slots"), "small")),
      store.data.heard.length ? tools.el("div", "list", store.data.heard.slice(0, 100).map(line)) : tools.el("p", "hint", "Nothing heard yet. The list holds the last 24 hours, without sound.")];
  }

  const measured = ({ warmth, humidity, pressure }) =>
    [[warmth, "°C"], [humidity, "%"], [pressure, "hPa"]].filter(([value]) => isNumber(value)).map(([value, unit]) => `${value} ${unit}`).join(", ");

  /** The APRS stations that the radio has heard, newest first. */
  function aprs() {
    if (!store.data.aprs) return overview();
    const { place, stations } = store.data.aprs;
    const listens = receivers().some((s) => s.use === "APRS");
    const about = (s) => [s.weather ? measured(s.weather) : "", s.text, s.speed ? `${s.speed} km/h` : ""].filter(Boolean).join(", ") || "–";
    const line = (s) => tools.el("div", "row who",
      tools.el("span", "name", tools.el("span", "", tools.el("b", "", said(s.name)), tools.el("br"), tools.el("small", "", said(about(s))))),
      tools.el("span", "kind", s.kind || "–"), place ? tools.el("span", "", isNumber(s.km) ? `${s.km} km ${s.wind}` : "–") : null,
      tools.el("span", "kind", said(s.via)), styled(tools.el("span", "", ago(s.ageS)), { flexBasis: "96px" }));
    return [title("APRS", styled(tools.el("span", listens ? "state" : "state off", listens ? "Listening" : "Not listening"), { marginRight: "14px" }), key("Back", go("slots"), "small")),
      stations.length ? tools.el("div", "who titles", tools.el("span", "name", "Station"), tools.el("span", "kind", "Kind"), place ? tools.el("span", "", "Away") : null, tools.el("span", "kind", "Via"), styled(tools.el("span", "", "Last"), { flexBasis: "96px" })) : null,
      stations.length ? tools.el("div", "list", stations.map(line)) : tools.el("p", "hint", listens ? "Nothing heard yet." : "No receiver of the radio listens for APRS. Switch on APRS on the radio."),
      stations.length ? tools.el("p", "note", `${stations.length} station${stations.length === 1 ? "" : "s"} heard in 24 hours`) : null];
  }

  function tune() {
    const s = chosen();
    if (!s) return overview();
    const { zones, channels, zone, complete, message, can, tune: may } = store.data;
    const locked = !may || s.locked || s.sends;
    const wish = (what) => () => ask({ receiver, ...what });
    const small = (label, what, off = locked) => styled(key(label, wish(what), "word", off), { height: "48px", padding: "0", fontSize: "16px" });
    const steps = box({ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "8px", marginTop: "10px" },
      can.zone ? small("◂ Zone", { do: "zone", by: -1 }) : "", can.step ? small("▲", { do: "step", by: 1 }) : "", can.zone ? small("Zone ▸", { do: "zone", by: 1 }) : "",
      can.scan ? small(s.scans ? "Stop" : "Scan", { do: "scan", on: !s.scans }) : "", can.step ? small("▼", { do: "step", by: -1 }) : "",
      can.mute ? small(s.muted ? "Sound" : "Mute", { do: "mute", on: !s.muted }, !may || s.sends) : "");
    const groups = zones.map(([number, name, count]) => {
      const button = tools.el("button", number === zone ? "on" : "", said(name || `Zone ${number + 1}`), ` ${count}`);
      button.addEventListener("click", () => ask({ do: "zone-list", zone: number }));
      return button;
    });
    const list = channels.map(([number, name, frequency]) => {
      const button = key([said(name || `Channel ${number + 1}`), styled(tools.el("small", "", mhz(frequency)), { color: "inherit", opacity: ".7" })], wish({ do: "channel", channel: number }), `wide${number === s.channel ? " on" : ""}`, locked);
      return styled(button, { height: "48px", marginBottom: "6px", fontSize: "17px" });
    });
    const upright = root.parentElement && root.parentElement.clientWidth < 600;
    const why = !may ? "Tuning is switched off." : s.locked ? s.locked : s.sends ? "The radio is transmitting." : "";
    return [title(`Receiver ${s.label}`, can.frequency ? styled(key("Frequency", go("type"), "small", locked), { marginRight: "10px" }) : "", key("Back", go("slots"), "small")),
      box({ display: "grid", gridTemplateColumns: upright ? "minmax(0, 1fr)" : "300px minmax(0, 1fr)", gridTemplateRows: upright ? "auto minmax(0, 1fr)" : "minmax(0, 1fr)", gap: "10px 22px", flex: "1", minHeight: "0", marginTop: "10px" },
        box({ minWidth: "0" }, styled(card(s, true), { cursor: "default", pointerEvents: "none" }), steps),
        box({ display: "flex", flexDirection: "column", minHeight: "0", minWidth: "0" },
          styled(tools.el("div", "range threads", groups), { margin: "0 0 8px", padding: "2px", order: "-1", overflowX: "auto", flex: "none" }),
          list.length ? styled(tools.el("div", "list", list), { padding: "2px" }) : tools.el("p", "hint", complete ? "Choose a zone above." : "The channels are being read."))),
      tools.el("p", "note", message || why || can.rest ? "The station never transmits. The transmit key on the radio works only after Let go." : "The station never transmits.")];
  }

  function type() {
    const reaches = store.data.can.frequency || [];
    const value = Math.round(parseFloat(typed) * 1e5) * 10;
    const good = /^\d{1,4}(\.\d{0,5})?$/.test(typed) && reaches.some(([lowest, highest]) => value >= lowest && value <= highest);
    const press = (sign) => () => {
      if (sign === "←") typed = typed.slice(0, -1);
      else if (typed.length < 10 && (sign !== "." || (typed && !typed.includes(".")))) typed += sign;
      paint(true);
    };
    const send = () => { ask({ do: "frequency", receiver, frequency: value }); go("tune")(); };
    return [title(`Receiver ${chosen() ? chosen().label : ""}`, key("Back", go("tune"), "small")),
      tools.el("div", "pinrow", tools.el("div", "", tools.el("div", "k", "Frequency in MHz"), tools.el("div", "dots", typed || " "),
        tools.el("p", "text", `From ${reaches.map(([lowest, highest]) => `${mhz(lowest)} to ${mhz(highest)}`).join(" or ")} MHz. Listening is not allowed on every frequency in every country.`), styled(key("Tune", send, "word main", !good), { height: "60px", width: "100%", marginTop: "16px" })),
      tools.el("div", "pad", ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "←"].map((sign) => key(sign, press(sign)))))];
  }

  function paint(now = false) {
    if (!tools || (touching && !now)) return;
    const wrong = trouble();
    const scrolled = [".list", ".threads"].map((name) => [name, root.querySelector(name)]).map(([name, node]) => [name, node ? [node.scrollTop, node.scrollLeft] : null]);
    const nodes = wrong ? [tools.head("Radio", tools.el("span", "state off", wrong[0])), tools.el("p", "hint", wrong[1]),
      store.data && store.data.state === "resting" ? styled(key("Connect again", () => ask({ do: "rest", on: false }), "word main"), { height: "60px", width: "260px", marginTop: "20px" }) : null]
      : { slots: overview, tune, type, log, aprs }[view]();
    const page = `${view}${receiver}${store.data && store.data.zone}`;
    root.replaceChildren(...nodes.filter(Boolean));
    if (page === root.dataset.page) for (const [name, at] of scrolled) if (at && root.querySelector(name)) [root.querySelector(name).scrollTop, root.querySelector(name).scrollLeft] = at;
    root.dataset.page = page;
  }

  setInterval(async () => {
    if (!root.isConnected) { view = "slots"; return; }
    try {
      const response = await fetch("/addon.json", { cache: "no-store" });
      if (response.ok) store = await response.json();
    } catch {
      // panel.js looks too, and counts how old the data is
    }
    paint();
  }, LOOK_MS);

  window.statusPanelAddon({
    label: "Radio",
    render(found, helpers) {
      tools = helpers;
      store = found;
      paint();
      return [root];
    },
  });
}
