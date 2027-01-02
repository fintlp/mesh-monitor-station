/* The page Radio: a page for each receiver, with all of them in the line at the top, who was heard, the APRS stations, and tuning. It cannot press the transmit key: radio.py has no way to.
   radio.py talks to the radio and cleans every text. This page only shows it, and hands over what somebody taps. */
"use strict";
{
  const OLD_S = 30;
  const ANSWER_MS = 5000; // a browser has only a few connections, and one that hangs must not hold up the others
  const LOOK_MS = 500; // while the page is open, so that the signal moves
  const S9 = -93; // dBm, above 30 MHz
  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);
  const root = document.createElement("div");
  root.style.display = "contents";
  let tools = null;
  let store = { ageS: null, data: null };
  let where = null; // what the radio says about its GPS, only while that page is open
  let looked = 0;
  let view = "receiver"; // or "channels", "type", "log", "pictures", "station", "messages", "gps", "mode", "use", "sure", "pin", "squelch", "how", "sound", "dry", "scope", "saved"
  let station = null; // the APRS station that somebody has opened, by its name
  let post = false; // the page Messages of the station shows what this radio has read
  let receiver = null; // the one that the radio itself has chosen, until somebody taps
  let typed = "";
  let pin = { typed: "", message: "", waiting: false }; // only while its page is open, and for 2 minutes
  let forget = 0;
  let opened = ""; // the message of an aircraft that is shown whole
  let cut2 = false; // somebody has been told that the picture that comes in would end
  let behind = false; // while ACARS is in the place of a receiver: somebody wants to see its old page, for example the APRS stations
  let kind = "All"; // on the page Messages
  let touching = false;
  let holding = null; // the receiver whose squelch page is open: the radio holds a key meanwhile
  let told = 0;
  let askedUses = 0;
  let loud = null; // the volume that somebody has just tapped, until the station tells it
  let aim = null; // the level that somebody has just tapped, until the radio has it
  let scoping = false; // the page with the band scope is open: the radio measures, and hears nothing else meanwhile
  let scopeTold = 0;
  let sight = null; // the middle and the step that somebody has just tapped, until the radio has them
  let goal = null; // the last ones
  let hearing = null; // the frequency in it that somebody wants to hear. The scope pauses meanwhile
  let marked = null; // the frequency that somebody has tapped in the picture
  let peaks = null; // the highest level of each bar since the picture last moved
  let holds = true; // somebody wants to see them
  let falls = []; // the sweeps that this page has seen, the newest first. They are kept nowhere else
  const number = (/\/addons\/radio-(\d)\//.exec((document.currentScript && document.currentScript.src) || "") || [])[1];
  const called = ({ data }) => String((data && data.name) || (number ? `Radio ${number}` : "Radio")); // the owner has chosen it at the installation
  let picture = null; // the one that is shown, or null for the newest
  let doomed = null; // the one that the next tap on Delete deletes
  let seen = null; // the newest one when somebody last looked
  const points = new Map(); // what has been drawn, by the number of the picture
  let wanted = null; // the zone that somebody has tapped, until the station shows it
  let fetched = 0; // when this page has read its numbers itself
  let looks = false; // a look at the numbers is on its way
  let drawn = ""; // what the long list of channels was drawn from

  let lifted = 0;
  root.addEventListener("pointerdown", () => { clearTimeout(lifted); touching = true; });
  for (const end of ["pointerup", "pointercancel"]) window.addEventListener(end, () => { clearTimeout(lifted); lifted = setTimeout(() => { touching = false; }, 60); });

  const mhz = (frequency) => {
    if (!isNumber(frequency)) return "–";
    const [whole, rest] = (frequency / 1e6).toFixed(5).split(".");
    return `${whole}.${rest.slice(0, 3)}${rest.slice(3).replace(/0+$/, "")}`;
  };
  const inMhz = (frequency, size = "14px") => [mhz(frequency), styled(tools.el("small", "", " MHz"), { fontSize: size, color: "inherit", opacity: ".7", letterSpacing: "0" })]; // where a frequency stands alone and large
  const ago = (seconds) => (seconds < 60 ? "now" : seconds < 3600 ? `${Math.round(seconds / 60)} min ago` : seconds < 172800 ? `${Math.round(seconds / 3600)} h ago` : `${Math.round(seconds / 86400)} days ago`);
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

  /** The station says where the data of this page is, so there can be more than one radio. */
  const address = () => (tools && tools.data) || "/addon.json";
  const place = () => (address() === "/addon.json" ? "/addon" : address().replace(/\/[^/]*$/, ""));

  async function ask(wish) {
    try {
      await fetch(tools.ask || "/addon", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(wish), signal: AbortSignal.timeout(ANSWER_MS) });
    } catch {
      // the next look shows that nothing has changed
    }
  }

  const go = (next) => () => { view = next; typed = ""; noPin(); keepSquelch(); keepScope(); paint(true); };

  /** Opens a zone in the list of channels. The page shows at once that the tap has arrived, and says it again until the station has done it. */
  function openZone(zone) {
    wanted = { zone, told: Date.now() };
    ask({ do: "zone-list", zone });
  }

  function keepZone() {
    if (wanted && (view !== "channels" || post || (store.data && store.data.zone === wanted.zone))) wanted = null;
    if (wanted && Date.now() - wanted.told > 1400) openZone(wanted.zone);
  }

  function askUses(s) {
    askedUses = Date.now();
    ask({ do: "uses", receiver: s.number });
  }

  /** What the receiver is used for is asked once, with the tap. If that got lost, the page would say "One moment." for good, so it asks again. */
  function keepUses() {
    const { uses } = store.data || {};
    const s = chosen();
    if (["use", "paging"].includes(view) && !post && s && !flying() && !(uses && uses.sends) && Date.now() - askedUses > 2900) askUses(s);
  }

  const openedZone = () => (wanted ? wanted.zone : store.data && store.data.zone);

  /** While the page about the squelch is open, the radio is told every 2 seconds. It lets go of its key as soon as this stops. */
  function keepSquelch(open = view === "squelch" && !post) {
    if (open && (holding !== receiver || Date.now() - told > (aim ? 900 : 1900))) {
      if (holding !== receiver) aim = null;
      [holding, told] = [receiver, Date.now()];
      ask({ do: "squelch", receiver, on: true, ...(aim ? { level: aim.level } : {}) }); // a tap that got lost is said again
    } else if (!open && holding !== null) {
      ask({ do: "squelch", receiver: holding, on: false });
      [holding, aim] = [null, null];
    }
  }

  /** While the page with the band scope is open, the radio is told every 2 seconds. A few seconds after this stops, it is a receiver again. */
  function keepScope(open = view === "scope" && !post) {
    if (!open) {
      if (scoping) ask({ do: "scope", receiver, on: false });
      [scoping, sight, hearing] = [false, null, null];
      return;
    }
    if (hearing) {
      const told = store.data && store.data.hears;
      if (told && told.frequency === hearing.frequency) hearing.came = true;
      else if (hearing.came || Date.now() - hearing.at > 8000) hearing.lost = true; // somebody has tuned the radio, or it cannot
      [scoping, sight] = [true, null];
      if (Date.now() - scopeTold > (hearing.came ? 1900 : 900)) {
        scopeTold = Date.now();
        ask({ do: "scope", receiver, on: true, ...(hearing.came || hearing.lost ? {} : { hear: hearing.frequency }) }); // only until the station has it, because afterwards somebody can tune at the radio
      }
      return;
    }
    const now = store.data && store.data.scope;
    scoping = true;
    const age = sight ? Date.now() - sight.at : 0;
    const there = Boolean(sight && now && now.centre === sight.centre && now.step === sight.step);
    if (sight && now && !there) sight.old = false;
    if (sight && now && ((there && age > (sight.old ? 3000 : 900)) || age > (now.why ? 1500 : 6000))) sight = null; // what the page has at first can be from before the tap
    if (!now && !sight && goal) sight = { ...goal, at: Date.now() }; // the radio was away for a moment
    if (Date.now() - scopeTold > (sight ? 900 : 1900)) {
      scopeTold = Date.now();
      ask({ do: "scope", receiver, on: true, ...(sight ? { centre: sight.centre, step: sight.step } : {}) }); // a tap that got lost is said again
    }
  }

  /** Another part of the band, or another width. Between its bands, the radio cannot measure, so the middle goes to the nearest end. */
  function aimScope(centre, step) {
    const reaches = store.data.can.scope.frequency;
    const inside = reaches.find(([lowest, highest]) => centre >= lowest && centre <= highest);
    const ends = reaches.flat().sort((a, b) => Math.abs(a - centre) - Math.abs(b - centre));
    goal = { centre: inside ? centre : ends[0], step };
    const now = store.data.scope;
    const old = Boolean(sight && now && now.centre === goal.centre && now.step === goal.step); // back again before the radio has shown the last place: these numbers are no answer
    [sight, scopeTold] = [{ ...goal, at: Date.now(), old }, 0];
    hearing = null;
  }

  function noPin() {
    clearTimeout(forget);
    forget = 0;
    pin = { typed: "", message: "", waiting: false };
  }

  /** A wish that the station hands over only after it has checked the PIN itself. */
  async function askWithPin(wish, then) {
    const now = pin;
    if (now.waiting || !now.typed) return;
    const secret = now.typed;
    Object.assign(now, { typed: "", message: "One moment.", waiting: true });
    paint(true);
    let answer;
    try {
      const response = await fetch("/admin", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "addon-wish", addon: number ? `radio-${number}` : "", wish, pin: secret }) });
      answer = await response.json();
    } catch {
      answer = {};
    }
    if (pin !== now) return; // somebody has left the page meanwhile
    if (answer.ok) return void then();
    Object.assign(now, { message: answer.message === "Unknown action" ? "Update the station first." : answer.message || "No answer from the station", waiting: false });
    paint(true);
  }

  function pinPage() {
    const s = chosen();
    const now = pin;
    const press = (digit) => key(digit, () => { if (!now.waiting && now.typed.length < 12) { Object.assign(now, { typed: now.typed + digit, message: "" }); paint(true); } });
    const done = () => askWithPin({ do: "use", receiver: s.number, use: "APRS", sure: true }, go("receiver"));
    forget = forget || setTimeout(go("receiver"), 120000);
    return [title("Switch the radio to APRS", key("Cancel", go("use"), "small")),
      tools.el("div", "pinrow", tools.el("div", "", tools.el("div", "text", "The radio can then transmit by itself."), tools.el("div", "k", "PIN of the station"), tools.el("div", "dots", "•".repeat(now.typed.length) || " "), tools.el("p", "message", now.message)),
        tools.el("div", "pad", ...[..."123456789"].map(press), key("Delete", () => { now.typed = now.typed.slice(0, -1); paint(true); }, "word"), press("0"), key("APRS", done, "word main", now.waiting || s.sends)))];
  }
  const receivers = () => store.data.receivers || [];

  /** Opens a page on the radio itself, or its first page again. Without the right to tune, or with another firmware, there is no such key. */
  const opens = (page) => store.data.state === "ready" && store.data.tune && (store.data.can.opens || []).includes(page);
  function opener(name, page, className, style = {}) {
    if (!opens(page)) return "";
    const from = store.data.page;
    return styled(key(store.data.opening ? "One moment" : name, () => {
      if (page === "Home" && from === "SSTV" && store.data.receiving && !cut2) { cut2 = true; paint(true); return; } // the picture would end there
      cut2 = false;
      store.data.opening = true;
      ask({ do: "open", page, receiver });
      paint(true);
    }, className, store.data.opening), style);
  }
  const complaint = () => (store.data.message ? tools.el("p", "text", tools.el("span", "warn", store.data.message)) : "");
  const chosen = () => receivers().find((s) => s.number === receiver);

  /** One or two words for the top, and what to do when there is nothing to show. */
  function trouble() {
    const { ageS, data } = store;
    if (!data || !isNumber(ageS) || ageS > OLD_S) return ["No data", "The program that reads the radio does not answer. Restart the station."];
    return {
      unplugged: ["No radio", "Connect the radio with its programming cable."],
      failed: ["No access", "The station cannot open this USB device. Is another program using it?"],
      "usb-other": ["Another device", "Something else is in the USB socket of the radio. Put the cable back into its old socket, or remove the radio under Mesh setup and add it again."],
      "usb-twins": ["Which one?", "Two USB devices have the same name. Remove the radio under Mesh setup and add it again, with the right socket."],
      swapped: ["Another radio", `This is not the radio that was here before. Have two radios changed places? Then put the cables back. If this one belongs here, tap the key, and it is ${called(store)} from now on.`],
      silent: ["No answer", data.can.help],
      other: ["Wrong version", "The firmware of the radio speaks another version of its language. The station has to learn it first."],
      resting: ["Let go", `${data.message ? `${data.message} ` : ""}The station leaves the radio alone. ${data.can.rest || ""}`],
    }[data.state] || (receivers().length ? null : ["Connecting", "One moment."]);
  }

  function title(name, ...buttons) {
    return tools.head(name, tools.el("div", "buttons", ...buttons));
  }

  // With a broadcast station, the radio tells neither a call nor a signal as with the others, so its scale and the last minute stay away.
  const broadcast = (s) => s.use === "Broadcast" && !s.off;
  const hears = (s) => s.open || Boolean(broadcast(s) && s.air && s.air.ratio);
  const rests = (s) => Boolean(store.data.radio.saves) && s.number !== store.data.radio.active && !s.off; // in the Low Power Mode of the radio, only the active one works
  const word = (s) => (s.off || rests(s) ? "off" : s.sends ? "sends" : s.scans ? "scanning" : s.open ? "receives" : s.muted ? "muted" : hears(s) ? "receives" : broadcast(s) && !s.air ? "not known" : "quiet");

  const GREEN = "var(--fine, var(--accent))";
  const MUTED = { fontSize: "15px", color: "var(--muted)" };
  const part = (dbm) => Math.min(1, Math.max(0.03, (dbm - (S9 - 54)) / 84)); // from S0 to S9+30

  /** The scale of the signal, with the marks where they belong. */
  function meter(s) {
    const now = s.open && isNumber(s.signal) ? part(s.signal) : 0;
    const marks = [["1", 6], ["3", 18], ["5", 30], ["7", 42], ["9", 54], ["+10", 64], ["+20", 74]];
    return box({}, box({ display: "grid", gridTemplateColumns: "repeat(28, minmax(0, 1fr))", gap: "2px" }, ...Array.from({ length: 28 }, (_, i) => box({ height: "16px", borderRadius: "2px", background: i / 28 < now ? GREEN : "var(--line)" }))),
      box({ position: "relative", height: "17px", marginTop: "2px" }, ...marks.map(([mark, at]) => styled(tools.el("span", "", mark), { position: "absolute", left: `${(at / 84) * 100}%`, transform: "translateX(-50%)", fontSize: "13px", color: "var(--muted)" }))));
  }

  /** The last minute: a line for each second or two, as high as the signal was. */
  function minute(s, height, each = 1, quiet = "var(--line)") {
    const levels = Array.from({ length: 60 / each }, (_, i) => s.minute.slice(i * each, (i + 1) * each).filter(isNumber));
    return box({ display: "flex", alignItems: "flex-end", gap: each > 1 ? "1px" : "2px", height: `${height}px` },
      ...levels.map((found) => box({ flex: "1", height: found.length ? `${Math.max(12, part(Math.max(...found)) * 100)}%` : "2px", background: found.length ? GREEN : quiet, opacity: found.length || quiet !== "currentColor" ? "1" : ".3", borderRadius: "1px" })));
  }

  const cut = { whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" };
  const upright = () => (root.parentElement || document.getElementById("main")).clientWidth < 600; // at the first look, root has no place on the page yet
  const nameOf = ([channel, name]) => name || `Channel ${channel + 1}`;
  /** The name of a receiver. In italics: a channel is saved on this frequency, but the receiver has not loaded it. */
  const named = (s) => (s.name || !s.saved ? [label(s)] : [tools.el("em", "", said(nameOf(s.saved.channels[0]))), s.saved.count > 1 ? ` +${s.saved.count - 1}` : ""]);
  const label = (s) => (s.name ? said(s.name) : s.use || s.zoneName || "no channel");

  /** ACARS is no receiver of its own. While it is open on the radio, it stands in the place of the last one, and the others pause. */
  const flying = () => Boolean(store.data.acars && store.data.acars.listens);
  const last = () => receivers()[receivers().length - 1];

  /** All receivers, always in sight. A tap goes to one. */
  function line() {
    const air = flying() ? store.data.acars : null;
    const ear = store.data.sound ? listener() : "";
    return box({ display: "grid", gridTemplateColumns: `repeat(${receivers().length}, minmax(0, 1fr))${ear ? upright() ? " 46px" : " 58px" : ""}`, gap: "8px", flex: "none", padding: "2px" }, ...receivers().map((s) => {
      const [plane, pauses] = [air && s === last(), (air && s !== last()) || rests(s)];
      const here = s.number === receiver;
      const button = styled(key("", () => { [receiver, behind] = [s.number, false]; go("receiver")(); }, here ? "on" : ""),
        { height: "58px", padding: upright() ? "0 8px" : "0 12px", display: "flex", alignItems: "center", gap: upright() ? "6px" : "10px", textAlign: "left", minWidth: "0", opacity: s.off || pauses ? ".55" : "1" });
      if (here) Object.assign(button.style, { background: "var(--ink)", color: "var(--bg)" });
      const live = !air && (hears(s) || s.sends);
      const [at, name] = plane ? [mhz(air.frequency), ["ACARS"]] : [mhz(s.frequency), pauses ? ["pauses"] : named(s)];
      button.setAttribute("aria-label", `${s.label}, ${at}, ${plane ? "ACARS" : pauses ? "pauses" : word(s)}`);
      button.append(styled(tools.el("span", "", s.label), { fontSize: "24px", fontWeight: "600" }),
        box({ flex: "1", minWidth: "0", lineHeight: "1.25" }, box({ fontSize: upright() ? "16px" : "19px", fontWeight: "600", ...cut }, at), box({ fontSize: "14px", fontWeight: "400", opacity: ".8", ...cut }, ...name)),
        ...(air ? [] : [upright() || broadcast(s) ? "" : styled(minute(s, 28, 3, "currentColor"), { width: ear ? "48px" : "74px", flex: "none" }),
          box({ width: "11px", height: "11px", flex: "none", borderRadius: "50%", boxSizing: "border-box", background: s.sends ? "var(--warn)" : live ? GREEN : "transparent", border: `2px solid ${s.sends ? "var(--warn)" : live ? GREEN : "currentColor"}`, opacity: live ? "1" : ".45" })]));
      return button;
    }), ear);
  }

  /** The key to the sound of the receivers. It is dark while somebody listens, and two waves then come out of the speaker. */
  function listener() {
    const { on } = store.data.sound;
    const button = styled(key("", go("sound"), on ? "on" : ""), { height: "58px", padding: "0", minWidth: "0", display: "grid", placeItems: "center" });
    if (on) Object.assign(button.style, { background: "var(--ink)", color: "var(--bg)" });
    button.setAttribute("aria-label", on ? "Listen, on" : "Listen");
    const stroke = { fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round" };
    button.append(drawing("svg", { viewBox: "0 0 24 24", width: 28, height: 28, "aria-hidden": "true" }, drawing("path", { d: "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z", fill: "currentColor" }),
      ...(on ? [drawing("path", { d: "M15 9.5a3.5 3.5 0 0 1 0 5M17.5 7a7 7 0 0 1 0 10", ...stroke })] : [drawing("path", { d: "M15.5 9.8l4.5 4.5M20 9.8l-4.5 4.5", ...stroke })])));
    return button;
  }

  /** What the receivers hear, on a headphone or a speaker of the station: on or off, how loud, and where. */
  function sound() {
    const now = store.data.sound;
    const back = key("Back", go("receiver"), "small");
    if (!now) return [title("Listen", back), tools.el("p", "text", "This radio sends no sound to the station.")];
    const none = !now.outputs.length;
    if (loud && (loud.volume === now.volume || Date.now() - loud.at > 2000)) loud = null;
    const level = loud ? loud.volume : now.volume;
    const set = (change, wish) => () => { Object.assign(now, change); ask(wish); paint(true); };
    const step = (sign, name, by) => {
      const volume = level + by;
      const button = styled(key(sign, () => { loud = { volume, at: Date.now() }; ask({ do: "volume", to: volume }); paint(true); }, "word", volume < 1 || volume > now.most), { height: "60px", width: "76px", padding: "0", fontSize: "26px" });
      button.setAttribute("aria-label", name);
      return button;
    };
    const heard = receivers().find((s) => s.number === now.hears);
    const state = none ? "Plug a headphone or a speaker into the Raspberry Pi: into its round socket, or into USB." : !now.on ? "You hear the calls of all receivers, one at a time."
      : !now.comes ? "One moment." : heard ? `You hear ${heard.label}, ${mhz(heard.frequency)} MHz.` : "Quiet now. You hear the next call.";
    const places = now.outputs.length > 1 ? [styled(tools.el("div", "k", "Where"), { marginTop: "16px" }), box({ display: "grid", gridTemplateColumns: upright() ? "minmax(0, 1fr)" : "1fr 1fr", gap: "8px", padding: "2px", marginTop: "4px" },
      ...now.outputs.map(([id, name]) => styled(key(said(name), set({ output: id }, { do: "output", to: id }), `wide${id === now.output ? " on" : ""}`), { height: "50px", minWidth: "0" })))] : [];
    return [title("Listen", back),
      box({ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "12px 28px", marginTop: "14px", padding: "2px", flex: "none" },
        styled(key(now.on ? "Stop" : "Listen", set({ on: !now.on, comes: false, hears: null }, { do: "listen", on: !now.on }), now.on ? "word" : "word main", none && !now.on), { height: "60px", width: "190px" }),
        box({ display: "flex", alignItems: "center", gap: "12px" }, step("−", "Quieter", -1), box({ width: "92px", textAlign: "center", lineHeight: "1.2" }, box({ fontSize: "26px", fontWeight: "600" }, String(level)), box({ fontSize: "14px", color: "var(--muted)" }, "Volume")), step("+", "Louder", 1))),
      tools.el("p", "text", state), complaint(), ...places,
      tools.el("p", "note", "Everybody in the room can hear it. The station records nothing, and after a restart it is off.")];
  }

  /** What a message without a text is, as far as its two signs are commonly known. */
  const SORTS = { Q0: "Link test", _: "Acknowledgement", SQ: "A ground station is on the air" };

  /** The messages of the aircraft that the radio holds now, newest first. */
  const planes = () => store.data.acars.messages.map((one) => {
      const id = `${one.craft}${one.flight}${one.label}${one.lines.join()}`;
      const sort = one.data ? "Data for a computer" : SORTS[one.label] || (one.lines.length ? "" : `Kind ${one.label || "unknown"}, no text`);
      const row = box({ display: "flex", gap: "14px", padding: "9px 0", borderBottom: "1px solid var(--line)", fontSize: "17px", lineHeight: "1.35", cursor: "pointer" },
        box({ flex: "none", width: upright() ? "84px" : "104px" }, tools.el("b", "", said(one.flight || one.craft || "Ground")), one.flight && one.craft ? box({ ...MUTED, ...cut }, said(one.craft)) : ""),
        box({ flex: "1", minWidth: "0", overflowWrap: "anywhere" },
          one.ground || sort || one.broken || one.short ? tools.el("small", "", [one.ground && one.craft ? "To the aircraft" : "", sort].filter(Boolean).join(", "), one.broken ? tools.el("span", "warn", " Damaged on the way") : one.short ? " Not complete" : "") : "",
          styled(box({}, ...one.lines.map((line) => box({}, said(line)))), id === opened ? {} : { maxHeight: "46px", overflow: "hidden" })),
        box({ ...MUTED, flex: "none", width: "88px", textAlign: "right" }, ago(one.ageS), one.times > 1 ? box({}, `${one.times} times`) : ""));
      row.addEventListener("click", () => { opened = id === opened ? "" : id; paint(true); });
      return row;
    });

  const NOT_YOURS = "Not meant for you: do not pass them on. The station keeps none of them.";
  const unopened = () => (store.data.acars.old ? "The firmware of the radio is too old for this." : store.data.can.acars);

  /** In the place of the last receiver. Its old page is behind a key, because the radio still has the APRS stations. */
  function acars() {
    const lines = planes();
    const list = last().use ? styled(key(last().use === "APRS" ? "APRS list" : last().use, () => { behind = true; paint(true); }, "small"), { flex: "none", margin: "0" }) : "";
    return [line(), box({ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "12px", minHeight: "42px", padding: "10px 2px 8px 0", borderBottom: "1px solid var(--ink)", flex: "none", ...MUTED },
      tools.el("span", "", `${receivers().slice(0, -1).map((s) => s.label).join(", ")}${last().use === "APRS" ? " and APRS" : ` and ${last().label}`} pause until you leave ACARS${opens("Home") ? "" : " on the radio"}.`), box({ display: "flex", gap: "8px", flex: "none" }, list, opener("Leave ACARS", "Home", "small", { flex: "none", margin: "0" }))),
    complaint(),
    lines.length ? many(lines) : tools.el("p", "hint", "No message yet."), tools.el("p", "note", NOT_YOURS)];
  }

  /** Why something did not work, or cannot work now. */
  function hurdle(s) {
    const { message, tune: may, radio } = store.data;
    return message || (!may ? "Tuning is switched off." : s.locked && !s.use ? s.locked : s.sends || radio.sends ? "The radio is transmitting." : "");
  }

  /** The radio saves its battery and does much less. Without this, it would look as if nobody was there. */
  function saver() {
    const { radio } = store.data;
    const active = receivers().find((s) => s.number === radio.active);
    return radio.saves ? `Low Power Mode${isNumber(radio.percent) ? ` at ${radio.percent} %` : ""}: only ${active ? active.label : "one receiver"} receives, in short bursts.` : "";
  }

  /** What stays on the page as long as it is so: that mode, or before it comes, that the battery needs the charger. */
  function notice() {
    const { weak, percent, saver: level } = store.data.radio;
    return saver() || (!weak ? "" : `Radio battery ${isNumber(percent) ? `${percent} %` : "low"}. Charge it${level && percent >= level ? `: below ${level} %, Low Power Mode leaves only one receiver on.` : "."}`);
  }

  function page() {
    const s = chosen();
    if (flying() && s === last() && !behind) return acars();
    return s.use === "APRS" && store.data.aprs ? aprs(s) : s.use === "Pager" && store.data.pages ? pager(s) : single(s);
  }

  function keys(s) {
    const { can, tune: may } = store.data;
    const locked = !may || Boolean(s.locked) || s.sends;
    const wish = (what) => () => ask({ receiver, ...what });
    const small = (name, action, off = locked) => styled(key(name, action, "word", off), { height: upright() ? (document.querySelector("#bar.many") ? "44px" : "50px") : can.pictures ? "40px" : "48px", padding: "0", fontSize: "16px" }); // six rows have to fit, also below two lines of names
    const step = s.channel === null ? "Step" : "Channel";
    const ends = [can.off ? small(s.off ? "Switch on" : "Switch off", wish({ do: "off", on: !s.off }), locked || s.scans) : "", can.rest ? small("Let go", () => ask({ do: "rest", on: true }), false) : ""].filter(Boolean);
    const pair = [can.channel ? small("Channels", () => { // a receiver that is tuned by frequency has no zone, so the list opens where it was, or at the first one
      const { zones, zone } = store.data;
      openZone(s.zone ?? (zone !== null && zones.some(([number]) => number === zone) ? zone : zones.length ? zones[0][0] : null));
      go("channels")();
    }) : "", can.frequency ? small("Frequency", go("type")) : ""].filter(Boolean);
    return box({ display: "grid", gridTemplateColumns: "1fr 1fr", gap: can.pictures ? "6px 8px" : "8px", alignContent: "start", padding: "2px" },
      can.step ? small(`▲ ${step}`, wish({ do: "step", by: 1 })) : "", can.zone ? small(s.channel === null ? "Band ▸" : "Zone ▸", wish({ do: "zone", by: 1 })) : "",
      can.step ? small(`▼ ${step}`, wish({ do: "step", by: -1 })) : "", can.zone ? small(s.channel === null ? "◂ Band" : "◂ Zone", wish({ do: "zone", by: -1 })) : "",
      can.scan ? small(s.scans ? "Stop" : "Scan", wish({ do: "scan", on: !s.scans }), locked || s.off) : "", can.mute ? small(s.muted ? "Sound" : "Mute", wish({ do: "mute", on: !s.muted }), !may || s.sends || s.off) : "",
      ...(!can.scope || !may ? pair : [box({ gridColumn: "1 / -1", display: "grid", gridTemplateColumns: "minmax(0, 8fr) minmax(0, 9fr) minmax(0, 6fr)", gap: "8px" }, ...pair, small("Scope", openScope(s), false))]),
      ...(can.dry && may ? [box({ gridColumn: "1 / -1", display: "grid", gridTemplateColumns: ends.length > 1 ? "minmax(0, 5fr) minmax(0, 4fr) minmax(0, 4fr)" : "1fr 1fr", gap: "8px" }, ...ends, dryKey(small("Dry TX", go("dry"), false)))] : ends),
      can.pictures ? styled(small(store.data.receiving ? "Picture coming" : fresh() ? "New picture" : "Pictures", go("pictures"), false), can.gps ? {} : { gridColumn: "1 / -1" }) : "",
      can.gps ? styled(small("GPS", () => { where = null; go("gps")(); lookUp().then(() => paint()); }, false), can.pictures ? {} : { gridColumn: "1 / -1" }) : "");
  }

  const LOWEST_DBM = -130; // the bars of the scope go from here
  const HIGHEST_DBM = -50; // to here
  const FALLS = 90; // so many sweeps at most
  const BUSY = 10; // so many dB above the noise is a signal
  const FINGER = 14; // pixels to each side
  // The waterfall in the colours of the station, from the noise to the strongest: at night each brighter than the one before, by day each darker.
  const NIGHT = [[26, 25, 23], [98, 46, 18], [180, 76, 18], [239, 108, 26], [242, 183, 5], [253, 252, 249]];
  const DAY = [[243, 241, 235], [245, 208, 96], [240, 150, 20], [222, 92, 20], [150, 48, 10], [30, 29, 27]];
  const wide = (hertz) => (hertz >= 1e6 ? `${hertz / 1e6} MHz` : `${hertz / 1e3} kHz`);
  const level = (dbm) => `${dbm} dBm`.replace("-", "−");

  function openScope(s) {
    return () => {
      const { steps, bars } = store.data.can.scope;
      [marked, peaks, falls] = [null, null, []];
      fingers.clear(); // one that was still down when the page went away
      slide = null;
      const again = goal && Math.abs(s.frequency - goal.centre) <= goal.step * bars / 2; // back from listening: the same part of the band
      aimScope(again ? goal.centre : s.frequency || 145000000, again ? goal.step : broadcast(s) ? steps[steps.length - 1] : steps[1]);
      store.data.scope = null;
      go("scope")();
    };
  }

  /** What the picture is drawn from. While the scope pauses, or the radio is on its way to another part of the band, its last sweep stays, so a second swipe has something to hold. */
  const pictured = () => {
    const now = store.data && store.data.scope;
    const waits = now ? !now.bars && !now.why : store.data && hearing;
    return waits && falls.length ? falls[0] : now || null;
  };

  const sweepPicture = document.createElement("canvas");
  Object.assign(sweepPicture.style, { display: "block", position: "absolute", inset: "0", width: "100%", height: "100%", touchAction: "none", cursor: "crosshair" });
  sweepPicture.setAttribute("role", "img");

  /** What the picture shows: what somebody has just asked for, also while the radio is still on its way there. Under a finger it moves along. */
  let slide = null;
  const sightOf = (now) => slide || sight || now;
  /** Where a frequency is in the picture, in pixels. */
  const pixel = (seen, now, width, frequency) => ((frequency - seen.centre) / seen.step / now.bars + 0.5) * width + width / now.bars / 2;
  const barOf = (one, frequency) => Math.round((frequency - one.centre) / one.step + one.bars / 2);

  /** The bars, the frequencies under them, and the waterfall with the height of a line. */
  function partsOf(height) {
    const top = Math.round((height - 20) * 0.5);
    return { top, below: top + 20, line: Math.max(2, (height - top - 20) / FALLS) };
  }

  const fingers = new Map();
  let swiped = false; // no tap any more
  const spot = () => {
    const all = [...fingers.values()].slice(0, 2);
    return { x: all.reduce((sum, [x]) => sum + x / all.length, 0), apart: all.length > 1 ? Math.hypot(all[0][0] - all[1][0], all[0][1] - all[1][1]) : 0 };
  };
  sweepPicture.addEventListener("pointerdown", (event) => {
    swiped = fingers.size > 0;
    fingers.set(event.pointerId, [event.offsetX, event.offsetY]);
    sweepPicture.setPointerCapture(event.pointerId);
  });
  sweepPicture.addEventListener("pointermove", (event) => {
    const now = pictured();
    if (!fingers.has(event.pointerId) || !now || !now.bars) return;
    const before = spot();
    const [x, y] = fingers.get(event.pointerId);
    if (!swiped && Math.hypot(event.offsetX - x, event.offsetY - y) < 8) return; // a finger is never quite still
    swiped = true;
    fingers.set(event.pointerId, [event.offsetX, event.offsetY]);
    const after = spot();
    const { centre, step } = sightOf(now);
    const { steps } = store.data.can.scope;
    const width = sweepPicture.clientWidth;
    const next = before.apart > 10 && after.apart > 10 ? Math.min(steps[steps.length - 1], Math.max(steps[0], step * before.apart / after.apart)) : step;
    slide = { centre: centre + now.bars * ((before.x / width - 0.5) * step - (after.x / width - 0.5) * next), step: next }; // what is under the finger stays there
    drawScope();
  });
  for (const end of ["pointerup", "pointercancel"]) sweepPicture.addEventListener(end, (event) => {
    fingers.delete(event.pointerId);
    if (fingers.size || !slide) return;
    const now = pictured();
    const to = slide;
    slide = null;
    if (!now || now.centre === null || end === "pointercancel") return void paint(true);
    const from = sightOf(now);
    const step = store.data.can.scope.steps.reduce((best, one) => (Math.abs(Math.log(one / to.step)) < Math.abs(Math.log(best / to.step)) ? one : best));
    aimScope(from.centre + Math.round((to.centre - from.centre) / step) * step, step); // in whole bars, so that the channels stay in the middle of theirs
    keepScope();
    paint(true);
  });
  sweepPicture.addEventListener("click", (event) => {
    const now = pictured();
    if (swiped || !now || !now.bars || !falls.length) return;
    const [seen, width, x] = [sightOf(now), sweepPicture.clientWidth, event.offsetX];
    const far = (frequency) => Math.abs(pixel(seen, now, width, frequency) - x);
    if (marked !== null && far(marked) <= FINGER) return void (hearing && hearing.frequency === marked ? goOn() : hearIt()); // the second tap on it
    const { below, line } = partsOf(sweepPicture.clientHeight);
    const one = falls[event.offsetY < below ? 0 : Math.floor((event.offsetY - below) / line)] || falls[0]; // in the waterfall, the sweep under the finger: the signal can be gone by now
    const near = signals(one).map((i) => frequencyOf(one, i)).filter((frequency) => far(frequency) <= FINGER); // a finger is wider than a signal
    marked = near.length ? near[0] : frequencyOf(one, barOf(one, seen.centre + (Math.floor(x / width * now.bars) - now.bars / 2) * seen.step));
    paint(true);
  });

  /** The frequency of a bar, or of the known channel in it, because a wide bar is not exact. */
  function frequencyOf(now, bar) { // `now` is a sweep
    const middle = now.centre + (bar - now.bars / 2) * now.step;
    const known = ((pictured() || now).names || []).filter(([frequency]) => barOf(now, frequency) === bar).sort((a, b) => Math.abs(a[0] - middle) - Math.abs(b[0] - middle));
    return known.length ? known[0][0] : middle;
  }

  /** The bars that stand out of the noise and above their neighbours, the strongest first. */
  function signals(now) {
    if (!isNumber(now.noise)) return [];
    const level = (i) => (isNumber(now.levels[i]) ? now.levels[i] : -Infinity);
    return now.levels.map((_, i) => i).filter((i) => level(i) >= now.noise + BUSY && level(i) >= level(i - 1) && level(i) > level(i + 1)).sort((a, b) => level(b) - level(a));
  }

  const deaf = (s) => Boolean(s.locked) || s.sends || s.scans;

  /** The receiver goes to the marked signal, and this page stays. The scope pauses, because the radio cannot do both. */
  function hearIt() {
    if (marked === null || deaf(chosen())) return;
    [hearing, scopeTold] = [{ frequency: marked, at: Date.now() }, 0];
    store.data.message = "";
    keepScope();
    paint(true);
  }

  /** The scope measures again, the same part of the band. */
  function goOn() {
    const { centre, step } = falls[0] || goal;
    aimScope(centre, step);
    keepScope();
    paint(true);
  }

  /** To the marked signal for good, and to the page of the receiver. The station ends the scope by itself before it tunes. */
  function tuneScope() {
    if (marked === null || deaf(chosen())) return;
    scoping = false;
    ask({ do: "frequency", receiver, frequency: marked });
    go("receiver")();
  }

  const colourOf = (name) => { // as the page shows it, day or night
    const probe = styled(document.createElement("i"), { color: name, display: "none" });
    root.append(probe);
    const parts = (getComputedStyle(probe).color.match(/[\d.]+/g) || [0, 0, 0]).slice(0, 3).map(Number);
    probe.remove();
    return parts;
  };

  /** Above, the last sweep as bars. Below, the ones before it, a line for each, with the newest at the top. */
  function drawScope() {
    const now = pictured();
    const [width, height] = [sweepPicture.clientWidth, sweepPicture.clientHeight];
    if (!sweepPicture.isConnected || !width || !height) return;
    const sharp = window.devicePixelRatio || 1;
    [sweepPicture.width, sweepPicture.height] = [Math.round(width * sharp), Math.round(height * sharp)];
    const pen = sweepPicture.getContext("2d");
    pen.scale(sharp, sharp);
    pen.font = `13px ${getComputedStyle(root.parentElement).fontFamily}`;
    const [empty, green, ink, faint, quiet] = ["var(--panel)", GREEN, "var(--ink)", "var(--line)", "var(--muted)"].map(colourOf);
    const rgb = (parts) => `rgb(${parts.map(Math.round).join(" ")})`;
    const mix = (a, b, share) => a.map((value, i) => value + (b[i] - value) * share);
    const share = (dbm) => Math.min(1, Math.max(0, (dbm - LOWEST_DBM) / (HIGHEST_DBM - LOWEST_DBM)));
    const heat = empty[0] > 128 ? DAY : NIGHT;
    const tint = (dbm, noise) => {
      const at = Math.min(0.9999, Math.max(0, (dbm - noise) / (HIGHEST_DBM - noise))) * (heat.length - 1);
      return rgb(mix(heat[Math.floor(at)], heat[Math.floor(at) + 1], at % 1));
    };
    const { top, below, line } = partsOf(height);
    pen.fillStyle = rgb(empty);
    pen.fillRect(0, 0, width, top);
    pen.fillStyle = rgb(heat[0]);
    pen.fillRect(0, below, width, height - below);
    if (!now || !now.bars) return;
    const seen = sightOf(now);
    const last = falls[0]; // it stays until the radio has measured the new part of the band
    const at = (frequency) => pixel(seen, now, width, frequency);
    const wideOf = (one) => width / now.bars * one.step / seen.step;
    const left = (one, i) => at(one.centre + (i - one.bars / 2) * one.step) - wideOf(one) / 2;
    const y = (dbm) => top - share(dbm) * (top - 4);
    pen.textBaseline = "middle";
    pen.fillStyle = rgb(faint);
    for (let dbm = -110; dbm < HIGHEST_DBM; dbm += 20) pen.fillRect(0, Math.round(y(dbm)), width, 1);
    const trace = (one, colour, thick, filled) => { // what was not measured stays a gap
      const { levels } = one;
      for (let i = 0; i < levels.length; i += 1) {
        if (!isNumber(levels[i])) continue;
        const first = i;
        while (i + 1 < levels.length && isNumber(levels[i + 1])) i += 1;
        const path = new Path2D();
        path.moveTo(left(one, first), y(levels[first]));
        for (let bar = first; bar <= i; bar += 1) path.lineTo(left(one, bar + 0.5), y(levels[bar]));
        path.lineTo(left(one, i + 1), y(levels[i]));
        if (filled) {
          const area = new Path2D(path);
          area.lineTo(left(one, i + 1), top);
          area.lineTo(left(one, first), top);
          pen.fillStyle = rgb(mix(empty, colour, 0.3));
          pen.fill(area);
        }
        [pen.strokeStyle, pen.lineWidth, pen.lineJoin] = [rgb(colour), thick, "round"];
        pen.stroke(path);
      }
    };
    if (holds && peaks) trace(peaks, mix(empty, quiet, 0.75), 1, false);
    if (last) trace(last, green, 2, true);
    if (last && isNumber(last.noise)) { // what is above this line is a signal
      pen.fillStyle = rgb(quiet);
      for (let x = 0; x < width; x += 8) pen.fillRect(x, Math.round(y(last.noise + BUSY)), 4, 1);
    }
    pen.fillStyle = rgb(quiet);
    for (let dbm = -110; dbm < HIGHEST_DBM; dbm += 20) pen.fillText(String(dbm).replace("-", "−"), 4, y(dbm) - 8);
    falls.forEach((one, row) => { // what was measured before somebody moved it stays at its own frequency
      if (below + row * line < height) one.levels.forEach((dbm, i) => { if (isNumber(dbm)) { pen.fillStyle = tint(dbm, one.noise); pen.fillRect(left(one, i), below + row * line, wideOf(one) + 0.5, line + 0.5); } });
    });
    pen.fillStyle = rgb(heat[heat.length - 1]); // how long ago it was
    for (let s = 15, free = below + 10; falls.length && s <= 120; s += 15) {
      const row = falls.findIndex((one) => falls[0].at - one.at >= s * 1000);
      const at = below + row * line;
      if (row < 0 || at > height - 8) break;
      if (at < free) continue;
      pen.fillRect(0, Math.round(at), 6, 1);
      pen.fillText(s < 60 ? `${s} s` : `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ""}`, 9, at);
      free = at + 18;
    }
    pen.fillStyle = rgb(ink);
    for (const [place, x, align] of [[0, 2, "left"], [0.25, width / 4, "center"], [0.5, width / 2, "center"], [0.75, width * 0.75, "center"], [1, width - 2, "right"]]) {
      if (width < 520 && place % 0.5) continue;
      pen.textAlign = align;
      pen.fillText(mhz(Math.round((seen.centre + Math.round((place - 0.5) * now.bars) * seen.step) / 10) * 10), x, top + 11);
    }
    const here = chosen();
    const taken = [];
    const sign = (x, text) => { // the names stand in one line at the top, each only where there is room
      const half = pen.measureText(text).width / 2 + 5;
      const middle = Math.min(width - half, Math.max(half + 34, x)); // the scale is on the left
      if (x < 0 || x > width || taken.some(([from, to]) => middle - half < to && middle + half > from)) return;
      taken.push([middle - half, middle + half]);
      pen.fillText(text, middle, 10);
    };
    pen.textAlign = "center";
    pen.fillStyle = rgb(quiet);
    for (const [frequency] of now.names || []) pen.fillRect(Math.round(at(frequency)), top - 4, 1, 4); // a known channel
    pen.fillStyle = rgb(ink);
    for (const i of last ? signals(last) : []) {
      const known = (now.names || []).find(([frequency]) => frequency === frequencyOf(last, i));
      if (known) sign(at(known[0]), known[1]);
    }
    if (here.frequency && at(here.frequency) >= 0 && at(here.frequency) <= width) { // where the receiver is tuned to
      const x = Math.round(at(here.frequency));
      for (let row = 20; row < top; row += 6) pen.fillRect(x, row, 1, 3);
      pen.fillText(here.label, Math.min(width - 6, x + 8), top - 12);
    }
    if (marked !== null) {
      const x = Math.round(at(marked));
      const dbm = last ? last.levels[barOf(last, marked)] : null;
      pen.fillStyle = rgb(ink); // an arrow onto it, so that the signal itself stays in sight
      pen.fillRect(x - 1, 20, 2, Math.max(0, (isNumber(dbm) ? y(dbm) : top) - 27));
      pen.beginPath();
      const tip = Math.max(28, (isNumber(dbm) ? y(dbm) : top) - 1);
      pen.moveTo(x - 6, tip - 8);
      pen.lineTo(x + 6, tip - 8);
      pen.lineTo(x, tip);
      pen.fill();
    }
  }

  /** How strong everything is around one frequency. It only receives. */
  function scope() {
    const s = chosen();
    const { can, tune: may, message } = store.data;
    const now = hearing ? pictured() : store.data.scope;
    const back = key("Back", go("receiver"), "small");
    if (!may || !can.scope) return [title("Scope", back), tools.el("p", "text", "This radio sends no scope to the station.")];
    const { steps, bars } = can.scope;
    const { centre, step } = sight || (now && now.centre !== null ? now : goal || { centre: s.frequency, step: steps[1] });
    if (now && now.levels.length && (!falls.length || falls[0].count !== now.count || falls[0].centre !== now.centre)) {
      falls = [{ ...now, at: Date.now() }, ...falls].slice(0, FALLS);
      const same = peaks && peaks.centre === now.centre && peaks.step === now.step;
      peaks = { centre: now.centre, step: now.step, bars: now.bars, levels: now.levels.map((dbm, i) => (same && isNumber(peaks.levels[i]) && !(dbm > peaks.levels[i]) ? peaks.levels[i] : dbm)) };
    }
    if (marked !== null && Math.abs(marked - centre) > step * bars / 2) marked = null;
    const ready = Boolean(now && now.levels.length);
    const bar = ready && marked !== null ? barOf(now, marked) : -1;
    const name = bar < 0 ? null : (now.names || []).find(([frequency]) => frequency === marked);
    const found = ready ? signals(now) : [];
    const next = found[(found.indexOf(bar) + 1) % found.length]; // the strongest, then the one after it
    const at = steps.indexOf(step);
    const aimed = (middle, next) => () => { aimScope(middle, next); keepScope(); paint(true); };
    const small = (name, action, off = false, className = "word", spoken = "") => {
      const button = styled(key(name, action, className, off), { height: "48px", padding: "0", fontSize: "16px", minWidth: "0" });
      if (spoken) button.setAttribute("aria-label", spoken);
      return button;
    };
    const keys = box({ display: "grid", gridTemplateColumns: `repeat(${upright() ? 3 : 6}, minmax(0, 1fr))`, gap: "8px", padding: "2px", marginTop: "8px", flex: "none" },
      small("◂ Lower", aimed(centre - step * bars / 2, step), false, "word", "Lower"), small("Higher ▸", aimed(centre + step * bars / 2, step), false, "word", "Higher"), small(found.includes(bar) ? "Next signal" : "Strongest", () => { marked = frequencyOf(now, next); paint(true); }, !found.length || sight !== null), // not out of the picture from before the last tap
      small("Narrower", aimed(marked ?? centre, steps[at - 1]), at < 1), small("Wider", aimed(centre, steps[at + 1]), at < 0 || at > steps.length - 2),
      small(`Tune ${s.label}`, tuneScope, marked === null || deaf(s), "word main"));
    const there = hearing && !hearing.lost && hearing.came && Math.abs(s.frequency - hearing.frequency) < 100;
    const heard = hearing && now && (now.names || []).find(([frequency]) => frequency === hearing.frequency);
    const words = hearing ? [tools.el("strong", "", `${mhz(hearing.frequency)} MHz`), heard ? styled(tools.el("span", "", said(heard[1])), cut) : "", ...(hearing.lost ? [tools.el("span", "warn", message || `${s.label} is not there any more.`)]
      : [tools.el("span", "", !there ? "One moment." : s.muted ? `${s.label} is muted` : !s.open ? "Quiet now" : isNumber(s.signal) ? level(s.signal) : "You hear it")])]
      : now && now.why ? [tools.el("span", "warn", now.why)] : message ? [tools.el("span", "warn", message)] : !ready ? [tools.el("span", "", "One moment.")]
      : isNumber(now.listens) ? [tools.el("span", "", `The radio listens to ${mhz(now.listens)} MHz.`)]
        : marked !== null ? [tools.el("strong", "", `${mhz(marked)} MHz`), name ? styled(tools.el("span", "", said(name[1])), cut) : "", tools.el("span", "", isNumber(now.levels[bar]) ? level(now.levels[bar]) : "")] : [tools.el("span", "", "Tap a signal.")];
    const hold = key("Peaks", () => { [holds, peaks] = [!holds, null]; paint(true); }, holds ? "small on" : "small");
    hold.setAttribute("aria-pressed", String(holds));
    sweepPicture.setAttribute("aria-label", ready ? `Band scope around ${mhz(now.centre)} MHz` : "Band scope");
    requestAnimationFrame(drawScope); // now it is on the page
    return [title("Scope", now && now.why ? key("Try again", aimed(centre, step), "small") : "", hearing ? key("Go on", goOn, "small") : marked !== null && !deaf(s) ? key("Hear it", hearIt, "small") : "", hold, back),
      box({ display: "flex", flexWrap: upright() ? "wrap" : "nowrap", justifyContent: "space-between", alignItems: "baseline", gap: "2px 16px", fontSize: "18px", lineHeight: "1.4", marginTop: "6px", flex: "none" }, box({ display: "flex", gap: "12px", ...(upright() ? { flex: "1 0 100%" } : { minWidth: "0" }) }, ...words),
        box({ ...MUTED, flex: "none" }, hearing ? "The scope pauses" : [ready && isNumber(now.noise) ? `Noise ${level(now.noise)}` : "", `${wide(step * bars)} wide`].filter(Boolean).join(", "))),
      box({ position: "relative", flex: "1", minHeight: "120px", marginTop: "4px" }, sweepPicture), keys,
      tools.el("p", "note", hearing ? `Tap the signal again, and the scope goes on. Back puts ${s.label} where it was.` : marked !== null && !deaf(s) ? `Tap the signal again to hear it. Tune ${s.label} stays there.` : "While this page is open, the radio only measures. You hear nothing, and APRS pauses.")];
  }

  /** It is dark while the radio holds its transmitter at zero, so nobody wonders why nobody answers. */
  function dryKey(button) {
    if (!store.data.radio.dry) return button;
    button.setAttribute("aria-label", "Dry TX, on");
    return styled(button, { background: "var(--ink)", color: "var(--bg)" });
  }

  /** Dry TX: the radio sends without power, for tests. It goes on from here, and off only on the radio. */
  function dry() {
    const { can, radio, tune: may, message } = store.data;
    const top = title("Dry TX", key("Back", go("receiver"), "small"));
    const off = `To switch it off, use the radio: ${can.dry}, or switch the radio off and on. The station cannot do that.`;
    if (radio.dry) return [top, tools.el("p", "text", tools.el("strong", "", "It is on. "), "The radio holds the power of its transmitter at zero, so nobody hears you."), tools.el("p", "text", off)];
    if (!may || !can.dry) return [top, tools.el("p", "text", "It cannot be switched on from here.")];
    return [top, tools.el("p", "text", "For tests: the radio does everything as if it were sending, but holds the power at zero. Nobody hears you then."), tools.el("p", "text", off),
      styled(key("Switch it on", () => { ask({ do: "dry", receiver, on: true }); store.data.message = ""; paint(true); }, "word main", Boolean(radio.sends)), { height: "60px", width: "240px", marginTop: "14px" }),
      message ? complaint() : radio.sends ? tools.el("p", "text", "The radio is transmitting.") : ""];
  }

  /** The mode is a key where the radio can change it, and only a word where not. */
  function sort(s) {
    const { can, tune: may } = store.data;
    const tone = s.tone ? `tone ${s.tone}` : "";
    const small = { height: "38px", margin: "-6px 0", padding: upright() ? "0 9px" : "0 12px" };
    const other = [threshold(s, "small", small), purpose(s, "small", small)];
    if (!can.mode || !s.mode || !may || s.locked || s.sends || s.scans || s.off) return box({ display: "flex", alignItems: "center", gap: "10px", flex: "none" }, [s.mode, tone].filter(Boolean).join(", "), ...other);
    const button = styled(key(`${s.mode} ▾`, go("mode"), "small"), small);
    button.setAttribute("aria-label", `Mode, ${s.mode}`);
    return box({ display: "flex", alignItems: "center", gap: "10px", flex: "none" }, tone, button, ...other);
  }

  /** The key to the squelch of a receiver. */
  function threshold(s, className, style) {
    const { can, tune: may } = store.data;
    if (!may || !can.squelch) return "";
    const button = styled(key("Squelch ▾", go("squelch"), className, s.sends || s.scans || s.off), style);
    button.setAttribute("aria-label", `Squelch of ${s.label}`);
    return button;
  }

  /** The level of the squelch, and the noise, which the radio tells only while its own page is open. */
  function squelch() {
    const s = chosen();
    const { can, squelch: found, message } = store.data;
    const now = found && found.receiver === s.number ? found : null;
    const ready = Boolean(now && isNumber(now.level));
    if (aim && ((ready && now.level === aim.level) || Date.now() - aim.at > 4000)) aim = null;
    const level = aim ? aim.level : ready ? now.level : null;
    const set = (i) => () => { [aim, told] = [{ level: i, at: Date.now() }, Date.now()]; ask({ do: "squelch", receiver: s.number, on: true, level: i }); paint(true); };
    const levels = Array.from({ length: can.squelch || 0 }, (_, i) => {
      const button = styled(key(String(i), set(i), i === level ? "on" : "", !ready), { height: upright() ? "58px" : "64px", padding: "0", fontSize: "22px", minWidth: "0", ...(i === level ? { background: "var(--ink)", color: "var(--bg)" } : {}) });
      button.setAttribute("aria-label", `Level ${i}`);
      return button;
    });
    const line = (name, value, note) => box({ display: "flex", alignItems: "baseline", gap: "12px", padding: "9px 0", borderBottom: "1px solid var(--line)", fontSize: "17px" },
      box({ flex: "none", width: upright() ? "96px" : "150px", color: "var(--muted)" }, name), styled(tools.el("b", "", value), { fontSize: "22px" }), tools.el("span", "", styled(tools.el("span", "", note), MUTED)));
    const why = (now && now.why) || (s.off || s.scans ? `Receiver ${s.label} ${s.off ? "is off" : "scans"}. Change that first.` : ready ? "" : message);
    const own = now && now.stored ? " This channel keeps a squelch of its own, so a new level is stored in the channel, on every receiver that uses it." : "";
    return [title(`Squelch of ${s.label}`, can.mute ? key(s.muted ? "Sound" : "Mute", () => ask({ do: "mute", receiver: s.number, on: !s.muted }), "small", s.sends) : "", key("Back", go("receiver"), "small")),
      box({ display: "grid", gridTemplateColumns: `repeat(${upright() ? 5 : 10}, minmax(0, 1fr))`, gap: "8px", padding: "2px", marginTop: "14px" }, ...levels),
      box({ display: "flex", justifyContent: "space-between", padding: "4px 4px 8px", ...MUTED }, tools.el("span", "", "0 always open"), tools.el("span", "", "9 only strong signals")),
      line("Noise floor", ready && isNumber(now.noise) ? `${now.noise} dBm`.replace("-", "−") : "–", ready && !isNumber(now.noise) ? "shown while the squelch is closed" : "while this page is open"),
      line("Signal", ready && now.signal ? now.signal : "–", ready ? (now.open ? "squelch open" : "squelch closed") : ""),
      why ? tools.el("p", "text", tools.el("span", "warn", why)) : !ready ? tools.el("p", "text", "One moment.")
        : tools.el("p", "text", now.sure ? `The radio shows its squelch page meanwhile, and ${s.label} is its active receiver.${own}` : "It was at 8 or 9 before. The radio does not tell which of the two. Choose the one that you want.")];
  }

  /** The key to what a receiver is used for, only at the one that can change it. */
  function purpose(s, className, style) {
    const { can, tune: may } = store.data;
    const changes = may && can.use && can.use.receiver === s.number;
    if (!changes && !(store.data.acars && s === last())) return "";
    const button = styled(key("Use ▾", () => { if (changes) askUses(s); go("use")(); }, className, s.sends), style);
    button.setAttribute("aria-label", `Use receiver ${s.label} for`);
    return button;
  }

  /** A channel, APRS or the pager. */
  function use() {
    const s = chosen();
    const { can, uses, tune: may, acars: air } = store.data;
    const back = key("Back", go("receiver"), "small");
    const wide = (name, about, tap, on, off) => styled(key([name, styled(tools.el("small", "", about), { color: "inherit", opacity: ".7", whiteSpace: "normal" })], tap, `wide${on ? " on" : ""}`, off), { height: air ? "48px" : "54px" });
    const plane = air && s === last() ? wide("ACARS", flying() ? `now, until you leave it${opens("Home") ? "" : " on the radio"}` : opens("ACARS") ? "messages of aircraft" : "open it on the radio", go("how"), flying(), false) : null;
    const alone = plane ? box({ display: "grid", padding: "2px", marginTop: "10px" }, plane) : null;
    if (flying() && plane) return [title(`Use receiver ${s.label} for`, back), alone, tools.el("p", "text", `The other uses come back when you leave ACARS${opens("Home") ? "" : " on the radio"}.`), opener("Leave ACARS", "Home", "word", { height: "56px", width: "240px", marginTop: "10px" }), complaint()];
    if (!may || !can.use || can.use.receiver !== s.number) return [title(`Use receiver ${s.label} for`, back), alone, tools.el("p", "text", "The rest cannot be changed from here.")];
    if (!uses || !uses.sends) return [title(`Use receiver ${s.label} for`, back), alone, tools.el("p", "hint", store.data.message || "One moment.")];
    const about = { Channel: "tune it like the others", APRS: "stations and messages", Pager: isNumber(uses.pager) ? `${mhz(uses.pager)} MHz` : "" };
    const list = can.use.as.map((name) => wide(name, about[name] || "", () => {
      if (name === uses.now) go("receiver")();
      else if (can.use.asks.includes(name)) go("sure")();
      else { ask({ do: "use", receiver: s.number, use: name }); go("receiver")(); }
    }, name === uses.now, s.sends));
    return [title(`Use receiver ${s.label} for`, back), box({ display: "grid", gap: "8px", padding: "2px", marginTop: "10px" }, ...list, plane || ""),
      tools.el("p", "text", can.use.as.includes(uses.now) ? "One at a time. Only APRS can send by itself, as it is set on the radio." : `Now it is used for ${uses.now}, which somebody has chosen on the radio.`)];
  }

  /** Where the pager listens: the two frequencies of DAPNET, or another one in the band of the radio amateurs. The station drops the pages of all others. */
  function paging() {
    const s = chosen();
    const { can, uses, tune: may } = store.data;
    const top = title("Frequency of the pager", key("Back", go("receiver"), "small"));
    if (!may || !can.use || !can.use.pager || can.use.receiver !== s.number || s.use !== "Pager") return [top, tools.el("p", "text", "It can be changed here while this receiver is a pager.")];
    if (!uses || !uses.sends) return [top, tools.el("p", "hint", store.data.message || "One moment.")];
    const line = (words, about, press, on) => styled(key([words, styled(tools.el("small", "", about), { color: "inherit", opacity: ".7", whiteSpace: "normal" })], press, `wide${on ? " on" : ""}`, s.sends), { height: "58px" });
    const list = can.use.pager.map(([frequency, about]) => line(`${mhz(frequency)} MHz`, about,
      () => { if (frequency !== uses.pager) ask({ do: "use", receiver: s.number, use: "Pager", pager: frequency }); go("receiver")(); }, frequency === uses.pager));
    const other = isNumber(uses.pager) && !can.use.pager.some(([frequency]) => frequency === uses.pager);
    if (can.use.pagerFrom) list.push(line("Another frequency", other ? `now ${mhz(uses.pager)} MHz` : "type it in", go("pagerType"), other));
    return [top, box({ display: "grid", gap: "10px", padding: "2px", marginTop: "14px" }, ...list),
      tools.el("p", "text", "DAPNET is the network of the radio amateurs. The station shows only pages in their 70 cm band.")];
  }

  /** ACARS is a page of the radio. This one goes on by itself as soon as it is open there. */
  function how() {
    if (flying()) { [view, behind] = ["receiver", false]; return page(); }
    if (opens("ACARS") && !store.data.acars.old) {
      return [title("Use for ACARS", key("Back", go("use"), "small")), tools.el("p", "text", `The station opens ACARS on the radio. Until you leave it again, ${receivers().map((s) => s.label).join(", ")} and APRS pause.`),
        opener("Open ACARS", "ACARS", "word main", { height: "60px", width: "240px", marginTop: "14px" }), complaint()];
    }
    return [title("Use for ACARS", key("Back", go("use"), "small")), tools.el("p", "text", unopened()), store.data.acars.old ? null : tools.el("p", "text", "This page then shows the messages by itself. To end it, press Back on the radio.")];
  }

  /** The question before APRS, with what the radio itself says that it will send. */
  function sure() {
    const s = chosen();
    const { uses } = store.data;
    if (!uses || !uses.sends) return use();
    const line = (text) => box({ fontSize: "18px", padding: "4px 0" }, text);
    return [title("Switch the radio to APRS?", key("Back", go("use"), "small")),
      tools.el("div", "list", styled(tools.el("b", "", "The radio then sends by itself:"), { display: "block", padding: "8px 0 4px", fontSize: "18px" }), ...uses.sends.map(line),
        uses.off.length ? line(`Off: ${uses.off.join(", ")}`) : "", uses.power ? line(`Power: ${uses.power}`) : "",
        box({ ...MUTED, padding: "6px 0" }, "This is set on the radio, and the station changes none of it. Sending needs a licence.")),
      box({ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", padding: "8px 2px 2px", flex: "none" }, styled(key("No", go("use"), "word"), { height: "54px" }), styled(key("Yes, APRS", go("pin"), "word main", s.sends), { height: "54px" }))];
  }

  /** The key to the channels that are saved on this frequency. */
  function loader(s) {
    const button = styled(key(upright() ? "Load ▾" : "Load channel ▾", go("saved"), "small"), { height: "38px", margin: "-6px 0", padding: upright() ? "0 9px" : "0 12px", flex: "none" });
    button.setAttribute("aria-label", `Load a channel of this frequency: ${nameOf(s.saved.channels[0])}${s.saved.count > 1 ? ` or ${s.saved.count - 1} more` : ""}`);
    return button;
  }

  /** What is saved on the frequency of a receiver, and what a channel would change. */
  function saved() {
    const s = chosen();
    if (!s.saved) { // it is on another frequency now, or a channel is loaded
      view = "receiver";
      return page();
    }
    const { can, tune: may } = store.data;
    const sends = (frequency, tone) => `sends on ${mhz(frequency)}, ${tone ? `tone ${tone}` : "no tone"}`;
    const list = s.saved.channels.map((one) => {
      const [channel, , zone, kind, out, tone] = one;
      const about = [zone, kind, isNumber(out) ? sends(out, tone) : ""].filter(Boolean).join(", ");
      const button = styled(key([box({ ...cut }, said(nameOf(one))), box({ fontSize: "15px", fontWeight: "400", opacity: ".75", ...cut }, about)],
        () => { ask({ do: "channel", receiver, channel }); go("receiver")(); }, "wide", !may || !can.channel || Boolean(s.locked) || s.sends), { height: "62px", minWidth: "0", display: "block", textAlign: "left", lineHeight: "1.3", fontSize: "19px", flex: "none" });
      return button;
    });
    return [title(`Saved on ${mhz(s.frequency)}`, key("Back", go("receiver"), "small")),
      tools.el("p", "text", `${s.label} is tuned by frequency${s.out ? `. It ${sends(s.out.frequency, s.out.tone)}` : ""}. Tap a channel to load it with its mode, tone and offset.`),
      many(box({ display: "grid", gap: "8px", padding: "2px", marginTop: "10px" }, ...list)),
      s.saved.count > 1 ? tools.el("p", "note", "Several channels have this frequency. The station cannot know which one you hear.") : ""];
  }

  /** FM, AM and the like for one receiver. */
  function mode() {
    const s = chosen();
    const list = (store.data.can.mode || []).map(([name, about]) => styled(key([name, styled(tools.el("small", "", about), { color: "inherit", opacity: ".7" })],
      () => { if (name !== s.mode) ask({ do: "mode", receiver, mode: name }); go("receiver")(); }, `wide${name === s.mode ? " on" : ""}`, Boolean(s.locked) || s.sends), { height: "58px", minWidth: "0" }));
    return [title(`Mode for ${s.label}`, key("Back", go("receiver"), "small")),
      box({ display: "grid", gridTemplateColumns: upright() ? "minmax(0, 1fr)" : "minmax(0, 1fr) minmax(0, 1fr)", gap: "10px", padding: "2px", marginTop: "14px" }, ...list),
      s.channel === null ? "" : tools.el("p", "text", "The channel stays as it is stored. The receiver leaves it and stays on its frequency, in the new mode. Channels brings you back."),
      tools.el("p", "text", "Look at the radio before you transmit afterwards: a frequency without its channel has another tone and offset.")];
  }

  /** A broadcast station has nobody to list. In place of the calls stands what it sends along. */
  function sentAlong({ air }) {
    const about = air ? [air.stereo ? tools.el("strong", "", "STEREO") : tools.el("span", "", "Mono"), tools.el("span", "", `${air.ratio} dB signal-to-noise`), tools.el("span", "", `${air.signal} dBµV`)]
      : [tools.el("span", "", "Stereo and text come while the radio shows its first page.")];
    return tools.el("div", "", box({ display: "flex", flexWrap: "wrap", gap: "2px 18px", borderTop: "1px solid var(--line)", paddingTop: "6px", ...MUTED }, ...about),
      air ? box({ marginTop: "6px", fontSize: "22px", lineHeight: "1.3", overflowWrap: "anywhere", ...(air.text ? {} : MUTED) }, air.text ? said(air.text) : "No text from this station") : "");
  }

  function single(s) {
    const why = hurdle(s);
    const { can, tune: may } = store.data;
    const calls = store.data.heard.filter((c) => c.receiver === s.number).slice(0, upright() && store.data.can.pictures ? 1 : notice() ? 2 : 3); // six rows of keys leave room for one
    const plan = store.data.follows;
    const time = plan && new Date(plan.until * 1000).toTimeString().slice(0, 5);
    const where = plan && plan.receiver === s.number ? `Follows ${plan.name} until ${time}` : s.channel === null ? (s.saved ? "Saved channel, not loaded" : "Tuned by frequency") : `Channel ${s.channel + 1}${s.zoneName ? `, ${s.zoneName}` : ""}`;
    const signal = s.open && isNumber(s.signal);
    const heard = broadcast(s) ? sentAlong(s) : tools.el("div", "", calls.map((c) => box({ display: "flex", gap: "10px", padding: "3px 0", borderTop: "1px solid var(--line)", fontSize: "16px" },
      box({ flex: "1", minWidth: "0", ...cut }, said(c.name || mhz(c.frequency))), box({ width: "56px" }, isNumber(c.signal) ? strength(c.signal) : "–"), box({ width: "54px" }, long(c.lastS)), box({ width: "88px", textAlign: "right", color: "var(--muted)" }, c.on ? "now" : ago(c.ageS)))),
      calls.length ? "" : box({ ...MUTED, borderTop: "1px solid var(--line)", paddingTop: "6px" }, "Nobody heard yet"));
    Object.assign(heard.style, { marginTop: "9px", cursor: "pointer" });
    const warning = notice() ? styled(tools.el("div", "warn", notice()), { fontSize: "16px", marginTop: "9px" }) : "";
    heard.addEventListener("click", go("log"));
    return [line(), box({ display: "grid", gridTemplateColumns: upright() ? "minmax(0, 1fr)" : "minmax(0, 1fr) 262px", gap: "12px 24px", alignContent: "start", flex: "1", minHeight: "0", marginTop: "10px" },
      box({ minWidth: "0" },
        box({ display: "flex", justifyContent: "space-between", gap: "12px", ...MUTED }, why ? styled(tools.el("span", "warn", why), { ...cut }) : s.saved && may && can.channel && !s.locked ? loader(s) : styled(tools.el("span", "", s.use || said(where)), cut), why ? "" : sort(s)),
        box({ display: "flex", alignItems: "baseline", gap: "12px", lineHeight: "1.15", height: "49px", margin: "1px 0 7px" }, styled(tools.el("span", "", ...inMhz(s.frequency, "17px")), { fontSize: mhz(s.frequency).length > 7 ? "34px" : "42px", fontWeight: "600", flex: "none" }),
          box({ flex: "1", minWidth: "0", fontSize: "21px", ...cut }, ...(s.name || s.saved ? named(s) : [])), styled(tools.el("span", "", signal ? strength(s.signal) : word(s)), { fontSize: signal ? "24px" : "19px", fontWeight: signal ? "600" : "400", flex: "none" }),
          signal ? styled(tools.el("span", "", `${s.signal} dBm`.replace("-", "−")), { ...MUTED, flex: "none" }) : ""),
        ...(broadcast(s) ? [] : [meter(s),
          box({ display: "flex", justifyContent: "space-between", fontSize: "14px", color: "var(--muted)", margin: "4px 0 3px" }, tools.el("span", "", "Last minute"), tools.el("span", "", "now")),
          minute(s, 34)]), warning, warning && upright() ? "" : heard), // no room for both above the keys
      keys(s))];
  }

  const seconds = (age) => (!isNumber(age) ? "" : age < 1 ? "now" : age < 60 ? `${age} s ago` : age < 3600 ? `${Math.round(age / 60)} min ago` : `${Math.round(age / 3600)} h ago`);

  async function lookUp() {
    try {
      const response = await fetch("/gps.json", { cache: "no-store" });
      const found = response.ok ? (await response.json()).radios.find((one) => one.radio === (number || "")) : null;
      where = found || { state: "stopped" };
    } catch {
      where = { state: "stopped" };
    }
  }

  function drawing(name, about, ...children) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [part_name, value] of Object.entries(about)) node.setAttribute(part_name, value);
    node.append(...children);
    return node;
  }

  const COLOURS = { GPS: "var(--third)", BeiDou: "var(--second)" };
  const colour = (system) => COLOURS[system] || "var(--muted)";

  /** North is up, and the middle is straight above. */
  function sky(satellites) {
    const [middle, radius] = [112, 94];
    const ring = (part) => drawing("circle", { cx: middle, cy: middle, r: radius * part, fill: "none", stroke: "var(--line)" });
    const letter = (text, x, y) => drawing("text", { x, y, "text-anchor": "middle", "font-size": 12, fill: "var(--muted)" }, text);
    const dots = satellites.filter(([, , , azimuth, height]) => isNumber(azimuth) && isNumber(height)).flatMap(([number, system, , azimuth, height]) => {
      const [far, turn] = [radius * (90 - height) / 90, azimuth * Math.PI / 180];
      const [x, y] = [middle + far * Math.sin(turn), middle - far * Math.cos(turn)];
      const left = x > middle + radius - 24;
      return [drawing("circle", system ? { cx: x, cy: y, r: 5, fill: colour(system) } : { cx: x, cy: y, r: 4.5, fill: "none", stroke: "var(--muted)", "stroke-dasharray": "2 2" }),
        drawing("text", { x: x + (left ? -8 : 8), y: y + 4, "font-size": 12, "text-anchor": left ? "end" : "start", fill: system ? "var(--ink)" : "var(--muted)" }, String(number))];
    });
    return drawing("svg", { viewBox: "0 0 224 224", width: 224, height: 200, role: "img", "aria-label": "Where the satellites are in the sky" }, ring(1), ring(2 / 3), ring(1 / 3),
      drawing("path", { d: `M${middle} ${middle - radius}V${middle + radius}M${middle - radius} ${middle}H${middle + radius}`, stroke: "var(--line)" }),
      letter("N", middle, 13), letter("S", middle, 220), letter("W", 8, 116), letter("E", 216, 116), ...dots);
  }

  /** How strong each one is. 50 dB-Hz fills the height. */
  function strengths(satellites) {
    return box({ display: "flex", gap: "5px", alignItems: "flex-end", height: "72px", marginTop: "4px" }, ...satellites.map(([number, system, signal]) =>
      box({ flex: "1", minWidth: "0", maxWidth: "40px", textAlign: "center", fontSize: "12px", lineHeight: "16px", color: system ? "var(--ink)" : "var(--muted)" },
        box({ height: `${Math.max(2, Math.min(50, signal) * 1.1)}px`, borderRadius: "2px 2px 0 0", background: system ? colour(system) : "var(--line)" }), String(number))));
  }

  /** Where the radio is, as far as it says: always the position, and the rest while it shows its own GPS pages. */
  function gps() {
    const back = key("Back", go("receiver"), "small");
    if (!where) return [title("GPS", back), tools.el("p", "hint", "One moment.")];
    const { state, gps: now, detail, sky: above, lat, lon, locator, hint, screen } = where;
    if (state !== "ready" || !now) return [title("GPS", tools.el("span", "state unknown", "Not known"), back), tools.el("p", "hint", state === "ready" ? "The radio has not said anything about its GPS yet." : "The radio does not answer.")];
    const satellites = above ? above.satellites : [];
    const seen = [above, detail].filter((one) => one && isNumber(one.seen)).sort((a, b) => a.ageS - b.ageS)[0];
    const count = seen && seen.ageS < 30 ? `${now.used} of ${seen.seen}` : now.used;
    const fix = { fix: `${now.fix} fix`.trim(), searching: "No fix yet", off: "Off" }[now.state] || "Not known";
    const degrees = (value, signs) => `${Math.abs(value).toFixed(4)}° ${signs[value < 0 ? 1 : 0]}`;
    const entry = (name, text, small = "") => styled(tools.row(name, styled(tools.el("div", "v", text, small ? tools.el("small", "", ` ${small}`) : null), { fontSize: "19px" })), { padding: "3px 0" });
    const old = detail && detail.ageS >= 30 ? seconds(detail.ageS) : "";
    const missing = [detail, above].map((one, i) => (one && one.ageS < 30 ? "" : screen[i])).filter(Boolean);
    const exact = [above, detail].filter((one) => one && isNumber(one.accuracy)).sort((a, b) => a.ageS - b.ageS)[0];
    const winds = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
    const size = (value, unit) => (detail && isNumber(value) ? [`${value} ${unit}`, old] : ["–"]);
    const lines = [entry("Position", isNumber(lat) ? `${degrees(lat, "NS")}, ${degrees(lon, "EW")}` : "–"), entry("Locator", locator || "–"),
      entry("Last position", now.from === "stored" ? "stored in the radio" : seconds(now.ageS) || "–"),
      entry("Accuracy", ...(exact ? [`±${exact.accuracy} m`, exact.ageS >= 30 ? seconds(exact.ageS) : ""] : ["–"])), entry("Height", ...size(detail && detail.height, "m")), entry("Speed", ...size(detail && detail.speed, "km/h")),
      entry("Direction", ...(!detail ? ["–"] : isNumber(detail.course) ? [`${detail.course}°`, old || winds[Math.round(detail.course / 45) % 8]] : [detail.still ? "not moving" : "–", detail.still ? old : ""]))];
    const on = store.data.page;
    const [className, style] = upright() ? ["word", { height: "46px", padding: "0 10px", fontSize: "16px", flex: "1" }] : ["small", {}];
    const doors = on === "GPS" || on === "Sky" ? [on === "GPS" ? opener("Satellites", "Sky", className, style) : opener("Height, speed", "GPS", className, style), opener("Leave GPS", "Home", className, style)]
      : [opener("Open on the radio", "GPS", className, style)];
    const keys = opens("GPS") && upright() ? box({ display: "flex", gap: "8px", padding: "2px", marginTop: "8px" }, ...doors) : ""; // lying, they stand at the top
    const dot = (system) => styled(tools.el("i", ""), { display: "inline-block", width: "9px", height: "9px", borderRadius: "50%", background: colour(system), margin: "0 5px 0 0" });
    const left = above ? box({ minWidth: "0" }, box({ display: "flex", justifyContent: "center" }, sky(satellites)), strengths(satellites),
      box({ ...MUTED, fontSize: "13px", marginTop: "2px" }, dot("GPS"), "GPS\u2003", dot("BeiDou"), "BeiDou\u2003", satellites.some(([, system]) => !system) ? "grey: not used" : "", above.ageS >= 30 ? `\u2003${seconds(above.ageS)}` : ""),
      keys || (missing.length && !opens("GPS") ? box({ ...MUTED, fontSize: "13px", ...cut }, `On the radio: ${missing[0]}`) : ""))
      : box({ minWidth: "0", paddingTop: "10px" }, ...(now.state === "off" ? [tools.el("p", "text", hint)] : [tools.el("p", "text", "The radio tells more while it shows its own GPS pages."), ...(opens("GPS") ? [] : missing.map((one) => tools.el("p", "text", one)))]), keys);
    return [title("GPS", tools.el("span", `state${now.state === "fix" ? "" : now.state === "off" ? " off" : " unknown"}`, now.state === "off" ? fix : `${fix}, ${count} satellites`), ...(upright() ? [] : doors), back), complaint(),
      tools.el("div", "list", box({ display: "grid", gridTemplateColumns: upright() ? "minmax(0, 1fr)" : "310px minmax(0, 1fr)", gap: "0 26px", marginTop: "2px" }, left, box({ minWidth: "0" }, ...lines)))];
  }

  function log() {
    const line = (c) => tools.el("div", "row who", tools.el("span", "name", tools.el("span", "", said(c.name || `${mhz(c.frequency)} MHz`))),
      styled(tools.el("span", "", c.label), { flexBasis: "30px" }), tools.el("span", "kind", mhz(c.frequency)), tools.el("span", "", isNumber(c.signal) ? strength(c.signal) : "–"),
      tools.el("span", "", long(c.lastS)), styled(tools.el("span", "", c.on ? "now" : ago(c.ageS)), { flexBasis: "96px" }));
    return [title("Heard", key("Back", go("receiver"), "small")),
      store.data.heard.length ? many(store.data.heard.slice(0, 100).map(line)) : tools.el("p", "hint", "Nothing heard yet. The list holds the last 24 hours, without sound.")];
  }

  const measured = ({ warmth, humidity, pressure }) =>
    [[warmth, "°C"], [humidity, "%"], [pressure, "hPa"]].filter(([value]) => isNumber(value)).map(([value, unit]) => `${value} ${unit}`).join(", ");

  /** The page of a receiver that the radio itself uses: a narrow top, and a list of what the radio has read. */
  function used(s, lines, empty, count, extra = "") {
    const { can, tune: may } = store.data;
    const why = hurdle(s);
    const narrow = upright() ? "74px" : "88px";
    if (extra) extra.style.width = narrow;
    const small = (name, action, off) => styled(key(name, action, "word", off), { height: "50px", padding: "0", width: narrow, fontSize: "16px" });
    return [line(),
      box({ display: "flex", gap: upright() ? "8px" : "14px", alignItems: "center", marginTop: "10px", paddingBottom: "8px", borderBottom: "1px solid var(--ink)", flex: "none" },
        box({ lineHeight: "1.2", flex: "none" }, box({ fontSize: "28px", fontWeight: "600" }, ...inMhz(s.frequency)), box({ fontSize: "14px", color: "var(--muted)" }, [s.mode, s.use].filter(Boolean).join(", "))),
        box({ flex: "1", minWidth: "0", visibility: upright() ? "hidden" : "visible" }, minute(s, 28), box({ display: "flex", justifyContent: "space-between", fontSize: "13px", color: "var(--muted)" }, tools.el("span", "", "Last minute"), tools.el("span", "", "now"))),
        purpose(s, "word", { height: "50px", padding: "0", width: narrow, fontSize: "16px" }), threshold(s, "word", { height: "50px", padding: "0", width: upright() ? "82px" : "104px", fontSize: upright() ? "15px" : "16px" }), extra, can.mute && !(may && can.squelch) ? small(s.muted ? "Sound" : "Mute", () => ask({ do: "mute", receiver, on: !s.muted }), !may || s.sends) : "", can.rest ? small("Let go", () => ask({ do: "rest", on: true }), false) : ""),
      lines.length ? many(lines) : tools.el("p", "hint", empty),
      tools.el("p", "note", why || notice() ? tools.el("span", "warn", why || notice()) : count)];
  }

  const letters = () => store.data.messages || [];
  const drift = (one) => (one.speed ? `${one.speed} km/h${one.course ? ` to ${one.course}` : ""}` : "");
  const breeze = ({ windFrom, windSpeed, gust }) => (isNumber(windSpeed) ? `${windSpeed} km/h${windFrom && windSpeed ? ` from ${windFrom}` : ""}${gust > windSpeed ? `, gusts ${gust} km/h` : ""}` : "");

  /** What is known of a station, for its page and for the map. */
  function facts(one) {
    const w = one.weather;
    return [["Kind", one.kind || "–"], ["Way", one.via], ["Speed", drift(one)], ["Height", isNumber(one.height) ? `${one.height} m` : ""], ["Weather", w ? measured(w) : ""], ["Wind", w ? breeze(w) : ""],
      ["Rain", w && isNumber(w.rain) ? `${w.rain} mm in an hour` : ""], ["Says", one.text]].filter(([, value]) => value);
  }

  const fate = (one) => ({ waiting: "sent, no answer yet", received: "received", trying: `sending again, try ${one.tries}`, failed: "not received", rejected: "rejected", stopped: "stopped" }[one.state] || "");

  function letter(one) {
    const state = one.incoming ? (one.state === "new" ? "new" : "") : fate(one);
    return box({ display: "flex", gap: "14px", padding: "9px 0", borderBottom: "1px solid var(--line)", fontSize: "17px", lineHeight: "1.35" },
      box({ flex: "1", minWidth: "0", overflowWrap: "anywhere" }, tools.el("small", "", one.incoming ? "From " : "To ", tools.el("b", "", said(one.name || "–")), state ? `, ${state}` : ""), tools.el("br"), said(one.text || "–")),
      box({ ...MUTED, flex: "none", width: "96px", textAlign: "right" }, isNumber(one.ageS) ? ago(one.ageS) : "earlier"));
  }

  /** The APRS messages to and from this radio. Only to read. */
  function messages() {
    const all = letters();
    return [title("APRS messages", key("Back", go("receiver"), "small")), all.length ? many(all.map(letter)) : tools.el("p", "hint", "No message yet."),
      tools.el("p", "note", "Answer on the radio. The station only reads, so a message stays new until you open it there.")];
  }

  /** The page Messages of the station, while this radio is chosen: the pages of the paging network, and the APRS messages.
      The messages of aircraft are a choice of their own, never among those for the owner. */
  function mailbox() {
    const air = store.data.acars;
    if (!air) kind = "All";
    const choice = air ? styled(tools.el("div", "", ["All", "APRS", "Pager", "ACARS"].map((name) => {
      const button = styled(key(name, () => { kind = name; paint(true); }, `small${name === kind ? " on" : ""}`), { height: "42px", margin: "0", padding: "0 18px", ...(name === kind ? { background: "var(--ink)", color: "var(--bg)" } : {}) });
      button.setAttribute("aria-pressed", String(name === kind));
      return button;
    })), { display: "flex", gap: "8px", padding: "12px 2px 8px", flex: "none" }) : null;
    if (kind === "ACARS") {
      const lines = planes();
      return [tools.head("Messages", null), choice, lines.length ? many(lines) : tools.el("p", "hint", flying() ? "No message yet." : `ACARS is not open. ${unopened()}`), lines.length ? tools.el("p", "note", NOT_YOURS) : null];
    }
    const [all, found] = [kind === "Pager" ? [] : letters(), kind === "APRS" ? [] : store.data.pages || []];
    const unread = all.filter((one) => one.incoming && one.state === "new").length;
    const part = (name, lines) => (lines.length ? [all.length && found.length ? styled(tools.el("div", "k", name), { marginTop: "10px" }) : "", ...lines] : []);
    return [tools.head("Messages", unread ? tools.el("span", "state new", `${unread} new`) : null), choice,
      all.length + found.length ? many(part("Pager", found.map(bleep)), part("APRS", all.map(letter)))
        : tools.el("p", "hint", store.data.messages ? "No message yet. Here you see the APRS messages to and from the radio, and the pages of the radio amateurs' network." : "This radio does not hand over its APRS messages."),
      all.length ? tools.el("p", "note", "Answer on the radio. A message stays new until you open it there.") : ""];
  }

  /** One APRS station, with all that it has told. */
  function about() {
    const one = ((store.data.aprs || {}).stations || []).find((other) => other.name === station);
    const back = key("Back", go("receiver"), "small");
    if (!one) return [title(said(station), back), tools.el("p", "hint", "Not heard in the last 24 hours.")];
    const written = letters().filter((other) => other.name === one.name);
    const row = ([name, value]) => box({ display: "flex", gap: "14px", padding: "9px 0", borderBottom: "1px solid var(--line)", fontSize: "18px", lineHeight: "1.35" }, box({ ...MUTED, flex: "none", width: "96px" }, name), box({ flex: "1", minWidth: "0", overflowWrap: "anywhere" }, said(value)));
    return [title(said(one.name), back), tools.el("div", "list", [["Heard", `${ago(one.ageS)}, ${one.times === 1 ? "once" : `${one.times} times`}`], ...(isNumber(one.km) ? [["Distance", `${one.km} km ${one.wind}`]] : []), ...facts(one)].map(row),
      written.length ? styled(tools.el("div", "k", "Messages"), { marginTop: "16px" }) : "", written.map(letter))];
  }

  /** The APRS stations that the radio has heard, newest first. */
  function aprs(s) {
    const { place, stations } = store.data.aprs;
    const about = (one) => [one.weather ? measured(one.weather) : "", one.text, drift(one)].filter(Boolean).join(", ") || "–";
    const unread = letters().filter((one) => one.incoming && one.state === "new").length;
    const mail = store.data.messages ? styled(key(unread ? `Mail, ${unread}` : "Mail", go("messages"), `word${unread ? " on" : ""}`), { height: "50px", padding: "0", width: "88px", fontSize: "16px" }) : "";
    if (mail) mail.setAttribute("aria-label", unread ? `APRS messages, ${unread} new` : "APRS messages");
    const open = (row, name) => { row.style.cursor = "pointer"; row.addEventListener("click", () => { station = name; go("station")(); }); return row; };
    return used(s, stations.map((one) => open(tools.el("div", "row who",
      tools.el("span", "name", tools.el("span", "", tools.el("b", "", said(one.name)), tools.el("br"), tools.el("small", "", said(about(one))))),
      tools.el("span", "kind", one.kind || "–"), place ? tools.el("span", "", isNumber(one.km) ? `${one.km} km ${one.wind}` : "–") : null,
      tools.el("span", "kind", said(one.via)), styled(tools.el("span", "", ago(one.ageS)), { flexBasis: "96px" })), one.name)),
    "No station heard yet.", stations.length ? `${stations.length} station${stations.length === 1 ? "" : "s"} heard in 24 hours` : "The radio decodes APRS, and the station lists what it has heard.", mail);
  }

  /** One page. The list may come from another receiver, too. */
  const bleep = (one) => box({ display: "flex", gap: "14px", padding: "9px 0", borderBottom: "1px solid var(--line)", fontSize: "17px", lineHeight: "1.35" },
    box({ flex: "1", minWidth: "0", overflowWrap: "anywhere" }, said(one.text || "–")), box({ ...MUTED, flex: "none", width: "72px", textAlign: "right" }, String(one.number)), box({ ...MUTED, flex: "none", width: "88px", textAlign: "right" }, ago(one.ageS)));

  /** The pages of the radio amateurs, newest first. */
  function pager(s) {
    const { pages, pagesGoOn, can, tune: may } = store.data;
    const here = may && can.use && can.use.pager && can.use.receiver === s.number;
    const other = here ? styled(key("Tune", () => { askUses(s); go("paging")(); }, "word", s.sends), { height: "50px", padding: "0", fontSize: "16px" }) : "";
    if (other) other.setAttribute("aria-label", "Frequency of the pager");
    return used(s, pages.map(bleep),
    `No page yet. The station shows only pages of the radio amateurs. Their network DAPNET is on 438.025 MHz in Austria and on 439.9875 MHz in most other countries. ${here ? "The key Tune changes the frequency." : "Set the frequency on the radio."}`, pages.length ? pagesGoOn ? `The newest ${pages.length} pages of radio amateurs. The radio can have more.` : `${pages.length} page${pages.length === 1 ? "" : "s"} of radio amateurs in 24 hours` : "The radio decodes the pages. APRS pauses meanwhile.", other);
  }

  const clock = (at) => {
    const date = new Date(at * 1000);
    const today = date.toDateString() === new Date().toDateString();
    return `${today ? "Today" : date.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${date.toTimeString().slice(0, 5)}`;
  };

  /** Two bytes a point, as the radio stores them. They are drawn point by point, so nothing has to open a picture file of a stranger. */
  function canvas(one) {
    if (points.has(one.id)) return points.get(one.id);
    const node = document.createElement("canvas");
    [node.width, node.height] = [320, one.lines];
    node.setAttribute("role", "img");
    node.setAttribute("aria-label", "Received picture");
    points.set(one.id, node);
    fetch(`${place()}/pictures/${one.id}`, { cache: "no-store" }).then(async (response) => {
      const raw = response.ok ? new DataView(await response.arrayBuffer()) : null;
      if (!raw || raw.byteLength !== 640 * one.lines) throw new Error("not a picture");
      const pen = node.getContext("2d");
      const image = pen.createImageData(320, one.lines);
      for (let i = 0; i < 320 * one.lines; i += 1) {
        const point = raw.getUint16(i * 2, true);
        image.data.set([(point >> 11) * 255 / 31, (point >> 5 & 63) * 255 / 63, (point & 31) * 255 / 31, 255], i * 4);
      }
      pen.putImageData(image, 0, 0);
    }).catch(() => points.delete(one.id)); // the next look tries again
    return node;
  }

  const fresh = () => (store.data.pictures || []).length > 0 && store.data.pictures[0].id !== seen;

  /** The pictures that the radio has received by SSTV, one at a time. */
  function pictures() {
    const { pictures: all, receiving, can } = store.data;
    const back = key("Back", () => { [picture, doomed] = [null, null]; go("receiver")(); }, "small");
    const coming = receiving ? "A picture is coming in." : "";
    if (!receiving) cut2 = false;
    const on = store.data.page === "SSTV";
    const open = opener(!on ? "Open SSTV" : cut2 ? "Tap again: ends the picture" : "Leave SSTV", on ? "Home" : "SSTV", "small");
    const s = chosen();
    const uses = open && !on && s ? `SSTV listens to the active receiver, so ${s.label} becomes that${s.use ? ", or another one while the radio holds it" : `. It is on ${mhz(s.frequency)} MHz now`}. The others pause.` : "";
    for (const id of points.keys()) if (!all.some((one) => one.id === id)) points.delete(id);
    if (!all.length) return [title("Pictures", open, back), tools.el("p", "hint", coming || (on ? "SSTV is open on the radio. No picture yet." : `No picture yet. ${uses || can.pictures || ""}`)), complaint(), coming ? null : tools.el("p", "note", "The radio decodes SSTV, and the station keeps the last 20 pictures.")];
    const at = Math.max(0, all.findIndex((one) => one.id === picture));
    const one = all[at];
    if (at === 0) seen = one.id;
    const wide = !upright();
    const to = (next) => () => { [picture, doomed] = [next === 0 ? null : all[next].id, null]; paint(true); };
    const small = (name, action, off = false, className = "word") => styled(key(name, action, className, off), { height: "50px", padding: "0", fontSize: "16px" });
    const drop = () => {
      if (doomed === one.id) { ask({ do: "picture-delete", id: one.id }); [picture, doomed] = [null, null]; } else doomed = one.id;
      paint(true);
    };
    const shown = styled(canvas(one), { display: "block", width: wide ? "auto" : "100%", height: wide ? "100%" : "auto", maxWidth: "100%", objectFit: "contain", objectPosition: "left top", minHeight: "0" });
    return [title("Pictures", open, back), complaint(), box({ display: "grid", gridTemplateColumns: wide ? "minmax(0, 1fr) 236px" : "minmax(0, 1fr)", gridTemplateRows: wide ? "minmax(0, 1fr)" : "auto auto", gap: "12px 24px", flex: "1", minHeight: "0", marginTop: "10px" },
      box({ minWidth: "0", minHeight: "0", overflow: "hidden" }, shown),
      box({ display: "flex", flexDirection: "column", minWidth: "0", fontSize: "17px", lineHeight: "1.45" },
        box({ fontSize: "21px", fontWeight: "600" }, clock(one.at)), box({}, one.frequency ? `${mhz(one.frequency)} MHz` : "Frequency unknown"), box({}, said(one.mode || "Mode unknown")),
        one.whole ? "" : styled(tools.el("div", "warn", "The signal was lost before the end."), { fontSize: "16px" }), coming ? box({ fontSize: "16px" }, coming) : "",
        box({ marginTop: "auto", paddingTop: "10px" }, box({ ...MUTED, marginBottom: "6px" }, at === 0 ? `Newest of ${all.length}` : `${at + 1} of ${all.length}`),
          box({ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px", padding: "2px" }, small("◂ Newer", to(at - 1), at === 0), small("Older ▸", to(at + 1), at === all.length - 1),
            styled(small(doomed === one.id ? "Tap again to delete" : "Delete", drop), { gridColumn: "1 / -1" })))))];
  }

  /** A list of equal things. The station puts keys for up and down beside it, and tells how many there are. */
  function many(...lines) {
    const node = tools.el("div", "list", ...lines);
    node.dataset.count = "";
    return node;
  }

  /** A line of keys that can be wider than the display. The arrows show that there is more, and move it for a mouse, too. */
  function sideways(keys, fresh) {
    const strip = styled(tools.el("div", "range threads", keys), { flex: "1", margin: "0", padding: "2px", order: "0" });
    const arrow = (sign, name, way) => { // at once: a smooth move ends where it is when the page is drawn again
      const button = styled(key(sign, () => strip.scrollBy({ left: way * strip.clientWidth * 0.8 }), "small"), { flex: "none", minWidth: "44px", height: "40px", margin: "0" });
      button.setAttribute("aria-label", name);
      return button;
    };
    const [back, more] = [arrow("◂", "Zones before", -1), arrow("▸", "More zones", 1)];
    const look = () => {
      const [at, last] = [strip.scrollLeft, strip.scrollWidth - strip.clientWidth];
      const wide = strip.scrollWidth > strip.parentNode.clientWidth + 1; // measured without the arrows, or they would come and go
      for (const button of [back, more]) button.style.display = wide ? "" : "none";
      [back.disabled, more.disabled] = [at < 2, at > last - 2];
      const fade = (on) => (on ? "transparent, #000 36px" : "#000, #000 36px");
      strip.style.maskImage = wide ? `linear-gradient(to right, ${fade(at >= 2)}), linear-gradient(to left, ${fade(at <= last - 2)})` : "";
      strip.style.maskComposite = "intersect";
    };
    strip.addEventListener("scroll", look);
    strip.addEventListener("wheel", (event) => { // the wheel of a mouse only knows up and down
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
      event.preventDefault();
      strip.scrollLeft += event.deltaY;
    }, { passive: false });
    requestAnimationFrame(() => { // now it is on the page
      const on = strip.querySelector(".on");
      if (on && fresh) strip.scrollLeft = on.offsetLeft + on.offsetWidth / 2 - strip.offsetLeft - strip.clientWidth / 2;
      look();
    });
    return box({ display: "flex", alignItems: "center", gap: "8px", margin: "10px 0 8px", flex: "none" }, back, strip, more);
  }

  // The dial of the page Channels, like the scale of an old radio: the saved channels of one zone by name, and a needle for each receiver.
  const SAME_HZ = 100; // closer than that is the same frequency, as in radio.py
  const [KHZ, MEGA] = [1e3, 1e6];
  // Where each scale begins, its name, and the steps of the knob on it, the usual one first. Together they leave no gap.
  const SCALES = [[0, "HF", 5], [26, "11 m", 5], [28, "10 m", 10], [30, "VHF", 12.5], [50, "6 m", 10], [54, "VHF", 12.5], [87, "FM", 100, 50], [108, "Air", 25, 25 / 3], [137, "VHF", 12.5], [144, "2 m", 12.5, 25, 5],
    [146.001, "VHF", 12.5], [156, "Sea", 25], [162.1, "VHF", 12.5], [174, "UHF", 25], [430, "70 cm", 12.5, 25, 5], [440.001, "UHF", 6.25], [446, "PMR", 6.25], [446.2, "UHF", 12.5], [1240, "23 cm", 25], [1300.001, "SHF", 25]]
    .map(([from, name, ...steps], i, all) => ({ from: from * MEGA, to: (i + 1 < all.length ? all[i + 1][0] : 1e5) * MEGA - 1, name, steps: steps.map((step) => step * KHZ) }));
  const scaleAt = (frequency) => SCALES.find((one) => frequency >= one.from && frequency <= one.to);
  const MARKS = [10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 20000, 50000].map((step) => step * KHZ);
  const SIZES = [[17, 23], [16, 20], [15, 18], [14, 16], [14, 15]]; // of the names, and from line to line. 14 is the smallest label of the station
  const FOOT = 39; // the line, its numbers and the discs of the needles
  const LOWEST_SCALE = FOOT + 15;
  const BETWEEN = 4;
  const MORE = 44; // the line with the scales that have no room
  const CLICK = 12; // degrees from one step of the knob to the next
  const TELL_MS = 400; // while somebody turns the knob, the radio is told no more often

  let dialed = false; // the page Channels shows the dial, not the list
  let alone = null; // the scale that has the whole dial, by where it begins
  let aimed = null; // where somebody has just put a needle, until the station shows it
  let telling = 0;
  let turned = 0; // the knob, in degrees
  let scales = []; // what is printed
  let printed = ""; // what it was printed from
  let dialParts = null; // what changes at the top while a needle moves
  const steps = new Map(); // the step that somebody has chosen for a scale
  const stepOf = (scale) => steps.get(scale.name) || scale.steps[0];

  const plate = document.createElement("div");
  const knob = document.createElement("div");
  plate.className = "plate";
  knob.className = "knob";
  knob.append(document.createElement("i"));
  knob.tabIndex = 0;
  for (const [name, value] of [["role", "slider"], ["aria-label", "Tuning knob"]]) knob.setAttribute(name, value);

  /** What a name needs not say on a scale: the call sign in front, the band, the frequency. */
  function short(name, scale) {
    const band = { "2 m": / 2 ?m$/i, "70 cm": / 70( ?cm)?$/i, "23 cm": / 23( ?cm)?$/i }[scale.name];
    const plain = name.replace(/[!#]$/, "").replace(/ \d{2,4}\.\d{2,5}$/, "");
    const found = (band ? plain.replace(band, "") : plain).replace(scale.name === "Air" ? /^[A-Z]{4} (?=\S)/ : /^(?=\w*\d)(?!CH)[A-Z0-9]{4,7}[ .-]+(?=\D)/, "").trim();
    return found || name;
  }

  /** The channels of the open zone, from the lowest to the highest, and what has been heard there. */
  function stationsOfZone() {
    const { channels: found, heard, zone } = store.data;
    if (openedZone() !== zone) return [];
    const list = found.map(([channel, name, frequency]) => {
      const scale = scaleAt(frequency);
      const whole = name || `Channel ${channel + 1}`;
      return { channel, name: whole, frequency, scale, print: short(whole, scale) };
    });
    for (const one of list) if (list.some((other) => other !== one && other.scale === one.scale && other.print === one.print && other.name !== one.name)) one.full = true;
    for (const one of list) {
      if (one.full) one.print = one.name;
      const calls = heard.filter((c) => Math.abs(c.frequency - one.frequency) < SAME_HZ && (c.name === one.name || !list.some((other) => other.name === c.name && Math.abs(other.frequency - c.frequency) < SAME_HZ))); // on one frequency, the loaded channel counts
      [one.heard, one.live] = [calls.length > 0, calls.some((c) => c.on)];
    }
    return list.sort((a, b) => a.frequency - b.frequency || a.channel - b.channel);
  }

  /** Where a receiver is, or where somebody has just put it: its frequency, and the channel that is loaded, or null. */
  const standing = (s) => (aimed && aimed.receiver === s.number ? aimed : { frequency: s.frequency, channel: s.channel, name: s.name });
  const beside = (list, frequency) => list.filter((one) => Math.abs(one.frequency - frequency) < SAME_HZ);

  /** The printed station that a receiver is on. Without a loaded channel, the one that fits best. */
  function stationOf(s, list) {
    const now = standing(s);
    const near = beside(list, now.frequency);
    if (now.channel !== null) return list.find((one) => one.channel === now.channel) || near.find((one) => one.name === now.name); // the same channel can be in two zones
    if (now === aimed) return near[0];
    const fits = s.saved ? s.saved.channels : [];
    return fits.map(([channel]) => near.find((one) => one.channel === channel)).find(Boolean) || near.find((one) => fits.some(([, name]) => name === one.name));
  }

  /** Puts the needle of the chosen receiver somewhere. The page shows it at once. `held`: the finger is still on it, so the radio is not told yet. */
  function aimNeedle(to, held = false) {
    aimed = { receiver, frequency: to.frequency, channel: to.channel ?? null, name: to.name || "", held, at: Date.now(), told: aimed && aimed.receiver === receiver ? aimed.told : 0, sent: false };
    if (!held) tellNeedle();
    showDial();
  }

  function tellNeedle() {
    clearTimeout(telling);
    if (!aimed || aimed.held) return;
    const wait = aimed.told + TELL_MS - Date.now();
    if (wait > 0) { telling = setTimeout(tellNeedle, wait); return; }
    Object.assign(aimed, { told: Date.now(), sent: true });
    store.data.message = ""; // it was about the last wish
    ask(aimed.channel === null ? { do: "frequency", receiver: aimed.receiver, frequency: aimed.frequency } : { do: "channel", receiver: aimed.receiver, channel: aimed.channel });
  }

  /** Until the radio is there, a wish that got lost is said again. When it cannot, the needle goes back to where the receiver is. */
  function keepNeedle() {
    if (!aimed || aimed.held || !aimed.sent) return;
    const s = ((store.data && store.data.receivers) || []).find((one) => one.number === aimed.receiver);
    const since = Date.now() - aimed.told;
    const there = s && (aimed.channel === null ? s.channel === null && Math.abs(s.frequency - aimed.frequency) < SAME_HZ : s.channel === aimed.channel);
    if (!s || s.locked || s.sends || (there && since > 600) || Date.now() - aimed.at > 6000) aimed = null;
    else if (!there && since > 1900) tellNeedle();
  }

  const fixed = (s) => !store.data.tune || Boolean(s.locked) || s.sends;
  const turns = () => !fixed(chosen()) && Boolean(store.data.can.frequency);

  /** One step of the knob. It stops at each saved station on its way, and loads it. */
  function turnKnob(way) {
    if (!turns()) return;
    const { frequency } = standing(chosen());
    const shown = scales.find((one) => frequency >= one.low && frequency <= one.high);
    const scale = scaleAt(frequency);
    const [low, high] = shown ? [shown.low, shown.high] : [scale.from, scale.to];
    const step = stepOf(scale);
    const next = Math.round((way > 0 ? Math.floor(frequency / step + 1e-3) + 1 : Math.ceil(frequency / step - 1e-3) - 1) * step / 10) * 10;
    const list = stationsOfZone();
    const passed = list.filter((one) => (one.frequency - frequency) * way >= SAME_HZ && (next - one.frequency) * way > -SAME_HZ);
    const to = passed.length ? beside(list, (way > 0 ? passed[0] : passed[passed.length - 1]).frequency)[0] : { frequency: next };
    if (to.frequency < low || to.frequency > high || (to.channel === undefined && !store.data.can.frequency.some(([lowest, highest]) => to.frequency >= lowest && to.frequency <= highest))) return;
    turned += way * CLICK;
    aimNeedle(to);
  }

  /** To the next station, also through several on one frequency, and on into the next scale. */
  function nextStation(way) {
    const s = chosen();
    const list = scales.length ? stationsOfZone().filter((one) => alone === null || one.scale.from === alone) : [];
    if (!list.length || fixed(s)) return;
    const { frequency, channel } = standing(s);
    const here = stationOf(s, list);
    if (here && channel === null) return void aimNeedle(here); // it fits, but is not loaded
    if (here) return void aimNeedle(list[(list.indexOf(here) + way + list.length) % list.length]);
    const ahead = list.filter((one) => (one.frequency - frequency) * way >= 0);
    aimNeedle(ahead.length ? ahead[way > 0 ? 0 : ahead.length - 1] : list[way > 0 ? 0 : list.length - 1]);
  }

  const measure = document.createElement("canvas").getContext("2d");
  function wideAs(text, size) {
    measure.font = `600 ${size}px ${getComputedStyle(plate).fontFamily}`;
    return measure.measureText(text).width;
  }

  /** Where each name of a scale stands: right of its mark in the lowest line with room, or left of it. Where other receivers are comes first, then what was heard, and what has no room stays a dot. */
  function arrange(scale, size, width, most) {
    const lines = [];
    for (const one of most === Infinity ? scale.list : [...scale.list].sort((a, b) => b.taken - a.taken || b.heard - a.heard || a.channel - b.channel)) {
      const at = scale.x(one.frequency);
      const wide = wideAs(one.print, size) + (one.live ? 20 : 9);
      one.spot = { line: null, at, wide, left: false };
      for (const left of at + wide > width - 4 ? [true] : most === Infinity ? [false] : [false, true]) {
        const [from, to] = left ? [at - wide, at + 3] : [at - 2, at + wide];
        if (left && from < 6) continue;
        let line = lines.findIndex((taken) => taken.every(([a, b]) => to < a || from > b));
        if (line < 0 && lines.length < most) line = lines.push([]) - 1;
        if (line < 0) continue;
        lines[line].push([from, to + 3]);
        Object.assign(one.spot, { line, left });
        break;
      }
    }
    return lines.length;
  }

  /** Prints the scales. Only when the zone, the place or what was heard has changed: the needles move without it. */
  function printDial() {
    const [width, height] = [plate.clientWidth, plate.clientHeight];
    if (!plate.isConnected || !width || !height) return;
    const list = stationsOfZone();
    const taken = receivers().filter((s) => s.number !== receiver).map((s) => stationOf(s, list)); // the chosen one has a flag instead, or the names would move with its needle
    for (const one of list) one.taken = taken.includes(one);
    const now = JSON.stringify([width, height, alone, store.data.complete, openedZone(), store.data.zone, list.map((one) => [one.channel, one.print, one.frequency, one.heard, one.live, one.taken])]);
    if (now === printed) return void showDial();
    printed = now;
    const all = SCALES.map((scale) => ({ ...scale, list: list.filter((one) => one.scale === scale) })).filter((scale) => scale.list.length);
    if (!all.some((scale) => scale.from === alone)) alone = null;
    scales = alone === null ? all : all.filter((scale) => scale.from === alone);
    let others = [];
    if (scales.length * (LOWEST_SCALE + BETWEEN) - BETWEEN > height) { // those with a needle stay, then those with the most stations
      const rank = (scale) => { const at = receivers().map((s) => standing(s).frequency).findIndex((frequency) => scaleAt(frequency).from === scale.from); return at < 0 ? -scale.list.length : -1e6 + at - (receivers()[at].number === receiver ? 99 : 0); };
      const kept = [...scales].sort((a, b) => rank(a) - rank(b)).slice(0, Math.max(1, Math.floor((height - MORE) / (LOWEST_SCALE + BETWEEN))));
      others = scales.filter((scale) => !kept.includes(scale));
      scales = scales.filter((scale) => kept.includes(scale));
    }
    const room = height - (others.length ? MORE : 0);
    for (const scale of scales) {
      const [first, last] = [scale.list[0].frequency, scale.list[scale.list.length - 1].frequency];
      const rim = Math.max((last - first) * 0.05, scale.steps[0] * 4);
      Object.assign(scale, { low: Math.max(scale.from, first - rim), high: Math.min(scale.to, last + rim), left: 68, right: width - 14 });
      scale.x = (frequency) => scale.left + (frequency - scale.low) / (scale.high - scale.low) * (scale.right - scale.left);
      scale.at = (x) => scale.low + (x - scale.left) / (scale.right - scale.left) * (scale.high - scale.low);
    }
    let size, pitch;
    const needs = () => scales.reduce((sum, scale) => sum + scale.lines * pitch + FOOT + BETWEEN, -BETWEEN);
    for ([size, pitch] of SIZES) {
      for (const scale of scales) scale.lines = scale.all = arrange(scale, size, width, Infinity);
      if (needs() <= room) break;
    }
    while (needs() > room) {
      const most = scales.reduce((a, b) => (b.lines > a.lines ? b : a));
      if (most.lines < 2) break;
      most.lines -= 1;
    }
    for (const scale of scales) if (scale.lines < scale.all) arrange(scale, size, width, scale.lines);

    const picture = drawing("svg", { viewBox: `0 0 ${width} ${height}`, width, height, "aria-hidden": "true" });
    const tags = [];
    const tag = (scale, x, y) => {
      const button = tools.el(all.length > 1 ? "button" : "div", `band${alone === scale.from ? " on" : ""}`, tools.el("span", "", scale.name));
      Object.assign(button.style, { left: `${x}px`, top: `${y}px` });
      if (all.length > 1) {
        button.setAttribute("aria-label", alone === null ? `Only ${scale.name}` : "All bands");
        button.addEventListener("click", () => { alone = alone === null ? scale.from : null; printDial(); });
      }
      tags.push(button);
    };
    const spare = scales.length ? Math.max(0, room - needs()) / scales.length : 0;
    let y = 0;
    for (const scale of scales) {
      const tall = scale.lines * pitch + FOOT + spare;
      const base = y + tall - FOOT + 8;
      Object.assign(scale, { top: y, base, end: y + tall, size, numbers: [], poles: drawing("g", {}) });
      if (y) picture.append(drawing("path", { class: "part", d: `M12 ${y - 2}H${width - 12}` }));
      y += tall + BETWEEN;
      picture.append(drawing("path", { class: "rule", d: `M${scale.left - 6} ${base}H${scale.right + 6}` }));
      const [span, long] = [scale.high - scale.low, scale.right - scale.left];
      const big = MARKS.find((step) => span / step * 62 < long) || span;
      const fine = [scale.steps[0], ...MARKS].find((step) => step >= scale.steps[0] && Math.abs(big / step - Math.round(big / step)) < 1e-6 && span / step * 5 < long) || big;
      let marks = "";
      for (let i = Math.ceil(scale.low / fine - 1e-6); i * fine <= scale.high; i += 1) {
        const [x, main] = [scale.x(i * fine), Math.abs(i * fine / big - Math.round(i * fine / big)) < 1e-6];
        marks += `M${x.toFixed(1)} ${base}v${main ? 8 : 4}`;
        if (!main || x < scale.left + 8 || x > scale.right - 8) continue;
        const digits = big % 1e6 === 0 ? 0 : big % 1e5 === 0 ? 1 : big % 1e4 === 0 ? 2 : 3;
        const text = drawing("text", { class: "number", x, y: base + 22 }, (i * fine / MEGA).toFixed(digits));
        scale.numbers.push([x, text]);
        picture.append(text);
      }
      picture.append(drawing("path", { class: "marks", d: marks }));
      tag(scale, 2, base - 10);
      for (const one of scale.list) {
        const { at, wide, left, line } = one.spot;
        if (line === null) { picture.append(drawing("circle", { class: "dot", cx: at, cy: base - 4, r: 1.8 })); continue; }
        const row = base - 9 - line * pitch;
        one.spot.y = row;
        one.chip = drawing("rect", { class: "chip", x: left ? at - wide : at - 1, y: row - size + 1.5, width: wide + 1, height: size + 3, rx: 4 });
        one.mark = drawing("rect", { x: at - 1, y: row - size * 0.78, width: one.heard ? 3 : 1.5, height: size * 0.86 });
        one.text = drawing("text", { x: left ? at - 5 : at + 5, y: row, "font-size": size, "text-anchor": left ? "end" : "start" }, one.print);
        picture.append(one.chip, one.mark, one.text);
        one.lamp = one.live ? drawing("circle", { class: "lamp", r: 4.5, cx: left ? at - wide + 8 : at + wide - 6, cy: row - size * 0.36 }) : "";
        picture.append(one.lamp);
      }
      scale.flag = drawing("g", {}, drawing("rect", { class: "chip on", rx: 4, height: size + 3, y: base - size - 7.5 }), drawing("text", { class: "name on", "font-size": size, y: base - 9 }));
      picture.append(scale.flag, scale.poles);
      scale.needles = receivers().map((s) => {
        const pole = drawing("g", { class: "needle" }, drawing("path", { class: "edge", d: `M0 ${scale.top + 4}V${base + 8}` }), drawing("path", { d: `M0 ${scale.top + 4.7}V${base + 8}` }));
        const disc = drawing("g", { class: "needle" }, drawing("circle", { cy: base + 16, r: 10.5 }), drawing("text", { y: base + 20.5 }, s.label));
        picture.append(disc);
        return { number: s.number, pole, disc };
      });
    }
    others.forEach((scale, i) => tag(scale, 2 + i * 58, height - MORE + 2));
    const empty = list.length ? "" : tools.el("p", "hint", openedZone() !== store.data.zone ? "One moment." : store.data.complete ? "Choose a zone above." : "The channels are being read.");
    plate.replaceChildren(picture, ...tags, empty);
    showDial();
  }

  /** Puts the needles where the receivers are, and what depends on it. */
  function showDial() {
    if (!dialParts || !plate.isConnected || !chosen()) return;
    const list = scales.flatMap((scale) => scale.list);
    const places = receivers().map((s) => ({ s, ...standing(s), mine: s.number === receiver, station: stationOf(s, list) }));
    const me = places.find((one) => one.mine);
    for (const scale of scales) {
      const inside = places.filter((one) => one.frequency >= scale.low - 1 && one.frequency <= scale.high + 1).map((one, i, all) => {
        const x = scale.x(one.frequency);
        return { ...one, x, disc: x + 21 * all.slice(0, i).filter((other) => Math.abs(scale.x(other.frequency) - x) < 21).length };
      });
      for (const { number: whose, pole, disc } of scale.needles) {
        const one = inside.find((other) => other.s.number === whose);
        for (const shape of [pole, disc]) { shape.style.display = one ? "" : "none"; shape.classList.toggle("mine", whose === receiver); }
        if (!one) continue;
        [pole.style.transform, disc.style.transform] = [`translateX(${one.x}px)`, `translateX(${Math.min(one.disc, plate.clientWidth - 12)}px)`];
        if (!pole.parentNode || (one.mine && pole.nextSibling)) scale.poles.append(pole); // the chosen one in front. Moved again each time, it would jump
      }
      for (const [x, text] of scale.numbers) text.style.visibility = inside.some((one) => Math.abs(one.disc - x) < 34) ? "hidden" : "";
      let flag = null; // the chosen one always has its name
      const lost = me.station && me.station.spot.line === null && scale.list.includes(me.station) ? me.station : null;
      scale.flag.style.display = lost ? "" : "none";
      if (lost) {
        const [back, text] = scale.flag.children;
        const [x, wide] = [scale.x(lost.frequency), wideAs(lost.print, scale.size) + 12];
        flag = x + wide > scale.right + 10 ? [x - wide, x] : [x, x + wide];
        text.textContent = lost.print;
        text.classList.toggle("fits", me.channel === null);
        back.setAttribute("width", wide);
        back.setAttribute("x", flag[0]);
        text.setAttribute("x", flag[0] + 6);
      }
      for (const one of scale.list) {
        const { line, left, at, wide } = one.spot;
        if (line === null) continue;
        const here = places.filter((other) => other.station === one);
        const covered = flag && line === 0 && (left ? at - wide : at) < flag[1] && (left ? at : at + wide - 4) > flag[0]; // no half names beside the flag
        for (const shape of [one.text, one.mark]) shape.style.visibility = covered ? "hidden" : "";
        if (here.length && one.chip.getAttribute("class") === "chip") scale.flag.before(one.chip, one.mark, one.text, one.lamp); // in front of the names beside it
        one.chip.setAttribute("class", `chip${here.length ? " on" : ""}`);
        one.mark.setAttribute("class", `mark${one.heard ? " heard" : ""}`);
        one.text.setAttribute("class", `name${one.heard ? " heard" : ""}${here.length ? " on" : ""}${here.length && here.every((other) => other.channel === null) ? " fits" : ""}`);
      }
    }
    headDial(me, stationsOfZone());
  }

  /** The line at the top and the key below the knob. */
  function headDial(me, list) {
    const { s, frequency, channel } = me;
    const station = stationOf(s, list);
    const near = beside(list, frequency);
    const shown = scales.some((scale) => frequency >= scale.low - 1 && frequency <= scale.high + 1);
    const moving = aimed && aimed.receiver === s.number;
    const why = moving ? "" : hurdle(s);
    const { follows } = store.data;
    const name = station ? [tools.el(channel === null ? "em" : "span", "", said(station.name)), channel === null && near.length > 1 ? ` +${near.length - 1}` : ""]
      : !moving && (s.name || s.saved) ? named(s) : [!moving && s.scans ? "Scanning" : !moving && s.use ? s.use : "Between stations"];
    const about = why || (follows && follows.receiver === s.number && !moving ? `Follows ${follows.name}` : !shown && list.length ? "Not on this dial"
      : channel !== null ? station && near.length > 1 ? `${near.indexOf(station) + 1} of ${near.length} on this frequency` : "Channel loaded" : station ? "Channel not loaded" : "Tuned by frequency");
    dialParts.frequency.textContent = mhz(frequency);
    dialParts.name.replaceChildren(...name);
    dialParts.about.textContent = about;
    dialParts.about.classList.toggle("warn", Boolean(why));
    for (const [whose, button] of dialParts.keys) button.classList.toggle("on", whose === receiver);
    const scale = scaleAt(frequency);
    dialParts.step.textContent = `${Math.round(stepOf(scale) / 10) / 100} kHz`;
    dialParts.step.disabled = scale.steps.length < 2 || fixed(s);
    dialParts.step.setAttribute("aria-label", `Steps of the knob: ${dialParts.step.textContent}`);
    knob.firstChild.style.transform = `rotate(${turned}deg)`;
    knob.setAttribute("aria-disabled", String(!turns()));
    for (const [what, value] of [["valuemin", Math.round(scale.from / KHZ)], ["valuemax", Math.round(scale.to / KHZ)], ["valuenow", frequency / KHZ]]) knob.setAttribute(`aria-${what}`, value);
    knob.setAttribute("aria-valuetext", `${mhz(frequency)} MHz, ${station ? station.name : "between stations"}`);
  }

  let grabbed = null; // the needle under the finger
  const scaleUnder = (y) => scales.find((scale) => y >= scale.top - 2 && y <= scale.end + 2);
  const nearest = (scale, x) => scale.list.reduce((best, one) => (Math.abs(scale.x(one.frequency) - x) < Math.abs(scale.x(best.frequency) - x) ? one : best));
  plate.addEventListener("pointerdown", (event) => { // the finger that touches first has the needle
    if (event.target !== plate || grabbed || !event.isPrimary) return; // a key of a scale
    const [x, y] = [event.offsetX, event.offsetY];
    const scale = scaleUnder(y);
    if (!scale) return;
    const discs = y < scale.base - 2 ? [] : receivers().map((s) => [s, standing(s).frequency]).filter(([, frequency]) => frequency >= scale.low && frequency <= scale.high)
      .map(([s, frequency], i, all) => [s, scale.x(frequency) + 21 * all.slice(0, i).filter(([, other]) => Math.abs(scale.x(other) - scale.x(frequency)) < 21).length]).filter(([, at]) => Math.abs(at - x) < 20).sort((a, b) => Math.abs(a[1] - x) - Math.abs(b[1] - x));
    if (discs.length) receiver = discs[0][0].number;
    grabbed = { scale, x, y, disc: discs.length > 0, moved: false };
    plate.setPointerCapture(event.pointerId);
    showDial();
  });
  plate.addEventListener("pointermove", (event) => {
    if (!grabbed || !event.isPrimary || fixed(chosen())) return;
    if (!grabbed.moved && Math.abs(event.offsetX - grabbed.x) < 6) return;
    grabbed.moved = true;
    plate.classList.add("moves");
    const to = nearest(grabbed.scale, event.offsetX);
    if (Math.abs(to.frequency - standing(chosen()).frequency) >= SAME_HZ || standing(chosen()).channel === null) aimNeedle(to, true);
  });
  for (const end of ["pointerup", "pointercancel"]) plate.addEventListener(end, (event) => {
    if (!grabbed || !event.isPrimary) return;
    const { scale, x, y, disc, moved } = grabbed;
    grabbed = null;
    plate.classList.remove("moves");
    if (end === "pointercancel") { if (aimed && aimed.held) aimed = null; return void showDial(); }
    if (moved) { if (aimed && aimed.held) aimNeedle(aimed); return; }
    if (disc || fixed(chosen())) return;
    const far = (one) => { const { at, wide, left, y: row } = one.spot; const [from, to] = left ? [at - wide, at + 3] : [at - 3, at + wide]; return Math.max(from - x, 0, x - to) + Math.abs(row - 5 - y); };
    const called_ = y < scale.base ? scale.list.filter((one) => one.spot.line !== null).sort((a, b) => far(a) - far(b))[0] : null;
    aimNeedle(called_ && far(called_) < 16 ? called_ : nearest(scale, x));
  });

  let spins = null;
  const angle = (event) => Math.atan2(event.offsetY - knob.offsetHeight / 2, event.offsetX - knob.offsetWidth / 2) * 180 / Math.PI;
  knob.addEventListener("pointerdown", (event) => { if (event.isPrimary) { spins = { at: angle(event), rest: 0 }; knob.setPointerCapture(event.pointerId); } });
  knob.addEventListener("pointermove", (event) => {
    if (!spins || !event.isPrimary) return;
    const at = angle(event);
    spins.rest += (at - spins.at + 540) % 360 - 180;
    spins.at = at;
    for (; Math.abs(spins.rest) >= CLICK; spins.rest -= Math.sign(spins.rest) * CLICK) turnKnob(Math.sign(spins.rest));
  });
  for (const end of ["pointerup", "pointercancel"]) knob.addEventListener(end, () => { spins = null; });
  knob.addEventListener("keydown", (event) => {
    const way = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (way) { event.preventDefault(); turnKnob(way); }
  });
  for (const node of [plate, knob]) node.addEventListener("wheel", (event) => { event.preventDefault(); if (event.deltaY || event.deltaX) turnKnob(Math.sign(event.deltaY || event.deltaX)); }, { passive: false });

  /** List or dial: the same channels, and the same zones above them. */
  function ways() {
    return [[false, "List"], [true, "Dial"]].map(([to, name]) => {
      const button = key(name, () => { dialed = to; paint(true); }, dialed === to ? "small on" : "small");
      button.setAttribute("aria-pressed", String(dialed === to));
      return button;
    });
  }

  function dial(strip) {
    const s = chosen();
    const may = !fixed(s);
    const pick = receivers().length < 2 ? [] : receivers().map((one) => {
      const button = styled(key(one.label, () => { receiver = one.number; paint(true); }, "small"), { width: "42px", padding: "0", fontSize: "17px", fontWeight: "600" });
      button.setAttribute("aria-label", `${one.label}, ${mhz(one.frequency)}, ${word(one)}`);
      return [one.number, button];
    });
    const small = (sign, name, way) => {
      const button = styled(key(sign, () => nextStation(way), "small", !may), { width: "52px", height: "46px", padding: "0", margin: "0", fontSize: "17px" });
      button.setAttribute("aria-label", name);
      return button;
    };
    const step = key("", () => {
      const scale = scaleAt(standing(chosen()).frequency);
      steps.set(scale.name, scale.steps[(scale.steps.indexOf(stepOf(scale)) + 1) % scale.steps.length]);
      showDial();
    }, "small step");
    dialParts = { frequency: tools.el("span", ""), name: tools.el("div", ""), about: tools.el("small", ""), keys: pick, step };
    requestAnimationFrame(() => { if (plate.isConnected) printDial(); }); // now it has its size
    return [tools.el("div", "head tuned", tools.el("div", "buttons", ...pick.map(([, button]) => button)), tools.el("div", "where", tools.el("h2", "", dialParts.frequency, tools.el("small", "", " MHz")), tools.el("div", "", dialParts.name, dialParts.about)),
      tools.el("div", "buttons", ...ways(), key("Back", go("receiver"), "small"))), strip,
    tools.el("div", "dial", plate, tools.el("div", "side", ...(store.data.can.frequency ? [knob, step] : []), tools.el("div", "buttons", small("◂", "Station before", -1), small("▸", "Next station", 1))))];
  }

  function channels() {
    const s = chosen();
    const { zones, complete, tune: may } = store.data;
    const [zone, comes] = [openedZone(), openedZone() !== store.data.zone];
    const found = comes ? [] : store.data.channels;
    const locked = !may || Boolean(s.locked) || s.sends;
    const groups = zones.map(([number, name, count]) => {
      const button = tools.el("button", number === zone ? "on" : "", said(name || `Zone ${number + 1}`), ` ${count}`);
      button.addEventListener("click", () => { openZone(number); paint(true); });
      return button;
    });
    const list = found.map(([number, name, frequency]) => styled(key([said(name || `Channel ${number + 1}`), styled(tools.el("small", "", mhz(frequency)), { color: "inherit", opacity: ".7" })],
      () => { ask({ do: "channel", receiver, channel: number }); go("receiver")(); }, `wide${number === s.channel ? " on" : ""}`, locked), { height: "50px", fontSize: "17px", minWidth: "0" }));
    const strip = sideways(groups, root.dataset.page !== pageName());
    if (dialed) return dial(strip);
    return [title(`Channel for ${s.label}`, ...ways(), key("Back", go("receiver"), "small")), strip,
      list.length ? many(box({ display: "grid", gridTemplateColumns: upright() ? "minmax(0, 1fr)" : "minmax(0, 1fr) minmax(0, 1fr)", gap: "6px 10px", padding: "2px" }, ...list)) : tools.el("p", "hint", comes ? "One moment." : complete ? "Choose a zone above." : "The channels are being read.")];
  }

  function type() {
    return typing(`Frequency for ${chosen().label}`, store.data.can.frequency || [], "Listening is not allowed on every frequency in every country.", "receiver",
      (frequency) => ask({ do: "frequency", receiver, frequency }));
  }

  /** Another frequency for the pager. */
  function pagerType() {
    const reaches = ((store.data.can || {}).use || {}).pagerFrom || [];
    if (chosen().use !== "Pager") return paging();
    return typing("Frequency of the pager", reaches, "Others can have pagers in between.", "paging", (frequency) => ask({ do: "use", receiver, use: "Pager", pager: frequency }));
  }

  function typing(heading, reaches, about, back, tuned) {
    const value = Math.round(parseFloat(typed) * 1e5) * 10;
    const good = /^\d{1,4}(\.\d{0,5})?$/.test(typed) && reaches.some(([lowest, highest]) => value >= lowest && value <= highest);
    const press = (sign) => () => {
      if (sign === "←") typed = typed.slice(0, -1);
      else if (typed.length < 10 && (sign !== "." || (typed && !typed.includes(".")))) typed += sign;
      paint(true);
    };
    const send = () => { tuned(value); go("receiver")(); };
    return [title(heading, key("Back", go(back), "small")),
      styled(tools.el("div", "pinrow", tools.el("div", "", tools.el("div", "k", "Frequency in MHz"), tools.el("div", "dots", typed || " "),
        tools.el("p", "text", `From ${reaches.map(([lowest, highest]) => `${mhz(lowest)} to ${mhz(highest)}`).join(" or ")} MHz. ${about}`), styled(key("Tune", send, "word main", !good), { height: "60px", width: "100%", marginTop: "16px" })),
      styled(tools.el("div", "pad", ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "←"].map((sign) => key(sign, press(sign)))), { rowGap: "8px" })), { marginTop: "8px" })];
  }

  const pageName = () => `${post}${kind}${behind}${view}${view === "station" ? station : ""}${receiver}${openedZone()}`;

  function paint(now = false) {
    if (!tools || (touching && !now)) return;
    const wrong = view === "pictures" && store.data ? null : trouble(); // the pictures are there without the radio, too
    const scrolled = [".list", ".threads"].map((name) => [name, root.querySelector(name)]).map(([name, node]) => [name, node ? [node.scrollTop, node.scrollLeft] : null]);
    if (!wrong && !chosen() && receivers().length) receiver = (flying() ? last() : receivers().find((s) => s.number === store.data.radio.active) || receivers()[0]).number; // while ACARS is open, the others pause
    const d = store.data;
    if (view === "how" && d && !d.acars) view = "receiver"; // somebody has switched it off
    if (d && !(d.acars && d.acars.listens)) behind = false;
    const list = view === "channels" && !post && !wrong ? JSON.stringify([openedZone(), d.zone, d.complete, d.zones, d.channels.length, d.tune, receiver, dialed || chosen().channel, chosen().locked, chosen().sends, upright()]) : "";
    if (list && list === drawn && !now) { // up to 256 keys, not twice a second
      if (dialed) printDial();
      return;
    }
    drawn = list;
    const nodes = wrong ? [tools.head(called(store), tools.el("span", "state off", wrong[0])), tools.el("p", "hint", wrong[1]),
      store.data && store.data.state === "resting" ? styled(key("Connect again", () => ask({ do: "rest", on: false }), "word main"), { height: "60px", width: "260px", marginTop: "20px" }) : null,
      store.data && store.data.state === "swapped" ? styled(key("It belongs here", () => ask({ do: "keep" }), "word main"), { height: "60px", width: "260px", marginTop: "20px" }) : null,
      store.data && (store.data.pictures || []).length ? styled(key("Pictures", go("pictures"), "word"), { height: "60px", width: "260px", marginTop: "12px" }) : null]
      : post ? mailbox() : { receiver: page, channels, type, log, pictures, station: about, messages, gps, mode, use, sure, pin: pinPage, squelch, how, paging, pagerType, sound, dry, scope, saved }[view]();
    const shown = pageName();
    (tools.steady || ((change) => change()))(() => root.replaceChildren(...nodes.filter(Boolean))); // an older station has no `steady`
    if (shown === root.dataset.page) for (const [name, at] of scrolled) if (at && root.querySelector(name)) [root.querySelector(name).scrollTop, root.querySelector(name).scrollLeft] = at;
    root.dataset.page = shown;
  }

  setInterval(async () => {
    keepSquelch(root.isConnected && view === "squelch" && !post);
    keepScope(root.isConnected && view === "scope" && !post);
    if (!root.isConnected) { view = "receiver"; noPin(); return; }
    keepZone();
    keepUses();
    keepNeedle();
    if (looks) return; // one after the other, or old numbers could come after new ones
    looks = true;
    try {
      const response = await fetch(address(), { cache: "no-store", signal: AbortSignal.timeout(ANSWER_MS) });
      if (response.ok) [store, fetched] = [await response.json(), Date.now()];
    } catch {
      // panel.js looks too, and counts how old the data is
    }
    looks = false;
    keepZone();
    if (view === "gps" && !post && Date.now() - looked > 1900) {
      looked = Date.now();
      await lookUp();
    }
    paint();
  }, LOOK_MS);

  /** For the map of the station: the APRS stations, and the channels whose place is stored in the radio. */
  function layers({ ageS, data }) {
    if (!data || !data.map || ageS > OLD_S) return [];
    const { map: { blurKm, channels }, aprs: air, receivers: all, can, tune: may, message } = data;
    const heard = ((air && air.stations) || []).filter((one) => one.at).map((one) => ({ id: one.name, name: one.name, east: one.at[0], north: one.at[1], ageS: one.ageS, blurKm,
      lines: facts(one).filter(([name]) => name !== "Height" && name !== "Rain") }));
    const placed = channels.map(([number, name, frequency, east, north]) => ({ id: number, name: name || mhz(frequency), note: mhz(frequency), east, north, blurKm,
      lines: [["Frequency", mhz(frequency)], ["Channel", String(number + 1)], ...(message ? [["Radio", message]] : [])],
      keys: may && can.channel ? all.map((s) => ({ label: `Tune ${s.label}`, on: s.channel === number, off: Boolean(s.locked) || s.sends, tap: () => ask({ do: "channel", receiver: s.number, channel: number }) })) : [] }));
    return [...(air ? [{ id: "aprs", label: number ? `APRS ${number}` : "APRS", word: "APRS", shape: "triangle", on: true, marks: heard }] : []),
      ...(placed.length ? [{ id: "channels", label: number ? `Repeaters ${number}` : "Repeaters", word: "repeater", shape: "square", on: false, marks: placed }] : [])];
  }

  /** What panel.js has read can be 2 seconds old, and older than what this page knows from its own look. */
  const newest = (found) => (root.isConnected && Date.now() - fetched < 2500 ? store : found);

  window.statusPanelAddon({
    label: called,
    layers,
    /** For the light at the top. Letting go is what somebody wanted, so it is no fault. */
    fault: ({ ageS, data }) => (!data || !isNumber(ageS) || ageS > OLD_S ? "no data" : { unplugged: "not connected", failed: "no access", silent: "no answer", other: "wrong version", swapped: "another radio", "usb-other": "another device", "usb-twins": "which USB device?" }[data.state] || ""),
    /** For the same light, while the radio still works: its battery needs the charger. */
    warning: ({ data }) => (!data || !data.radio || !data.radio.weak ? "" : data.radio.saves ? "Low Power Mode" : isNumber(data.radio.percent) ? `battery ${data.radio.percent} %` : "battery low"),
    source: "radio", // it hears something itself, so it stands at the top, beside the meshes
    news: ({ data }) => ((data && data.messages) || []).filter((one) => one.incoming && one.state === "new").length,
    reset() { noPin(); [view, receiver, typed, opened, behind, kind] = ["receiver", null, "", "", false, "All"]; },
    /** The card on the overview: what each receiver is on, and a green light while it hears something. */
    card({ data }, helpers) {
      tools = helpers;
      const air = data && data.aprs;
      return [...((data && data.receivers) || []).map((s) => {
        const live = hears(s) || s.sends;
        const color = s.sends ? "var(--warn)" : live ? GREEN : "var(--muted)";
        return box({ display: "flex", alignItems: "center", gap: "12px", padding: "8px 0", borderBottom: "1px solid var(--line)", opacity: s.off ? ".55" : "1" },
          styled(tools.el("span", "", s.label), { fontSize: "21px", fontWeight: "600", width: "18px" }),
          box({ flex: "1", minWidth: "0", lineHeight: "1.25" }, box({ fontSize: "21px", fontWeight: "600", ...cut }, ...inMhz(s.frequency)), box({ ...MUTED, fontSize: "14px", ...cut }, ...named(s))),
          box({ width: "11px", height: "11px", flex: "none", borderRadius: "50%", boxSizing: "border-box", background: live ? color : "transparent", border: `2px solid ${color}` }));
      }), air ? tools.row("APRS heard 24 h", tools.value(air.stations.length)) : null];
    },
    /** The same on a small card: one line for each receiver. */
    small({ data }, helpers) {
      tools = helpers;
      return ((data && data.receivers) || []).map((s) => {
        const live = hears(s) || s.sends;
        const color = s.sends ? "var(--warn)" : live ? GREEN : "var(--muted)";
        return box({ display: "flex", alignItems: "baseline", gap: "9px", height: "31px", lineHeight: "31px", borderBottom: "1px solid var(--line)", whiteSpace: "nowrap", opacity: s.off ? ".55" : "1" },
          styled(tools.el("span", "", s.label), { fontSize: "16px", fontWeight: "600" }), styled(tools.el("span", "", mhz(s.frequency)), { fontSize: "18px", fontWeight: "500" }),
          box({ ...MUTED, fontSize: "14px", flex: "1", minWidth: "0", ...cut }, ...named(s)),
          box({ width: "11px", height: "11px", flex: "none", alignSelf: "center", borderRadius: "50%", boxSizing: "border-box", background: live ? color : "transparent", border: `2px solid ${color}` }));
      });
    },
    messages(found, helpers) {
      [tools, store, post] = [helpers, newest(found), true];
      paint();
      return [root];
    },
    render(found, helpers) {
      post = false;
      tools = helpers;
      store = newest(found);
      paint();
      return [root];
    },
  });
}
