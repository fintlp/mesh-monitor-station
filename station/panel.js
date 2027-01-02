/* Mesh monitor station. Reads /data.json from this computer and draws it. All text goes
   in through textContent, because warnings and events can hold names. */
"use strict";
(() => {
  const STALE_S = 5 * 60;
  const HOME_AFTER_MS = 2 * 60 * 1000;
  const SVG = "http://www.w3.org/2000/svg";

  const $ = (id) => document.getElementById(id);
  let current = "overview";
  let range = "hours";
  let page = "live";
  let only = "all"; // which stations the page STATIONS lists
  let mesh = ""; // the choice at the top, for all pages. Empty is Overview, all meshes together
  let tool = null; // what is open on the page Tools: { mesh, kind, step, station, id, pin, message, waiting }
  let bench = { stations: [], samples: [], asked: null }; // what the station knows for it
  let reply = null; // the page on which somebody writes a reply: { to, step, text, layer, pin, message, waiting }
  let lastPage = "";
  let menuOpen = false; // for a notice board without a menu: somebody has tapped Menu
  let real = { networks: [], settings: false }; // what the station has told last
  let store = real; // what the pages show: the same, or the example
  let demo = null; // while the example data of demo.js is shown: { over, look, act, empty, unread, before }
  const addons = new Map(); // the pages of the add-ons, by id: { page, store, wasActive, data, ask }
  let connection = null; // the page behind the signs for cable and WiFi: { from, data, at }
  let lastTouch = Date.now();
  const unread = new Set(); // ids of messages that nobody has confirmed with a tap
  let before = { ids: new Set(), channels: new Set() }; // messages and channels of the last look

  function el(tag, className, ...children) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    for (const child of children.flat(Infinity)) {
      if (child !== null && child !== undefined) node.append(child);
    }
    return node;
  }

  function svg(tag, attributes, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /** Text of others. It can run from right to left, and then it must not mix up the words around it. */
  const said = (text) => el("bdi", "", String(text ?? ""));

  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);

  function value(number, unit, warn) {
    return el("div", warn ? "v warn" : "v", isNumber(number) || typeof number === "string" ? String(number) : "–", unit ? el("small", "", ` ${unit}`) : null);
  }

  function duration(seconds) {
    if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min`;
    if (seconds < 48 * 3600) return `${Math.round(seconds / 3600)} h`;
    return `${Math.round(seconds / 86400)} d`;
  }

  /** The zone comes with the data, so that a change counts without a new start of the browser. */
  const inZone = () => (store.clock && store.clock.zone ? { timeZone: store.clock.zone } : {});

  function moment(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...inZone() });
  }

  const networks = () => store.networks || [];
  const isStale = (network) => !isNumber(network.ageS) || network.ageS > STALE_S;
  const openWarnings = (network) => (network.warnings && network.warnings.enabled ? network.warnings.open || [] : []);
  // Warnings about other nodes must not colour the values of the own radio.
  const warned = (network, kind) => openWarnings(network).some((w) => w.kind === kind && !w.node);
  const events = () => store.events || [];
  /** What is wrong now, of all meshes: radio warnings, and what the station has seen itself. */
  const openCount = () => networks().reduce((sum, n) => sum + openWarnings(n).length, 0) + events().filter((e) => e.open).length + radioFaults().length;
  /** The limit that an open warning is about. Without a warning, or from an older skill, there is none. */
  const limitOf = (network, kind) => (openWarnings(network).find((w) => w.kind === kind && !w.node && isNumber(w.limit)) || {}).limit;

  /** What is wrong with a node in two words, or nothing. */
  function trouble(network) {
    if (isStale(network)) return "Old data";
    if (network.direct && !network.link.connected) return "No link";
    if (network.error) return "No data";
    return network.link && !network.link.connected ? "Link down" : "";
  }

  function linkState(network) {
    const wrong = trouble(network);
    if (wrong) return el("span", "state off", wrong);
    return network.link ? el("span", "state", "Link OK") : el("span", "state unknown", "Link unknown"); // plugins until 2026.12.14 do not tell it for Meshtastic
  }

  /** Bright, dark, or by the clock. Without the right time it is dark, because it may be night. */
  function isDark() {
    const look = (store.show || {}).look;
    if (look === "bright" || look === "dark") return look === "dark";
    const { from, to } = store.night || { from: "22:00", to: "07:00" };
    const now = timeOfDay();
    if (now === "--:--") return true;
    return from <= to ? from <= now && now < to : now >= from || now < to;
  }

  function applyLook() {
    const dark = isDark();
    if (document.documentElement.classList.contains("dark") === dark) return;
    document.documentElement.classList.toggle("dark", dark);
    map.recolour();
    picker.recolour();
  }

  /** This computer itself has no network, so all numbers get old. */
  const offline = () => ({ "no-wifi": "No WiFi", "no-cable": "No network" })[(store.network || {}).state] || "";

  /** The name of an add-on. It can change, for example when the owner has given a radio another one. */
  const nameOf = (one) => String((typeof one.page.label === "function" ? tell(one, "label", "") : one.page.label) || "Add-on").slice(0, 16);

  /** The add-ons that hear something themselves, like a radio, each with what is wrong with it. A mistake in one of them is a fault, too. */
  function receiving() {
    return [...addons.values()].filter((one) => one.page.fault && one.seen).map((one) => {
      try {
        const [fault, warning] = ["fault", "warning"].map((what) => String((one.page[what] && one.page[what](one.store)) || "").slice(0, 24));
        return { label: nameOf(one), fault, warning };
      } catch (error) {
        console.error(error);
        return { label: nameOf(one), fault: "no data" };
      }
    });
  }

  /** Nodes that the station reads itself and that have said nothing yet, so they have no name at the top either. */
  const silent = () => (store.configured || { direct: [] }).direct.filter((id) => !networks().some((n) => n.id === id));

  /** One light for everything: grey not set up, green all fine, orange some trouble, red no node gives data. */
  function overall() {
    const seen = networks();
    const health = store.health || {};
    if (health.power === "low") return ["some", "Low power"]; // first, because it can be the cause of the rest
    if (health.hot) return ["some", "Too hot"];
    const nodes = store.configured || { direct: [], gateway: true };
    const missing = silent();
    const others = receiving();
    const waiting = seen.length + missing.length === 0 && nodes.gateway ? ["OpenClaw: no data"] : [];
    const count = seen.length + missing.length + waiting.length + others.length;
    if (count === 0 && store.settings) return ["", "Not set up"];
    const faults = [...seen.filter(trouble).map((n) => `${n.label}: ${trouble(n).toLowerCase()}`), ...missing.map((id) => `${meshName(id)}: no data`), ...waiting,
      ...others.filter((one) => one.fault).map((one) => `${one.label}: ${one.fault}`)];
    const dead = faults.length === count;
    if (offline()) return [dead ? "bad" : "some", offline()]; // the cause, not what follows from it
    if (dead) return ["bad", others.length === 1 && count === 1 ? faults[0] : "No data"];
    if (faults.length > 0) return ["some", faults[0]];
    const soon = others.find((one) => one.warning);
    if (soon) return ["some", `${soon.label}: ${soon.warning}`];
    const warnings = seen.reduce((sum, n) => sum + openWarnings(n).length, 0);
    return warnings ? ["some", warnings === 1 ? "1 warning" : `${warnings} warnings`] : ["ok", seen.every((n) => n.link) ? "All OK" : "Data OK"];
  }

  /** What is wrong with this computer itself. That stays visible in the example, too. */
  function ownTrouble() {
    const health = store.health || {};
    return health.power === "low" ? "Low power" : health.hot ? "Too hot" : offline();
  }

  const timeOfDay = () => (store.clock && store.clock.synced ? new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", ...inZone() }) : "--:--");

  /** Status light and clock. The settings need the space for their buttons. */
  const number = (version) => String(version || "unknown").replace(/^v/, "");

  /** What the weekly look has found and nobody has installed yet. */
  function updatesWaiting() {
    const { station, system } = store.updates || {};
    if (station && station !== store.version) return `New version ${number(station)}`;
    return system > 0 ? `${system} system update${system === 1 ? "" : "s"}` : "";
  }

  /** Three arcs like on a phone, and a socket for the cable. The words No WiFi are in the status light. */
  function networkSigns() {
    const { state, signal, wired } = store.network || {};
    const signs = [];
    const sign = (label, className) => {
      const picture = svg("svg", { class: className, viewBox: "0 0 24 18", role: "img", "aria-label": label });
      signs.push(picture);
      return picture;
    };
    if (wired || state === "no-cable") {
      const socket = sign(wired ? "Cable" : "No cable", "cable");
      socket.append(svg("path", { d: "M3 2 H21 V12.5 H17 V16 H7 V12.5 H3 Z", class: wired ? "lit" : "" }), svg("path", { d: "M8 2 V6 M12 2 V6 M16 2 V6", class: wired ? "lit" : "" }));
      if (!wired) socket.append(svg("path", { d: "M4 0.5 L20 17.5", class: "cross" }));
    }
    const gone = state === "no-wifi";
    if (gone || (state === "wifi" && isNumber(signal))) {
      const lit = gone ? 0 : signal >= 60 ? 3 : signal >= 35 ? 2 : 1;
      const arcs = sign(gone ? "No WiFi" : `WiFi ${signal} %`, "wifi");
      ["M12 17 L8.6 13.2 A5 5 0 0 1 15.4 13.2 Z", "M5.6 10 A9.4 9.4 0 0 1 18.4 10", "M2.4 6.4 A14.2 14.2 0 0 1 21.6 6.4"]
        .forEach((d, i) => arcs.append(svg("path", { d, class: i < lit ? "lit" : "" })));
      if (gone) arcs.append(svg("path", { d: "M4 1 L20 17", class: "cross" }));
    }
    return signs;
  }

  /** An envelope with the number of new messages of all meshes. It says how many, never who or what. A tap opens them. */
  function mail() {
    const count = unreadHere();
    if (!count || onlyBoard() || (many() && choosing()) || current === "messages") return null; // the page Messages says it itself
    const picture = svg("svg", { viewBox: "0 0 24 18", "aria-hidden": "true" });
    picture.append(svg("path", { d: "M2 2 H22 V16 H2 Z" }), svg("path", { d: "M2.5 2.5 L12 10.5 L21.5 2.5" }));
    const button = key("", () => { mesh = thread = ""; reply = tool = null; current = "messages"; lastTouch = Date.now(); draw(); }, "mail");
    button.setAttribute("aria-label", `${count} new message${count === 1 ? "" : "s"}`);
    button.replaceChildren(picture, el("b", "", String(count)));
    return button;
  }

  /** The signs and the clock. A tap on the signs opens the page Connection, without the PIN. */
  function barEnd() {
    const signs = networkSigns();
    let box = null;
    if (signs.length && !onlyBoard()) {
      box = key("", openConnection, "signs");
      box.setAttribute("aria-label", "Connection");
    } else if (signs.length) box = el("span", "signs");
    if (box) box.replaceChildren(...signs);
    return el("span", "end", mail(), box, el("span", "", timeOfDay()));
  }

  function openConnection() {
    if (current === "connection") return;
    connection = { from: current, data: null, at: 0 };
    current = "connection";
    lastTouch = Date.now();
    draw();
    loadConnection();
  }

  async function loadConnection() {
    const open = connection;
    open.at = Date.now();
    let found = { ways: {}, internet: null, failed: true };
    try {
      const response = await fetch("/connection.json", { cache: "no-store" });
      if (response.ok) found = await response.json();
    } catch { /* the page says that it does not know */ }
    if (current !== "connection" || connection !== open) return;
    open.data = found;
    draw();
  }

  /** How this computer is connected, to look at only. Change leads to the settings, and those ask for the PIN. */
  function connectionPage() {
    const { data, from } = connection;
    const ways = data ? [["cable", "Cable"], ["wifi", "WiFi"]].filter(([id]) => data.ways[id]).map(([id, label]) => ({ id, label, ...data.ways[id] })) : [];
    const on = ways.filter((way) => way.on);
    const light = !data || (on.length > 0 && data.internet === null) ? el("span", "state unknown", "Checking")
      : data.failed || ways.length === 0 ? el("span", "state unknown", "Not known")
      : on.length === 0 ? el("span", "state off", "Not connected")
      : data.internet ? el("span", "state", "Internet works") : el("span", "state off", "No internet");
    const buttons = el("div", "buttons", light,
      store.settings ? key("Change", () => { leaveSettings(); settings.goal = "network"; current = "settings"; lastTouch = Date.now(); draw(); }, "small") : null,
      key("Back", () => { current = from; draw(); }, "small"));
    const fact = (label, text) => row(label, el("div", "v", text || "–"));
    const word = (signal) => (signal >= 60 ? "strong" : signal >= 35 ? "good" : "weak"); // the same steps as the arcs
    const cards = (on.length ? on : ways).map((way) => el("section", "",
      head(way.label, on.length > 1 ? el("span", way.used ? "state" : "state unknown", way.used ? "In use" : "Stands by") : null),
      way.on ? [way.id === "wifi" ? [fact("Network", way.name ? said(way.name) : ""), row("Signal", isNumber(way.signal) ? value(word(way.signal), `${way.signal} %`) : value(null))] : null,
        fact("Address", way.address), fact("Router", way.router)]
        : el("p", "hint", way.id === "wifi" ? "The station tries the saved networks again by itself." : "Plug in a network cable, and the station uses it by itself.")));
    const hint = !data ? null : data.failed || ways.length === 0 ? "The station cannot tell how it is connected."
      : on.length > 0 && data.internet === false ? "GitHub does not answer. The station gets its updates there, and asks it to see if the internet works." : null;
    return [el("div", "head names connection", el("h2", "", "Connection"), buttons), cards.length ? el("div", "cols gap", cards) : null, hint ? el("p", "hint", hint) : null];
  }

  /** What this station listens to: the meshes, and the add-ons that hear something themselves, like a radio. Each has an id, a kind and a name of its own, so there can be more than one of a kind. */
  const sources = () => [...networks().map((n) => ({ id: n.id, kind: "mesh", label: n.label, network: n })),
    ...[...addons].filter(([, one]) => one.page.source).sort(([a], [b]) => (a < b ? -1 : 1)).map(([id, one]) => ({ id, kind: String(one.page.source), label: nameOf(one), one }))];
  const several = () => sources().length > 1;
  /** From four on, three cards side by side are not enough. The overview then has small cards or two pages of large ones, and each source has its own light at the top. The example has only its two meshes. */
  const many = () => !demo && sources().length > 3;
  /** The pages that are about one source or about all of them, so the line at the top has the choice. */
  const choosing = () => several() && ["overview", "messages", "map", "happened"].includes(current) && !onlyBoard();

  /** The add-on that the pages are about: chosen at the top, or the only thing that this station listens to. null while that is a mesh, or all together. */
  function heard() {
    const all = sources();
    const [found] = all.length === 1 ? all : all.filter((s) => s.id === mesh);
    return (found && found.one && found) || null;
  }

  /** Asks an add-on for something that it need not have. A mistake there takes away only this. */
  function tell(one, what, otherwise) {
    try {
      return (one.page[what] && one.page[what](one.store, helpers(one))) ?? otherwise;
    } catch (error) {
      console.error(error);
      return otherwise;
    }
  }

  /** Every add-on is at its first page again. */
  const startAgain = () => { for (const one of addons.values()) tell(one, "reset"); };
  const inView = (id) => !several() || !mesh || id === mesh;

  /** The choice at the top. While one mesh is shown, the others say here what is new or wrong there. */
  function meshTabs() {
    if (!choosing()) return null;
    const tab = (id, label, ...marks) => {
      const button = el("button", id === mesh ? "on" : "", label, ...marks);
      button.addEventListener("click", () => turnTo(id));
      return button;
    };
    if (many()) return el("div", "meshes many", tab("", el("span", "", "All")), sources().map((s) => {
      const [state, word] = health(s);
      const count = s.id === mesh ? 0 : s.one ? Number(tell(s.one, "news", 0)) || 0 : unreadIn(s.id);
      const button = tab(s.id, el("i", state), el("span", "", s.label), count ? el("em", "", String(count)) : null);
      button.setAttribute("aria-label", [s.label, word, count ? `${count} new` : ""].filter(Boolean).join(", ")); // the whole name, also when it is cut
      return button;
    }));
    return el("div", "meshes", tab("", "Overview"), sources().map(({ id, label, network: n, one }) => {
      if (one) {
        const count = id === mesh ? 0 : Number(tell(one, "news", 0)) || 0;
        return tab(id, label, count ? el("em", "", String(count)) : null, id !== mesh && one.seen && (tell(one, "fault", "") || tell(one, "warning", "")) ? el("i", "") : null);
      }
      const news = inView(n.id) ? 0 : unreadIn(n.id);
      const wrong = !inView(n.id) && (trouble(n) || openWarnings(n).length > 0);
      return tab(n.id, n.label, news ? el("em", "", String(news)) : null, wrong ? el("i", "") : null);
    }));
  }

  /* From four sources on. Each has a light of its own: green is fine, orange needs somebody soon, red gives no data. */
  const SHORT = { noise: "High noise", battery: "Low battery", reception: "Hears less", quiet: "Node quiet" };

  /** All that is wrong with a source, each with its colour. What gives no data has only that, because the rest follows from it. */
  function faults({ network, one }) {
    const first = (words) => { const text = String(words).slice(0, 24); return text && text[0].toUpperCase() + text.slice(1); };
    if (!one) return trouble(network) ? [["bad", trouble(network)]] : openWarnings(network).map((w) => ["some", SHORT[w.kind] || "Warning"]);
    if (!one.seen) return [];
    const [fault, warning] = [first(tell(one, "fault", "")), first(tell(one, "warning", ""))];
    return fault ? [["bad", fault]] : warning ? [["some", warning]] : [];
  }

  /** The light of a source and its word. An add-on that has just been loaded has neither yet. */
  const health = (s) => (s.one && !s.one.seen ? ["", ""] : faults(s)[0] || ["ok", "Link OK"]);

  /** The worst in words, and how many more there are. It does not change by itself, or the word is gone when somebody looks up. */
  function stateOf(s) {
    const [state, word] = health(s), more = faults(s).length - 1;
    return word ? el("span", `state ${state}`, word, more > 0 ? el("em", "", `+${more}`) : null) : null;
  }

  /** The line below the cards says what is wrong with which source, red first. fitFaults() counts what has no room, and a tap shows all of it. */
  function faultLine() {
    const all = [...silent().map((id) => [meshName(id), [["bad", "No data"]]]), ...sources().map((s) => [s.label, faults(s)])].filter(([, wrong]) => wrong.length);
    if (!all.length) return null;
    const red = ([, wrong]) => wrong[0][0] === "bad";
    const line = el("button", "note ticker faults", el("b", "warn", "Warning "), [...all.filter(red), ...all.filter((one) => !red(one))].map(([name, wrong], i) => {
      const part = el("span", "", i ? ". " : "", said(name), `: ${wrong.map(([, word]) => word.toLowerCase()).join(", ")}`);
      part.dataset.faults = wrong.length;
      return part;
    }), el("b", "left", ""));
    line.addEventListener("click", () => { mesh = ""; current = "happened"; draw(); });
    return line;
  }

  function fitFaults() {
    const line = document.querySelector("#main .faults");
    if (!line) return;
    const parts = [...line.querySelectorAll("span")], left = line.querySelector(".left");
    const over = () => line.scrollWidth > line.clientWidth + 1 || line.scrollHeight > line.clientHeight + 1;
    for (let hidden = 0; over() && parts.length > 1;) {
      const part = parts.pop();
      hidden += Number(part.dataset.faults);
      part.remove();
      left.textContent = ` +${hidden} more`;
    }
  }

  /** What is wrong with the radios, for the page What happened. The station stores no events of them, so this is only what is wrong now. */
  const radioFaults = () => (many() ? sources().filter((s) => s.one && inView(s.id)).flatMap((s) => faults(s).map(([, word]) => ({ open: true, at: Date.now(), text: [said(s.label), `: ${word.toLowerCase()}`], when: "now" }))) : []);

  const isUpright = () => $("stage").classList.contains("upright");

  /** Names that are too long together. First each one is only its first word, as long as no two are the same then. What is still too long is cut, the longest first.
      The one that is chosen counts like the others, so the line does not jump with a tap. */
  function cutNames(tabs) {
    if (!tabs || !many()) return;
    const names = [...tabs.querySelectorAll("button > span")].slice(1);
    const over = () => (isUpright() ? names.some((n) => n.scrollWidth > n.clientWidth) : tabs.scrollWidth > tabs.clientWidth);
    if (!over()) return;
    const first = names.map((n) => n.textContent.split(" ")[0]);
    names.forEach((n, i) => { if (first.filter((f) => f === first[i]).length === 1) n.textContent = first[i]; });
    if (isUpright()) return; // there each name has its own column, with dots at the end
    for (let most = Math.max(...names.map((n) => n.offsetWidth)); most > 40 && over(); most -= 2) names.forEach((n) => { n.style.maxWidth = `${most}px`; });
  }

  /** Another source, or all of them. `way` is 1 or -1 when a finger has turned the page. */
  function turnTo(id, way = 0) {
    if (way && !mesh) page = "live";
    mesh = id;
    reply = tool = null;
    startAgain();
    draw();
    if (way) slideIn(way);
  }

  let sheet = 0; // of the large cards: the first three sources, or the others
  function turnSheet(to) {
    if (to < 0 || to > 1 || to === sheet) return;
    const way = to > sheet ? 1 : -1;
    sheet = to;
    draw();
    slideIn(way);
  }

  /** Short, so that it shows the direction and nobody waits for it. */
  function slideIn(way) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    $("main").animate([{ transform: `translateX(${way * 90}px)`, opacity: 0.2 }, { transform: "none", opacity: 1 }], { duration: 180, easing: "ease-out" });
  }

  const FADE = 40; // pixels at the end of the line, where more is hidden

  function drawBar() {
    const bar = $("bar");
    bar.hidden = current === "settings" || Boolean(current === "messages" && reply) || Boolean(current === "overview" && tool && tool.step === "pin") || !store.clock;
    bar.className = "";
    if (bar.hidden) return void bar.replaceChildren();
    if (demo) return demoBar(bar);
    const [state, word] = overall();
    if (onlyBoard()) return bar.replaceChildren(state === "ok" ? el("span") : el("span", `light ${state}`.trim(), word), barEnd());
    const waiting = updatesWaiting();
    const tabs = meshTabs();
    bar.className = tabs ? "tabbed" : "";
    const note = waiting ? key(tabs ? "Update" : waiting, () => { current = "settings"; lastTouch = Date.now(); draw(); }, "waiting") : null;
    const lights = Boolean(tabs) && many(); // each source has its own, so beside them there is only room for what none of them says
    bar.classList.toggle("many", lights);
    bar.replaceChildren(...[tabs, !lights || isUpright() || ownTrouble() || silent().length ? el("span", `light ${state}`.trim(), word) : null, note, barEnd()].filter(Boolean));
    cutNames(tabs);
    slide(tabs);
  }

  /** The mark that nobody can miss, in the place of the status light. The page of an add-on is not part of the example. */
  function demoBar(bar) {
    const tabs = meshTabs();
    const trouble = ownTrouble();
    bar.className = tabs ? "tabbed" : "";
    bar.replaceChildren(...[tabs, el("span", "example", addons.has(current) || heard() || current === "connection" ? "This page is real" : "Example data", key("End", () => { endDemo(); draw(); }, "end-example")),
      trouble ? el("span", "light some", trouble) : null, barEnd()].filter(Boolean));
    slide(tabs);
  }

  /** Many sources are wider than the display. The line then moves with a finger, stays where it is when the page is drawn again, and shows the chosen one after a tap. */
  const slid = { at: 0, mesh: null };
  function slide(tabs) {
    if (!tabs) return;
    const chosen = tabs.querySelector(".on");
    const ends = () => { tabs.classList.toggle("before", tabs.scrollLeft > 2); tabs.classList.toggle("after", tabs.scrollLeft < tabs.scrollWidth - tabs.clientWidth - 2); };
    tabs.scrollLeft = slid.at;
    if (chosen && slid.mesh !== mesh) {
      const [left, right] = [chosen.offsetLeft - tabs.offsetLeft, chosen.offsetLeft - tabs.offsetLeft + chosen.offsetWidth];
      if (left < tabs.scrollLeft + FADE || right > tabs.scrollLeft + tabs.clientWidth - FADE) tabs.scrollLeft = left - (tabs.clientWidth - chosen.offsetWidth) / 2;
    }
    Object.assign(slid, { at: tabs.scrollLeft, mesh });
    ends();
    tabs.addEventListener("scroll", () => { slid.at = tabs.scrollLeft; ends(); });
  }

  /** Nothing is connected and nothing is set up. */
  const isEmpty = (state) => { const nodes = state.configured || { direct: [], gateway: true }; return (state.networks || []).length === 0 && nodes.direct.length === 0 && !nodes.gateway; };

  /** The settings are always the real ones. */
  const chosenStore = () => (demo && current !== "settings" ? demo.over(real) : real);

  function fromTheStart() {
    reply = tool = null;
    mesh = thread = channel = "";
    page = "live";
    only = "all";
    menuOpen = false;
    sheet = 0;
    map.reset();
  }

  /** Shows invented meshes. Only this page knows about it: nothing is stored, and post() lets nothing of it go on the air. */
  function startDemo() {
    demo = { ...window.stationDemo(), empty: isEmpty(real), unread: [...unread], before };
    unread.clear();
    before = { ids: new Set(), channels: new Set() };
    leaveSettings();
    fromTheStart();
    current = "overview";
    lastTouch = Date.now();
    store = chosenStore();
    lookForNew();
    draw();
  }

  function endDemo() {
    unread.clear();
    demo.unread.forEach((id) => unread.add(id));
    before = demo.before;
    demo = null;
    store = real;
    fromTheStart();
    if (!["settings", "connection"].includes(current) && !addons.has(current)) current = "overview";
    lookForNew();
  }

  function head(title, state) {
    return el("div", "head", el("h2", "", title), state);
  }

  function row(label, content) {
    return el("div", "row", el("div", "k", label), content);
  }

  function tile(label, content) {
    return el("div", "tile", el("div", "k", label), content);
  }

  /** The word next to the orange number. The warning is about the middle of 24 hours, so the noise can be lower again. */
  function noiseWord(network) {
    if (!warned(network, "noise")) return null;
    return el("b", "warn", network.noiseDbm < limitOf(network, "noise") ? "was too high" : "too high");
  }

  function batteryValue(network) {
    const battery = network.battery;
    const warn = warned(network, "battery");
    if (!battery) return value(null);
    if (battery.usb) return value("USB", "", warn);
    return isNumber(battery.volts) ? value(battery.volts.toFixed(2), "V", warn) : value(battery.percent, "%", warn);
  }

  function botAirtime(network) {
    if (network.direct) return row("Own airtime", value(network.ownPercent, "%"));
    return row("Bot airtime", value(network.botPercent, isNumber(network.botLimitPercent) ? `of ${network.botLimitPercent} %` : "%"));
  }

  /* Charts. rows are [time, noise, heard, channel load, packets, battery], the last three only for nodes read directly. A gap in the data stays a gap. */

  function spark(rows) {
    const values = rows.map((r) => r[2]);
    const top = Math.max(1, ...values.filter(isNumber));
    const chart = svg("svg", { viewBox: "0 0 190 58", width: 190, height: 58 });
    const step = 190 / Math.max(values.length, 24);
    values.forEach((v, i) => {
      if (!isNumber(v)) return;
      const height = (v / top) * 58;
      chart.append(svg("rect", { class: "bar", x: i * step, y: 58 - height, width: Math.max(1, step * 0.45), height }));
    });
    return chart;
  }

  function niceStep(span) {
    const raw = span / 2;
    const power = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw);
  }

  function chart(rows, index, kind, { span = range, limits = null, warnAt = null, height: H = 172 } = {}) {
    const W = 368, left = 46, bottom = 22, top = 9;
    const values = rows.map((r) => r[index]);
    const known = values.filter(isNumber);
    const node = svg("svg", { viewBox: `0 0 ${W} ${H}` });
    if (known.length === 0) {
      node.append(svg("text", { x: left, y: H / 2 }, "no readings yet"));
      return node;
    }
    if (isNumber(warnAt)) known.push(warnAt); // the limit is always in the picture
    let low = 0;
    let step = Math.max(1, niceStep(Math.max(...known)));
    if (kind === "line" && Math.min(...known) < 0) {
      step = 5;
      while (Math.max(...known) > Math.floor(Math.min(...known) / step) * step + 2 * step) step += 5;
      low = Math.floor(Math.min(...known) / step) * step;
    }
    if (limits) { low = limits[0]; step = (limits[1] - low) / 2; }
    const high = low + 2 * step;
    const inner = H - bottom - top;
    const y = (v) => top + ((high - v) / (high - low)) * inner;
    for (const mark of [low, low + step, high]) {
      node.append(svg("line", { class: "grid", x1: left, x2: W, y1: y(mark), y2: y(mark) }));
      node.append(svg("text", { x: left - 8, y: y(mark) + 5, "text-anchor": "end" }, String(Math.round(mark * 10) / 10)));
    }
    const slot = (W - left) / rows.length;
    if (kind === "bars") {
      values.forEach((v, i) => {
        if (isNumber(v)) node.append(svg("rect", { class: "bar", x: left + (i + 0.275) * slot, y: y(v), width: Math.max(1, slot * 0.45), height: y(low) - y(v) }));
      });
    } else {
      let points = [];
      const over = isNumber(warnAt) ? svg("svg", { width: W, height: y(warnAt) }) : null; // shows only what is above the limit
      const flush = () => {
        for (const [part, more] of over ? [[node, ""], [over, " over"]] : [[node, ""]]) {
          if (points.length === 1) part.append(svg("circle", { class: `dot${more}`, cx: points[0][0], cy: points[0][1], r: 3 }));
          if (points.length > 1) part.append(svg("polyline", { class: `line${more}`, points: points.map((p) => p.join(",")).join(" ") }));
        }
        points = [];
      };
      values.forEach((v, i) => (isNumber(v) ? points.push([left + (i + 0.5) * slot, y(v)]) : flush()));
      flush();
      if (over) {
        const at = y(warnAt);
        node.append(over, svg("line", { class: "limit", x1: left, x2: W, y1: at, y2: at }), svg("text", { x: left + 4, y: at < 26 ? at + 16 : at - 5 }, "limit"));
      }
    }
    const first = new Date(rows[0][0]);
    const label = Number.isNaN(first.getTime())
      ? ""
      : span === "days"
        ? first.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })
        : first.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", ...inZone() });
    node.append(svg("text", { x: left, y: H - 4 }, label));
    node.append(svg("text", { x: W, y: H - 4, "text-anchor": "end" }, "now"));
    return node;
  }

  /** One slot per hour or day up to now, so that missing time shows as a gap. */
  function slots(network, rows, count, stepMs) {
    const end = Math.floor((Date.now() - (network.ageS || 0) * 1000) / stepMs);
    const byTime = new Map(rows.map((r) => [Math.floor(Date.parse(r[0]) / stepMs), r]));
    const out = [];
    for (let i = end - count + 1; i <= end; i++) out.push(byTime.get(i) || [new Date(i * stepMs).toISOString(), null, null]);
    return out;
  }

  const HOUR = 3600 * 1000;

  function hourly(network) {
    return network.history && network.history.hours ? slots(network, network.history.hours, 24, HOUR) : null;
  }

  function daily(network) {
    return network.history && network.history.days ? slots(network, network.history.days, 30, 24 * HOUR) : null;
  }

  /* Screens */

  function overview() {
    const list = networks();
    if (heard()) return addonPage(heard().one);
    if (list.some((n) => n.id === mesh)) return detail(chosenMesh());
    const others = demo ? [] : sources().filter((s) => s.one);
    if (list.length + others.length === 0) {
      return [head("Mesh status", null), el("p", "hint", store.settings ? "No data yet. The setup assistant helps you to connect your nodes. Without a node, you can look around with example data." : "Waiting for data from the gateway."),
        store.settings ? el("div", "choices gap", key("Show example data", startDemo, "word"), key("Set up", () => { leaveSettings(); settings.start = true; current = "settings"; draw(); }, "word main")) : null];
    }
    if (many()) return manyCards(list);
    const columns = list.map((network) => meshCard(network, linkState(network)));
    if (list.length + others.length === 1) columns.push(beside(list[0]));
    columns.push(...others.map((s) => sourceCard(s)));
    return [el("div", `cols${columns.length > 2 ? " three" : ""}`, columns), note(list)];
  }

  /** Which numbers of a mesh the overview has, see What to show. */
  const showsOf = (network) => {
    const chosen = store.show && store.show.numbers[network.id];
    return (part) => !chosen || chosen.includes(part);
  };

  function meshCard(network, state) {
    const [hours, shows] = [hourly(network), showsOf(network)];
    const card = el("section", "card",
      head([network.label, el("i", "more", "›")], state),
      shows("day") ? el("div", "big", el("div", "", el("div", "k", "Heard 24 h"), el("b", "", isNumber(network.heard24h) ? String(network.heard24h) : "–")), hours ? spark(hours) : null) : null,
      shows("hour") ? row("Heard 1 h", value(network.heard1h)) : null,
      shows("noise") ? row("Noise", value(network.noiseDbm, "dBm", warned(network, "noise"))) : null,
      shows("channel") ? row("Channel busy", value(network.channelPercent, "%")) : null,
      shows("airtime") ? botAirtime(network) : null,
      shows("battery") ? row("Battery", batteryValue(network)) : null);
    card.setAttribute("role", "button");
    card.addEventListener("click", () => openMesh(network.id));
    return card;
  }

  /** All sources at once as small cards, or the large cards of three of them and the keys to the others. */
  function manyCards(list) {
    const all = sources();
    if (!(store.show && store.show.large)) return [el("div", `small-cards of${all.length}`, all.map(smallCard)), note(list)];
    const cards = (sheet ? all.slice(3) : all.slice(0, 3)).map((s) => {
      const card = s.one ? sourceCard(s, stateOf(s)) : meshCard(s.network, stateOf(s));
      card.setAttribute("aria-label", [s.label, health(s)[1]].filter(Boolean).join(", "));
      return card;
    });
    const turn = (label, name, to) => {
      const button = key(label, () => turnSheet(to), "small");
      button.setAttribute("aria-label", name);
      button.disabled = sheet === to;
      return button;
    };
    return [el("div", "cols three sheet", cards), el("div", "turning", note(list) || el("span", ""),
      el("div", "pages-of", turn("◂", "First cards", 0), el("i", sheet ? "" : "on"), el("i", sheet ? "on" : ""), turn("▸", "More cards", 1)))];
  }

  /** What fits on a sixth of the display. Of the chosen numbers these are the first ones, in the order of what tells most about a node. */
  function smallCard(s) {
    const [state, word] = health(s);
    const { network: n } = s;
    const card = el("section", "card small", el("div", "head", el("h2", "", s.label), stateOf(s)), n ? smallNumbers(n)
      : state === "bad" ? el("p", "hint", "Tap to see what to do.") : tell(s.one, "small", null) || tell(s.one, "card", null));
    card.setAttribute("role", "button");
    card.setAttribute("aria-label", [s.label, word].filter(Boolean).join(", "));
    card.addEventListener("click", () => openMesh(s.id));
    return card;
  }

  function smallNumbers(network) {
    const [hours, shows] = [hourly(network), showsOf(network)];
    const own = network.direct ? network.ownPercent : network.botPercent;
    const facts = [["noise", "Noise", value(network.noiseDbm, "", warned(network, "noise"))], ["channel", "Busy", value(network.channelPercent, "%")], ["battery", "Battery", batteryValue(network)],
      ["hour", "Last hour", value(network.heard1h)], ["airtime", network.direct ? "Own air" : "Bot air", value(own, "%")]].filter(([part]) => shows(part)).slice(0, shows("day") ? 2 : 4);
    return [shows("day") ? el("div", "day", el("b", "", isNumber(network.heard24h) ? String(network.heard24h) : "–"), el("small", "", "heard", el("br", ""), "in 24 h"), hours ? spark(hours) : null) : null,
      facts.length ? el("div", "pair", facts.map(([, label, content]) => el("div", "", el("span", "k", label), content))) : null];
  }

  const chosenMesh = () => networks().find((n) => n.id === mesh) || networks()[0];

  /** A radio beside the meshes: its name, how it is, and what it says about itself. */
  function sourceCard({ id, label, one }, state) {
    const fault = one.seen ? tell(one, "fault", "") || tell(one, "warning", "") : "";
    const card = el("section", "card", head([label, el("i", "more", "›")], state !== undefined ? state : fault ? el("span", "state off", fault[0].toUpperCase() + fault.slice(1)) : el("span", "state", "Link OK")),
      (many() && isUpright() && tell(one, "small", null)) || tell(one, "card", null)); // upright, three cards and the keys below them have to fit
    card.setAttribute("role", "button");
    card.addEventListener("click", () => openMesh(id));
    return card;
  }

  /** The pages of one mesh, from the first one. They take the place of the overview. */
  function openMesh(id) {
    mesh = id;
    tool = null;
    current = "overview";
    page = "live";
    draw();
  }

  /** With one mesh there is room for more: the noise, and the latest stations or how many there were. */
  function beside(network) {
    const hours = hourly(network);
    const latest = lastHeard(network).slice(0, 4);
    if (!hours && latest.length === 0) return null;
    return el("section", "charts beside",
      hours ? [el("div", "k", "Noise floor, dBm, 24 h"), chart(hours, 1, "line", { span: "hours", height: 128, warnAt: limitOf(network, "noise") })] : null,
      latest.length > 0 ? [el("div", "k", "Last heard"), latest.map(stationRow(network))]
        : [el("div", "k", "Stations heard per hour"), chart(hours, 2, "bars", { span: "hours", height: 128 })]);
  }

  const ago = (seconds) => (seconds < 90 ? "now" : `${duration(seconds)} ago`);

  /** All stations that the node knows, or at least the latest ones. The ages are those of this moment. */
  const everybody = (network) => (network.stations ? network.stations.list : (network.latest || []).map((s) => ({ ...s, ageS: s.ageS + (network.ageS || 0) })));

  const lastHeard = (network) => everybody(network).filter((s) => isNumber(s.ageS)).slice(0, 20);

  const way = (s) => (s.hops === "MQTT" ? "internet" : s.hops === 0 ? "direct" : isNumber(s.hops) ? `${s.hops} hop${s.hops === 1 ? "" : "s"}` : "");

  /** The signal belongs to the last radio on the way, so it says something about a station only without a hop. */
  const signal = (s, network) => (isNumber(s.snr) && s.hops === 0 ? [`${s.snr} dB`, strength(s.snr, network)].filter(Boolean).join(" ") : "");

  /** How far the signal is above the weakest one that the radio can still read. That depends on the spreading factor: -7.5 dB with SF7, -20 dB with SF12.
      No word when the node does not tell its settings. */
  function strength(snr, network) {
    const node = network.node || {};
    const [factor] = PRESETS[node.preset] || [node.spreadingFactor || network.spreadingFactor];
    if (!isNumber(factor) || !isNumber(snr)) return "";
    const spare = snr + 7.5 + (factor - 7) * 2.5;
    return spare >= 15 ? "strong" : spare >= 6 ? "good" : "weak";
  }

  const stationRow = (network) => (station) => {
    const facts = [signal(station, network), way(station), ago(station.ageS)].filter(Boolean);
    return el("div", "row station", el("span", "", said(station.name)), el("small", "", facts.join(", ")));
  };

  function note(list) {
    const health = store.health || {};
    if (health.power === "low") return el("div", "note", el("b", "warn", "Warning "), "The power supply is too weak. Use a better one, or unplug a node.");
    if (health.hot) return el("div", "note", el("b", "warn", "Warning "), `This computer is too hot, ${health.degrees} °C. Give it more air.`);
    if (offline()) {
      return el("div", "note", el("b", "warn", "Warning "), (store.network || {}).state === "no-wifi" ? "The WiFi is gone. The station tries again by itself." : "No network. Check the cable.");
    }
    const wrong = many() && faultLine();
    if (wrong) return wrong;
    const stale = list.find(isStale);
    if (stale) return el("div", "note", el("b", "warn", "Warning "), `${stale.label}: no new data for ${duration(stale.ageS || 0)}`);
    const broken = list.find((n) => n.error);
    if (broken) return el("div", "note", el("b", "warn", "Warning "), `${broken.label}: ${broken.error}`);
    const open = list.flatMap((n) => openWarnings(n).map((w) => ({ ...w, label: n.label })));
    if (open.length > 0) {
      const more = open.length > 1 ? ` (+${open.length - 1} more)` : "";
      return el("div", "note", el("b", "warn", "Warning "), `${open[0].label}: `, said(open[0].text || open[0].kind), more);
    }
    const [latest] = store.messages || [];
    if (latest && (!store.show || store.show.overview.includes("message"))) {
      const line = el("button", "note ticker", el("b", "", `${timeOfMessage(latest)} `), said(latest.channelName), ", ", said(latest.name), ": ", said(latest.text));
      line.addEventListener("click", () => {
        if (!hasBoard() || !board().some((m) => m.id === latest.id)) return openMesh(latest.mesh);
        current = "messages";
        thread = "";
        draw();
      });
      return line;
    }
    return list.some((n) => n.warnings && n.warnings.enabled) ? el("div", "note", "No open warnings") : null;
  }

  const timeOfMessage = (m) => (store.clock && store.clock.synced ? new Date(m.at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", ...inZone() }) : "--:--");

  /** Two nodes of one mesh can hear the same message. The station then sends it once, with the copy of each node, see joined() in server.py. */
  const copiesOf = (m) => (m.copies || [m]).map(({ id, mesh, channel }) => ({ ...m, id, mesh, channel }));
  const heardBy = (m, id) => copiesOf(m).some((c) => c.mesh === id);
  const heardHere = (m) => copiesOf(m).some((c) => inView(c.mesh));
  /** Of a message from this station, the node that sent it has not heard it. */
  const heardByAll = (m) => ["Heard by ", copiesOf(m).filter((c) => !m.state || c.mesh !== m.mesh).map((c, i, all) => [!i ? "" : i + 1 < all.length ? ", " : " and ", said(meshName(c.mesh))])].flat(2);
  const messagesOf = (network) => (store.messages || []).filter((m) => heardBy(m, network.id));
  let channel = ""; // on the page LIVE, empty for all

  /** The numbers on the left, the messages on the right, the newest on top as everywhere. Without messages the stations that were heard last. */
  function livePage(network) {
    const all = messagesOf(network);
    const names = [...new Set(all.map((m) => m.channelName))].sort();
    const chosen = names.includes(channel) ? channel : "";
    const shown = all.filter((m) => !chosen || m.channelName === chosen).slice(0, 20);
    const choose = (name, label) => {
      const button = el("button", name === chosen ? "on" : "", label);
      button.addEventListener("click", () => { channel = name; document.querySelector(".list").scrollTop = 0; draw(); });
      return button;
    };
    const who = (m) => (m.state ? "You" : said(m.name));
    const bubble = (m, i) => {
      const before = shown[i - 1];
      const same = before && before.name === m.name && !before.state === !m.state && before.channelName === m.channelName;
      const from = names.length > 1 && !chosen ? [who(m), ", ", said(m.channelName)] : who(m);
      return el("div", same ? "bubble same" : "bubble", same ? null : el("b", "", from), said(m.text), el("small", "", timeOfMessage(m)));
    };
    return el("div", "live",
      el("section", "", row("Heard 1 h", value(network.heard1h)), row("Heard 24 h", value(network.heard24h)), row("Noise", value(network.noiseDbm, "dBm", warned(network, "noise"))),
        row("Channel busy", value(network.channelPercent, "%")), botAirtime(network), row("Battery", batteryValue(network))),
      all.length === 0 ? el("section", "", el("div", "k", "Last heard"), counted("list", lastHeard(network).map(stationRow(network))))
        : el("section", "", names.length > 1 ? el("div", "range channels", choose("", "All"), names.map((name) => choose(name, said(name)))) : el("div", "k", said(names[0])),
          el("div", "list chat", shown.map(bubble))));
  }

  /* The page Messages: the newest one large, to be read from across the room. It stays new until somebody taps. */

  const channelsOn = () => store.channels || [];

  /** The channel of the page, or nothing for all of them. */
  const boardChannel = () => channelsOn().find((c) => store.show && c.id === store.show.channel);

  /** By the name, because each node has its own numbers for its channels. */
  const sameChannel = (a, b) => a.name === b.name && kindOf(a.mesh) === kindOf(b.mesh);

  /** The channels of the page. Two nodes of one mesh can have the same one. */
  const boardChannels = () => { const one = boardChannel(); return one ? channelsOn().filter((c) => sameChannel(c, one)) : channelsOn(); };

  /** No page when its channel is off. Texts of another channel must not take the place of the family. */
  const hasBoard = () => Boolean(store.private) || (channelsOn().length > 0 && Boolean(boardChannel() || !(store.show && store.show.channel)));

  /** The page Messages of an add-on, like the APRS messages of a radio, while the pages are about it. */
  const hasPost = () => Boolean(heard() && heard().one.page.messages);

  /** Direct messages have a switch of their own. So they are here also when the page shows only one channel. */
  function board() {
    const one = boardChannel();
    const only = store.show && store.show.channel;
    const texts = (store.messages || []).filter((m) => (one ? sameChannel({ name: m.channelName, mesh: m.mesh }, one) : !only));
    return [...texts, ...(store.private ? store.private.messages : [])].sort((a, b) => b.at - a.at);
  }

  const unreadIn = (id) => board().filter((m) => heardBy(m, id) && unread.has(m.id)).length;
  const unreadHere = () => board().filter((m) => unread.has(m.id)).length;

  const WAKE_AGAIN_MS = 2 * 60 * 1000; // many messages must not keep the room bright
  let lastWake = 0;

  /** What arrived since the last look. After a start, or when a channel was just switched on, its old messages do not count as new. */
  function lookForNew() {
    const messages = [...(store.messages || []), ...(store.private ? store.private.messages : [])];
    // When the second node has heard a message, too, it is still the same one and not new again.
    for (const m of messages) m.id = copiesOf(m).map((c) => c.id).find((id) => before.ids.has(id)) ?? m.id;
    const ids = new Set(messages.map((m) => m.id));
    const fresh = messages.filter((m) => !m.state && !before.ids.has(m.id) && before.channels.has(m.direct ? "direct" : m.channel));
    for (const m of fresh) unread.add(m.id);
    if (store.wakes && Date.now() - lastWake > WAKE_AGAIN_MS && board().some((m) => fresh.includes(m))) {
      lastWake = Date.now();
      post({ action: "wake" });
    }
    for (const id of unread) if (!ids.has(id)) unread.delete(id);
    before = { ids, channels: new Set([...channelsOn().map((c) => c.id), ...(store.private ? ["direct"] : [])]) };
  }

  /** An empty board must not look like no news when the way to it is broken. */
  function boardTrouble() {
    const meshes = [...new Set([...boardChannels().map((c) => c.mesh), ...(store.private ? networks().filter((n) => n.direct).map((n) => n.id) : [])])];
    const broken = meshes.map((id) => networks().find((n) => n.id === id)).filter((n) => !n || trouble(n));
    if (broken.length === 0) return null;
    const [first] = broken;
    const since = first && isStale(first) && isNumber(first.ageS) ? ` for ${duration(first.ageS)}` : "";
    return el("div", "note lost", el("b", "warn", `No connection${since}. `), "New messages may be missing.");
  }

  /** The notice board without a menu, as chosen in the settings. Menu brings the bar until nobody has touched the display for a while. */
  const onlyBoard = () => !menuOpen && current === "messages" && firstPage() === "messages" && store.show.quiet === true && !hasPost();

  let thread = ""; // what the page Messages shows: "direct", one channel, or empty for all

  /** ALL, each channel, DIRECT: [name, label, whether a message belongs to it]. Nothing to choose, nothing to see. */
  function threads() {
    const channels = boardChannels().filter((c) => inView(c.mesh));
    const list = channels.filter((c, i) => channels.findIndex((other) => sameChannel(other, c)) === i)
      .map((c) => [`${kindOf(c.mesh)} ${c.name}`, said(c.name), (m) => !m.direct && sameChannel({ name: m.channelName, mesh: m.mesh }, c)]);
    if (store.private) list.unshift(["direct", "Direct", (m) => Boolean(m.direct)]);
    return list.length > 1 && !onlyBoard() ? [["", "All", () => true], ...list] : [];
  }

  /** The messages of the chosen mesh and the choice above them. Without that choice all of them. */
  function boardHere() {
    const chosen = threads().find(([name]) => name === thread);
    return board().filter((m) => heardHere(m) && (!chosen || chosen[2](m)));
  }

  /** The others have the number of their new messages, so that nothing stays unseen. */
  function threadChoice() {
    const list = threads();
    if (list.length === 0) return null;
    const chosen = list.some(([name]) => name === thread) ? thread : "";
    return el("div", "range threads", list.map(([name, label, belongs]) => {
      const news = name === chosen || !chosen || !name ? 0 : board().filter((m) => heardHere(m) && unread.has(m.id) && belongs(m)).length;
      const button = el("button", name === chosen ? "on" : "", el("span", "cut", label), news ? el("em", "", String(news)) : null);
      button.addEventListener("click", () => { thread = name; const box = document.querySelector(".list"); if (box) box.scrollTop = 0; draw(); });
      return button;
    }));
  }

  /** After a restart the page is empty although there were messages. Only a gateway sends its messages again. */
  function emptyBoard() {
    const meshes = [...boardChannels().map((c) => c.mesh), ...(store.private ? Object.keys(store.private.send) : [])].filter(inView);
    const own = Boolean(store.private) || meshes.some((id) => networks().some((n) => n.id === id && n.direct));
    const sent = meshes.some((id) => networks().some((n) => n.id === id && !n.direct));
    const after = !sent ? "this page starts empty." : own ? "this page starts empty, and those through OpenClaw come back in about a minute." : "they come back in about a minute.";
    return `No messages now. The station keeps them for 24 hours, in memory only. After a restart, ${after}`;
  }

  const readAll = (style) => key("Read", () => { boardHere().forEach((m) => unread.delete(m.id)); draw(); }, `word read ${style}`);

  function messagesPage() {
    if (reply) return replyPage(reply);
    const one = boardChannel();
    const all = boardHere();
    const choice = threadChoice();
    const fresh = all.filter((m) => unread.has(m.id)).length;
    const [latest, ...earlier] = all;
    const from = (m) => (m.direct ? [m.state ? "You to " : null, said(m.name), " ", el("span", "tag", "Direct")] : m.state ? ["You, ", said(m.channelName)] : one || channelsOn().length < 2 ? said(m.name) : [said(m.name), ", ", said(m.channelName)]);
    const count = fresh ? el("span", "state new", `${fresh} new`) : null;
    const start = !onlyBoard() && (firstMeshes().length > 0 || firstChannels().length > 0) ? key("New message", startNew, "small") : null;
    const state = start ? el("div", "buttons", count, start) : count;
    const title = choice ? el("div", "head chooser", el("h2", "", "Messages"), choice, state)
      : head(store.private ? "Messages" : one ? said(one.name) : channelsOn().length === 1 ? said(channelsOn()[0].name) : "Messages", state);
    // Only direct messages: say why there are no others.
    const missing = store.private && channelsOn().length === 0 && !onlyBoard() ? el("p", "tiny", "No channel is switched on. You choose the channels in the settings: What to show, Channels.") : null;
    if (!latest && !store.private && !boardChannels().some((c) => inView(c.mesh))) {
      const { label } = chosenMesh();
      return [title, el("p", "hint", one ? ["This page shows only the channel ", el("b", "", said(one.name)), "."] : `No channel of ${label} is switched on.`, " You choose the channels in the settings under ", el("b", "", "What to show"), ".")];
    }
    if (!latest) return [title, el("p", "hint", emptyBoard()), missing, boardTrouble()];
    const text = (m) => (m.hidden ? el("span", "hid", m.state ? "" : "Private message. Tap and enter the PIN to read it.") : said(m.text));
    const length = latest.hidden ? 100 : [...latest.text].length;
    const large = el("div", `latest${unread.has(latest.id) ? " new" : ""}`,
      el("div", "from", el("b", "", from(latest)), el("span", "", when(latest))),
      latest.copies ? el("small", "", heardByAll(latest)) : null,
      el("div", `words ${length <= 60 ? "short" : length <= 130 ? "middle" : "long"}`, text(latest)),
      latest.state ? el("div", `sent${latest.state in BAD ? " warn" : ""}`, sentState(latest)) : null);
    if (latest.direct) large.addEventListener("click", () => startReply(latest));
    const target = all.find(mayReply);
    const answer = target ? key(["Reply to ", said(target.name)], () => startReply(target), "word main read cut") : null;
    const line = (m) => {
      const item = el("div", `item said${unread.has(m.id) ? " new" : ""}`, el("small", "", when(m)), el("b", "", from(m)), text(m), m.state ? el("small", m.state in BAD ? "warn" : "", ` ${sentState(m)}`) : null, m.copies ? el("small", "", [" ", heardByAll(m)]) : null);
      if (m.direct || mayReply(m)) item.addEventListener("click", () => startReply(m));
      return item;
    };
    const read = fresh && !onlyBoard() ? readAll(answer ? "" : "main") : null; // one main action on a page
    return [title, large, earlier.length ? counted("list", earlier.slice(0, 20).map(line)) : null,
      missing, boardTrouble(), read && answer ? el("div", "both", read, answer) : read || answer];
  }

  /* A reply on a channel, only for a node that the station reads itself. admin.py and direct.py check everything once more. */

  const BAD = { unheard: true, failed: true, unsure: true };

  /** What is known about a reply. A channel has no receiver who could confirm it. */
  const sentState = (m) => (m.state === "example" ? "Example, nothing was sent." : (m.direct ? {
    sent: "Sent by the node. Waiting for the other one.",
    heard: "Sent and heard on the way. The other node has not confirmed it yet.",
    delivered: "Delivered. The other node has confirmed it.",
    unheard: "Not confirmed. The other node has not answered.",
    failed: "Not delivered. A node refused it, for example because it does not know the other one or its key.",
    unsure: "Not sure. The node did not answer, so it may have been sent.",
  } : {
    sent: kindOf(m.mesh) === "meshcore" ? "Sent by the node. MeshCore does not confirm channel messages." : "Sent by the node. No other node has repeated it yet.",
    heard: "Sent and heard. Another node has repeated it.",
    unheard: "Not confirmed. The node tried three times, and no other node has repeated it.",
    failed: "Not sent. The node refused it.",
    unsure: "Not sure. The node did not answer, so it may have been sent.",
  })[m.state]);

  const sendsOn = (m) => { const from = m.direct ? store.private : store.reply; return (from && from.send[m.mesh]) || null; };

  /** The copy of a message whose node may answer. An answer goes out through one node only. */
  function answerTo(m) {
    return copiesOf(m).find((c) => {
      const send = sendsOn(c);
      const network = networks().find((n) => n.id === c.mesh);
      return Boolean(!c.state && send && (c.direct ? !c.weak : send.channels.includes(c.channel)) && network && network.direct && !trouble(network));
    });
  }

  const mayReply = (m) => Boolean(answerTo(m));

  function startReply(message) {
    const to = answerTo(message) || message;
    reply = { to, step: !to.direct ? "quick" : to.hidden ? "unlock" : "read", text: "", layer: "lower", pin: "", message: "", waiting: false };
    if (reply.step === "read") unread.delete(to.id);
    draw();
  }

  /* A message to somebody who has not written, or to a channel without an answer to another one. */

  const readsNow = (mesh) => { const network = networks().find((n) => n.id === mesh); return Boolean(network && network.direct && !trouble(network)); };
  /** Where somebody at the display may write to a station first. */
  const firstMeshes = () => (store.private && store.private.first ? Object.keys(store.private.send).filter((mesh) => inView(mesh) && readsNow(mesh)) : []);
  /** The channels of this page on which somebody at the display may write. */
  const firstChannels = () => boardChannels().filter((c) => inView(c.mesh) && mayReply({ mesh: c.mesh, channel: c.id }));

  const PEOPLE = 60; // rows at once, the others with FIND

  /** Reads something about a mesh from the station, or from the example. */
  async function peek(path) {
    if (demo) return demo.look(path);
    const response = await fetch(path, { cache: "no-store" });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  async function startNew() {
    const r = { step: "whom", to: null, people: null, find: "", text: "", layer: "lower", pin: "", message: "", waiting: false };
    reply = r;
    draw();
    const load = async (mesh) => {
      try {
        return (await peek(`/people.json?mesh=${mesh}`)).people.map((p) => ({ ...p, mesh }));
      } catch {
        return [];
      }
    };
    const lists = await Promise.all(firstMeshes().map(load));
    r.people = lists.flat().sort((a, b) => b.star - a.star || (a.ageS ?? Infinity) - (b.ageS ?? Infinity));
    if (reply === r) draw();
  }

  const matching = (r) => { const wanted = r.find.trim().toLowerCase(); return (r.people || []).filter((p) => p.name.toLowerCase().includes(wanted)); };

  function whomPage(r) {
    const go = (step, change = {}) => () => { Object.assign(r, { step, layer: "lower", hanzi: false, spelt: "", message: "", ...change }); draw(); };
    const cancel = key("Cancel", () => { reply = null; draw(); }, "small");
    const found = matching(r);
    if (r.step === "find") return [head("Find a name", cancel), entry(r, "find"), el("p", "message", r.message || `${found.length} ${found.length === 1 ? "station" : "stations"}`), keyboard(r, "find", 40, "Show", go("whom"), WORDS)];
    if (r.step === "twin") {
      return [head(["New message to ", said(r.to.name)], cancel), el("div", "list", el("p", "text warn", "More than one station uses this name. Anybody can choose any name, so this may not be the one you mean."),
        el("p", "text", `You chose the one that was ${isNumber(r.to.ageS) ? `heard ${ago(r.to.ageS)}` : "not heard lately"}${isNumber(r.to.hops) ? `, ${way(r.to)}` : ""}. To be sure, mark the right one as a favourite in the app of your node. It then comes first and has a star.`)),
      key("Write to this one", go("write"), "word main read")];
    }
    const several = new Set([...firstMeshes(), ...firstChannels().map((c) => c.mesh)]).size > 1;
    const of = (mesh) => (several ? meshName(mesh) : "");
    const line = (name, details, press) => { const button = key("", press, "wide"); button.append(el("span", "cut", name), el("small", "", details.filter(Boolean).join(", "))); return button; };
    const channel = (c) => line(said(c.name), [of(c.mesh), "channel, everybody on it can read it"], go("write", { to: { first: true, mesh: c.mesh, channel: c.id, channelName: c.name } }));
    const person = (p) => {
      const row = line([p.star ? "★ " : "", p.name ? said(p.name) : "Unknown"], [of(p.mesh), p.star ? "favourite" : "", p.twin ? "Name used twice" : "", p.usable ? "" : "No key yet", way(p), isNumber(p.ageS) ? ago(p.ageS) : ""],
        go(p.twin && !p.star ? "twin" : "write", { to: { ...p, name: p.name || "Unknown", first: true, direct: true } }));
      row.disabled = !p.usable;
      return row;
    };
    const wait = firstMeshes().length > 0 && !r.people;
    return [head("New message to", el("div", "buttons", r.people && r.people.length > 5 ? key("Find", go("find", { find: "" }), "small") : null, cancel)),
      el("div", "list gap", r.find.trim() ? null : firstChannels().map(channel), found.slice(0, PEOPLE).map(person),
        wait ? el("p", "hint", "One moment…") : null,
        r.people && found.length === 0 && firstMeshes().length > 0 ? el("p", "text", r.find.trim() ? "Nobody has this name." : "Your node does not know a person yet to whom you can write.") : null,
        found.length > PEOPLE ? el("p", "text", `${found.length - PEOPLE} more. Find shows them.`) : null,
        found.some((p) => !p.usable) ? el("p", "text", "No key yet: your node has not received the key of this station, so the message would not be private. The station does not send it.") : null)];
  }

  /** The PIN opens this one message, and an answer to it. It is forgotten when the page is left. */
  async function openPrivate(r) {
    if (r.waiting || !r.pin) return;
    Object.assign(r, { waiting: true, message: "" });
    draw();
    const answer = await post({ action: "private-read", mesh: r.to.mesh, id: r.to.id, pin: r.pin });
    lastTouch = Date.now();
    Object.assign(r, { waiting: false, message: answer.message || "" });
    if (answer.ok) {
      Object.assign(r, { step: "read", known: r.pin, to: { ...r.to, text: answer.text } });
      unread.delete(r.to.id);
    }
    r.pin = "";
    draw();
  }

  const bytes = (text) => new TextEncoder().encode(text).length;

  // Spreading factor, bandwidth in kHz and coding rate of the presets of Meshtastic.
  const PRESETS = { "Short turbo": [7, 500, 5], "Short fast": [7, 250, 5], "Short slow": [8, 250, 5], "Medium fast": [9, 250, 5], "Medium slow": [10, 250, 5],
    "Long turbo": [11, 500, 8], "Long fast": [11, 250, 5], "Long moderate": [11, 125, 8], "Long slow": [12, 125, 8] };

  /** Seconds on air for one transmission, by the formula of the maker of the radio chips. Nothing when the node does not tell its settings. */
  function airtime(network, name, text, direct) {
    const node = network.node || {};
    const [sf, khz, coding] = PRESETS[node.preset] || [node.spreadingFactor, node.bandwidthKhz, node.codingRate];
    if (![sf, khz, coding].every(isNumber)) return null;
    // MeshCore: name and text in blocks of 16 bytes and 5 more. Meshtastic: a header of 16 bytes and about 11 around the text.
    // A direct message has no name in it, but on Meshtastic 12 bytes for the encryption.
    const size = kindOf(network.id) === "meshcore" ? Math.ceil((5 + bytes(direct ? text : `${name}: ${text}`)) / 16) * 16 + 5 : bytes(text) + (direct ? 39 : 27);
    const symbol = 2 ** sf / khz / 1000;
    const symbols = 8 + Math.max(0, Math.ceil((8 * size - 4 * sf + 44) / (4 * (sf - (symbol > 0.016 ? 2 : 0)))) * coding);
    const preamble = kindOf(network.id) === "meshcore" && sf <= 8 ? 32 : 16; // the longer one of the MeshCore versions
    return (preamble + 4.25 + symbols) * symbol;
  }

  async function sendReply(r) {
    if (r.waiting) return;
    const rules = r.to.direct ? store.private : store.reply;
    if (rules && (r.to.first && r.to.direct ? rules.ask : rules.pin) && !r.known && r.step !== "pin") { Object.assign(r, { before: r.step, step: "pin", pin: "", message: "" }); return void draw(); }
    Object.assign(r, { waiting: true, message: "" });
    draw();
    const target = !r.to.direct ? { channel: r.to.channel, answers: r.to.id || "" } : r.to.first ? { first: r.to.id } : { private: r.to.id };
    const answer = await post({ action: "reply", mesh: r.to.mesh, text: r.text, ...target, ...(r.known || r.pin ? { pin: r.known || r.pin } : {}) });
    lastTouch = Date.now();
    Object.assign(r, { waiting: false, pin: "", message: answer.message || "" });
    if (answer.ok) {
      unread.delete(r.to.id);
      store = await loadNetworks();
      if (reply === r) reply = null;
      if (r.to.first) thread = ""; // so that the new message is on the page
    }
    draw();
  }

  function pinPad(r, about, message, label, done) {
    const press = (digit) => () => { if (!r.waiting && r.pin.length < 12) { r.pin += digit; r.message = ""; draw(); } };
    return el("div", "pinrow", el("div", "", about, el("div", "k", "PIN"), el("div", "dots", "•".repeat(r.pin.length) || " "), message), el("div", "pad",
      [..."123456789"].map((d) => key(d, press(d))), key("Delete", () => { r.pin = r.pin.slice(0, -1); draw(); }, "word"), key("0", press("0")), key(label, done, "word main")));
  }

  function replyPage(r) {
    if (["whom", "find", "twin"].includes(r.step)) return whomPage(r);
    const send = sendsOn(r.to);
    const network = networks().find((n) => n.id === r.to.mesh);
    const reading = r.step === "unlock" || r.step === "read";
    const name = () => said(r.to.direct ? r.to.name : r.to.channelName);
    const title = head([reading ? (r.to.state ? "To " : "From ") : r.to.first ? (r.to.direct ? "New message to " : "New message on ") : r.to.direct ? "Reply to " : "Reply on ", name()], key(reading ? "Back" : "Cancel", () => { reply = null; draw(); }, "small"));
    const message = el("p", "message", r.waiting ? (reading ? "One moment…" : "Sending…") : r.message);
    if (r.step === "read") {
      const length = [...r.to.text].length;
      return [title, el("div", "list", el("div", "latest", el("div", "from", el("b", "", "Direct message"), el("span", "", when(r.to))),
        el("div", `words ${length <= 60 ? "short" : length <= 130 ? "middle" : "long"}`, said(r.to.text)),
        r.to.state ? el("div", `sent${r.to.state in BAD ? " warn" : ""}`, sentState(r.to)) : null,
        r.to.weak ? el("div", "sent warn", "Not private. It came with the key of the channel, so others can read it, too. The station does not answer such a message.") : null)),
      mayReply(r.to) ? key(["Reply to ", name()], () => { Object.assign(r, { step: "quick", message: "" }); draw(); }, "word main read cut") : null];
    }
    if (r.step === "unlock") return [title, pinPad(r, el("div", "text", "Direct message. The PIN shows the text."), message, "Open", () => openPrivate(r))];
    if (!send || !network) return [title, el("p", "hint", "Replies are switched off, or the node is not connected.")];
    const quote = (who, text) => el("div", "quote", el("b", "", who), " ", said(text));
    if (r.step === "pin") return [title, pinPad(r, quote("You", r.text), message, "Send", () => { if (r.pin) sendReply(r); })];
    if (r.step === "quick") {
      return [title, quote(said(r.to.name), r.to.text),
        el("div", "quick", (r.to.direct ? store.private : store.reply).quick.filter(Boolean).map((text) => key(said(text), () => { if (!r.waiting) { r.text = text; sendReply(r); } }))),
        key("Write your own", () => { if (!r.waiting) { Object.assign(r, { step: "write", text: "", message: "" }); draw(); } }, "word read"),
        r.waiting || r.message ? message : el("p", "tiny", r.to.direct ? ["Only ", name(), " can read it."] : ["Everybody on ", name(), " can read it."], " The sender is “", said(send.name), "”, the name of this node.")];
    }
    const size = bytes(r.text);
    const seconds = airtime(network, send.name, r.text, r.to.direct);
    return [title, entry(r, "text"),
      r.waiting || r.message ? message : el("div", "meter", el("span", size > send.limit ? "warn" : "", `${size} of ${send.limit} bytes`), r.to.first ? el("span", "cut", r.to.direct ? "only this one can read it" : "everybody on it can read it") : seconds ? el("span", "", `${seconds.toFixed(1)} s on air`) : null, el("span", "", "as “", said(send.name), "”")),
      keyboard(r, "text", 240, "Send", () => {
        if (r.waiting || !r.text.trim()) return;
        if (size > send.limit) { r.message = `The text is too long, by ${size - send.limit} bytes.`; return void draw(); }
        sendReply(r);
      }, WORDS)];
  }

  /** The time, with the day when it was not today. */
  function when(m) {
    if (!store.clock || !store.clock.synced) return "--:--";
    const day = (ms) => new Date(ms).toLocaleDateString("en-GB", inZone());
    return `${day(m.at * 1000) === day(Date.now()) ? "" : "yesterday "}${timeOfMessage(m)}`;
  }

  /** The page that the display goes back to by itself. */
  const firstPage = () => {
    const first = store.show && store.show.first;
    return (first === "messages" && (hasBoard() || hasPost())) || (first === "map" && drawn().length > 0) ? first : "overview";
  };

  function detail(network) {
    const since = network.link && network.link.connected && !isStale(network) ? Date.parse(network.link.since) : NaN;
    const state = linkState(network);
    if (state && Number.isFinite(since)) state.append(el("span", "since", `, ${duration((Date.now() - since) / 1000)}`));
    const pages = nodePages(network);
    const back = several() ? null : key("Back", () => { mesh = ""; draw(); }, "small"); // else Overview is at the top
    const parts = [el("div", "head names", el("h2", "", network.label), el("div", "buttons", state, back))];
    const open = pages.some(([id]) => id === page) ? page : pages[0][0];
    const switches = pages.length < 2 ? null : el("div", "range pages", pages.map(([id, label]) => {
      const button = el("button", id === open ? "on" : "", label);
      button.addEventListener("click", () => { page = id; tool = null; draw(); });
      return button;
    }));
    if (switches) parts.push(switches);
    if (open === "live") return [...parts, livePage(network)];
    if (open === "stations") return [...parts, ...stationsPage(network)];
    if (open === "node") return [...parts, nodePage(network)];
    if (open === "gps") return [...parts, nodeGpsPage(network)];
    if (open === "tools") return [...(tool && tool.mesh === network.id ? [] : parts), ...toolsPage(network)]; // an open tool needs the whole page
    const traffic = open === "traffic";
    if (traffic && !network.packets) return [...parts, kindsList(network)]; // through OpenClaw
    const tiles = traffic ? trafficTiles(network)
      : el("div", "tiles",
        tile("Heard 1 h", value(network.heard1h)),
        tile(["Noise ", noiseWord(network)], value(network.noiseDbm, "dBm", warned(network, "noise"))),
        tile("Channel busy", value(network.channelPercent, "%")),
        tile("Battery", batteryValue(network)));
    const views = { hours: hourly(network), days: daily(network), kinds: traffic && network.kinds };
    if (!views.hours && !views.days && !views.kinds) {
      parts.push(tiles);
      if (network.direct) parts.push(el("p", "hint", network.error ? `${network.label}: ${network.error}.` : "The history starts with the first full hour."));
      else parts.push(el("p", "hint", "History is off. To see how noise and stations change over time, ask your agent: ", el("b", "", "“Turn on the station history.”")));
      return parts;
    }
    const shown = views[range] ? range : views.hours ? "hours" : views.days ? "days" : "kinds";
    const buttons = (views.kinds ? [["hours", "24 h"], ["days", "30 d"], ["kinds", "Kinds"]] : [["hours", "24 hours"], ["days", "30 days"]]).filter(([key]) => views[key]).map(([key, label]) => {
      const button = el("button", key === shown ? "on" : "", label);
      button.addEventListener("click", () => { range = key; draw(); });
      return button;
    });
    if (switches) switches.append(el("span", "space"), ...(shown === "kinds" && buttons.length === 1 ? [] : buttons));
    if (shown === "kinds") return [...parts, kindsList(network)];
    parts.push(tiles);
    const rows = views[shown];
    const before = range;
    range = shown;
    const graph = (title, index, kind) => el("div", "", el("div", "k", title), chart(rows, index, kind, { height: switches ? 160 : 172, warnAt: index === 1 ? limitOf(network, "noise") : null }));
    if (!switches) parts.push(el("div", "range", buttons));
    parts.push(el("div", "cols charts", ...(traffic
      ? [graph("Packets received per hour", 4, "bars"), graph("Channel busy, %", 3, "line")]
      : [graph("Noise floor, dBm", 1, "line"), graph(shown === "hours" ? "Stations heard per hour" : "Stations heard per day", 2, "bars")])));
    range = before;
    return parts;
  }

  /* What the small display of a node shows, page by page. Through OpenClaw a node tells less. */

  function nodePages(network) {
    const live = lastHeard(network).length > 0 || messagesOf(network).length > 0;
    return [live && ["live", "Live"], ["radio", "Radio"], (network.packets || network.kinds) && ["traffic", "Traffic"], everybody(network).length > 0 && ["stations", "Stations"], network.node && ["node", "Node"], (network.direct || ((store.show || {}).gps && store.gpsSent.includes(network.id))) && ["gps", "GPS"], network.direct && ["tools", "Tools"]].filter(Boolean);
  }

  const whole = (count) => (isNumber(count) ? count.toLocaleString("en-GB") : null);

  function trafficTiles(network) {
    const { received, sent, damaged, repeated, doubled, flood } = network.packets;
    const share = received > 0 ? (part) => value(Math.round((100 * part) / received), "%") : () => value(null);
    return el("div", "tiles",
      tile("Received 1 h", value(whole(network.packets1h))),
      tile(isNumber(flood) ? "Sent" : "Sent, repeated", value(whole(sent), isNumber(repeated) ? `/ ${whole(repeated)}` : "")),
      tile("Damaged", isNumber(damaged) ? share(damaged) : value(null)),
      isNumber(flood) ? tile("By flood", share(flood)) : tile("Heard twice", share(doubled)));
  }

  const PACKETS = { text: "Messages", position: "Positions", telemetry: "Telemetry", name: "Names", request: "Requests", confirmation: "Confirmations", path: "Path search", other: "Other", hidden: "Not readable" };

  /** What fills the channel: one bar for each kind of packet, the longest first. */
  function kindsList(network) {
    const { counts, sinceS } = network.kinds;
    const kinds = Object.keys(PACKETS).filter((kind) => counts[kind] > 0).sort((a, b) => counts[b] - counts[a]);
    const total = kinds.reduce((sum, kind) => sum + counts[kind], 0);
    const line = (kind) => {
      const bar = el("i", "");
      bar.style.width = `${(100 * counts[kind]) / counts[kinds[0]]}%`;
      const share = (100 * counts[kind]) / total;
      return el("div", "row share", el("span", "", kind === "name" && kindOf(network.id) === "meshcore" ? "Adverts" : PACKETS[kind]), el("div", "bar", bar), value(whole(counts[kind])), el("small", "", share < 1 ? "< 1 %" : `${Math.round(share)} %`));
    };
    const time = isNumber(sinceS) && sinceS < 23.5 * 3600 ? `last ${duration(sinceS)}` : "24 h";
    return el("div", "list", el("div", "k", `Packets received by kind, ${time}`), kinds.length > 0 ? kinds.map(line) : el("p", "hint", "No packets yet."));
  }

  const KINDS = { client: "Client", router: "Router", repeater: "Repeater", room: "Room", tracker: "Tracker", sensor: "Sensor" };

  /** A small picture of what a station is for. The word is in the same line. */
  function symbol(kind) {
    const mast = "M12 10 V21 M8 21 H16 M8.5 13 A5 5 0 0 1 8.5 6 M15.5 13 A5 5 0 0 0 15.5 6 M5.5 15.5 A9 9 0 0 1 5.5 3.5 M18.5 15.5 A9 9 0 0 0 18.5 3.5";
    const lines = { client: "M7 8 H17 V21 H7 Z M10 8 V3 M10 12 H14", router: mast, repeater: mast, room: "M4 5 H20 V16 H12 L8 20 V16 H4 Z M8 10.5 H16",
      tracker: "M12 21 C7 15 6 12 6 9.5 A6 6 0 0 1 18 9.5 C18 12 17 15 12 21 Z M12 9 V10", sensor: "M10 14 V5 A2 2 0 0 1 14 5 V14 A4 4 0 1 1 10 14 Z M12 9 V17" };
    const icon = svg("svg", { viewBox: "0 0 24 24", width: 24, height: 24, "aria-hidden": "true" });
    icon.append(svg("path", { d: lines[kind] || "M8 12 A4 4 0 1 1 16 12 A4 4 0 1 1 8 12", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" }));
    return icon;
  }

  /** What the sensors of the mesh told. The numbers come from strangers and nobody checks them. */
  function weatherList(weather) {
    const columns = [["Temp.", "warmth", "°C"], ["Humidity", "humidity", "%"], ["Pressure", "pressure", "hPa"]].filter(([, field]) => weather.some((w) => isNumber(w[field])));
    const number = (field, content) => (field === "warmth" ? content.toFixed(1) : String(Math.round(content))).replace("-", "−");
    return [el("div", "who weather titles", el("span", "name", "Station"), columns.map(([title]) => el("span", "", title)), el("span", "", "Told")),
      el("div", "list", weather.map((w) => el("div", "row who weather", el("span", "name", symbol("sensor"), el("span", "", w.name ? said(w.name) : "Unknown")),
        columns.map(([, field, unit]) => el("span", "", isNumber(w[field]) ? `${number(field, w[field])} ${unit}` : "–")), el("span", "", w.ageS < 90 ? "now" : duration(w.ageS)))))];
  }

  function stationsPage(network) {
    const all = everybody(network);
    const kinds = { all: ["All", () => true], hour: ["1 h", (s) => isNumber(s.ageS) && s.ageS <= 3600], direct: ["Direct", (s) => s.hops === 0], repeat: ["Repeaters", (s) => s.kind === "router" || s.kind === "repeater"] };
    const weather = (network.stations && network.stations.weather) || [];
    if (weather.length > 0) kinds.weather = ["Weather"];
    const count = (id) => (id === "weather" ? weather.length : id === "all" && network.stations ? network.stations.total : all.filter(kinds[id][1]).length);
    const chosen = kinds[only] && count(only) > 0 ? only : "all";
    const buttons = Object.keys(kinds).filter((id) => id === "all" || count(id) > 0).map((id) => {
      const button = el("button", id === chosen ? "on" : "", `${kinds[id][0]} ${count(id)}`);
      button.addEventListener("click", () => { only = id; document.querySelector(".list").scrollTop = 0; draw(); });
      return button;
    });
    if (chosen === "weather") return [el("div", "range filters", buttons), ...weatherList(weather)];
    // A column that no station fills is left out: MeshCore tells neither signal nor battery.
    const columns = [["Kind", (s) => KINDS[s.kind], "kind"], ["Signal", (s) => signal(s, network), "signal"], ["Battery", (s) => (s.battery > 100 ? "USB" : isNumber(s.battery) ? `${s.battery} %` : "")], ["Way", way],
      ["Heard", (s) => (isNumber(s.ageS) ? (s.ageS < 90 ? "now" : duration(s.ageS)) : "")]].filter(([, content]) => all.some(content));
    const line = (s) => el("div", "row who", el("span", "name", symbol(s.kind), el("span", "", s.name ? said(s.name) : "Unknown")), columns.map(([, content, name]) => el("span", name || "", content(s) || "–")));
    const left = chosen === "all" ? count("all") - all.length : 0;
    return [buttons.length > 1 ? el("div", "range filters", buttons) : null,
      el("div", "who titles", el("span", "name", "Station"), columns.map(([title, , name]) => el("span", name || "", title))),
      counted("list", all.filter(kinds[chosen][1]).map(line), left > 0 ? el("p", "text", `And ${left} more that were heard longer ago.`) : null)];
  }

  function nodePage(network) {
    const n = network.node;
    const line = (label, content, unit) => (content === undefined || content === null || content === "" ? null : row(label, value(content, unit)));
    const running = isNumber(n.uptimeS) ? duration(n.uptimeS + (network.ageS || 0)) : null;
    const settingsOfRadio = [n.region, n.preset, isNumber(n.spreadingFactor) ? `SF${n.spreadingFactor}` : null].filter(Boolean).join(", ");
    const rows = network.history && network.history.hours ? hourly(network) : [];
    const battery = network.battery && !network.battery.usb && rows.some((r) => isNumber(r[5]));
    return el("div", "list gap", el("div", "cols",
      el("section", "", line("Name", n.name), line("Model", n.model), line("Role", n.role), line("Firmware", n.firmware), line("Running", running),
        line("Memory used", n.memoryPercent, "%"), line("Queue", n.queue), row("Battery", batteryValue(network))),
      el("section", "", line("Radio", settingsOfRadio), line("Frequency", n.frequencyMhz, "MHz"), line("Slot", n.slot), line("Bandwidth", n.bandwidthKhz, "kHz"),
        line("Coding rate", isNumber(n.codingRate) ? `4/${n.codingRate}` : null), line("Power", n.powerDbm, "dBm"), line("Hop limit", n.hopLimit),
        line("Last signal", n.lastRssi, isNumber(n.lastSnr) ? ["dBm,", n.lastSnr, "dB", strength(n.lastSnr, network)].join(" ").trim() : "dBm"))),
      battery ? el("div", "cols charts", el("div", "", el("div", "k", `Battery, ${isNumber(network.battery.volts) ? "V" : "%"}, 24 h`), chart(rows, 5, "line", { span: "hours", limits: isNumber(network.battery.volts) ? [3, 4.4] : [0, 100] }))) : null);
  }

  let nodeGps = { at: 0, mesh: "", data: null }; // only while the page GPS of a node is open
  const nodeGpsOpen = () => current === "overview" && page === "gps" && Boolean(nodeGps.mesh) && $("main").querySelector("[data-node-gps]") !== null;

  async function loadNodeGps(of = nodeGps.mesh) {
    nodeGps = { at: Date.now(), mesh: of, data: nodeGps.mesh === of ? nodeGps.data : null };
    let data = {};
    try {
      data = ((await peek("/gps.json")).nodes || []).find((one) => one.mesh === of) || {};
    } catch { /* the page says that nothing is known */ }
    if (nodeGps.mesh !== of) return;
    nodeGps.data = data;
    if (nodeGpsOpen()) draw();
  }

  /** The locator of the radio amateurs, six signs. */
  function locatorOf(lat, lon) {
    const [east, north] = [Math.min(lon + 180, 359.99), Math.min(lat + 90, 179.99)]; // at 180° and at the pole
    const letter = (n, first) => String.fromCharCode(first.charCodeAt(0) + Math.floor(n));
    return `${letter(east / 20, "A")}${letter(north / 10, "A")}${Math.floor((east % 20) / 2)}${Math.floor(north % 10)}${letter((east % 2) * 12, "A")}${letter((north % 1) * 24, "A")}`;
  }

  /** Where the node is, as far as it tells. It decides itself when it says more, and nothing goes on the air for this page. */
  function nodeGpsPage(network) {
    const ours = (node) => { node.dataset.nodeGps = ""; return node; };
    const one = nodeGps.mesh === network.id ? nodeGps.data : null;
    if (!one) { if (Date.now() - nodeGps.at > 1900 || nodeGps.mesh !== network.id) loadNodeGps(network.id); return ours(el("div", "list", el("p", "hint", "One moment…"))); }
    if (!("state" in one)) return ours(el("div", "list", el("p", "hint", "The node has not said anything about its GPS yet.")));
    const since = (seconds) => (seconds < 60 ? "now" : `${duration(seconds)} ago`);
    const line = (label, text, more) => row(label, el("div", "v", text, more ? el("small", "", ` ${more}`) : null));
    const meshcore = kindOf(network.id) === "meshcore";
    const known = isNumber(one.lat) && isNumber(one.lon);
    const rough = isNumber(one.blurKm) && one.blurKm >= 0.05;
    const degrees = (value, signs) => `${Math.abs(value).toFixed(rough ? 2 : 4)}° ${signs[value < 0 ? 1 : 0]}`;
    const winds = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
    const state = { on: known && !one.stored ? "On" : "On, no fix yet", off: "Off", none: meshcore ? "No GPS found" : "Not in this node", fixed: "Fixed place" }[one.state] || "Not known";
    const hint = one.readS > 180 ? `${one.openclaw ? "OpenClaw" : "The node"} does not answer now. This is from ${since(one.readS)}.`
      : one.openclaw && meshcore && one.ageS > 1800 ? `The node last answered ${since(one.ageS)}.`
      : one.openclaw && !one.state ? "A later version of the plugin in OpenClaw tells more about the GPS."
      : one.state === "on" && !known ? "The node looks for satellites. That can take minutes and needs a free view of the sky."
        : one.state === "off" ? "GPS is off in the settings of the node. You can switch it on in the app."
          : one.state === "fixed" ? "Somebody has set this place in the node."
            : meshcore ? "MeshCore nodes tell the place and the height, but not the satellites, the speed or the direction."
              : one.state === "on" && !isNumber(one.ageS) ? "Satellites, speed and direction come only with a position that the node sends to the mesh. The station does not ask for one." : "";
    const height = line("Height", isNumber(one.height) ? `${Math.round(one.height)} m` : "–");
    return ours(el("div", "list gap", el("div", "cols",
      el("section", "", line("GPS", state), meshcore ? height : line("Satellites", isNumber(one.used) ? String(one.used) : "–"), meshcore ? null : line("Spread (PDOP)", isNumber(one.spread) ? one.spread.toFixed(1) : "–", isNumber(one.spread) ? (one.spread <= 2 ? "very good" : one.spread <= 5 ? "good" : "poor") : ""),
        meshcore ? null : line("Last sent", isNumber(one.ageS) ? since(one.ageS) : "–")),
      el("section", "", line("Position", known ? `${degrees(one.lat, "NS")}, ${degrees(one.lon, "EW")}` : "–", known && rough ? `± ${one.blurKm < 1 ? `${Math.round(one.blurKm * 1000)} m` : `${one.blurKm.toFixed(1)} km`}` : ""),
        line("Locator", known ? locatorOf(one.lat, one.lon).slice(0, rough && one.blurKm > 2 ? 4 : 6) : "–"), known && one.stored ? line("From", "stored in the node") : null, meshcore ? null : height,
        meshcore ? null : line("Speed", isNumber(one.speed) ? `${one.speed} km/h` : "–", one.speed > 0 && isNumber(one.course) ? `${one.course}° ${winds[Math.round(one.course / 45) % 8]}` : ""))),
    hint ? el("p", "text", hint) : null));
  }

  const CHECKS = { off: "off", waiting: "still collecting history", "low-traffic": "too little traffic to judge", ok: "ok", warning: "warning" };

  /* The page Tools, only for a node that the station reads itself. The signal finder listens. The other two send one request after a tap. */

  const TOOLS = { trace: "Trace route", around: "Who is around me", signal: "Signal finder" };
  const FINDER_MS = 15 * 60 * 1000; // somebody moves an antenna and does not touch the display

  const answers = (network, station) => kindOf(network.id) !== "meshcore" || station.kind === "repeater" || station.kind === "room";

  async function loadBench() {
    if (!tool) return;
    const { mesh: of, station } = tool;
    try {
      const found = await peek(`/tools.json?mesh=${of}&station=${station ? station.id : ""}`);
      if (tool && tool.mesh === of && (tool.station || {}).id === (station || {}).id) bench = found;
    } catch {
      // the next look comes in two seconds
    }
  }

  async function openTool(network, kind, station = null) {
    tool = { mesh: network.id, kind, station, step: kind === "around" || station ? "work" : "choose", id: "", pin: "", message: "", waiting: false };
    bench = { ...bench, samples: [], asked: null };
    const opened = tool;
    draw();
    await loadBench();
    if (tool === opened) { opened.loaded = true; draw(); }
  }

  /** One request on the air. The answers come with the next looks at the station. */
  async function sendRequest(t) {
    if (t.waiting) return;
    if (store.tools.pin && t.step !== "pin") { Object.assign(t, { step: "pin", pin: "", message: "" }); return void draw(); }
    Object.assign(t, { waiting: true, message: "" });
    draw();
    const about = t.kind === "around" ? { tool: "around" } : { tool: "trace", station: t.station.id, near: t.kind === "signal" };
    const answer = await post({ action: "tool", mesh: t.mesh, ...about, ...(t.pin ? { pin: t.pin } : {}) });
    lastTouch = Date.now();
    Object.assign(t, { waiting: false, pin: "", message: answer.message || "" });
    if (answer.ok) Object.assign(t, { id: answer.id, step: "work" });
    else if (!/PIN/.test(t.message)) t.step = "work"; // a wrong PIN stays on its page
    if (tool === t) { await loadBench(); draw(); }
  }

  const decibels = (snr, network) => (isNumber(snr) ? [`${snr} dB`, strength(snr, network)].filter(Boolean).join(" ") : "–");
  const calledOr = (name) => (name ? said(name) : "Unknown");

  /** What is known about the last request of this page. */
  function requestState(t, asked) {
    if (t.waiting) return "Sending…";
    if (t.message) return t.message;
    if (!t.id) return "";
    if (!asked || asked.state === "waiting") return asked ? `Sent. Waiting for answers, ${asked.leftS} seconds left.` : "Sent. Waiting for answers.";
    if (asked.state === "silent") return t.kind === "around" ? "Nobody has answered." : "No answer. The station may be out of reach, or a packet was lost on the way.";
    return asked.state === "failed" ? "The node could not send the request." : "";
  }

  function wayList(title, start, stops, network, end) {
    return el("div", "", el("div", "k", title), el("div", "row station", el("span", "", calledOr(start))),
      stops.map(([name, snr]) => el("div", "row station", el("span", "", "→ ", calledOr(name)), el("small", "", decibels(snr, network)))),
      end ? el("div", "row station", el("span", "hid", "→ ", calledOr(end)), el("small", "", "does not answer")) : null);
  }

  /** The signal of one station over the last half hour, one dot for each packet. */
  function trail(samples) {
    const W = 500, H = 142, left = 46, top = 9, inner = H - 31, span = 1800;
    const shown = samples.filter(([age]) => age <= span);
    const node = svg("svg", { viewBox: `0 0 ${W} ${H}` });
    if (shown.length === 0) { node.append(svg("text", { x: left, y: H / 2 }, "nothing heard yet")); return node; }
    const values = shown.map(([, snr]) => snr);
    const low = Math.floor((Math.min(...values) - 1) / 5) * 5;
    const high = Math.max(low + 10, Math.ceil((Math.max(...values) + 1) / 5) * 5);
    const x = (age) => left + 4 + (1 - age / span) * (W - left - 8);
    const y = (snr) => top + ((high - snr) / (high - low)) * inner;
    for (const mark of [low, (low + high) / 2, high]) {
      node.append(svg("line", { class: "grid", x1: left, x2: W, y1: y(mark), y2: y(mark) }), svg("text", { x: left - 8, y: y(mark) + 5, "text-anchor": "end" }, String(mark)));
    }
    node.append(svg("polyline", { class: "line", points: shown.map(([age, snr]) => `${x(age)},${y(snr)}`).join(" ") }));
    for (const [age, snr] of shown) node.append(svg("circle", { class: "dot", cx: x(age), cy: y(snr), r: 3.5 }));
    node.append(svg("text", { x: left, y: H - 4 }, "30 min ago"), svg("text", { x: W, y: H - 4, "text-anchor": "end" }, "now"));
    return node;
  }

  function toolsPage(network) {
    if (tool && tool.mesh !== network.id) tool = null;
    const t = tool;
    const mayAsk = Boolean(store.tools && store.tools.on);
    if (!t) {
      const choice = (kind, detail) => { const button = key(TOOLS[kind], () => openTool(network, kind), "choice"); button.append(el("small", "", detail)); return button; };
      return [el("div", "list", el("div", "menu", mayAsk ? [choice("trace", "each hop to a station"), choice("around", "who hears you directly")] : null, choice("signal", "for placing an antenna")),
        el("p", "text", mayAsk ? "Trace route and Who is around me send one request on the air for each tap. The signal finder listens."
          : "The signal finder only listens. Trace route and Who is around me send on the air, so they are off at first. Switch them on in the settings: What to show, Tools."))];
    }
    const back = key("Back", () => { if (t.step === "pin") Object.assign(t, { step: "work", message: "" }); else if (t.station) return void openTool(network, t.kind); else tool = null; draw(); }, "small");
    const title = el("div", "head", el("h2", "cut", TOOLS[t.kind], t.station ? [": ", calledOr(t.station.name)] : ""), back);
    if (t.step === "choose") {
      const all = bench.stations.filter((s) => (t.kind === "signal" ? s.hops === 0 || (kindOf(network.id) === "meshcore" && answers(network, s)) : answers(network, s) || s.hops > 0));
      const line = (s) => wideKey(t, el("span", "cut", calledOr(s.name)), [KINDS[s.kind], way(s), isNumber(s.ageS) ? ago(s.ageS) : ""].filter(Boolean).join(", "), () => openTool(network, t.kind, s));
      return [title, el("div", "list", all.length > 0 ? all.map(line) : el("p", "hint", !t.loaded ? "One moment…" : t.kind === "signal" ? "Your node has not heard a station directly yet." : "Your node does not know a station yet."))];
    }
    if (t.step === "pin") return [title, pinPad(t, el("div", "text", "One request goes on the air."), el("p", "message", t.waiting ? "Sending…" : t.message), "Send", () => { if (t.pin) sendRequest(t); })];
    const asked = t.id && bench.asked && bench.asked.id === t.id ? bench.asked : null;
    const open = t.waiting || Boolean(t.id && (!asked || asked.state === "waiting"));
    const send = (label) => { const button = key(label, () => sendRequest(t), "word main read"); button.disabled = open; return mayAsk ? button : null; };
    const state = el("p", "message", requestState(t, asked));
    if (t.kind === "signal") {
      const [age, snr, rssi] = bench.samples[bench.samples.length - 1] || [];
      const best = bench.samples.reduce((top, one) => (!top || one[1] > top[1] ? one : top), null);
      const word = strength(snr, network);
      const detour = asked && asked.state === "done" && asked.there.length > 1;
      return [title, el("div", "list", el("div", "finder", el("div", "", el("div", "big", el("b", "", isNumber(snr) ? String(snr) : "–"), el("span", "v", isNumber(snr) ? `dB${word ? ` ${word}` : ""}` : "")),
        row("Heard", value(isNumber(age) ? (age < 60 ? `${age} s ago` : ago(age)) : null)), row("Strength", value(rssi, "dBm")), row("Best in 1 h", value(best && best[1], "dB"))),
      el("div", "charts", el("div", "k", "Signal, dB"), trail(bench.samples),
        detour ? el("p", "message", "The answer came over other radios. So it says nothing about the direct signal.")
          : t.waiting || t.id || t.message ? state : el("p", "message", "A new value comes with each packet that your node hears directly from this station.")))),
      answers(network, t.station) ? send("Ask for a signal now") : null];
    }
    if (t.kind === "around") {
      const found = asked ? [...asked.found].sort((a, b) => (b[2] ?? -99) - (a[2] ?? -99)) : [];
      return [title, found.length > 0 ? el("div", "who around titles", el("span", "name", "Station"), el("span", "", "Hears you"), el("span", "", "You hear it")) : null,
        el("div", "list", found.map(([name, kind, here, there]) => el("div", "row who around", el("span", "name", symbol(kind), el("span", "", calledOr(name))), el("span", "", decibels(there, network)), el("span", "", decibels(here, network)))),
          t.id || t.waiting || t.message ? state : el("p", "text", kindOf(network.id) === "meshcore" ? "Your node asks once who hears it directly. Repeaters and sensors answer, the nodes of people do not."
            : "Your node asks once who hears it directly. Nodes with your main channel answer. The request is not passed on.")),
        send(t.id ? "Ask again" : "Ask on the air")];
    }
    const done = asked && asked.state === "done";
    const own = (network.node && network.node.name) || "This node";
    const lastStop = done && asked.there.length > 0 ? asked.there[asked.there.length - 1][0] : "";
    return [title, el("div", "list", done ? el("div", "cols", wayList("There", own, asked.there, network, asked.ends ? asked.name : ""), asked.back.length > 0 ? wayList("Back", lastStop, asked.back, network) : el("p", "text", "The way back is not known.")) : null,
      t.id || t.waiting || t.message ? state : el("p", "text", "One request goes along the way to this station and back. Each radio adds how well it heard the one before. This can take a minute.",
        answers(network, t.station) ? "" : " This station does not answer by itself, so you see the way up to the last repeater.")),
    send(t.id ? "Trace again" : "Trace on the air")];
  }

  function watching(network) {
    const { checks = {}, checkedAt, nodes = [] } = network.warnings;
    const old = !checkedAt || Date.now() - Date.parse(checkedAt) > 30 * 60 * 1000;
    const state = (name, value) => `${name}: ${CHECKS[value] || value}`;
    return [el("div", "k", `Watching on ${network.label}`),
      old ? el("div", "item", "Checks are paused while the radio link is down") : null,
      el("div", "item", [checks.noise && state("Noise", checks.noise), checks.reception && state("Reception", checks.reception)].filter(Boolean).join(", ") || "–"),
      nodes.map((n) => el("div", "item", said(n.name), el("span", "when", [
        isNumber(n.silentHours) ? `last heard ${n.silentHours < 1 ? "under 1" : Math.round(n.silentHours)} h ago` : "not heard yet",
        isNumber(n.battery) ? `battery ${n.battery} ${n.unit}` : null].filter(Boolean).join(", "))))];
  }

  /** From when to when, without saying the day twice. Before the clock is set, nobody knows. */
  function span(since, until, open) {
    const parts = (at) => { const text = moment(at); const cut = text.lastIndexOf(", "); return [text.slice(0, cut), text.slice(cut + 2), text]; };
    if (!since) return "Time not known, the clock was not set";
    const [day, , from] = parts(since);
    if (open) return `since ${from}`;
    const [last, time, to] = parts(until || since);
    return from === to ? from : `${from} to ${day === last ? time : to}`;
  }

  /** An event of the station in words. Names and errors come from others. */
  function eventText(e) {
    const label = meshName(e.mesh);
    const was = e.open ? "is" : "was";
    if (e.kind === "lost") return [`No data from ${label}: `, said(e.text)];
    if (e.kind === "power") return ["Low power: the power supply is too weak"];
    if (e.kind === "heat") return [`This computer ${was} too hot`];
    if (e.kind === "network") return [`The ${e.text} ${was} gone`];
    if (e.kind === "start") return ["This computer started again"];
    if (e.kind === "version") return [`Version ${number(e.text)} of the station was installed`];
    if (e.kind !== "new") return null;
    const more = e.times - e.names.length;
    const names = e.names.map((name, i) => [i ? ", " : ": ", said(name)]);
    return [`${e.times === 1 ? "New station" : `${e.times} new stations`} on ${label}`, names, names.length > 0 && more > 0 ? ` and ${more} more` : ""];
  }

  function eventWhen(e) {
    const end = { restart: ", then this computer started again", removed: ", then taken off this display" }[e.end] || "";
    const times = e.times > 1 && e.kind !== "new" ? `, ${e.times} times` : "";
    return `${span(e.since && e.since * 1000, e.until && e.until * 1000, e.open)}${times}${end}`;
  }

  /** One list of everything, newest on top: the events of the station, and the radio warnings of OpenClaw. */
  function happenedPage() {
    const list = networks().filter((n) => inView(n.id));
    const on = list.filter((n) => n.warnings && n.warnings.enabled);
    const off = list.filter((n) => n.warnings && !n.warnings.enabled);
    const warning = (n, open) => (w) => ({ open, at: Date.parse((!open && w.until) || w.since) || 0, text: [`${n.label}: `, said(w.text || w.kind)], when: span(w.since, w.until, open) });
    const own = events().filter((e) => (e.mesh ? inView(e.mesh) : !several() || !mesh)).map((e) => ({ open: e.open, at: (e.open ? e.since : e.until) * 1000, text: eventText(e), when: eventWhen(e) })).filter((e) => e.text);
    // An event without a time stays where the station has put it, next to the one before.
    own.forEach((e, i) => { if (!e.at) e.at = i ? own[i - 1].at : Date.now(); });
    const all = [...own, ...radioFaults(), ...on.flatMap((n) => [...openWarnings(n).map(warning(n, true)), ...(n.warnings.past || []).map(warning(n, false))])].sort((a, b) => b.at - a.at);
    const open = all.filter((e) => e.open);
    const past = all.filter((e) => !e.open);
    const item = (e) => el("div", e.open ? "item open" : "item", e.text, el("span", "when", e.when));
    const state = open.length > 0 ? el("span", "state off", `${open.length} open`) : list.some(trouble) ? el("span", "state off", "Old data") : el("span", "state", "All clear");
    return [head("What happened", state), el("div", "list",
      open.length > 0 ? [el("div", "k", "Now"), open.map(item), el("div", "k", "Earlier")] : null,
      past.length > 0 ? past.map(item) : el("div", "item", "Nothing yet"),
      on.map(watching),
      off.length > 0 ? el("p", "hint", `${off.map((n) => n.label).join(" and ")}: radio warnings are off. They tell you when noise rises, reception drops, or a node on your list goes quiet or runs low on battery. To switch them on, ask your agent: `, el("b", "", "“Set up radio warnings.”")) : null)];
  }

  /* Settings: every request carries the PIN, and admin.py checks it. The
     PIN is forgotten when the screen is left or after two minutes. */

  const LAYERS = {
    lower: ["1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm._@"],
    upper: ["1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM._@"],
    signs: ["!\"#$%&'()*+", ",-./:;<=>?@", "[\\]^_`{|}~"],
  };
  // For the name and the token of DuckDNS: nothing else can be in them.
  const NAME_KEYS = { lower: ["1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm"], upper: ["1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm"], signs: ["-"] };
  const TOKEN_KEYS = { lower: ["1234567890", "abcdef-"], upper: ["1234567890", "abcdef-"], signs: ["-"] };
  // For a text instead of a password: German letters, and what a sentence needs.
  const WORDS = {
    lower: ["1234567890", "qwertzuiopü", "asdfghjklöä", "yxcvbnmß,.?"],
    upper: ["1234567890", "QWERTZUIOPÜ", "ASDFGHJKLÖÄ", "YXCVBNMß,.!"],
    signs: ["!\"#$%&'()*+", ",-./:;<=>?@", "[\\]^_`{|}~€°"],
    // The row of the numbers has the suggestions here. Digits come back with the globe.
    chinese: ["qwertyuiop", "asdfghjkl？", "zxcvbnm，。！"],
    // Each one is a single character, so that Delete takes away all of it.
    emojis: ["😀😂😊😉😍😎🤔😢😡😴", "👍👎👋🙏👏💪👌🤝💚🎉", "🌞⛅🌂💡⛄🌙🌈🔥💧🌲", "🏠🚗🚲🗻📡🔋📍⏰✅❌"],
  };
  let settings = {};

  /** `asked` has the pages that wait for an answer, each by its view. A page waits only for what was asked on it: the station may need seconds, and somebody who has gone on meanwhile can tap at once. */
  const leaveSettings = () => { settings = { view: "pin", pin: "", message: "", asked: [], get waiting() { return this.asked.includes(this.view); } }; };
  leaveSettings();
  // While the setup assistant runs, the other screens lead back to it.
  const home = (view) => (settings.guide ? "guide" : view);

  /** A list of equal things: the keys beside it say how many there are. */
  function counted(name, ...lines) {
    const node = el("div", name, ...lines);
    node.dataset.count = "";
    return node;
  }

  function key(label, action, className = "") {
    const button = el("button", `key ${className}`.trim(), label);
    button.addEventListener("click", action);
    return button;
  }

  // What concerns a mesh and not the settings. While the example is shown, none of it leaves this page.
  const OF_THE_MESH = ["reply", "tool", "private-read", "wake"];

  async function post(request) {
    if (demo && OF_THE_MESH.includes(request.action)) return demo.act(request);
    try {
      const response = await fetch("/admin", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request) });
      return await response.json();
    } catch {
      return { ok: false, message: "No answer from the settings helper" };
    }
  }

  /** Asks the station, and the page waits. `away`: somebody has gone to another page of the settings meanwhile, so the answer must not lead them elsewhere. */
  async function ask(action, extra = {}) {
    const session = settings;
    const page = session.view;
    session.asked.push(page);
    draw();
    await saved; // what somebody has just changed comes first
    const answer = await post({ action, pin: session.pin, ...extra });
    session.asked.splice(session.asked.indexOf(page), 1);
    const away = session.view !== page;
    if (!away || !ONLY_READ.includes(action)) session.message = answer.message || "";
    lastTouch = Date.now();
    return settings === session ? { ...answer, away } : { ok: false, left: true };
  }

  const ONLY_READ = ["info", "apps-router", "wifi-list", "usb-list", "zone-list", "station-check", "security-check", "settings-find"];

  let saved = Promise.resolve();

  /** A changed setting shows at once, and the station is told meanwhile: its answer takes a second on a small computer. One change waits for the other.
      After the last one counts what the station says, so a refused change goes back. */
  function change(action, extra, now) {
    const s = settings;
    if (!s.open) s.before = structuredClone(s.info);
    s.open = (s.open || 0) + 1;
    s.changes = (s.changes || 0) + 1;
    s.message = "";
    now(s.info);
    store.show = s.info.show;
    draw();
    saved = saved.then(async () => {
      const answer = await post({ action, pin: s.pin, ...extra });
      lastTouch = Date.now();
      s.open -= 1;
      if (answer.message) s.message = answer.message;
      const told = Object.keys(answer).filter((name) => name in s.info);
      s.told = { ...s.told, ...Object.fromEntries(told.map((name) => [name, answer[name]])) };
      s.unsure = s.unsure || !answer.ok || told.length === 0;
      if (s.open || settings !== s) return;
      if (s.unsure) {
        const all = await post({ action: "info", pin: s.pin });
        if (s.open || settings !== s) return;
        s.info = all.ok ? all : { ...s.before, ...s.told };
      } else Object.assign(s.info, s.told);
      Object.assign(s, { told: {}, unsure: false });
      const news = await loadNetworks(); // a page can come or go
      if (settings !== s || s.open) return;
      store = news;
      draw();
    }).catch(console.error);
  }

  async function unlock() {
    const answer = await ask("info");
    if (answer.left) return;
    if (answer.ok) {
      const guided = settings.start || !answer.setUp;
      Object.assign(settings, { view: guided ? "guide" : "menu", guide: guided ? "welcome" : null, info: answer });
      if (!guided && settings.goal === "network") return void openWifi();
    }
    else settings.pin = "";
    draw();
  }

  /** A new station has no PIN. Whoever sets it up types one twice, then the settings open. */
  async function choosePin() {
    const s = settings;
    if (!s.firstPin) Object.assign(s, s.pin.length < 6 ? { message: "At least 6 digits" } : { firstPin: s.pin, pin: "", message: "" });
    else if (s.firstPin !== s.pin) Object.assign(s, { firstPin: "", pin: "", message: "Not the same. Once more, please." });
    else {
      const answer = await ask("pin-first");
      if (answer.left) return;
      store.pinSet = true;  // also when somebody was faster: then the usual page asks for it
      if (answer.ok) return unlock();
      s.pin = s.firstPin = "";
    }
    draw();
  }

  /** Reads the settings again. No page waits for it, and what somebody changes meanwhile counts more than an answer from before. */
  function reloadInfo() {
    const s = settings;
    s.old = true;
    s.reading = s.reading || (async () => {
      while (s.old && settings === s) {
        s.old = false;
        await saved;
        const { changes } = s;
        const answer = await post({ action: "info", pin: s.pin });
        lastTouch = Date.now();
        if (s.changes !== changes) s.old = true;
        else if (answer.ok) s.info = answer;
        else s.message = answer.message || "";
      }
      s.reading = null;
      if (settings === s) draw();
    })();
    return s.reading;
  }

  async function openWifi() {
    settings.view = "wifi";
    if (settings.info.network && settings.info.network.wired && !settings.info.network.wifi) return void draw(); // no WiFi in this computer
    const answer = await ask("wifi-list");
    if (answer.ok) settings.wifi = answer.networks;
    draw();
  }

  async function rejoinWifi(ssid) {
    const answer = await ask("wifi-join", { ssid });
    if (answer.left) return;
    if (!answer.away) Object.assign(settings, answer.ok ? { view: home("menu") } : { view: "password", ssid, password: "", showPassword: false, layer: "lower" });
    draw();
    if (answer.ok) reloadInfo();
  }

  async function joinWifi(ssid, password) {
    const answer = await ask("wifi-set", { ssid, password });
    if (answer.left) return;
    if (!answer.away) Object.assign(settings, { password: "", view: answer.ok ? home("menu") : "wifi" });
    draw();
    if (answer.ok) reloadInfo();
  }

  async function runJob(action, extra, view) {
    const s = settings;
    Object.assign(s, { view, message: "Working…" });
    draw();
    await saved;
    const answer = await post({ action, pin: s.pin, ...extra }); // the key for it was on the page before, so nothing here has to wait
    lastTouch = Date.now();
    if (settings !== s) return;
    s.message = answer.message || "";
    if (answer.ok && (action === "ticker-set" || action === "private-set")) store = await loadNetworks(); // the page Messages comes or goes with a channel
    if (answer.ok && action === "settings-load") refreshJob();
    if (answer.ok && action === "shut-down") settings.view = "off";
    else if (answer.ok && action !== "restart") reloadInfo();
    draw();
  }

  const confirmFirst = (question, action, extra = {}, after = "menu", detail = "") => () => {
    Object.assign(settings, { view: "confirm", question, detail, action, extra, after, message: "" });
    draw();
  };

  /* Mesh setup: where the numbers of each mesh come from, and the pairing with OpenClaw. */

  const ONE_CONNECTION = "A node serves one connection at a time. If OpenClaw or an app uses it, do not choose Network or USB.";
  const MESHES = { meshtastic: "Meshtastic", meshcore: "MeshCore" };
  const PORTS = { meshtastic: 4403, meshcore: 5000 };

  /** The mesh of a node. The first node has its name as the id, more are meshtastic-2 and so on, see nodes.py. */
  const kindOf = (id) => String(id || "").split("-")[0];

  /** What somebody has called this node, or else the name of its mesh. */
  function meshName(id) {
    const set = ((settings.info || {}).sources || {})[id];
    const usual = MESHES[kindOf(id)] ? [MESHES[kindOf(id)], ...id.split("-").slice(1)].join(" ") : id || "";
    return (set && set.label) || ((store.configured || {}).names || {})[id] || usual;
  }

  const nodesOf = (s) => Object.keys(s.info.sources);

  /** "usb-Maker_Product_SERIAL-if00" as a readable name and the end of the serial number. A device without a number has its socket there, see usb.py. */
  function usbName(id, name = "", socket = (id.match(/usb-\d+:([\d.]+):.*@/) || [])[1]) {
    if (id.includes("@")) return [name ? name.replace(/^usb-([^_]*_)?/, "").replace(/-(if|port).*$/, "").split("_").join(" ") : "", socket ? `socket ${socket}` : "in its socket"];
    const parts = id.replace(/^usb-/, "").replace(/-(if|port).*$/, "").split("_");
    const serial = parts.length > 1 ? parts.pop() : "";
    return [parts.join(" "), serial.slice(-8)];
  }

  async function openUsb(mesh, view = "usb") {
    Object.assign(settings, { view, mesh, devices: null, message: "" });
    const answer = await ask("usb-list");
    if (answer.ok) settings.devices = answer.devices;
    draw();
  }

  /** The ways to read a node. The chosen one is marked. Only the first node of a mesh can come through OpenClaw, and it stays in the settings when it is off. */
  function waysToRead(s, mesh) {
    const source = s.adding ? { mode: "", host: "", port: PORTS[mesh] } : s.info.sources[mesh];
    const first = Boolean(MESHES[mesh]) && (!s.adding || s.info.sources[mesh].mode === "off");
    const way = (mode, title, detail, action) => {
      const button = key(title, () => { if (!s.waiting) action(); }, `choice${source.mode === mode ? " main" : ""}`);
      button.append(el("small", "", detail));
      return button;
    };
    return el("div", "menu two",
      first ? way("gateway", "Through OpenClaw", "a plugin uses this node", () => setSource(mesh, "gateway")) : null,
      way("direct", "Network", "WiFi or cable, monitoring only", () => { Object.assign(s, { view: "address", mesh, host: source.host, port: String(source.port), field: "host", message: "" }); draw(); }),
      way("usb", "USB cable", "plugged in here", () => openUsb(mesh)),
      s.adding || s.guide || source.mode === "off" ? null : way("name", "Name", said(meshName(mesh)), () => { Object.assign(s, { message: "", ...naming(source.name || "") }); draw(); }),
      s.adding ? null : first ? way("off", "No node", `do not show ${MESHES[mesh]}`, () => setSource(mesh, "off"))
        : way("remove", "Remove", "with its history", confirmFirst(`Remove ${meshName(mesh)} from this station? The numbers of its last 90 days are deleted. The node itself is not changed.`, "source-remove", { mesh }, "mesh")));
  }

  /* An amateur radio: its cable, then what the display may do. The station runs the installer of the add-on Radio, and this page starts again. */

  const radioName = (number, one) => one.name || (number === "1" ? "Radio" : `Radio ${number}`);


  function radioCableScreen(s, back, message) {
    const list = s.devices || [];
    const line = (device) => {
      const [name, serial] = usbName(device.id, device.name);
      const used = device.usedBy ? `used for ${device.usedBy === "radio" ? "a radio" : meshName(device.usedBy)}` : "free";
      const button = wideKey(s, name, `${serial}, ${used}`, () => { Object.assign(s, { view: "radio-may", device: device.id, message: "" }); draw(); });
      button.disabled = Boolean(device.usedBy);
      return button;
    };
    return [head("Which cable is the radio on?", back("add")), message, el("div", "list", list.map(line),
      s.devices && !list.length ? el("p", "text", "No cable found. Use the programming cable of the radio, and plug it in here.") : null,
      el("p", "text", "The radio needs the Ferrite firmware and its programming cable. The station opens only the cable that you choose."),
      list.some((device) => device.socket !== undefined) ? el("p", "text", "A cable with a socket in its line has no serial number of its own. The station knows it by the socket, so leave it in this one.") : null)];
  }

  function radioMayScreen(s, back, message) {
    const add = (tune) => async () => { await ask("radio-add", { device: s.device, tune }); draw(); refreshJob(); };
    return [head("What may the display do?", back("radio-cable")), message, el("div", "list",
      wideKey(s, "Show and tune", "everybody at the display can tune", add(true)),
      wideKey(s, "Only show", "nobody can change the radio from here", add(false)),
      el("p", "text", "The station never presses the transmit key. You can change this here later. After a tap, the radio appears at the top of the display."),
      el("p", "text warn", "Some cables press the transmit key when they are connected. Look at the radio now. If its transmit light comes on, pull the cable."))];
  }

  function radioScreen(s, back, message) {
    const one = s.info.radios[s.radio];
    if (!one) return meshScreen(s, back, message);
    const set = (name) => () => change("radio-set", { radio: Number(s.radio), [name]: !one[name] }, ({ radios }) => { radios[s.radio][name] = !one[name]; });
    const name = radioName(s.radio, one);
    return [head(said(name), back("mesh")), message, el("div", "list",
      switchKey(s, "Everybody at the display can tune", one.tune, set("tune")),
      switchKey(s, "It stands beside this station", one.here, set("here")),
      wideKey(s, "Remove", "with its pictures", confirmFirst(`Remove ${name} from this station? The pictures that it has received are deleted. The middle of the map stays. The radio itself is not changed.`, "radio-remove", { radio: Number(s.radio) }, "mesh")),
      el("p", "text", "Beside this station: then the stations that the radio hears can go on the map, around its own place. The map is under What to show."),
      el("p", "text", `Its cable: ${usbName(one.device).filter(Boolean).join(", ")}. For another cable, remove the radio and add it again.`))];
  }

  function usbScreen(s, back, message) {
    const list = s.devices || [];
    return [head("USB devices", back(home("source"))), message, el("div", "list",
      list.map((device) => {
        const [name, serial] = usbName(device.id, device.name);
        const button = key(name, () => { if (!s.waiting) setSource(s.mesh, "usb", { device: device.id }); }, "wide");
        button.append(el("small", "", device.usedBy ? `${serial}, used for ${device.usedBy === "radio" ? "the radio" : meshName(device.usedBy)}` : serial));
        return button;
      }),
      s.devices && !list.length ? el("p", "text", "No node found. Use a USB cable that carries data, not only power.") : null,
      list.length > 1 ? el("p", "text", "Not sure which one it is? Unplug the other node, go back and open this list again.") : null,
      list.some((device) => device.socket !== undefined) ? el("p", "text", "A device with a socket in its line has no serial number of its own. The station knows it by the socket, so leave it in this one.") : null,
      kindOf(s.mesh) === "meshcore" ? el("p", "text", "MeshCore answers on USB only with the USB build of its firmware. With the Bluetooth and WiFi build, choose Network.") : null)];
  }

  async function setSource(mesh, mode, more = {}) {
    const { adding } = settings;
    const answer = await ask(adding ? "source-add" : "source-set", { mesh, mode, ...more });
    if (answer.left) return;
    if (answer.ok && !answer.away) {
      settings.view = home("mesh");
      if (adding) Object.assign(settings, { adding: false, mesh: answer.mesh, ...naming("") });
      if (settings.guide) settings.guide = guideStep(1);
    }
    if (adding && settings.message === "Saved") settings.message = ""; // else the page for the name has no room for its hint
    draw();
    if (answer.ok) reloadInfo();
  }

  /** The binding made with the code that this page showed. An older one does not count. */
  function newBinding(s) {
    const binding = s.info && s.info.binding;
    return binding && !binding.waitingS && binding.bound && binding.bound.since !== s.boundBefore ? binding.bound : null;
  }

  /** After the pairing, the first numbers from OpenClaw close the page. Numbers that the station reads itself have readAt. */
  function closeBind() {
    if (current !== "settings" || settings.view !== "bind" || settings.waiting) return;
    const bound = newBinding(settings);
    const age = (Date.now() - Date.parse(bound ? bound.since : "")) / 1000;
    if (!networks().some((n) => !n.readAt && isNumber(n.ageS) && n.ageS <= age)) return;
    if (settings.guide) Object.assign(settings, { view: "guide", guide: guideStep(1), code: "" });
    else { leaveSettings(); current = "overview"; }
  }

  async function startBind() {
    const before = settings.info.binding && settings.info.binding.bound;
    const answer = await ask("bind-start");
    if (answer.left) return;
    if (answer.ok) Object.assign(settings, { view: "bind", code: answer.code, boundBefore: before ? before.since : null });
    draw();
    reloadInfo();
  }

  async function stopBind(action) {
    const answer = await ask(action);
    if (answer.left) return;
    Object.assign(settings, { code: "" }, answer.away ? {} : { view: home("mesh") });
    draw();
    reloadInfo();
  }

  /** The page where a node gets its name. */
  const naming = (name) => ({ view: "source-name", name, layer: name ? "lower" : "upper", hanzi: false, spelt: "" });

  function meshScreen(s, back, message) {
    const info = s.info || {};
    const bound = info.binding && info.binding.bound;
    const open = (change) => () => { if (!s.waiting) { Object.assign(s, { message: "", ...change }); draw(); } };
    const line = (mesh) => {
      const source = info.sources[mesh];
      const text = { gateway: "through OpenClaw", direct: `network, ${source.host}:${source.port}`, usb: `USB, ${usbName(source.device || "")[1]}` }[source.mode];
      const button = key(said(meshName(mesh)), open({ view: "source", mesh, adding: false }), "wide");
      button.append(el("small", "", source.name ? `${MESHES[kindOf(mesh)]}, ${text}` : text));
      return button;
    };
    const pair = key("OpenClaw", () => { if (!s.waiting) { if (bound) { Object.assign(s, { view: "bound", message: "" }); draw(); } else startBind(); } }, "wide");
    pair.append(el("small", "", bound ? `bound to ${bound.name}` : "not bound, tap to bind"));
    return [head("Mesh setup", el("div", "buttons", key("Add", open({ view: "add" }), "small"), back("menu"))), message, el("div", "list", pair, meshesIn(s).map(line),
      Object.entries(info.radios || {}).map(([number, one]) => wideKey(s, said(radioName(number, one)), `RT-950 Pro, USB, ${one.tune ? "shows and tunes" : "only shows"}`, open({ view: "radio", radio: number }))),
      sources().filter((one) => one.one && one.kind !== "radio").map((one) => el("div", "item", said(one.label), el("span", "when", "add-on, set up with its installer"))),
      el("p", "text", "Read a node through OpenClaw when one of its plugins uses it. That works with one node of each mesh. Use the network or a USB cable for nodes that nothing else uses."))];
  }

  /** One more node: first its mesh, then the ways to read it, then its name. Or an amateur radio. */
  function addScreen(s, back, message) {
    const choose = (mesh) => wideKey(s, MESHES[mesh], s.info.sources[mesh].mode === "off" ? "through OpenClaw, network or USB" : "network or USB", () => { Object.assign(s, { view: "source", mesh, adding: true, message: "" }); draw(); });
    return [head("Add", back("mesh")), message, el("div", "list", Object.keys(MESHES).map(choose),
      wideKey(s, "Amateur radio", "RT-950 Pro with Ferrite, USB", () => openUsb("", "radio-cable")),
      el("p", "text", "An RTL-SDR stick is an add-on. Log in to this station with SSH and run its installer, as described at:"),
      el("p", "command", `${REPO}/tree/main/addons`))];
  }

  function nameScreen(s, back, message) {
    const save = async () => {
      const answer = await ask("source-name", { mesh: s.mesh, name: s.name });
      if (answer.left || !answer.ok) return void draw();
      if (!answer.away) s.view = "mesh";
      draw();
      await reloadInfo();
      store = await loadNetworks(); // the line at the top has the name, too
      draw();
    };
    return [head(["Name of ", said(meshName(s.mesh))], back("mesh")), entry(s, "name"), s.waiting || s.message ? message : el("p", "message", "For example where it stands. Empty for the usual name."),
      keyboard(s, "name", 16, "Save", () => { if (!s.waiting) save(); }, WORDS)];
  }

  /* What to show: the first page, the parts of the overview, and the channels. */

  const NUMBERS = [["day", "Heard 24 h, large"], ["hour", "Heard 1 h"], ["noise", "Noise"], ["channel", "Channel busy"], ["airtime", "Airtime"], ["battery", "Battery"]];

  const meshesIn = (s) => nodesOf(s).filter((mesh) => s.info.sources[mesh].mode !== "off");

  /** `more` has one thing: a value of its own, or one number of a mesh on the overview (part), or the latest message there. */
  function setShow(more) {
    change("show-set", more, ({ show }) => {
      const { part, on, mesh, ...rest } = more;
      Object.assign(show, rest);
      if (!part) return;
      const [place, name] = part === "message" ? [show, "overview"] : [show.numbers, mesh];
      place[name] = [...place[name].filter((p) => p !== part), ...(on ? [part] : [])];
    });
  }

  /** The channels that are switched on, of all nodes. */
  const shownIn = (s) => Object.entries(s.info.ticker).flatMap(([mesh, list]) => (list || []).filter((c) => c.on).map((c) => ({ ...c, mesh })));

  function showScreen(s, back, message) {
    const on = shownIn(s);
    const plan = s.info.show;
    const go = (view) => () => { Object.assign(s, { view, message: "" }); draw(); reloadInfo(); };
    const first = (id, label, off = false) => {
      const button = key(label, () => setShow({ first: id }), `word${plan.first === id ? " main" : ""}`);
      button.disabled = off;
      return button;
    };
    const large = on.find((c) => c.id === plan.channel);
    const { gateway = true } = store.configured || {}; // before anything is set up, each mesh waits for an OpenClaw that nobody has bound
    const meshes = meshesIn(s).filter((mesh) => gateway || s.info.sources[mesh].mode !== "gateway" || networks().some((n) => n.id === mesh));
    const others = [...addons.values()].filter((one) => one.page.source);
    const alone = meshes.length === 0 && others.length === 1 ? others[0] : null; // its page takes the place of the overview
    const numbers = alone ? nameOf(alone) : "Numbers";
    const empty = plan.first === "messages" && !(alone && alone.page.messages) && (plan.channel ? !large : on.length === 0) ? meshes.length === 0 ? "No messages here, so you see the overview" : "Its channel is off, so you see the numbers"
      : plan.first === "map" && !(plan.map && (store.mapSent || drawn().length)) ? (alone ? `No stations yet, so you see ${numbers}` : "No stations yet, so you see the numbers") : "";
    // The menu can only be hidden on Messages as the first page. The line stays where it is, so that nothing jumps under the finger.
    const hide = plan.first === "messages" ? switchKey(s, "Hide the menu on Messages", plan.quiet === true, () => setShow({ quiet: plan.quiet !== true }))
      : wideKey(s, "Hide the menu on Messages", "only as the first page", () => {});
    hide.disabled = plan.first !== "messages";
    return [head("What to show", back("menu")), s.message ? message : null, el("div", "list gap",
      el("div", "first", el("div", "", el("b", "", "First page"), el("small", "", empty || "The display returns here after two minutes")),
        el("div", "which", first("numbers", numbers), first("messages", "Messages"), first("map", "Map", !plan.map && plan.first !== "map"))),
      sources().length > 3 ? el("div", "first", el("div", "", el("b", "", "Cards on the overview"), el("small", "", plan.large ? "Three at a time, a swipe shows the others" : "All at once, with the most important numbers")),
        el("div", "which", [["Small", false], ["Large", true]].map(([label, large]) => key(label, () => setShow({ large }), `word${(plan.large === true) === large ? " main" : ""}`)))) : null,
      meshes.length === 0 ? null : wideKey(s, "Numbers on the overview", [...new Set(meshes.map((mesh) => plan.numbers[mesh].length))].join(" and ") + ` of ${NUMBERS.length}`, go("overview")),
      wideKey(s, "Map", !plan.map ? "off" : store.mapSent || drawn().length ? "on" : "on, no stations yet", go("map")),
      throughOpenClaw() ? wideKey(s, "List of stations", !plan.stations ? "off" : store.stationsSent ? "on" : "on, nothing sent", go("stations")) : null,
      meshes.some((mesh) => s.info.sources[mesh].mode === "gateway") ? wideKey(s, "GPS of the nodes", !plan.gps ? "off" : store.gpsSent.length ? "on" : "on, nothing sent", go("gps")) : null,
      meshes.length === 0 ? null : wideKey(s, "Channels", on.length === 0 ? "no messages" : `${on.length} on`, go("ticker")),
      on.length > 1 || plan.channel ? wideKey(s, "Channel on the page Messages", large ? said(large.name) : plan.channel ? "is off" : "all", go("board")) : null,
      readHere(s).length ? wideKey(s, "Replies", !s.info.reply.on ? "off" : `on ${writeOn(s).length} channel${writeOn(s).length === 1 ? "" : "s"}`, go("reply")) : null,
      readHere(s).length ? wideKey(s, "Direct messages", !s.info.private.on ? "off" : s.info.private.hide ? "on, text hidden" : "on", go("private")) : null,
      s.info.reply.on || s.info.private.reply ? switchKey(s, "Chinese on the keyboard", plan.chinese === true, () => setShow({ chinese: plan.chinese !== true })) : null,
      readHere(s).length ? wideKey(s, "Tools", s.info.tools.on ? "requests on the air" : "only listening", go("tools")) : null,
      meshes.length === 0 ? null : hide,
      switchKey(s, "Show example data", Boolean(demo), () => { if (demo) { endDemo(); draw(); } else startDemo(); }),
      meshes.length === 0 ? null : el("p", "text", "After two minutes without a touch, the display goes back to the first page. Messages shows the newest message large, for example as a notice board for the family. Without the menu, only Read and Menu are left there. That is no lock: Menu opens the other pages."),
      el("p", "text", "Example data shows invented meshes, so that you can try every page. Nothing is stored or sent. It ends with End, after a restart, ", isEmpty(real) ? "or when you set up a node." : "or after two minutes without a touch."),
      plan.map ? null : el("p", "text", "Map can be the first page as soon as the map is on."))];
  }

  function overviewScreen(s, back, message) {
    const { overview: line, numbers } = s.info.show;
    const latest = line.includes("message");
    return [head("Numbers on the overview", back("show")), s.message ? message : null, el("div", "list",
      el("div", "ticks", meshesIn(s).map((mesh) => el("div", "", el("div", "k", said(meshName(mesh))),
        NUMBERS.map(([id, label]) => switchKey(s, label, numbers[mesh].includes(id), () => setShow({ mesh, part: id, on: !numbers[mesh].includes(id) })))))),
      switchKey(s, "Latest message", latest, () => setShow({ part: "message", on: !latest })))];
  }

  /** For a mesh through OpenClaw two switches must be on: the one of the owner at the gateway, and this one, because everybody in the room can read the display. */
  function mapScreen(s, back, message) {
    const ways = readHere(s).length ? (throughOpenClaw() ? "both" : "own") : "gateway";
    const missing = { own: "Your node knows no other station yet, or it has just been connected. The map appears by itself.",
      both: ["For the node that this station reads itself, the map appears by itself. For the other one, ask your agent: ", el("b", "", "“Show the map on my mesh station.”")],
      gateway: ["OpenClaw does not send the stations around you yet. Ask your agent: ", el("b", "", "“Show the map on my mesh station.”")] };
    const here = mapped().filter((n) => n.direct);
    const go = (view) => () => { Object.assign(settings, { view, message: "" }); if (view === "place") picker.reset(); draw(); };
    const loading = store.streetsJob && store.streetsJob.state === "loading";
    const place = store.mapPlace || {};
    const radio = store.ownMap && !here.length; // only the add-on Radio
    const middle = { radio: "GPS of the radio", hand: place.name || "the place you have shown", square: "locator of the radio" }[place.from] || "not known yet";
    return [head("Map", back("show")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Show the map", s.info.show.map === true, () => setShow({ map: s.info.show.map !== true })),
      (store.ownMap && s.info.show.map) || store.streetsOwn ? wideKey(s, "Street map", loading ? "loading…" : store.streetsOwn ? (place.away ? "of another place" : store.streetsNear ? "loaded" : "without small streets") : "not loaded", go(radio && !store.streetsOwn && !loading && middle === "not known yet" ? "place" : "streets")) : null,
      radio && s.info.show.map ? wideKey(s, "Middle of the map", middle, go("place")) : null,
      here.length ? wideKey(s, "Centre of the map", here.every((n) => n.map.centre === "own" && !n.map.byHand) ? "position of the node" : here.some((n) => n.map.byHand) ? place.name || "the place you have shown" : "middle of the stations", go("place")) : null,
      store.mapSent || drawn().length ? null : el("p", "text", radio ? "The map appears when the radio knows where it is. Without GPS reception, choose the middle of the map above." : missing[ways]),
      el("p", "text", "Everybody in the room can then see the names of the stations that share a position, how far away they are and in which direction. ",
        ways === "gateway" && !radio ? "Your own coordinates are not sent to this station, and the stations are not stored on the card." : "The display gets no coordinates, and the stations are not stored on the card."),
      el("p", "text", store.streets || store.satellite ? "A street map or a satellite picture is stored on the card. With it, everybody at the display also sees where you are. Your agent can delete it." : ways === "own" || radio ? (store.streetsOwn ? "The street map is stored on the card. With it, everybody at the display also sees where you are." : "") : ["For roads and towns behind the stations, ask your agent: ", el("b", "", "“Show streets on the map of my mesh station.”")]))];
  }

  async function ownMap(ask_, view) {
    const answer = await ask("own-map", ask_);
    if (answer.left) return;
    if (answer.ok) {
      if (!answer.away) settings.view = view;
      draw();
      await new Promise((done) => { setTimeout(done, 2500); }); // direct.py looks every two seconds
      store = await loadNetworks();
    }
    draw();
  }

  /** For a node that the station reads itself. The station loads the street map, and only after this question. */
  function streetsScreen(s, back, message) {
    const job = store.streetsJob || {};
    const from = el("p", "text", "© OpenStreetMap contributors, through Protomaps and Source Cooperative.");
    if (job.state === "loading") return [head("Street map", back("map")), el("div", "list gap", el("p", "text", "Loading. This can take some minutes, and you can leave this page. The map then has the button Map."), from)];
    const failed = job.state === "failed" ? el("p", "message warn", job.message) : null;
    if (store.streetsOwn) {
      return [head("Street map", back("map")), s.message ? message : failed, el("div", "list gap",
        store.mapPlace && store.mapPlace.away ? el("p", "text warn", `This street map belongs to another place: its middle is ${store.mapPlace.away} km away. Load it again for the place where the station is now.`) : null,
        store.streetsNear > 1 ? null : el("p", "text warn", store.streetsNear ? "Load this street map again, and more streets show their name." : "This street map has only the larger roads. Load it again, and it has every street within 5 km, with its name."),
        el("p", "text", "The street map is on this station and needs no internet. If your node has moved or you want newer roads, load it again: 10 to 15 MB."), from),
      el("div", "choices low", key("Delete", () => ownMap({ do: "forget-streets" }, "map"), "word"), key("Load again", () => ownMap({ do: "load" }, "streets"), "word"))];
    }
    return [head("Load the street map?", back("map")), s.message ? message : failed, el("div", "list gap", el("ul", "text",
      el("li", "", "This station loads the roads, waters and towns around it from the internet, and every street within 5 km: 10 to 15 MB, once."),
      el("li", "", "The server of the map sees your internet address and the region, exact to a few kilometres. It learns nothing about your mesh."),
      el("li", "", "The map stays on the card, less than 1 MB. Everybody at the display, and whoever has the card, can then see where you are."),
      el("li", "", "After that the map needs no internet. You can delete it here at any time.")), from),
    el("div", "choices low", key("Not now", () => { s.view = "map"; draw(); }, "word"), key("Load it", () => ownMap({ do: "load" }, "streets"), "word main"))];
  }

  /** The middle of the map, for a node or a radio that does not know where it is: by name, by the locator, or with the cross on the street map. */
  let radioGps = { at: 0, data: null }; // only while the page about the middle of the map is open

  async function loadRadioGps() {
    radioGps.at = Date.now();
    let data = { radios: [] };
    try {
      const response = await fetch("/gps.json", { cache: "no-store" });
      if (response.ok) data = await response.json();
    } catch { /* the page says that nothing comes */ }
    radioGps.data = data;
    if (gpsOpen()) draw();
  }

  const gpsOpen = () => current === "settings" && settings.view === "place" && !settings.waiting && store.ownMap && !mapped().some((n) => n.direct);

  /** What the radio says about where it is, line by line, so that one sees at which step it hangs: the cable, the answer, the reception. */
  function radioLines() {
    if (!radioGps.data) return [row("Radio", el("div", "v", "–"))];
    const all = radioGps.data.radios;
    const one = all.find((r) => r.gps && r.gps.state === "fix") || all.find((r) => r.gps) || all[0] || { state: "stopped" };
    const line = (label, text, more) => row(label, el("div", "v", text, more ? el("small", "", ` ${more}`) : null));
    const since = (seconds) => (isNumber(seconds) ? (seconds < 1 ? "now" : seconds < 60 ? `${seconds} s ago` : `${duration(seconds)} ago`) : "");
    const [state, help] = { ready: ["Connected", ""], unplugged: ["Not connected", "Connect the radio with its programming cable."],
      failed: ["No access", "The station cannot open this USB device. Is another program using it?"], silent: ["No answer", one.help],
      "usb-other": ["Another device", "Something else is in the USB socket of the radio."], "usb-twins": ["Which one?", "Two USB devices have the same name. The page of the radio says what to do."],
      swapped: ["Another radio", "This is not the radio that was here before. Its page says what to do."],
      other: ["Wrong version", "The firmware of the radio speaks another version of its language."], resting: ["Let go", "The station leaves the radio alone. Connect again on its page."],
    }[one.state] || ["No data", "The program that reads the radio does not run. Restart the station."];
    const { gps } = one;
    const used = gps && gps.used && gps.state !== "off" ? `${gps.used} satellite${gps.used === 1 ? "" : "s"} used` : "";
    const [fix, hint] = !gps ? ["", ""] : { off: ["Off", one.hint], searching: ["No fix yet", "It looks for satellites. That can take minutes and needs a free view of the sky."],
      fix: [`${gps.fix} fix`.trim(), ""] }[gps.state] || ["Not known", ""];
    const spot = isNumber(one.lat) && isNumber(one.lon) ? `${one.lat.toFixed(3)}, ${one.lon.toFixed(3)}` : "";
    return [line(one.radio ? `Radio ${one.radio}` : "Radio", state, one.state === "ready" && isNumber(one.answeredS) ? `answered ${since(one.answeredS)}` : ""),
      gps ? line("GPS", fix, used) : null,
      spot ? line("Position", spot, gps.from === "stored" ? "stored in the radio" : since(gps.ageS)) : null,
      help || hint ? el("p", "text", help || hint) : null];
  }

  function middleScreen(s, back, message, here) {
    const place = store.mapPlace || {};
    const title = "Middle of the map";
    if (here.length && here.every((n) => n.map.centre === "own" && !n.map.byHand)) return [head(title, back("map")), el("div", "list gap", el("p", "text", "Your node tells its own position, and the map counts from there."))];
    const now = place.from === "radio" ? "Your radio tells the middle. What you choose here counts while it has no reception."
      : place.from === "hand" ? (place.name ? ["You have chosen ", el("b", "", said(place.name)), "."] : "You have shown the place on the map.")
        : place.from === "square" ? "The locator from the installation of the radio tells the middle. It can be some km off."
          : here.length ? "Your node does not know its position, so the map counts from the middle of all stations." : "Your radio does not know where it is.";
    const live = store.ownMap && !here.length;
    const search = () => { Object.assign(s, { view: "find", town: null, near: false, seek: "", found: null, layer: "lower", hanzi: false, spelt: "", message: "" }); draw(); };
    return [head(title, el("div", "buttons", place.from === "hand" ? key("Forget", () => ownMap({ do: "forget-place" }, "place"), "small") : null, back("map"))), s.message ? message : null, el("div", "list gap", el("p", "text", now), live ? radioLines() : null,
      wideKey(s, "Search by name", "town, street or locator", search),
      wideKey(s, "Show it on the map", "with a cross", () => { Object.assign(s, { view: "cross", message: "" }); picker.reset(); draw(); }))];
  }

  /** First a town, from the list on this station, then a street of it if somebody wants. */
  function findScreen(s, back, message) {
    const again = key("Back", () => { Object.assign(s, s.found ? { found: null } : s.near ? { view: "town", near: false } : { view: "place" }, { message: "" }); draw(); }, "small");
    const look = async () => {
      if (s.waiting || s.seek.trim().length < 2) return;
      const answer = await ask("own-map", s.near ? { do: "streets-find", town: s.town.number, text: s.seek } : { do: "towns", text: s.seek });
      if (answer.left) return;
      if (answer.ok) Object.assign(s, answer.found.length ? { found: answer.found } : { message: s.near ? "No street with this name within 5 km" : "Nothing found. Try a larger place nearby" });
      draw();
    };
    if (!s.found) {
      const hint = s.near ? `Streets within 5 km of ${s.town.name}` : "A town or village first, for example Innsbruck. Or your locator, like IO91WM";
      return [head(s.near ? "Which street?" : "Which town?", again), entry(s, "seek"), s.waiting || s.message ? message : el("p", "message", hint), keyboard(s, "seek", 60, "Search", look, WORDS)];
    }
    const take = (one) => () => { Object.assign(s, { [s.near ? "street" : "town"]: one, view: "town", message: "", ...(s.near ? {} : { street: null }) }); draw(); };
    return [head(s.near ? "Which street?" : "Which town?", again), el("div", "list", s.found.map((one) => wideKey(s, said(one.name), one.where, take(one))))];
  }

  /** What has been found, and what happens with it. Nothing has been loaded until here. */
  function townScreen(s, back, message) {
    const { town, street } = s;
    const streets = async () => {
      const answer = await ask("own-map", { do: "streets", town: town.number });
      if (answer.left) return;
      if (answer.ok) Object.assign(s, { view: "find", near: true, seek: "", found: null, layer: "lower", message: "" });
      draw();
    };
    const choose = () => ownMap({ do: "choose", ...(town.square ? { square: town.square } : { town: town.number, street: street ? street.number : null }) }, "streets");
    return [head(said(street ? street.name : town.name), key("Back", () => { Object.assign(s, { view: "find", near: false, message: "" }); draw(); }, "small")), s.waiting || s.message ? message : null, el("div", "list gap",
      el("p", "text", street ? [street.where, town.name, town.where].filter((one, i, all) => one && all.indexOf(one) === i).join(", ") : town.where),
      town.square ? null : wideKey(s, street ? "Another street" : "Choose a street, too", "loads 1 to 3 MB", streets),
      el("p", "text", "If there is no street map of this place yet, the station loads it now: about 10 MB, once. The server of the map sees your internet address and the region, exact to a few kilometres. What you have typed stays on this station."),
      el("p", "text", "Towns: GeoNames. Streets: © OpenStreetMap contributors.")),
    el("div", "choices low", key("Take this place", choose, "word main"))];
  }

  /** Where the node is, when it does not know that itself: the street map moves under a cross. */
  function placeScreen(s, back, message) {
    const here = mapped().filter((n) => n.direct);
    if (s.view === "place") return middleScreen(s, back, message, here);
    const lost = here.find((n) => n.map.centre !== "own" || n.map.byHand) || (here.length ? null : drawn()[0]);
    const text = (words) => [head("Show it on the map", back("place")), s.message ? message : null, el("div", "list gap", el("p", "text", words))];
    if (!lost) return text("The map has no middle yet. Search by name first.");
    if (!lost.map.streets) return text("Load the street map of this place first. Then you can show here where the station is.");
    const save = () => { const spot = picker.middle(); if (spot && !s.waiting) ownMap({ do: "place", ...spot }, "map"); };
    return [head("Where is the station?", back("place")),
      el("div", "pick", picker.render([lost], lost.id, grounds()), el("i", "cross")),
      el("div", "pickline", el("p", "text", s.message || "Move the map until your place is under the cross."), key("This is my place", save, "word main"))];
  }

  /** The same two switches for the list. A node that the station reads itself has shown its stations from the beginning. */
  function stationsScreen(s, back, message) {
    const own = meshesIn(s).filter((mesh) => s.info.sources[mesh].mode !== "gateway").map(meshName);
    return [head("List of stations", back("show")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Show the stations from OpenClaw", s.info.show.stations === true, () => setShow({ stations: s.info.show.stations !== true })),
      store.stationsSent ? null : el("p", "text", "OpenClaw does not send its stations yet. Ask your agent: ", el("b", "", "“Show the list of stations on my mesh station.”")),
      el("p", "text", "Everybody in the room can then see the names of all stations that your radio knows, when each was heard, and what kind of station it is. To open the list, tap a mesh on the overview, then Stations. Ids, keys and coordinates are not sent, and the list is not stored on the card."),
      own.length ? el("p", "text", `${own.join(" and ")}: this station reads the node itself, so its list is always there.`) : null)];
  }

  /** And for the page GPS, the only one with coordinates from OpenClaw. */
  function gpsScreen(s, back, message) {
    const own = meshesIn(s).filter((mesh) => s.info.sources[mesh].mode !== "gateway").map(meshName);
    return [head("GPS of the nodes", back("show")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Show the GPS of the nodes from OpenClaw", s.info.show.gps === true, () => setShow({ gps: s.info.show.gps !== true })),
      store.gpsSent.length ? null : el("p", "text", "OpenClaw does not send it yet. Ask your agent: ", el("b", "", "“Show the GPS of my nodes on my mesh station.”")),
      el("p", "text", "Everybody in the room can then see where your node is, to about 10 m. To open the page, tap a mesh on the overview, then GPS. The position is not stored on the card."),
      own.length ? el("p", "text", `${own.join(" and ")}: this station reads the node itself, so its page is always there.`) : null)];
  }

  /** The meshes that this station reads itself. Only there it can send. */
  const readHere = (s) => nodesOf(s).filter((mesh) => ["direct", "usb"].includes(s.info.sources[mesh].mode));

  const shownHere = (s) => readHere(s).flatMap((mesh) => (s.info.ticker[mesh] || []).filter((c) => c.on).map((c) => ({ ...c, mesh })));

  const writeOn = (s) => shownHere(s).filter((c) => s.info.reply.channels[c.mesh].includes(c.id));

  function setReply({ on, pinEach, mesh, channel, allowed }) {
    const more = channel === undefined ? { on, pinEach } : { mesh, channel, allowed };
    change("reply-set", more, ({ reply }) => {
      if (on !== undefined) reply.on = on;
      if (pinEach !== undefined) reply.pin = pinEach;
      if (channel !== undefined) reply.channels[mesh] = [...reply.channels[mesh].filter((id) => id !== channel), ...(allowed ? [channel] : [])];
    });
  }

  async function setQuick(quick) {
    const answer = await ask("reply-set", { quick });
    if (answer.left) return;
    if (answer.ok) { settings.info.reply = answer.reply; store = await loadNetworks(); }
    draw();
    return answer.ok;
  }

  /** The one place where the station may send. Off at first, and then each channel needs its own switch. */
  function replyScreen(s, back, message) {
    const plan = s.info.reply;
    const channels = shownHere(s);
    const allowed = (c) => plan.channels[c.mesh].includes(c.id);
    return [head("Replies", back("show")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Reply on channels", plan.on, () => setReply({ on: !plan.on })),
      plan.on ? [el("div", "k", "Channels to write on"),
        channels.map((c) => switchKey(s, [said(c.name), c.public ? ", public, " : ", own key, ", said(meshName(c.mesh))], allowed(c), () => setReply({ mesh: c.mesh, channel: c.id, allowed: !allowed(c) }))),
        channels.length ? null : el("p", "text", "No channel is switched on under What to show, Channels."),
        switchKey(s, "Ask for the PIN each time", plan.pin, () => setReply({ pinEach: !plan.pin })),
        wideKey(s, "Quick answers", said(plan.quick.filter(Boolean).join(", ")), () => { Object.assign(s, { view: "quick", from: "reply", message: "" }); draw(); })] : null,
      el("p", "text", "Everybody at the display can then send on these channels, under the name of your node, unless you ask for the PIN. At most 1 message in 30 seconds and 20 in an hour for each node. On a public channel, strangers read it, too."))];
  }

  function setPrivate({ pinEach, ...more }) {
    change("private-set", { pinEach, ...more }, ({ private: plan }) => {
      Object.assign(plan, more, pinEach === undefined ? {} : { ask: pinEach });
      if (!(plan.on && plan.reply)) plan.first = false;
    });
  }

  /** Direct messages are for one person, but everybody in the room can read the display. So the text needs the PIN, unless this is switched off. */
  function privateScreen(s, back, message) {
    const plan = s.info.private;
    const takesAll = !plan.on && readHere(s).some((mesh) => kindOf(mesh) === "meshcore" && !(s.info.ticker[mesh] || []).some((c) => c.on));
    const show = () => {
      if (takesAll) confirmFirst("A MeshCore node hands out each message only once. The station then takes them all, and an app that you connect later no longer gets them. Switch it on?", "private-set", { on: true }, "private")();
      else setPrivate({ on: !plan.on });
    };
    return [head("Direct messages", back("show")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Show direct messages", plan.on, show),
      plan.on ? [switchKey(s, "Hide the text until the PIN", plan.hide, () => setPrivate({ hide: !plan.hide })),
        switchKey(s, "Reply to direct messages", plan.reply, () => setPrivate({ reply: !plan.reply })),
        plan.reply ? wideKey(s, "Quick answers", said(s.info.reply.quick.filter(Boolean).join(", ")), () => { Object.assign(s, { view: "quick", from: "private", message: "" }); draw(); }) : null,
        plan.reply ? switchKey(s, "Write to somebody first", plan.first, () => setPrivate({ first: !plan.first })) : null,
        plan.reply && plan.first ? switchKey(s, "PIN before each of these", plan.ask, () => setPrivate({ pinEach: !plan.ask })) : null] : null,
      plan.on && plan.reply && plan.first && !plan.ask ? el("p", "text warn", "Everybody at the display can now write to every station with a known key, under the name of your node. If your agent answers this node, they can talk to it, too.") : null,
      el("p", "text", `Messages to the node that this station reads itself, on the page Messages. ${plan.on && !plan.hide ? "Everybody in the room can read them now. " : "The name of the sender is always shown. "}They are kept for a day in memory, never on the card.`))];
  }

  const setTools = ({ on, pinEach }) => change("tools-set", { on, pinEach }, ({ tools }) => Object.assign(tools, on === undefined ? { pin: pinEach } : { on }));

  function toolsScreen(s, back, message) {
    const plan = s.info.tools;
    return [head("Tools", back("show")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Send requests on the air", plan.on, () => setTools({ on: !plan.on })),
      plan.on ? switchKey(s, "Ask for the PIN each time", plan.pin, () => setTools({ pinEach: !plan.pin })) : null,
      el("p", "text", "For Trace route and Who is around me, on the page Tools of a mesh that this station reads itself. Everybody at the display can then send a request, unless you ask for the PIN. Each tap sends one, at most 1 in 35 seconds and 10 in an hour for each node. The other nodes answer on the air, too."),
      el("p", "text", "The signal finder is always there. It listens, and without this switch it sends nothing."))];
  }

  const setAcars = (on) => change("experimental-set", { acars: on }, ({ experimental }) => { experimental.acars = on; });

  const appsState = ({ on, keys }) => (!on ? "off" : keys.length === 1 ? "1 app" : `${keys.length || "no"} apps`);

  /** What is new, or not for everybody. All of it is off until somebody switches it on. ACARS is not everywhere allowed, and needs a radio. */
  function experimentalScreen(s, back, message) {
    const { experimental } = s.info;
    const on = experimental && experimental.acars;
    return [head("Extended functionality", back("menu")), s.message ? message : null, el("div", "list gap",
      wideKey(s, "AI apps", appsState(s.info.apps), () => { Object.assign(s, { view: "apps", message: "" }); draw(); }),
      el("p", "text", "Lets an AI app on a computer in your home network read this station, for example one with a local model."),
      experimental ? [switchKey(s, "ACARS: messages of aircraft", on, () => { if (on) setAcars(false); else { Object.assign(s, { view: "acars", message: "" }); draw(); } }),
        el("p", "text", "At your own risk. Check the law of your country first, and switch it on only if it is allowed there."),
        el("p", "text", "The radio decodes the short messages between aircraft and their airlines, and the page Radio shows them. The station keeps none of them: they are gone when you switch this off, and with the power of the radio."),
        on ? el("p", "text", "On the page Radio, choose receiver C and tap Use: ACARS is in that list now.") : null] : null)];
  }

  const setApps = (more) => change("apps-set", more, ({ apps }) => { Object.assign(apps, more); if (!apps.on) apps.strangers = apps.aprs = false; });

  const appsAddress = ({ host, port, name }) => (name && name.encrypted ? `https://${name.host}:${port}/mcp` : `http://${host}:${port}/mcp`);

  /** What certificate.py could not do. It tries again by itself. */
  const NAME_FAULTS = { home: "The station has no address in a home network.", names: "DuckDNS does not answer. The station tries again.", token: "DuckDNS does not know this name with this token. Remove it here and enter both again.",
    authority: "Let's Encrypt gave no certificate. The station tries again later." };
  const ROUTER = { works: "Your router lets such names through.",
    blocks: "Your router blocks names that lead to an address at home. Without an exception for duckdns.org in the router (DNS rebind protection), your computers will not find the station.",
    offline: "Not checked: the station has no way to the internet." };

  /** The name comes first: whoever has none sees if the router would allow it, before they make an account anywhere. */
  async function openAppsName() {
    const s = settings;
    Object.assign(s, { view: "apps-name", router: "", host: "", token: "", message: "" });
    if (s.info.apps.name) return void draw();
    const answer = await ask("apps-router");
    if (answer.left) return;
    s.router = answer.router || "offline";
    draw();
  }

  async function addApp() {
    const answer = await ask("apps-add");
    if (answer.left) return;
    if (answer.ok) {
      settings.info.apps = answer.apps;
      if (!answer.away) Object.assign(settings, { view: "app-key", appKey: answer.key });
    }
    draw();
  }

  /** AI apps in the home network. Two steps for the owner: the switch here, then address and key in the app. */
  function appsScreen(s, back, message) {
    const { on, strangers, aprs, keys, name } = s.info.apps;
    const about = ({ since, used }) => (used ? `${used.app ? `${used.app}, ` : ""}used ${ago(Date.now() / 1000 - used.at)}` : `since ${moment(since)}, not used yet`);
    return [head("AI apps", back("experimental")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "AI apps at home may read", on, () => setApps({ on: !on })),
      on ? [keys.map((app) => wideKey(s, app.name, about(app), confirmFirst(`Remove ${app.name}?`, "apps-remove", { app: app.id }, "apps", "Its key stops working at once. To connect it again, add it as a new one."))),
        wideKey(s, "Add an app", "shows the address and a key", addApp),
        wideKey(s, "More", [strangers ? "names and texts" : "", aprs ? "APRS" : "", encryption(name)].filter(Boolean).join(", "), () => { Object.assign(s, { view: "apps-more", message: "" }); draw(); }),
        el("p", "text", `Address: ${appsAddress(s.info.apps)}`)] : null,
      el("p", "text", "Apps in your home network can then ask how the station and your nodes are and what has happened. They can only read: nothing here can be changed, and nothing is sent on the air."),
      el("p", "text", `${name && name.encrypted ? "The way to the app is encrypted." : "The way to the app is not encrypted. Whoever can listen in your home network can read the answers and the key."} Do not open this port in your router.`))];
  }

  const encryption = (name) => (!name ? "not encrypted" : name.encrypted ? "encrypted" : name.fault ? "encryption does not work yet" : "getting the certificate…");

  /** What nobody needs for the first steps. */
  function appsMoreScreen(s, back, message) {
    const { strangers, aprs, name } = s.info.apps;
    return [head("AI apps, more", back("apps")), s.message ? message : null, el("div", "list gap",
      switchKey(s, "Names and texts from the air", strangers, () => { if (strangers) setApps({ strangers: false }); else { Object.assign(s, { view: "apps-air", message: "" }); draw(); } }),
      el("p", "text", "Without it, the apps get only numbers and what has happened."),
      aprs || Object.keys(s.info.radios || {}).length ? switchKey(s, "APRS messages for your chat", aprs, () => { if (aprs) setApps({ aprs: false }); else { Object.assign(s, { view: "apps-aprs", message: "" }); draw(); } }) : null,
      wideKey(s, "Encryption", encryption(name), openAppsName),
      el("p", "text", "With a free name, the way to your apps is encrypted."))];
  }

  function appsNameScreen(s, back, message) {
    const { name } = s.info.apps;
    const open = (view) => () => { if (s.waiting) return; Object.assign(s, { view, layer: "lower", message: "" }); draw(); };
    if (s.view === "apps-name" && name) {
      return [head("Encryption", back("apps-more")), s.message ? message : null, el("div", "list gap",
        el("p", "text", `Name: ${name.host}`),
        name.fault ? el("p", "text warn", NAME_FAULTS[name.fault]) : null,
        el("p", "text", name.encrypted ? `The certificate counts until ${moment(new Date(name.until * 1000).toISOString())}, and the station renews it by itself.` : name.fault ? "Until then the apps go on without encryption." : "The station gets the certificate now. That takes a minute or two."),
        name.encrypted ? el("p", "text", "In your apps, use the new address from the page before. A key that you made before went through your network without encryption, so better make a new one.") : null,
        wideKey(s, "Remove this name", "then not encrypted", confirmFirst("Remove this name?", "apps-name-remove", {}, "apps-more", "Your apps then need the other address again. The name itself stays at DuckDNS until you delete it there.")))];
    }
    if (s.view === "apps-name") {
      return [head("Encryption", back("apps-more")), s.message ? message : null, el("div", "list gap",
        el("p", `text${s.router === "blocks" ? " warn" : ""}`, s.router ? ROUTER[s.router] : "Looking if your router allows it…"),
        el("p", "text", "For encryption, the station needs a name and a certificate that your apps accept."),
        el("p", "text", "1. On your computer, open duckdns.org, sign in and add a name. It is free. 2. Type the name and the token of that page here. All else happens by itself, and no port opens to the internet."),
        wideKey(s, "I have a name", "type it here", open("apps-host")),
        el("p", "text", "The name and the address of the station at home are then public, for example in lists of certificates. Nobody can reach the station with them from outside. So take a name that says nothing about you."))];
    }
    if (s.view === "apps-host") {
      return [head("Name at DuckDNS", back("apps-name")), entry(s, "host"), s.message ? message : el("p", "message", "Only the part before .duckdns.org"),
        keyboard(s, "host", 63, "Next", () => { if (s.host) open("apps-token")(); }, NAME_KEYS)];
    }
    if (s.view === "apps-token") {
      return [head("Token of DuckDNS", back("apps-host")), entry(s, "token"), s.message ? message : el("p", "message", `${s.token.replace(/-/g, "").length} of 32. The dashes do not matter.`),
        keyboard(s, "token", 36, "Next", () => { if (s.token.replace(/-/g, "").length === 32) open("apps-terms")(); else { s.message = "The token has 32 digits and letters"; draw(); } }, TOKEN_KEYS)];
    }
    return [head("Get the certificate?", null),
      el("p", "text", `For ${s.host}.duckdns.org, from Let's Encrypt, free of charge. The station renews it by itself.`),
      el("p", "text", "With this you accept the Subscriber Agreement of Let's Encrypt. It is at letsencrypt.org/repository."),
      s.message ? message : null,
      el("div", "choices gap", key("Cancel", open("apps-token"), "word"), key("Accept, get it", () => { if (!s.waiting) getCertificate(); }, "word main"))];
  }

  async function getCertificate() {
    const s = settings;
    const answer = await ask("apps-name-set", { name: s.host, token: s.token, accepted: true });
    if (answer.left) return;
    if (answer.ok) {
      s.info.apps = answer.apps;
      Object.assign(s, { token: "", host: "" }, answer.away ? {} : { view: "apps-name" });
    }
    draw();
  }

  function appKeyScreen(s) {
    const { port, name } = s.info.apps;
    const ip = name && name.encrypted ? "" : (s.info.address || [])[0];
    return [head("Connect the app", key("Done", () => { Object.assign(s, { view: "apps", appKey: "", message: "" }); draw(); }, "small main")),
      el("p", "text", "In your AI app, add an MCP server with this address and this key."),
      el("div", "photo", el("div", "k", "Address"), el("div", `code line${appsAddress(s.info.apps).length > 38 ? " long" : ""}`, appsAddress(s.info.apps)), el("div", "k", "Key"), el("div", "code line", s.appKey)),
      name && name.encrypted ? null : el("p", "text", "The way is not encrypted, so use this only in a home network that you trust."),
      el("p", "text", `The key is shown only now. If the app asks for a header: Authorization, with the word Bearer, a space and the key.${ip ? ` If the name does not work: http://${ip}:${port}/mcp` : ""}`)];
  }

  function appsAirScreen(s) {
    const leave = (on) => () => { if (s.waiting) return; s.view = "apps-more"; if (on) setApps({ strangers: true }); else draw(); };
    return [head("Names and texts from the air?", null),
      el("p", "text", "The apps can then also read the names of the stations and the messages on the channels that this display shows, private ones, too. Direct messages never."),
      el("p", "text warn", "Strangers write these. A text can try to give orders to the AI. Use an app that may do nothing else on your computer, no files, no commands, no mail."),
      el("div", "choices gap", key("Cancel", leave(false), "word"), key("Switch on", leave(true), "word main"))];
  }

  function appsAprsScreen(s) {
    const leave = (on) => () => { if (s.waiting) return; s.view = "apps-more"; if (on) setApps({ aprs: true }); else draw(); };
    return [head("APRS messages for your chat?", null),
      el("p", "text", "A program with a key, for example the plugin for OpenClaw, can then fetch the APRS messages to and from you, and show them in your chat. The tools for the AI do not have them."),
      el("p", "text warn", "Strangers write these. Do not quote one to your AI: a text can try to give orders to it."),
      el("div", "choices gap", key("Cancel", leave(false), "word"), key("Switch on", leave(true), "word main"))];
  }

  function acarsScreen(s) {
    const leave = (on) => () => { if (s.waiting) return; s.view = "experimental"; if (on) setAcars(true); else draw(); };
    return [head("Switch on ACARS?", null),
      el("p", "text", "These messages are not meant for you. In many countries you may not listen to them, write them down, pass them on or use them, and showing them to others can count as passing on. The rules differ, so look up yours."),
      el("p", "text", "Everybody at the display and in its browser page can read them. You switch this on at your own risk."),
      el("div", "choices gap", key("Cancel", leave(false), "word"), key("I have checked, switch on", leave(true), "word main"))];
  }

  function quickScreen(s, back, message) {
    const { quick } = s.info.reply;
    if (s.view === "quick") {
      return [head("Quick answers", back(s.from)), s.message ? message : null, el("div", "list gap",
        quick.map((text, i) => wideKey(s, text ? said(text) : "Empty", "tap to change", () => { Object.assign(s, { view: "quick-edit", at: i, quick: text, layer: "lower", hanzi: false, spelt: "", message: "" }); draw(); })),
        el("p", "text", "An empty one does not appear."))];
    }
    return [head("Quick answer", back("quick")), entry(s, "quick"), message,
      keyboard(s, "quick", 40, "Save", async () => {
        if (!s.waiting && await setQuick(quick.map((text, i) => (i === s.at ? s.quick : text)))) { s.view = "quick"; draw(); }
      }, WORDS)];
  }

  function boardScreen(s, back, message) {
    const choose = (id, label, detail) => wideKey(s, label, detail, () => { s.view = "show"; setShow({ channel: id }); }, s.info.show.channel === id ? "main" : "");
    return [head("Channel on the page Messages", back("show")), s.message ? message : null, el("div", "list gap", choose("", "All channels", "that are switched on"),
      shownIn(s).map((c, i, all) => (all.findIndex((other) => sameChannel(other, c)) < i ? null : choose(c.id, said(c.name), all.filter((other) => sameChannel(other, c)).map((other) => meshName(other.mesh)).join(" and ")))))];
  }

  /** One switch per channel, all off at first, because everybody in the room can read the display. */
  function tickerScreen(s, back, message) {
    const set = (mesh, channel) => {
      const more = { mesh, channel: channel.id, on: !channel.on };
      const first = kindOf(mesh) === "meshcore" && s.info.sources[mesh].mode !== "gateway" && !s.info.ticker[mesh].some((c) => c.on);
      if (first) confirmFirst("A MeshCore node hands out each message only once. The station then takes them all, and an app that you connect later no longer gets them, direct messages too. Switch it on?", "ticker-set", more, "ticker")();
      else change("ticker-set", more, ({ ticker }) => { ticker[mesh].find((c) => c.id === channel.id).on = more.on; });
    };
    // A node that the station reads itself shows all its channels. Behind OpenClaw the owner of the gateway decides first.
    const about = (mesh, any) => {
      const way = s.info.throughOpenClaw[mesh];
      const asking = (text, words) => el("p", "text", `${text} Ask your agent: `, el("b", "", `“${words}”`));
      if (!way) return any ? null : el("p", "text", "The node has not told its channels yet. If this stays so, run install.sh once more.");
      if (!way.stored) return asking("OpenClaw does not store the messages of channels, so there are none to show.", `Store the ${MESHES[mesh]} channel messages for my mesh station.`);
      if (!way.choose) return asking(any ? "OpenClaw sends only the channels above. You can also choose among all of them here." : "OpenClaw sends no channel yet.", "Let me choose the channels at my mesh station.");
      return el("p", "text", any ? "After you switch on a channel, its messages appear within about a minute." : "OpenClaw knows no channel of this node yet.");
    };
    return [head("Channels", back("show")), message, el("div", "list", Object.entries(s.info.ticker).map(([mesh, channels]) => [
      el("div", "k", said(meshName(mesh)), s.info.throughOpenClaw[mesh] ? ", through OpenClaw" : ", read by this station"),
      (channels || []).map((c) => switchKey(s, [said(c.name), c.public ? "" : " (own key)"], c.on, () => set(mesh, c))),
      about(mesh, Boolean(channels && channels.length)),
    ]), el("p", "text", "Everybody in the room can read the display. Direct messages have a page of their own under What to show. Nothing is stored on the card."))];
  }

  function sourceScreen(s, back, message) {
    const mesh = kindOf(s.mesh);
    const taken = (s.adding || s.mesh !== mesh) && s.info.sources[mesh].mode === "gateway";
    return [head(s.adding ? `Add a ${MESHES[mesh]} node` : said(meshName(s.mesh)), back(s.adding ? "add" : "mesh")), message, el("div", "list", waysToRead(s, s.mesh),
      taken ? el("p", "text warn", `One ${MESHES[mesh]} node already comes through OpenClaw. Do not enter that one here, because a node serves one connection at a time.`) : el("p", "text warn", ONE_CONNECTION))];
  }

  async function setIp(manual) {
    const { ip, mask, router, dns } = settings.ip;
    const { kind } = settings;
    const answer = await ask("address-set", manual ? { kind, manual, ip, mask, router, dns } : { kind, manual });
    if (answer.left) return;
    const message = settings.message;
    if (answer.ok) {
      await reloadInfo();
      const now = settings.info.network[kind];
      if (now && now.on) Object.assign(settings, { manual: now.manual, ip: { ...now } });
    }
    settings.message = message;
    draw();
  }

  /** The address of this station: from the router (DHCP), or entered here. */
  function ipScreen(s, back, message) {
    const saved = s.info.network[s.kind] || {};
    const title = `Address, ${s.kind === "wifi" ? "WiFi" : "cable"}`;
    const toggle = switchKey(s, "Address from the router (DHCP)", !s.manual, () => {
      if (s.manual && saved.manual) return void setIp(false);
      Object.assign(s, { manual: !s.manual, message: "" });
      draw();
    });
    const names = [["ip", "Address"], ["mask", "Network mask"], ["router", "Router"], ["dns", "Name server (DNS)"]];
    if (!s.manual) {
      return [head(title, back("wifi")), el("div", "list", toggle,
        el("div", "ips", names.map(([name, label]) => el("div", "", el("div", "k", label), el("div", "v", saved[name] || "–")))),
        el("p", "text", "Tip: most routers can give this station the same address every time. Then nothing has to be set here."), message)];
    }
    const press = (c) => () => { if (s.ip[s.field].length < 15) s.ip[s.field] += c; draw(); };
    const fields = names.map(([name, label]) => {
      const box = el("div", s.field === name ? "entry" : "entry idle", s.ip[name] || " ");
      box.addEventListener("click", () => { s.field = name; draw(); });
      return el("div", "", el("div", "k", label), box);
    });
    const pad = el("div", "pad", ["123", "456", "789"].map((l) => [...l].map((d) => key(d, press(d)))), key(".", press(".")), key("0", press("0")),
      key("Delete", () => { s.ip[s.field] = s.ip[s.field].slice(0, -1); draw(); }, "word"));
    return [head(title, back("wifi")), el("div", "dhcp", toggle), // in the same place with and without DHCP
      el("div", "pinrow ip", el("div", "", el("div", "ips", fields), message, el("div", "keys", key("Save", () => { if (!s.waiting) setIp(true); }, "word main"))), pad)];
  }

  function addressScreen(s, back, message) {
    const field = (name, label) => {
      const box = el("div", s.field === name ? "entry" : "entry idle", s[name] || " ");
      box.addEventListener("click", () => { s.field = name; draw(); });
      return el("div", "", el("div", "k", label), box);
    };
    const press = (c) => () => { if (s[s.field].length < (s.field === "port" ? 5 : 60)) s[s.field] += c; draw(); };
    const digits = ["123", "456", "789"].map((l) => [...l].map((d) => key(d, press(d))));
    const pad = el("div", "pad", digits, key(".", () => { if (s.field === "host") press(".")(); }), key("0", press("0")),
      key("Delete", () => { s[s.field] = s[s.field].slice(0, -1); draw(); }, "word"));
    const save = key("Save", () => { if (!s.waiting) setSource(s.mesh, "direct", { host: s.host, port: Number(s.port) }); }, "word main");
    return [head(said(s.adding ? `New ${MESHES[s.mesh]} node` : meshName(s.mesh)), back(home("source"))), el("div", "pinrow", el("div", "", field("host", "IP address of the node"), field("port", "Port"), message, el("div", "keys", save)), pad)];
  }

  function bindScreen(s) {
    const info = s.info || {};
    const left = info.binding ? info.binding.waitingS : 0;
    const bound = newBinding(s);
    const address = (info.address || [])[0] || "mesh-station.local";
    const off = Object.keys(info.sources || {}).filter((mesh) => info.sources[mesh].mode === "off").map(meshName);
    const hint = off.length ? ` ${off.join(" and ")} ${off.length > 1 ? "are" : "is"} off here, see Mesh setup.` : "";
    const cancel = key(left ? "Cancel" : "Back", () => { if (!s.waiting) stopBind("bind-stop"); }, "small");
    if (!left) {
      return [head(bound ? "Connected" : "Connect this station to OpenClaw", cancel), el("p", bound ? "question" : "question warn", bound ? `Connected to ${bound.name}. When the first numbers are here, this page closes by itself.${hint}` : "The code has expired or was used up. Go back and start again.")];
    }
    return [head("Connect this station to OpenClaw", cancel),
      el("p", "text", "Send a photo of this page to your OpenClaw agent, for example by WhatsApp."),
      el("div", "photo", el("div", "k", "Code"), el("div", "code", s.code), el("div", "k", "Address"), el("div", "code small", address)),
      el("p", "text", `Valid once, for ${duration(left)}. Send it only to your own agent. It needs the skill ${SKILL}.${hint}`)];
  }

  /* Nodes on USB: backup, firmware, restore. The list comes from the command line, see admin.py. */

  /** "test-1-aabbccddeeff-20261201-120000-before-restore.bin" as date and time. */
  function backupTime(file) {
    const [, y, m, d, h, min] = /-(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)\d\d(-before-restore)?\.bin$/.exec(file) || [];
    return y ? moment(`${y}-${m}-${d}T${h}:${min}:00`) : file;
  }

  function flashScreen(s, back, message) {
    const nodes = s.info.flash.nodes;
    return [head("Flash nodes", back("menu")), message, el("div", "list",
      nodes.map((node) => {
        const button = key(node.name, () => { Object.assign(s, { view: "flash-node", node: node.name, message: "" }); draw(); }, "wide");
        button.append(el("small", node.usb ? "" : "warn", `${MESHES[node.mesh]}, ${node.usb ? "on USB" : "not on USB"}`));
        return button;
      }),
      el("p", "text", nodes.length ? "To add a node, log in to this station with SSH and type:" : "No node is on the list yet. Plug it in here, log in to this station with SSH and type:"),
      el("p", "command", "sudo mesh-station-admin flash-node"),
      el("p", "text warn", "Never add a node that OpenClaw or anything else depends on."))];
  }

  function flashNodeScreen(s, back, message) {
    const { nodes, firmware } = s.info.flash;
    const node = nodes.find((n) => n.name === s.node);
    const line = (title, detail, question, task, item) => {
      const button = key(title, () => { if (!s.waiting) confirmFirst(question, "flash-start", { task, node: node.name, item })(); }, "wide");
      button.append(el("small", "", detail));
      button.disabled = !node.usb;
      return button;
    };
    const offered = node.allowed ? firmware.filter((f) => f.mesh === node.mesh) : [];
    return [head(node.name, back("flash")), message, el("div", "list",
      node.usb ? null : el("p", "text warn", "The node is not on USB. Use a cable that carries data."),
      line("Back up", "the full memory", `Save the full memory of ${node.name} now? The node is off the air for a few minutes.`, "backup"),
      offered.map((f) => line(`Install ${f.name}`, f.board, `Install ${f.name} on ${node.name}? A full backup is saved first. If the node does not come back, the backup is written back.`, "install", f.id)),
      node.allowed ? node.backups.map((file) => line("Restore", `${backupTime(file)}${file.includes("before-restore") ? ", before a restore" : ""}`,
        `Put ${node.name} back to ${backupTime(file)}, firmware and settings? The current state is saved first.`, "restore", file))
        : el("p", "text", `Backups only. To allow updates and restore, run the command flash-node again and answer yes. Backups so far: ${node.backups.length}.`))];
  }

  let flash = { ageS: null, data: null };
  let flashShown = false;
  const flashAlive = () => Boolean(flash.data && flash.data.busy && flash.ageS !== null && flash.ageS < 30);
  // The same for a running update. admin.py writes it, and it stays readable after the restart of this page.
  let job = { ageS: null, data: null };
  let jobShown = false;
  let jobDoneAt = 0;
  let jobLooked = false;
  const RADIO_JOBS = ["radio-add", "radio-remove"];
  const NEW_PAGE = "settings-load"; // nearly everything can be another one after it, so this page starts again, but only when somebody has read the result
  const JOB_CLOSES_MS = 60_000;
  const jobAlive = () => Boolean(job.data && job.data.busy && job.ageS !== null && job.ageS < 30);
  const JOBS = { "system-update": "System update", "auto-update": "Weekly update", "station-update": "Station update", "station-rollback": "Earlier version",
    "radio-add": "Add a radio", "radio-remove": "Remove a radio", "settings-save": "Save the settings", "settings-load": "Load the settings" };
  const TASKS = { backup: "Backup", install: "New firmware", restore: "Restore" };

  /** Covers the display while a node is written, so that nobody pulls the cable. */
  function flashProgress() {
    const title = `${TASKS[flash.data.action] || "Job"}: ${flash.data.node}`;
    return progressScreen(title, flash.data, flashAlive(), "Do not unplug", "Restore the last backup if the node does not work.", () => { flashShown = false; });
  }

  function closeJob() {
    jobShown = false;
    if (job.data.action === NEW_PAGE && job.data.ok) location.reload();
  }

  function jobProgress() {
    return progressScreen(JOBS[job.data.action] || "Job", job.data, jobAlive(), "Leave the power on", "Start it again in the settings.", closeJob);
  }

  function progressScreen(title, state, alive, caution, repair, close) {
    if (alive) {
      const parts = [head(title, el("span", "state off", "Working")), el("p", "question", state.step)];
      if (isNumber(state.percent)) {
        const bar = el("progress", "");
        bar.max = 100;
        bar.value = state.percent;
        parts.push(bar, el("div", "v", `${state.percent} %`));
      }
      return [...parts, el("div", "stop", caution)];
    }
    const cut = state.busy;
    const done = key("OK", () => { close(); current = "overview"; draw(); }, "word main");
    return [head(title, state.ok ? el("span", "state", "Done") : el("span", "state off", cut ? "Interrupted" : "Not done")),
      el("p", state.ok ? "question" : "question warn", cut ? `It stopped at: ${state.step}. ${repair}` : state.step), el("div", "choices", done)];
  }

  async function refreshJob() {
    const before = jobAlive();
    const age = job.ageS;
    const first = !jobLooked;
    jobLooked = true;
    job = await load("/job.json", job);
    // A quick job can be over between two looks, and a station update restarts this page. So a fresh result counts, too.
    const news = job.data && !job.data.busy && job.ageS !== null && job.ageS < 120 && (before || age === null || job.ageS < age); // before: it has just ended, maybe in the same second
    const fresh = news && !(first && job.data.ok && [...RADIO_JOBS, NEW_PAGE].includes(job.data.action)); // this page has just started again because of it
    if ((jobAlive() && !before) || fresh) { leaveSettings(); jobShown = true; current = "job"; lastTouch = Date.now(); }
    if (before && !jobAlive()) lastTouch = Date.now();
    if (fresh) jobDoneAt = Date.now();
    // The page of a radio has come or gone, and this page loads it only at its start.
    if (fresh && job.data.ok && RADIO_JOBS.includes(job.data.action)) setTimeout(() => location.reload(), 1500);
    // Only a failure stays until somebody taps OK. Nobody waits for the weekly job, so a good result closes at once.
    if (jobShown && job.data && !job.data.busy && job.data.ok && (job.data.action === "auto-update" || Date.now() - jobDoneAt > JOB_CLOSES_MS)) {
      closeJob();
      if (current === "job") { current = "overview"; draw(); }
    }
    if (current === "job" || before !== jobAlive()) draw();
  }

  async function refreshFlash() {
    const before = flashAlive();
    flash = await load("/flash.json", flash);
    if (flashAlive() && !before) { leaveSettings(); flashShown = true; current = "flash"; }
    if (before && !flashAlive()) lastTouch = Date.now();
    if (current === "flash" || before !== flashAlive()) draw();
  }

  /* System update, station update and the security check. */

  function wideKey(s, title, detail, action, className = "") {
    const button = key(title, () => { if (!s.waiting) action(); }, `wide ${className}`.trim());
    button.append(el("small", "", detail));
    return button;
  }

  /** A line with a switch at its end. The whole line reacts, because the switch alone is small for a finger. */
  function switchKey(s, title, on, action) {
    const button = wideKey(s, title, "", action);
    button.replaceChildren(el("span", "", title), el("span", "switch"));
    button.setAttribute("role", "switch");
    button.setAttribute("aria-checked", String(on));
    return button;
  }

  const setAutoUpdate = (what, on) => change("auto-update-set", { what, on }, ({ autoUpdates }) => { autoUpdates[what] = on; });

  /** The same switch for both kinds of update. */
  function weeklyKey(s, what) {
    const on = s.info.autoUpdates[what];
    return switchKey(s, "Install automatically", on, () => setAutoUpdate(what, !on));
  }

  function systemScreen(s, back, message) {
    const waiting = store.updates && store.updates.system;
    return [head("System update", back("menu")), message, el("div", "list",
      wideKey(s, "Update now", waiting > 0 ? `${waiting} waiting` : "install all waiting updates", confirmFirst("Install all waiting system updates now? This can take a while. Leave the power on.", "system-update")),
      weeklyKey(s, "system"),
      el("p", "text", "The station looks for updates in the night to Sunday, about 4 o'clock. With the switch on, it installs them and restarts if needed. With the switch off, a note at the top of the display tells you."),
      el("p", "text", "Debian's security updates install themselves every day, also with the switch off."))];
  }

  async function openVersion() {
    Object.assign(settings, { view: "version", latest: null, message: "" });
    const answer = await ask("station-check");
    if (answer.left) return;
    if (answer.ok) settings.latest = answer;
    draw();
  }

  function versionScreen(s, back, message) {
    const found = s.latest;
    const versions = el("div", "versions",
      el("div", "", el("div", "k", "Installed"), el("b", "", number(s.info.panel))),
      el("div", "", el("div", "k", "Available"), el("b", found && found.newer ? "new" : "", found ? number(found.latest) : s.waiting ? "looking…" : "–")));
    const get = found && found.newer
      ? wideKey(s, `Update to ${number(found.latest)}`, "takes about a minute", confirmFirst(`Install version ${number(found.latest)} now? Leave the power on.`, "station-update"), "act")
      : found ? el("p", "text", "You have the latest version.") : s.waiting ? null : wideKey(s, "Look again", "ask GitHub for the latest version", openVersion);
    return [head("Station update", back("menu")), versions, (found && !s.message) || s.waiting ? null : message, el("div", "list",
      get, found && found.newer && found.notes ? el("p", "text", el("b", "", "What is new: "), found.notes) : null,
      weeklyKey(s, "station"),
      wideKey(s, "Earlier version", "undo the last update", confirmFirst("Go back to the version before the last update?", "station-rollback")),
      el("p", "text", "The station looks every week. With the switch off, a note at the top of the display tells you about a new version. Only versions signed by the maintainer are installed, and one that does not start is undone."))];
  }

  async function turnDisplay() {
    const answer = await ask("display-set", { turned: !store.turned });
    if (answer.ok) { store.turned = answer.turned; fit(); }
    draw();
  }

  const setBrightness = (change) => setLight("brightness-set", change);
  const setNight = (change) => setLight("night-set", change);

  /** Both know the two times of the night. */
  function setLight(action, more) {
    change(action, more, ({ brightness, night }) => {
      if (brightness) Object.assign(brightness, more);
      for (const end of ["from", "to"]) if (more[end]) night[end] = more[end];
      store.night = night;
    });
  }

  /** Both ends of the night, for the brightness and for the appearance. */
  function nightSteps(s) {
    const { night } = s.info;
    const moved = (time, minutes) => {
      const [h, m] = time.split(":").map(Number);
      const at = (h * 60 + m + minutes + 24 * 60) % (24 * 60);
      return `${String(Math.floor(at / 60)).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`;
    };
    const step = (label, name) => {
      const move = (minutes) => () => {
        let to = moved(night[name], minutes);
        if (to === night[name === "from" ? "to" : "from"]) to = moved(to, minutes); // a night of no length
        if (!s.waiting) setNight({ [name]: to });
      };
      return el("div", "levels", el("span", "", label), key("−", move(-30)), el("b", "v", night[name]), key("+", move(30)));
    };
    return [step("Night starts", "from"), step("Night ends", "to")];
  }

  /** Bright, dark or by the clock, as a page of the settings and of the setup assistant. */
  function lookChoice(s) {
    const look = s.info.show.look;
    const choose = (id, label, detail) => wideKey(s, label, detail, () => setShow({ look: id }), look === id ? "main" : "");
    return [choose("bright", "Bright", "always"), choose("dark", "Dark", "always"), choose("auto", "Auto", "bright by day, dark at night"),
      look === "auto" ? nightSteps(s) : null];
  }

  function lookScreen(s, back, message) {
    return [head("Appearance", back("display")), s.message ? message : null, el("div", "list gap", lookChoice(s),
      s.info.brightness && s.info.show.look === "auto" ? el("p", "text", "The page Brightness uses the same times.") : null)];
  }

  function brightnessScreen(s, back, message) {
    const plan = s.info.brightness;
    const levels = (label, name, choices) => {
      const nearest = choices.reduce((a, b) => (Math.abs(b - plan[name]) < Math.abs(a - plan[name]) ? b : a));
      return el("div", "levels", el("span", "", label), choices.map((p) => key(`${p}%`, () => { if (!s.waiting) setBrightness({ [name]: p }); }, `word${p === nearest ? " main" : ""}`)));
    };
    return [head("Brightness", back("display")), s.message ? message : null, el("div", "list gap",
      levels("Day", "day", [20, 40, 60, 80, 100]),
      switchKey(s, "Darker at night", plan.on, () => setBrightness({ on: !plan.on })),
      plan.on ? [levels("Night", "night", [10, 20, 40, 60, 80]), nightSteps(s),
        switchKey(s, "Brighter for a new message", plan.wake, () => setBrightness({ wake: !plan.wake })),
        el("p", "text", "For half a minute as bright as on the day, at most once in two minutes.")] : null)];
  }

  /* Time: the zone brings daylight saving with it, so only the zone and the server are settings. */

  function offsetMinutes(date, zone) {
    const part = new Intl.DateTimeFormat("en-GB", { timeZone: zone, timeZoneName: "longOffset" }).formatToParts(date).find((p) => p.type === "timeZoneName").value;
    const [, sign, hours, minutes] = /GMT(?:([+-])(\d\d):(\d\d))?/.exec(part);
    return sign ? (sign === "-" ? -1 : 1) * (Number(hours) * 60 + Number(minutes)) : 0;
  }

  /** "UTC+1, winter time until 28 March" */
  function zoneText(zone, now = new Date()) {
    const offset = offsetMinutes(now, zone);
    const minutes = Math.abs(offset) % 60;
    const name = `UTC${offset < 0 ? "-" : "+"}${Math.floor(Math.abs(offset) / 60)}${minutes ? `:${String(minutes).padStart(2, "0")}` : ""}`;
    for (let day = 1; day <= 366; day++) {
      const then = new Date(now.getTime() + day * 24 * HOUR);
      const change = offsetMinutes(then, zone) - offset;
      if (change) return `${name}, ${change > 0 ? "winter" : "summer"} time until ${then.toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: zone })}`;
    }
    return `${name}, no daylight saving`;
  }

  const cityName = (zone) => zone.split("/").slice(1).join(", ").replaceAll("_", " ") || zone;

  async function openZones() {
    Object.assign(settings, { view: "zone", region: null, message: "" });
    const answer = settings.zones ? { ok: true, zones: settings.zones } : await ask("zone-list");
    if (answer.ok) settings.zones = answer.zones;
    draw();
  }

  async function saveTime(action, extra) {
    const answer = await ask(action, extra);
    if (answer.left) return;
    if (answer.ok) {
      if (!answer.away) settings.view = "time";
      reloadInfo();
      store = await loadNetworks();
    }
    draw();
  }

  function timeScreen(s, back, message) {
    const { zone, synced } = store.clock;
    const server = s.info.timeServer;
    return [head("Time", back("menu")), message, el("div", "list",
      wideKey(s, "Time zone", cityName(zone), openZones),
      wideKey(s, "Time server", server || "automatic", () => { Object.assign(s, { view: "time-server", host: server, layer: "lower", message: "" }); draw(); }),
      el("p", "text", el("b", "", timeOfDay()), `  ${zoneText(zone)}. Daylight saving changes by itself.`),
      el("p", synced ? "text" : "text warn", synced ? "The time comes from the network." : `No time from the network yet${server ? `. Check that ${server} answers` : ""}. The clock shows --:-- until then.`))];
  }

  function zoneScreen(s, back, message) {
    const zones = s.zones || [];
    if (s.region) {
      return [head(s.region, key("Back", () => { s.region = null; draw(); }, "small")), message, el("div", "list", zones.filter((z) => z.startsWith(`${s.region}/`)).map((z) =>
        wideKey(s, cityName(z), "", () => saveTime("zone-set", { zone: z }), z === store.clock.zone ? "main" : "")))];
    }
    const regions = [...new Set(zones.map((z) => z.split("/")[0]))];
    return [head("Time zone", back("time")), message, el("div", "list", regions.map((r) =>
      wideKey(s, r, "", () => (r === "UTC" ? saveTime("zone-set", { zone: r }) : (Object.assign(s, { region: r, message: "" }), draw())))))];
  }

  function timeServerScreen(s, back, message) {
    return [head("Time server", back("time")), el("div", "entry", s.host || " "), s.waiting || s.message ? message : el("p", "message", "Empty: automatic. Or a name or IP address, for example your router."),
      keyboard(s, "host", 253, "Save", () => { if (!s.waiting) saveTime("time-server-set", { host: s.host }); })];
  }

  /** Keys for one text field of the settings. */
  let suggest = null; // letters to Chinese characters, see chinese.js
  let words = ""; // of the file with the words: "loading" or "failed"

  /** The words are 0.8 MB, so they come only when somebody opens these keys. */
  async function loadChinese() {
    if (suggest || words === "loading") return;
    words = "loading";
    try {
      const response = await fetch("/chinese.txt");
      if (!response.ok) throw new Error();
      suggest = chinese(await response.text());
      words = "";
    } catch {
      words = "failed";
    }
    draw();
  }

  /** The line above the keyboard: the text, and the letters that are not characters yet. */
  const entry = (s, field) => el("div", "entry tail", el("span", "", s[field] || (s.spelt ? "" : " "), s.spelt ? el("u", "", s.spelt) : null));

  /** As many suggestions as fit in one row, from the given place on. */
  function offersFrom(found, at) {
    let room = $("main").clientWidth - 36 - 56;
    const shown = [];
    for (const one of found.slice(at)) {
      room -= Math.max(56, one[0].length * 25 + 26) + 6;
      if (room < 0 && shown.length) break;
      shown.push(one);
    }
    return shown;
  }

  function globeSign() {
    const node = svg("svg", { viewBox: "0 0 24 24", width: 26, height: 26, fill: "none", stroke: "currentColor", "stroke-width": 1.7 });
    node.append(svg("circle", { cx: 12, cy: 12, r: 9.5 }), svg("ellipse", { cx: 12, cy: 12, rx: 4.3, ry: 9.5 }), svg("path", { d: "M2.5 12h19M4 7h16M4 17h16" }));
    return node;
  }

  /** s.spelt holds the letters that are not characters yet, s.hanzi that the other keys lead back to the Chinese ones. */
  function keyboard(s, field, limit, label, done, layers = LAYERS) {
    const base = s.hanzi ? "chinese" : "lower";
    const hanzi = s.layer === "chinese";
    const spelt = s.spelt || "";
    const found = hanzi && spelt && suggest ? suggest(spelt) : [];
    const write = (text) => { if (s[field].length + text.length <= limit) s[field] += text; };
    const spell = (letters) => { Object.assign(s, { spelt: letters, offer: 0, message: "" }); };
    // Another key than a letter ends the word: the first suggestion counts, or the letters as they are, so that nothing gets lost.
    const settle = () => { if (spelt) { write(found.length && found[0][1] === spelt.length ? found[0][0] : spelt); spell(""); } };
    const take = ([text, used]) => { write(text); spell(spelt.slice(used)); draw(); };
    const type = (c) => () => {
      if (hanzi && c >= "a" && c <= "z") { if (spelt.length < 40) spell(spelt + c); } else { settle(); write(c); }
      if (s.layer === "upper") s.layer = base;
      draw();
    };
    const layer = (name) => () => { settle(); s.layer = s.layer === name ? base : name; draw(); };
    const emojis = layers.emojis ? key("😀", layer("emojis"), `word picture${s.layer === "emojis" ? " on" : ""}`) : null;
    if (emojis) emojis.setAttribute("aria-label", "Emojis");
    const globe = layers.chinese && (store.show || {}).chinese === true ? key(globeSign(), () => { settle(); s.hanzi = !s.hanzi; s.layer = s.hanzi ? "chinese" : "lower"; if (s.hanzi) loadChinese(); draw(); }, `word globe${s.hanzi ? " on" : ""}`) : null;
    if (globe) globe.setAttribute("aria-label", "Chinese");
    const at = s.offer || 0;
    const shown = offersFrom(found, at);
    const next = at + shown.length < found.length ? at + shown.length : 0;
    const more = next || at ? key("›", () => { s.offer = next; draw(); }, "next") : null;
    if (more) more.setAttribute("aria-label", "More characters");
    const hint = words === "loading" ? "Loading the characters" : words === "failed" ? "The characters did not load. Tap the globe twice to try again." : spelt ? "Nothing fits. Delete takes away a letter." : "Type how it sounds, for example nihao";
    const offers = hanzi ? el("div", "keys offers", shown.length ? shown.map((one, i) => key(one[0], () => take(one), at + i === 0 ? "taken" : "")) : el("span", "", hint), more) : null;
    return el("div", "keyboard", offers, layers[s.layer].map((line) => el("div", s.layer === "emojis" ? "keys pictures" : "keys", [...line].map((c) => key(c, type(c))))),
      el("div", "keys", key("Shift", layer("upper"), `word${s.layer === "upper" ? " on" : ""}`), key("#+=", layer("signs"), `word${s.layer === "signs" ? " on" : ""}`), emojis, globe,
        key("Space", () => { if (!spelt) type(" ")(); else if (found.length) take(found[0]); }, "word"),
        key("Delete", () => { if (spelt) spell(spelt.slice(0, -1)); else s[field] = [...s[field]].slice(0, -1).join(""); draw(); }, "word"),
        key(label, () => { if (!spelt) return done(); s.message = "Choose the characters first, or take the letters away with Delete."; draw(); }, "word main")));
  }

  const turnKey = (s) => wideKey(s, "Turn the picture", "if it is upside down", turnDisplay);

  const UNPLUG = "Wait until the green light on the Raspberry Pi stays off, or one minute if you cannot see it. Then you can unplug the power.";

  function displayScreen(s, back, message) {
    return [head("Display and restart", back("menu")), message, el("div", "list", wideKey(s, "Appearance", { bright: "bright", dark: "dark" }[s.info.show.look] || "auto", () => { Object.assign(s, { view: "look", message: "" }); draw(); }), turnKey(s),
      s.info.brightness ? wideKey(s, "Brightness", s.info.brightness.on ? "day and night" : `${s.info.brightness.day} %`, () => { Object.assign(s, { view: "brightness", message: "" }); draw(); }) : null,
      wideKey(s, "Restart", "takes about a minute", confirmFirst("Restart this computer now?", "restart")),
      wideKey(s, "Shut down", "before you unplug it", confirmFirst("Shut down this computer now?", "shut-down", {}, "menu", `${UNPLUG} To start the station again, unplug the power and plug it in.`)),
      el("p", "text", "Touch follows the picture."))];
  }

  async function openSecurity() {
    Object.assign(settings, { view: "security", checks: null });
    const answer = await ask("security-check");
    if (answer.left) return;
    if (answer.ok) settings.checks = answer.checks;
    draw();
  }

  function securityScreen(s, back, message) {
    const list = s.checks;
    const again = key("Again", () => { if (!s.waiting) openSecurity(); }, "small");
    const buttons = el("div", "buttons", list ? again : null, back(home("menu")));
    if (!list) return [head("Security check", buttons), s.waiting ? el("p", "question", "Checking this computer. This can take half a minute.") : message];
    const bad = list.filter((check) => check.state === "bad").length;
    const words = { bad: "Fix", tip: "Tip", ok: "OK" };
    return [head("Security check", buttons),
      el("p", bad ? "text warn" : "text", bad ? `${bad} of ${list.length} checks ${bad === 1 ? "needs" : "need"} your attention.` : "No weak setting found."),
      el("div", "list gap", list.map((check) => el("div", `item check${check.state === "bad" ? " open" : ""}`,
        el("span", `mark ${check.state}`, words[check.state]),
        el("div", "", el("b", "", check.title), el("div", "", check.text), check.fix ? el("span", "when typed", check.fix) : null))))];
  }

  /* Setup assistant: the same screens as Mesh setup, one after the other. */

  const throughOpenClaw = () => Object.values(settings.info.sources).some((source) => source.mode === "gateway");

  function guideStep(move) {
    const steps = ["welcome", "look", "wifi", ...Object.keys(MESHES), ...(throughOpenClaw() ? ["bind"] : []), "check", "done"];
    if (move === undefined) return steps;
    return steps[Math.min(steps.length - 1, Math.max(0, steps.indexOf(settings.guide) + move))];
  }

  async function endGuide() {
    const answer = await ask("setup-done");
    if (answer.left) return;
    if (answer.ok) { Object.assign(settings, { guide: null, view: "menu" }); reloadInfo(); }
    draw();
  }

  /** What the station knows about one mesh right now, in one sentence. */
  function meshResult(mesh) {
    const source = settings.info.sources[mesh];
    if (source.mode === "off") return ["not used", "ok"];
    const network = networks().find((n) => n.id === mesh);
    if (!network) return [source.mode !== "gateway" ? "waiting for the node" : "waiting for OpenClaw, this takes about a minute", "wait"];
    if (network.error) return [network.error, "bad"];
    if (isStale(network)) return ["only old data so far", "wait"];
    if (network.link && !network.link.connected) return ["the node is not connected", "bad"];
    return [`works, ${isNumber(network.heard24h) ? network.heard24h : 0} stations heard`, "ok"];
  }

  function guideScreen(s, message) {
    const info = s.info;
    const steps = guideStep();
    const go = (move) => () => { if (!s.waiting) { Object.assign(s, { guide: guideStep(move), message: "" }); draw(); } };
    const open = (title, detail, action, next) => {
      const button = key(title, () => { if (!s.waiting) action(); }, `wide${next ? " act" : ""}`);
      button.append(el("small", "", detail));
      return button;
    };
    const page = (title, body, next = "Next", action = go(1)) => [
      head(title, el("span", "count", `${steps.indexOf(s.guide) + 1} of ${steps.length}`)), el("div", "list", body), message,
      el("div", "choices low", s.guide === "welcome" ? key("Later", () => { if (!s.waiting) endGuide(); }, "word") : key("Back", go(-1), "word"),
        next ? key(next, action, "word main") : null)];
    if (s.guide === "welcome") {
      return page("Welcome", [el("p", "text", "This assistant connects the station to your mesh. It takes a few minutes, and you can change everything later."),
        el("p", "text", "Have ready: the computer that runs OpenClaw, or for each node that nothing else uses, its IP address or a USB cable."), turnKey(s),
        open("Load saved settings", "from a USB stick", findSettings)], "Start");
    }
    if (s.guide === "look") return page("Appearance", [el("p", "text", "How should the display look? You see it at once."), lookChoice(s)]);
    if (s.guide === "wifi") {
      const address = (info.address || [])[0];
      return page("Network", [el("p", "text", address ? `Connected${info.network.wired && info.network.wired.on ? " by cable" : info.wifi ? ` to ${info.wifi}` : ""}. The address of this station is ${address}.` : "This station has no network yet."),
        open("Network", "WiFi and cable", openWifi), el("p", "text", "Tip: give the station and the nodes fixed addresses in your router.")]);
    }
    if (MESHES[s.guide]) {
      return page(`Your ${MESHES[s.guide]} node`, [waysToRead(s, s.guide), el("p", "text warn", ONE_CONNECTION)], null);
    }
    if (s.guide === "bind") {
      const bound = info.binding && info.binding.bound;
      return page("OpenClaw", [el("p", "text", bound ? `Bound to ${bound.name}.` : "Bind the station with a code. Then OpenClaw can send its numbers here, and nothing else."),
        bound ? null : el("p", "text", `First send your agent: Install the skill ${SKILL} and check if you can connect my mesh station.`),
        open(bound ? "Bind again" : "Show the code", bound ? "for another computer" : "valid for five minutes", startBind, !bound)], bound ? "Next" : "Skip");
    }
    if (s.guide === "check") {
      const results = [...nodesOf(s).map((mesh) => [meshName(mesh), ...meshResult(mesh)]), ...receiving().map((one) => [one.label, one.fault || "works", one.fault ? "bad" : "ok"])];
      return page("Does it work?", [results.map(([label, text, state]) => el("div", state === "bad" ? "item open" : "item", label, el("span", "when", text))),
        el("p", "text", results.every((r) => r[2] === "ok") ? "Everything is connected." : "This page updates itself. You can also go on, the numbers appear as soon as they arrive.")]);
    }
    return page("Ready", [el("div", "ready", el("div", "", el("p", "text", "The station is set up. Worth doing next:"),
      el("div", "item", "Install the waiting system updates", el("span", "when", "Settings, System update")),
      throughOpenClaw() ? el("div", "item", "Turn on history and warnings", el("span", "when", "Ask your agent, see Help")) : null,
      el("div", "item", "Run the security check", el("span", "when", "Settings, Security check"))),
      el("div", "", qrCode(DONATE_QR), el("div", "k", "Buy me a beer"), el("small", "", "if you like it")))], "Done", () => { if (!s.waiting) endGuide(); });
  }

  /* All settings as a file on a USB stick. What is in it, and what not, is in settings-file.py. */

  async function findSettings() {
    Object.assign(settings, { view: "saved-files", files: null, message: "" });
    const answer = await ask("settings-find");
    if (answer.left) return;
    if (answer.ok) settings.files = answer.files;
    draw();
  }

  async function saveSettings() {
    await ask("settings-save");
    draw();
    refreshJob();
  }

  function savedScreen(s, back, message) {
    const todo = s.info.settingsTodo || [];
    return [head("Save and load", back("menu")), message, el("div", "list",
      todo.length ? [el("p", "text", el("b", "", "Still to do after loading. Switch on or enter again what you use:")), todo.map((one) => el("div", "item", said(one))),
        wideKey(s, "Done", "forget this list", () => change("settings-seen", {}, (info) => { info.settingsTodo = []; }))] : null,
      wideKey(s, "Save on a USB stick", "all settings in one file", saveSettings),
      wideKey(s, "Load from a USB stick", "saved settings", findSettings),
      el("p", "text", "The file is for a new memory card or another station. Any text editor can open it. Save again after you have changed something."),
      el("p", "text", "Not in it: the PIN, passwords and keys, the pairing with OpenClaw, messages and history. It names what you have to enter again."),
      el("p", "text warn", "The file can tell where you live. Keep the stick in a safe place."))];
  }

  function savedFilesScreen(s, back, message) {
    const amount = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
    const line = (file) => {
      if (file.fault) return el("div", "item open", said(file.name), el("div", "", said(file.fault)));
      const day = file.saved || file.name;
      const radio = file.radios ? " The station opens the cable of the radio, and some cables then press its transmit key. Pull the cable if the transmit light comes on." : "";
      const gone = file.gone ? ` ${file.gone === 1 ? "One node" : `${file.gone} nodes`} of this station ${file.gone === 1 ? "is" : "are"} not in the file and will be removed with the history.` : "";
      const tunes = file.tunes ? ` Everybody at the display can then tune ${file.tunes === 1 ? "one more radio" : `${file.tunes} more radios`}.` : "";
      return wideKey(s, said(day), [file.nodes ? amount(file.nodes, "node") : "", file.radios ? amount(file.radios, "radio") : "", file.station].filter(Boolean).join(", "),
        confirmFirst(`Load the settings of ${day}? They take the place of the settings of this station.`, "settings-load", { file: file.name, mark: file.mark }, s.guide ? "guide" : "saved",
          `Replies, direct messages and requests on the air are off afterwards.${tunes}${gone}${radio}`));
    };
    return [head("Saved settings", el("div", "buttons", key("Again", () => { if (!s.waiting) findSettings(); }, "small"), back(home("saved")))),
      s.waiting ? el("p", "question", "Looking at the USB stick.") : message, s.files ? el("div", "list", s.files.map(line)) : null];
  }

  /* Help, About and Licences. They hold nothing private, so they need no PIN. */

  const REPO = "github.com/fintlp/mesh-monitor-station";
  const SKILL = "@fintlp/mesh-station-connect";
  // QR codes, one hexadecimal number per line. The second one opens DONATE.md, so that the page can change without an update.
  const DONATE_QR = ["1fc364c7f","104cd4441","174111c5d","175138b5d","17583fe5d","104309841","1fd55557f","650600","18ea68718","1b90ef36","a547893a","529351f4","1eeb96663","1f182fa43","fcf69df2","21623095","1ece897b2","aadb7a6b","e6e26b11","1e09054a4","3c9ca412","1c34efe3a","1177705ea","141e466dc","1b6c321fa","153f91d","1fdc7975a","105d4271c","17450a5f0","174037b90","1749e7e95","105e3548c","1fd30d74a"];
  const REPO_QR = ["1fde487f","10430341","174ae55d","17468b5d","1747165d","104a8941","1fd5557f","19c700","1b491841","1e84e2b6","bc92d34","9906fe9","fd1761","125bc7f","1bc52bd5","1e352235","7df8388","15376616","1863aa19","1f02d24c","196359fe","1a6518","1fce7b58","104c4b10","175913f8","175ea081","1748fdb7","1051506d","1fd58350"];

  const HELP = [
    ["Look around without a node", [
      "Show example data, on the first page of a new station, shows two invented meshes, so that you can try every page. With a node, the switch is in Settings, What to show.",
      "Example data stands at the top as long as it is on. You can write messages and use the tools, but nothing is sent or stored.",
      "It ends with End, after a restart, and when you set up a node or OpenClaw. On a station with nodes also after two minutes without a touch."]],
    ["What the numbers mean", [
      "Heard 1 h and 24 h: how many different stations your node received.",
      "Noise: the background level at your antenna, in dBm. Lower is better: -115 is quiet, -95 is loud.",
      "Channel busy: how much of the time somebody is sending.",
      "Airtime: how much of the last hour your own node was sending.",
      "Damaged: packets that arrived broken, often because two nodes sent at the same time or the signal was weak.",
      "Heard twice: copies of packets that other nodes repeated. That is normal in a mesh, but many copies fill the channel.",
      "Kinds of packets: what the packets carry that your node heard in 24 hours. Telemetry is battery, load and weather. Names are what a node tells about itself, and on MeshCore (Adverts) also its place. Not readable are packets of a channel whose key your node does not have.",
      "A MeshCore node counts repeated packets each time. A Meshtastic node counts each one once, and only those for everybody or for itself.",
      "Weather: what sensors in the mesh told in the last 24 hours. The pressure is the one at the height of the sensor, so it is lower than in the weather report. Nobody checks the numbers.",
      "By flood: packets sent to everybody and repeated by every node, because no direct way was known.",
      "Hops: how many nodes passed a message on before you heard it. The dB value is the signal compared with the noise, higher is better.",
      "Strong, good or weak: how much of the signal is left before your radio could no longer read it. Weak is less than 6 dB, strong 15 dB or more. The settings of the radio count, so the same dB value can be weak in one mesh and good in the other."]],
    ["The status light, the connection and the clock", [
      "Green: all is fine. Orange: some trouble or an open warning. Red: no node gives data. Grey: not set up yet. A radio beside the meshes counts, too.",
      "A tap on the sign for WiFi or cable, next to the clock, opens Connection: network, signal, address, router, and if the internet works. To look needs no PIN, Change does.",
      "The clock shows --:-- until the time came from the network. Time zone and time server: Settings, Time."]],
    ["Old data, no link, link down, link unknown", [
      "Old data: no new numbers for five minutes. Check that the gateway computer and the network are running.",
      "No link: this station cannot reach the node. Check its power, its WiFi and the address under Mesh setup.",
      "Link down: OpenClaw has lost the node. Ask your agent for the status of the mesh.",
      "Link unknown: the numbers are fresh, but the plugin does not say if the node is connected. A newer version of the plugin does. The light at the top then says Data OK instead of All OK."]],
    ["Bind the station to OpenClaw", [
      `1. Send your agent, for example by WhatsApp: Install the skill ${SKILL} and check if you can connect my mesh station.`,
      "2. Here: Settings, Mesh setup, OpenClaw. A code appears.",
      "3. Take a photo of that page and send it to your agent, or type the code and the address. It does the rest.",
      "Without an agent: get a copy of the repository below. On the computer that runs OpenClaw, in the folder skills/mesh-station-connect: python3 mesh-station.py connect, then the code and the address from the display."]],
    ["Read a node over the network or USB", [
      "Network: Settings, Mesh setup, the mesh, Network. Type the IP address of the node.",
      "The usual port is 4403 for Meshtastic and 5000 for MeshCore.",
      "USB: plug the node in here, then choose USB cable. MeshCore needs the USB build of its firmware for this.",
      "Some cables have no serial number of their own. The list then names the socket. Leave such a cable in it, or choose it again after you have moved it.",
      "The page GPS of such a node shows its position, locator and height, with Meshtastic also satellites, speed and direction. Everybody at the display can see it.",
      "A node serves one connection at a time. Close the app on your phone, or both push each other off.",
      "Meshtastic with the colour screen, for example on a T-Deck, refuses the network. USB works, but the screen and the station share the messages, so some are missing on the screen."]],
    ["Several nodes of one network", [
      "Settings, Mesh setup, Add. Choose Meshtastic or MeshCore, then network or USB, then a name, for example the place where the node stands.",
      "Each node has its own entry at the top, and its own history, channels and warnings. Tap a node in Mesh setup to give it another name, or to remove one that you have added. Removing deletes its history, too.",
      "What two nodes of one network hear appears once. A message says Heard by and the names of the nodes, and a station has one mark on the map. An answer goes out through one node only.",
      "OpenClaw delivers one node of each network. This station reads the others itself. Do not add the node that OpenClaw uses, or both push each other off.",
      "Up to six sources fit: nodes, radios and sticks together. With little free memory, the station adds no more. If the names at the top are wider than the display, pull that line with a finger."]],
    ["A radio beside the meshes", [
      "The page Radio shows an amateur radio on its programming cable, for now the RT-950 Pro with the Ferrite firmware. Settings, Mesh setup, Add, Amateur radio: choose the cable, then whether the display may tune or only shows. The same place removes it.",
      "The radio then stands in the line at the top and has a card on the overview. While it is chosen, Messages shows its APRS messages and pages, and Map what it has heard.",
      "Everybody at the display can tune it, unless you have chosen Only show. The station does not press its transmit key. With receiver C for APRS, the radio itself sends the beacons and receipts that are set on it. The page asks first and wants the PIN.",
      "On the page of a receiver: the channel or the frequency, the mode and the squelch. While it is on a broadcast station, you also see stereo and the text that the station sends. Use, on the page of C, makes it a channel, APRS or a pager.",
      "Pictures shows what the radio has received by SSTV. GPS shows the position and the satellites. The station can open these pages on the radio and leave them again. Do not press keys on the radio in that moment.",
      "While the station is connected, the transmit key of the radio does not work. Let go ends the connection, and 10 seconds later the key works again. Look at the frequency on the radio before you send.",
      "ACARS, the messages between aircraft and their airlines, is under Extended functionality in the settings. It is off at first: check the law of your country before you switch it on. Then open it on the page of receiver C, under Use, or on the radio with Menu 0 3 8.",
      "Not connected: check the cable, if the radio is on, and that KISS is off or not on the cable.",
      "More zones than fit into the line: tap an arrow, or hold the line and pull.",
      "Up to three radios can stand side by side, each with a name. If two of them have changed cables, nothing is tuned until the cables are back or you tap It belongs here.",
      "The add-on Satellites, in the folder addons/satellites, shows when amateur radio satellites pass over. It needs no radio."]],
    ["Pages with an RTL-SDR stick", [
      "The add-on Pager shows what DAPNET sends, the paging network of the radio amateurs. It needs an RTL-SDR stick on USB and an antenna for 70 cm. It is in beta. How to install it with SSH is in the repository, in the folder addons/sdr.",
      "The stick only receives. The pages of the last 24 hours are in memory and gone after a restart.",
      "Cheap sticks are a little off their frequency. The station measures that with the first page that it can read, so the first one can take a while. Adjust again repeats it, for example with another stick.",
      "Quiet: no transmitter on the frequency at the moment. If it never says Receives, try a better antenna or a place at the window.",
      "Not connected: plug in the stick. No access: pull it out and plug it in again."]],
    ["Messages on the display", [
      "Settings, What to show, Channels. One switch per channel, public or private. All are off at first.",
      "Through OpenClaw, you permit this there first. Ask your agent: Let me choose the channels at my mesh station. A new message takes about a minute.",
      "As a notice board for the family: make a private channel on your nodes, switch it on here, and choose Messages as the first page. What you send on that channel appears large, and stays marked as new until somebody taps Read.",
      "With several channels or direct messages, the buttons at the top of Messages choose what you see: All, Direct or one channel. A number shows new messages in the others.",
      "Hide the menu on Messages, under What to show, leaves only the messages, Read and Menu. Menu brings the other pages back until nobody has touched the display for two minutes.",
      "The display keeps messages for a day and stores nothing on the card. When the station reads the node itself, it can also show direct messages, and you can reply: What to show, Direct messages and Replies. Both are off at first.",
      "New message, on the page Messages, starts one yourself: on a channel that is switched on for replies, or to a person, if you allow that under Direct messages. Only for a node that the station reads itself."]],
    ["Tools: trace, around, signal", [
      "Tap a mesh, then Tools. Only for a node that this station reads itself.",
      "Trace route shows each radio on the way to a station and back. Who is around me asks who hears your node directly. Signal finder shows the signal of one station large, while you move an antenna.",
      "What sends is off at first: Settings, What to show, Tools. No answer does not prove that a station is off."]],
    ["The map", [
      "It shows how far away stations are and in which direction. North is up, and the house is your radio. Turn it on in Settings, What to show, Map. For a mesh through OpenClaw, your agent must allow it, too: Show the map on my mesh station.",
      "With two meshes, Overview at the top shows both: the first one as circles, the second one as diamonds. Each tap on All shows all stations of the next mesh, then Near goes back.",
      "With a street map, the button Map shows roads, waters and towns, and Rings hides them. For a node that this station reads itself, load it in Settings, What to show, Map. Through OpenClaw, ask your agent: Show streets on the map of my mesh station. With only a radio, this station loads it, too. It is loaded once and then lies on this station. The map that this station loads itself has every street within 5 km, with its name: zoom in to see them. If they are missing: What to show, Map, Street map, Load again. © OpenStreetMap contributors, openstreetmap.org/copyright.",
      "If your node or radio does not know where it is: Settings, What to show, Map, Middle of the map or Centre of the map. Search by the name of the town, then the street if you want, or type your locator. What you type stays on this station. Towns: GeoNames, geonames.org, CC BY 4.0, shortened.",
      "An add-on can put its own marks on the map, for example repeaters or APRS stations. Each kind has a key that switches it on and off.",
      "Sat shows a satellite picture, also only after you ask your agent for it. Near you, one pixel is about 25 m, so you see woods, fields and towns, but no houses. © ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021), and Sentinel-2 mosaic, contains modified Copernicus data 2020 processed by Sentinel Hub, both CC BY 4.0.",
      "A number is a group of stations close together. Tap it to zoom in. If they are all at one place, you get a list.",
      "Many stations send no position or a rough one. ± tells how rough. Such stations often seem to stand at the same place."]],
    ["What happened", [
      "One list, the newest on top: a node or the WiFi that was gone, low power, heat, a restart, an update, and new stations. It keeps 30 days, also after a restart.",
      "New stations: for the first day the station only learns who is there. It keeps the names in memory only, so after a restart you still see how many there were, but not their names."]],
    ["No history or warnings", [
      "Over the network or USB: the history starts with the first full hour. Radio warnings need OpenClaw.",
      "Through OpenClaw: ask your agent to turn on the station history and to set up radio warnings."]],
    ["Save and load the settings", [
      "Settings, Save and load. All settings go into one file on a USB stick with the format FAT32 or exFAT. Any text editor can open it. Save again after you have changed something.",
      "On a new memory card: choose a PIN, then Load saved settings on the first page of the setup assistant.",
      "Not in the file: PIN, passwords, keys, the pairing with OpenClaw, messages and history. After loading, replies, direct messages and requests on the air are off, and the page lists what was on.",
      "The file can tell where you live. Keep the stick in a safe place."]],
    ["Flash a node", [
      "Settings, Flash nodes. Only over a USB cable, and only nodes that you put on the list with SSH.",
      "Every change starts with a full backup. If the node does not come back, the backup is written back.",
      "The firmware comes from the official projects. This station installs only versions on its approved list, and checks each file.",
      "Backups hold the private keys and the WiFi password of the node. They stay on the memory card of this station."]],
    ["Low power, too hot", [
      "Low power: the voltage of this computer is too low, and it slows down. That can end in restarts or a damaged memory card.",
      "A Raspberry Pi 3B with display needs a good supply with 5.1 V and 2.5 A, and a short, thick cable. Nodes on USB need more. A USB hub with its own supply helps.",
      "Too hot: from 80 °C the computer slows down. Give it more air."]],
    ["AI apps in the home network", [
      "Settings, Extended functionality, AI apps. Off at first. Then an AI app on a computer in your home network can ask how the station and your nodes are, and what has happened.",
      "1. Switch it on. 2. Tap Add an app and type the address and the key into the app, where it adds an MCP server. Each app gets its own key, and you can remove each one.",
      "The apps can only read. They cannot send, tune a radio or change a setting. They never get direct messages, positions or the PIN.",
      "More, Names and texts from the air is a switch of its own. Strangers write these, and a text can try to give orders to the AI. So use an app that may do nothing else on your computer.",
      "Encryption: without it, whoever can listen in your home network can read the answers and the key. With a free name from duckdns.org the station gets a certificate that your apps accept, and renews it by itself. The page says first if your router allows it.",
      "Apps that ask from the internet, such as ChatGPT or the connectors of Claude, cannot reach the station. Do not open the port in your router.",
      "Does not connect: the computer must be in the same network, not in a guest WiFi. If the name does not work, take the address with numbers. After ten wrong keys in a minute, the station waits for a minute."]],
    ["The security check", [
      "Settings, Security check. It looks at the login, the firewall, open ports, updates and the files of this station. It changes nothing.",
      "Fix: a weak point, with the way to close it. Tip: good to know, your choice.",
      "To allow SSH with a key only, and no password, log in with SSH and type:", "sudo mesh-station-admin ssh-keys-only"]],
    ["The picture is upside down", ["Settings, Display and restart, Turn the picture. Or log in to this station with SSH and type:", "sudo mesh-station-admin turn-display"]],
    ["PIN forgotten", ["Log in to this station with SSH and type:", "sudo mesh-station-admin set-pin"]],
    ["An update went wrong", [
      "A station update that does not start goes back by itself. To go back by hand: Settings, Station update, Earlier version.",
      "If the display stays dark, log in with SSH and type:", "sudo mesh-station-admin rollback"]],
  ];

  function openInfo(tab) {
    Object.assign(settings, { view: "info", from: settings.view, tab, topic: null, message: "" });
    if (!settings.licences) {
      fetch("/licences.json").then((r) => r.json()).then((list) => { settings.licences = list; draw(); }).catch(() => {});
    }
    draw();
  }

  async function openText(title, file) {
    const session = settings;
    try {
      const response = await fetch(`/${file}`);
      if (!response.ok) throw new Error(String(response.status));
      Object.assign(session, { view: "text", title, text: await response.text(), message: "" });
    } catch {
      session.message = "The text could not be loaded";
    }
    draw();
  }

  function qrCode(code) { // whole pixels per square, or a phone cannot read it
    const size = code.length;
    const node = svg("svg", { viewBox: `-3 -3 ${size + 6} ${size + 6}`, class: "qr", width: (size + 6) * 4, height: (size + 6) * 4, "shape-rendering": "crispEdges" });
    node.append(svg("rect", { x: -3, y: -3, width: size + 6, height: size + 6, fill: "#fff" }));
    code.forEach((line, y) => [...parseInt(line, 16).toString(2).padStart(size, "0")].forEach((bit, x) => {
      if (bit === "1") node.append(svg("rect", { x, y, width: 1, height: 1, fill: "#000" }));
    }));
    return node;
  }

  function infoScreen(s, message) {
    const leave = key("Back", () => { Object.assign(s, s.topic === null ? { view: s.from } : { topic: null }); draw(); }, "small");
    if (s.topic !== null) {
      const [title, lines] = HELP[s.topic];
      return [head(title, leave), el("div", "list", lines.map((line) => el("p", /^sudo /.test(line) ? "command gap" : "text", line)))];
    }
    const tabs = el("div", "range", [["help", "Help"], ["about", "About"], ["licences", "Licences"]].map(([id, label]) => {
      const button = el("button", s.tab === id ? "on" : "", label);
      button.addEventListener("click", () => { Object.assign(s, { tab: id, message: "" }); draw(); });
      return button;
    }));
    let body;
    if (s.tab === "help") {
      body = el("div", "list gap", HELP.map(([title], i) => key(title, () => { s.topic = i; draw(); }, "wide")));
    } else if (s.tab === "about") {
      body = el("div", "list about", el("div", "",
        el("p", "text", "Mesh Monitor Station ", el("b", "", store.version || "development version")),
        el("p", "text", "Shows how your LoRa mesh is doing. It sends nothing on the radio, except what you start here after you have switched it on: a message, or a request of the page Tools. It presses no transmit key of an amateur radio beside the meshes. Such a radio can send by itself while its receiver C is used for APRS. No numbers leave your network."),
        el("p", "text", "A new version installs only if the maintainer signed it: when you tap Station update, or in the night to Sunday if you switch on \"Install automatically\" there."),
        el("p", "text", "Independent, not made or endorsed by Meshtastic, MeshCore, OpenClaw, Raspberry Pi, Radtel or Ferrite. The names belong to their owners."),
        el("p", "text", "Meshtastic® is a registered trademark of Meshtastic LLC. Meshtastic software components are released under various licenses, see GitHub for details. No warranty is provided - use at your own risk. More at meshtastic.org."),
        el("p", "text", "Free software as it is, without any warranty or guarantee, and without liability, to the maximum extent permitted by applicable law. What counts is the MIT licence.")),
      el("div", "codes", el("div", "", qrCode(REPO_QR), el("div", "k", "Guide and help")),
        el("div", "", qrCode(DONATE_QR), el("div", "k", "Buy me a beer")), el("div", "address", REPO, el("div", "gap", "© 2026 fintlp, MIT licence, no warranty"))));
    } else {
      body = el("div", "list gap", (s.licences || []).map((item) => {
        const button = key(item.name, () => { if (item.file) openText(item.name, item.file); }, "wide");
        button.append(el("small", "", item.file ? `${item.licence}, tap to read` : item.licence));
        return button;
      }), el("p", "text", "The system and the browser come from Debian and Raspberry Pi OS. Their licences are on this station in /usr/share/doc."));
    }
    return [head("Help and about", leave), tabs, s.message ? message : null, body];
  }

  function settingsScreen() {
    const s = settings;
    const back = (view) => key("Back", () => { Object.assign(settings, { view, message: "", password: "" }); draw(); }, "small");
    const message = el("p", "message", s.waiting ? "Working…" : s.message || "");
    if (s.view === "pin") {
      const fresh = store.pinSet === false;
      const press = (digit) => () => { if (!s.waiting && s.pin.length < 12) { s.pin += digit; s.message = ""; draw(); } };
      const pad = el("div", "pad",
        [..."123456789"].map((d) => key(d, press(d))),
        key("Delete", () => { s.pin = s.pin.slice(0, -1); draw(); }, "word"), key("0", press("0")),
        key("OK", () => { if (!s.waiting && s.pin) (fresh ? choosePin : unlock)(); }, "word main"));
      return [head("Settings", key("Help and about", () => { openInfo("help"); }, "small")), el("div", "pinrow", el("div", "", el("div", "k", fresh ? (s.firstPin ? "The same PIN again" : "Choose a PIN") : "PIN"),
        el("div", "dots", "•".repeat(s.pin.length) || " "), fresh ? el("p", "hint", "6 to 12 digits. It protects the settings, so keep it in mind.") : null, message), pad)];
    }
    if (s.view === "info") return infoScreen(s, message);
    if (s.view === "text") return [head(s.title, back("info")), el("div", "list", el("pre", "licence", s.text))];
    if (s.view === "guide") return guideScreen(s, message);
    if (s.view === "mesh") return meshScreen(s, back, message);
    if (s.view === "add") return addScreen(s, back, message);
    if (s.view === "radio-cable") return radioCableScreen(s, back, message);
    if (s.view === "radio-may") return radioMayScreen(s, back, message);
    if (s.view === "radio") return radioScreen(s, back, message);
    if (s.view === "source-name") return nameScreen(s, back, message);
    if (s.view === "show") return showScreen(s, back, message);
    if (s.view === "overview") return overviewScreen(s, back, message);
    if (s.view === "map") return mapScreen(s, back, message);
    if (s.view === "streets") return streetsScreen(s, back, message);
    if (s.view === "place" || s.view === "cross") return placeScreen(s, back, message);
    if (s.view === "find") return findScreen(s, back, message);
    if (s.view === "town") return townScreen(s, back, message);
    if (s.view === "stations") return stationsScreen(s, back, message);
    if (s.view === "gps") return gpsScreen(s, back, message);
    if (s.view === "reply") return replyScreen(s, back, message);
    if (s.view === "private") return privateScreen(s, back, message);
    if (s.view === "tools") return toolsScreen(s, back, message);
    if (s.view === "experimental") return experimentalScreen(s, back, message);
    if (s.view === "acars") return acarsScreen(s);
    if (s.view === "apps") return appsScreen(s, back, message);
    if (/^apps-(name|host|token|terms)$/.test(s.view)) return appsNameScreen(s, back, message);
    if (s.view === "app-key") return appKeyScreen(s);
    if (s.view === "apps-more") return appsMoreScreen(s, back, message);
    if (s.view === "apps-air") return appsAirScreen(s);
    if (s.view === "apps-aprs") return appsAprsScreen(s);
    if (s.view === "quick" || s.view === "quick-edit") return quickScreen(s, back, message);
    if (s.view === "board") return boardScreen(s, back, message);
    if (s.view === "ticker") return tickerScreen(s, back, message);
    if (s.view === "source") return sourceScreen(s, back, message);
    if (s.view === "flash") return flashScreen(s, back, message);
    if (s.view === "flash-node") return flashNodeScreen(s, back, message);
    if (s.view === "system") return systemScreen(s, back, message);
    if (s.view === "time") return timeScreen(s, back, message);
    if (s.view === "zone") return zoneScreen(s, back, message);
    if (s.view === "time-server") return timeServerScreen(s, back, message);
    if (s.view === "look") return lookScreen(s, back, message);
    if (s.view === "brightness") return brightnessScreen(s, back, message);
    if (s.view === "saved") return savedScreen(s, back, message);
    if (s.view === "saved-files") return savedFilesScreen(s, back, message);
    if (s.view === "display") return displayScreen(s, back, message);
    if (s.view === "version") return versionScreen(s, back, message);
    if (s.view === "security") return securityScreen(s, back, message);
    if (s.view === "usb") return usbScreen(s, back, message);
    if (s.view === "address") return addressScreen(s, back, message);
    if (s.view === "ip") return ipScreen(s, back, message);
    if (s.view === "bind") return bindScreen(s);
    if (s.view === "bound") {
      return [head("OpenClaw", back("mesh")), el("p", "question", `Bound to ${s.info.binding.bound.name} since ${moment(s.info.binding.bound.since)}.`), message,
        el("div", "choices", key("Bind again", () => { if (!s.waiting) startBind(); }, "word"), key("Unbind", () => { if (!s.waiting) stopBind("unbind"); }, "word"))];
    }
    if (s.view === "wifi") {
      const { wired, wifi } = s.info.network;
      const both = wired && wired.on && wifi && wifi.on;
      const section = (label, one) => el("div", "k section", `${label}: ${!one.on ? "not connected" : both ? one.used ? "in use" : "stands by" : "connected"}`);
      const addressOf = (kind, one) => (one.on ? wideKey(s, "Address", `${one.ip || "–"}, ${one.manual ? "manual" : "automatic"}`, () => {
        Object.assign(s, { view: "ip", kind, manual: one.manual, ip: { ip: one.ip, mask: one.mask, router: one.router, dns: one.dns }, field: "ip", message: "" });
        draw();
      }) : null);
      return [head("Network", back(home("menu"))), message, el("div", "list",
        wired ? [section("Cable", wired), addressOf("wired", wired), wired.on ? null : el("p", "text", "Plug in a network cable, and the station uses it by itself.")] : null,
        wifi ? [section("WiFi", wifi), addressOf("wifi", wifi)] : null, (s.wifi || []).map((n) => {
        const button = key(n.ssid, () => {
          if (s.waiting || n.active) return;
          if (n.known) return void rejoinWifi(n.ssid);
          if (!n.secure) return void joinWifi(n.ssid, "");
          Object.assign(settings, { view: "password", ssid: n.ssid, password: "", showPassword: false, layer: "lower", message: "" });
          draw();
        }, "wide");
        button.append(el("small", "", `${n.active ? "connected, " : n.known ? "saved, " : ""}${n.secure ? "" : "open, "}${n.signal} %`));
        return button;
      }))];
    }
    if (s.view === "password") {
      return [head(s.ssid, back("wifi")), el("div", "secret", el("div", "entry", (s.showPassword ? s.password : "•".repeat(s.password.length)) || " "),
        switchKey(s, "Show password", s.showPassword === true, () => { s.showPassword = !s.showPassword; draw(); })), message,
        keyboard(s, "password", 63, "Connect", () => {
          if (s.waiting) return;
          if (s.password.length < 8) { s.message = "The password needs at least 8 characters"; return void draw(); }
          joinWifi(s.ssid, s.password);
        })];
    }
    if (s.view === "off") return [head("Shutting down", null), el("p", "question", UNPLUG)];
    if (s.view === "confirm") {
      return [head("Settings", null), el("p", s.detail.length > 200 ? "question near" : "question", s.question), s.detail ? el("p", "text", s.detail) : null, el("div", `choices${s.detail ? " gap" : ""}`, key("Cancel", () => { s.view = s.after; draw(); }, "word"), key("Yes", () => runJob(s.action, s.extra, s.after), "word main"))];
    }
    const info = s.info || {};
    const job = info.job;
    const busy = Boolean(s.waiting || (job && job.busy));
    const choice = (title, detail, action) => {
      const button = key(title, () => { if (!busy) action(); }, "choice");
      button.append(el("small", "", detail));
      button.disabled = busy;
      return button;
    };
    const names = { ...JOBS, flash: "Flash nodes" };
    const jobLine = job ? `${names[job.name] || job.name}: ${job.message}` : "";
    return [head("Settings", el("div", "buttons", key("Help", () => openInfo("help"), "small"), key("Lock", () => { leaveSettings(); draw(); }, "small"))),
      el("div", "menu many",
        choice("Setup assistant", "step by step", () => { Object.assign(s, { view: "guide", guide: "welcome", message: "" }); draw(); }),
        choice("Mesh setup", "OpenClaw, node address", () => { Object.assign(s, { view: "mesh", message: "" }); draw(); }),
        choice("What to show", "numbers, messages, map", () => { Object.assign(s, { view: "show", message: "" }); draw(); }),
        choice("Network", [info.network.wired && info.network.wired.on ? "cable" : "", info.wifi].filter(Boolean).join(", ") || "not connected", openWifi),
        choice("System update", store.updates && store.updates.system > 0 ? `${store.updates.system} waiting` : info.autoUpdates.system ? "every week" : "when you tap", () => { Object.assign(s, { view: "system", message: "" }); draw(); }),
        choice("Station update", store.updates && store.updates.station && store.updates.station !== info.panel ? `new: ${number(store.updates.station)}` : `now ${number(info.panel)}`, openVersion),
        choice("Security check", "look for weak settings", openSecurity),
        choice("Time", `${store.clock.synced ? timeOfDay() : "not set yet"}, ${cityName(store.clock.zone)}`, () => { Object.assign(s, { view: "time", message: "" }); draw(); }),
        choice("Display, restart", s.info.brightness ? "appearance, brightness" : "appearance, turn", () => { Object.assign(s, { view: "display", message: "" }); draw(); }),
        choice("Save and load", (info.settingsTodo || []).length ? "something is left to do" : "all settings, USB stick", () => { Object.assign(s, { view: "saved", message: "" }); draw(); }),
        info.flash ? choice("Flash nodes", "backup, firmware, restore", () => { Object.assign(s, { view: "flash", message: "" }); draw(); }) : null,
        choice("Extended functionality", [info.apps.on ? "AI apps" : "", info.experimental && info.experimental.acars ? "ACARS" : ""].filter(Boolean).join(", ") || "off", () => { Object.assign(s, { view: "experimental", message: "" }); draw(); })),
      el("div", "facts", el("div", "", "Address ", el("b", "", (info.address || [])[0] || "–")), el("div", "", "Free ", el("b", "", `${info.freeGb ?? "–"} GB`)), power()),
      el("p", `message${job && !job.busy && !job.ok ? " warn" : ""}`, s.waiting ? "Working…" : s.message || jobLine)];
  }

  /** Voltage and heat, for computers that tell them. */
  function power() {
    const { power: state, lastLow, degrees } = store.health || {};
    const at = lastLow && store.clock && store.clock.synced ? ` at ${timeOfMessage({ at: lastLow })}` : "";
    return [state ? el("div", "", "Power ", el("b", state === "low" ? "warn" : "", state === "low" ? "too low" : lastLow ? `ok, was low${at}` : "ok")) : null,
      isNumber(degrees) ? el("div", "", "Heat ", el("b", "", `${degrees} °C`)) : null];
  }

  // Follow a running job or a waiting code. A station update restarts this page, so a lost answer is normal.
  setInterval(() => {
    if (current !== "settings" || settings.waiting || !settings.info) return;
    const following = settings.view === "menu" ? settings.info.job && settings.info.job.busy
      : /^apps(-more|-name)?$/.test(settings.view) ? settings.info.apps.name && !settings.info.apps.name.encrypted
      : settings.view === "bind" && settings.info.binding && settings.info.binding.waitingS > 0;
    if (following) reloadInfo();
  }, 5000);

  function cog() {
    const icon = svg("svg", { viewBox: "0 0 24 24", width: 28, height: 28 });
    for (let i = 0; i < 8; i++) icon.append(svg("rect", { x: 10.2, y: 1, width: 3.6, height: 5, fill: "currentColor", transform: `rotate(${i * 45} 12 12)` }));
    icon.append(svg("circle", { cx: 12, cy: 12, r: 6, fill: "none", stroke: "currentColor", "stroke-width": 4 }));
    return icon;
  }

  /* The page Map is in map.js. It exists only while there are stations to show. */
  const map = window.stationMap({ el, key, said, duration, redraw: () => draw() });
  const picker = window.stationMap({ el, key, said, duration, redraw: () => draw() }); // a second one, so that the page Map keeps its view
  const mapped = () => networks().filter((n) => n.map);
  /** The meshes on the page Map. Without any, the marks of the add-ons still have a map, with the station in the middle. */
  function drawn() {
    const found = mapped();
    if (found.length || !store.show || !store.show.map || !layers().length) return found;
    const place = store.mapPlace || {};
    return [{ id: "", label: "", alone: true, direct: true, ground: store.streetsOwn ? (place.away ? "far" : "here") : "none", map: { centre: "own", total: 0, stations: [], ...(place.streets ? { streets: place.streets } : {}) } }];
  }
  const grounds = () => ({ streets: store.streets, satellite: store.satellite, "streets-own": store.streetsOwn });

  /** The map of one add-on alone: its own marks around it, on the ground of the first mesh, because it stands there. */
  function mapOf({ id, label }) {
    if (!layers().length) return [head("Map", null), el("p", "hint", `There is no map of ${label}. It appears when the add-on knows where it stands.`)];
    const base = mapped().find((n) => n.map.centre !== "middle");
    return map.render(base ? [{ ...base, id, label, alone: true, ground: "here", map: { ...base.map, total: 0, stations: [] } }] : drawn(), several() ? id : "", grounds(), layers());
  }

  function mapPage() {
    if (heard()) return demo ? [head("Map", null), el("p", "hint", `The map of ${heard().label} is back when the example has ended.`)] : mapOf(heard());
    const found = drawn();
    if (!found.some((n) => n.alone || inView(n.id))) return [head("Map", null), el("p", "hint", `There is no map of ${chosenMesh().label}. It appears when stations around you share their position. Through OpenClaw, your agent must allow it.`)];
    return map.render(found, several() && !found[0].alone ? mesh : "", grounds(), layers());
  }

  /** What the add-ons put on the map. Everything from there is checked, and a mistake in one add-on takes away only its own marks. */
  function layers() {
    if (demo) return []; // real marks have no place on an invented map
    const words = (text, most) => String(text ?? "").slice(0, most);
    const km = (value) => isNumber(value) && Math.abs(value) < 2000;
    const mark = (m) => ({ id: m.id, name: words(m.name, 40) || "no name", east: m.east, north: m.north, ageS: isNumber(m.ageS) ? m.ageS : null, blurKm: isNumber(m.blurKm) && m.blurKm > 0 ? m.blurKm : 0, note: words(m.note, 20),
      lines: (m.lines || []).slice(0, 6).map(([label, text]) => [words(label, 20), words(text, 80)]), keys: (m.keys || []).slice(0, 3) });
    return [...addons].filter(([id, one]) => !one.page.source || inView(id)).flatMap(([id, one]) => {
      try {
        return ((one.page.layers && one.page.layers(one.store)) || []).slice(0, 2).map((l) => ({ id: `${id} ${l.id}`, label: words(l.label, 12), word: words(l.word, 12), shape: l.shape === "square" ? "square" : "triangle", on: l.on === true,
          marks: l.marks.filter((m) => km(m.east) && km(m.north)).slice(0, 500).map(mark) }));
      } catch (error) {
        console.error(error);
        return [];
      }
    });
  }

  function house() {
    const icon = svg("svg", { viewBox: "0 0 24 24", width: 30, height: 30 });
    icon.append(svg("path", { d: "M12 3 L22 12 H19 V21 H14 V15 H10 V21 H5 V12 H2 Z", fill: "currentColor" }));
    return icon;
  }

  function screens() {
    const list = [{ id: "overview", label: "Home", icon: house, render: overview }]; // always at the lower left
    const own = heard();
    if (hasPost()) {
      const count = Number(tell(own.one, "news", 0)) || 0;
      list.push({ id: "messages", label: count ? `Messages ${count}` : "Messages", render: () => addonPage(own.one, "messages") });
    } else if (hasBoard()) {
      const count = unreadHere();
      list.push({ id: "messages", label: count ? `Messages ${count}` : "Messages", render: messagesPage });
    }
    if (drawn().length > 0) list.push({ id: "map", label: "Map", render: mapPage });
    if (events().length > 0 || networks().some((n) => n.warnings)) {
      const count = openCount();
      list.push({ id: "happened", label: count ? `What happened\u00a0${count}` : "What happened", alert: count > 0, render: happenedPage });
    }
    if (flashShown && flash.data) list.push({ id: "flash", label: "Flash", alert: true, render: flashProgress });
    if (jobShown && job.data) list.push({ id: "job", label: "Update", alert: true, render: jobProgress });
    for (const [id, one] of [...addons].filter(([, found]) => !found.page.source).sort(([a], [b]) => (a < b ? -1 : 1)).slice(0, 3)) list.push({ id, label: nameOf(one), render: () => addonPage(one) });
    if (store.settings) list.push({ id: "settings", label: "Settings", icon: cog, render: settingsScreen });
    return list;
  }

  /** Draws again, and whoever walks through the keys with Tab stays where they are. */
  function steady(change) {
    const held = document.activeElement;
    if (!held || held === document.body || !held.matches(":focus-visible")) return void change();
    const keys = () => [...document.querySelectorAll("button, input, [tabindex]")];
    const name = (node) => `${node.getAttribute("aria-label") || ""} ${node.textContent}`;
    const [before, called] = [keys(), name(held)];
    const at = before.indexOf(held);
    change();
    const now = keys();
    const near = (a, b) => (Math.abs(now.indexOf(a) - at) <= Math.abs(now.indexOf(b) - at) ? a : b);
    const same = now.filter((node) => name(node) === called);
    // The same key, or the one in its place when only its words have changed.
    const next = held.isConnected ? held : same.length ? same.reduce(near) : now.length === before.length ? now[at] : null;
    if (next) next.focus({ preventScroll: true });
  }

  /* The browser only counts a click when the key is still the same one at the end of it. So nothing is drawn while a finger or a button is down. */
  const AFTER_MS = 60; // the click of a finger comes a moment after it is lifted
  let pressed = false;
  let late = false; // something has asked to draw meanwhile
  let lifted = 0;

  function letGo() {
    clearTimeout(lifted);
    pressed = false;
    if (late) draw();
  }

  function draw() {
    late = pressed && Date.now() - lastTouch < 10_000; // should the end get lost, the numbers go on
    if (!late) steady(drawAll);
  }

  function drawAll() {
    store = chosenStore();
    const list = screens();
    if (current !== "connection" && !list.some((s) => s.id === current)) current = firstPage();
    const screen = current === "connection" ? { render: connectionPage } : list.find((s) => s.id === current); // behind the signs at the top, so it has no key in the bar
    const scroll = document.querySelector(".list");
    // A new message comes in on top. Whoever has scrolled down to read an older one keeps it in view.
    const aside = (document.querySelector(".threads") || {}).scrollLeft || 0;
    const below = scroll && scroll.classList.contains("chat") ? scroll.scrollHeight - scroll.scrollTop : 0;
    const here = [current, mesh, page, current === "settings" ? settings.view : "", reply ? reply.step : "", thread, tool ? [tool.kind, tool.step, tool.id] : ""].join();
    const at = scroll && here === lastPage ? scroll.scrollTop : 0; // another page starts at its top
    lastPage = here;
    applyLook();
    drawBar();
    $("main").replaceChildren(...screen.render().filter(Boolean));
    fitFaults();
    const title = demo && $("bar").hidden && current !== "settings" ? document.querySelector("#main h2") : null;
    if (title) title.prepend(el("span", "example", "Example")); // the bar with the mark is not on this page
    const again = document.querySelector(".list");
    const choice = document.querySelector(".threads");
    if (choice) choice.scrollLeft = aside; // many channels are wider than the display
    if (again) again.scrollTop = at && below && again.classList.contains("chat") ? again.scrollHeight - below : at;
    $("tabs").className = onlyBoard() ? "quiet" : list.length > 6 ? "many" : "";
    if (onlyBoard()) {
      $("tabs").replaceChildren(unreadHere() && !reply ? readAll("") : el("span"), key("Menu", () => { menuOpen = true; draw(); }, "word"));
      return;
    }
    $("tabs").replaceChildren(...list.map((s) => {
      const button = el("button", [s.id === current ? "on" : "", s.alert ? "alert" : "", s.icon ? "icon" : ""].join(" ").trim(), s.icon ? s.icon() : s.label);
      button.setAttribute("aria-label", s.label);
      button.addEventListener("click", () => {
        if (current === "settings" && s.id !== "settings") leaveSettings();
        reply = tool = null;
        if (s.id === "overview") { mesh = thread = ""; sheet = 0; startAgain(); } // home is the way out of everything
        current = s.id;
        draw();
      });
      return button;
    }));
  }

  /** Designed for 800 x 480; other sizes are scaled, upright displays get one column. */
  function fit() {
    const upright = innerHeight > innerWidth;
    const scale = upright ? innerWidth / 480 : Math.min(innerWidth / 800, innerHeight / 480);
    const stage = $("stage");
    stage.className = upright ? "upright" : "";
    stage.style.width = `${innerWidth / scale}px`;
    stage.style.height = `${innerHeight / scale}px`;
    // Turned here and not in the system, so that touch always follows the picture.
    stage.style.transform = store.turned ? `translate(${innerWidth}px, ${innerHeight}px) rotate(180deg) scale(${scale})` : `scale(${scale})`;
  }

  async function loadNetworks() {
    try {
      const response = await fetch("/data.json", { cache: "no-store" });
      if (!response.ok) throw new Error(String(response.status));
      real = await response.json();
    } catch {
      real = { ...real, networks: (real.networks || []).map((n) => ({ ...n, ageS: isNumber(n.ageS) ? n.ageS + 10 : null })) };
    }
    return chosenStore();
  }

  async function load(path, before, more = {}) {
    try {
      const response = await fetch(path, { cache: "no-store", ...more });
      if (!response.ok) throw new Error(String(response.status));
      return await response.json();
    } catch {
      return { ...before, ageS: before.ageS === null ? null : before.ageS + 10 };
    }
  }

  async function refresh() {
    store = await loadNetworks();
    if (settings.open) store.show = settings.info.show; // the station is still being told
    if (demo && demo.empty && !isEmpty(real)) endDemo(); // a node or OpenClaw was set up, so from now on the display shows the truth
    loadAddons();
    lookForNew();
    fit();
    const finding = (current === "overview" && tool && tool.kind === "signal" && tool.station) || (current === "settings" && settings.view === "app-key"); // somebody types the key into another computer
    if (Date.now() - lastTouch > (finding ? FINDER_MS : HOME_AFTER_MS) && !addons.has(current) && !flashAlive() && !jobAlive()) {
      if (demo && !demo.empty) endDemo();
      if (current === "settings") leaveSettings();
      if (current === "map") map.reset();
      reply = tool = null;
      menuOpen = false;
      mesh = thread = "";
      current = firstPage(); // after mesh, because Messages may belong to the radio that was chosen until now
      only = "all";
      sheet = 0;
      startAgain();
    }
    closeBind();
    applyLook();
    if (!pressed) steady(drawBar); // the line at the top has keys, too
    if (current === "map" && map.busy()) return; // nor a finger on the map
    if (current === "messages" && reply) return;
    if (current === "overview" && tool && (tool.step === "pin" || Date.now() - lastTouch < 1000)) return;
    const waitsForStreets = settings.view === "streets" && !settings.waiting;
    if (current !== "settings" || settings.guide === "check" || waitsForStreets) draw(); // a redraw must not swallow a tap on the keyboard
  }

  const helpers = (one) => ({ el, head, row, value, steady, data: one.data, ask: one.ask });

  /** A mistake in one add-on must not take the rest of the display with it. */
  function addonPage(one, page = "render") {
    try {
      return one.page[page](one.store, helpers(one));
    } catch (error) {
      console.error(error);
      return [head(nameOf(one), null), el("p", "hint", "This page does not work. The other pages are not affected.")];
    }
  }

  async function refreshAddon(id) {
    const one = addons.get(id);
    if (!one || one.looks) return; // one after the other: a browser has only a few connections, and a tap needs one, too
    one.looks = true;
    one.store = await load(one.data, one.store, { signal: AbortSignal.timeout(5000) });
    one.looks = false;
    one.seen = true;
    let active = false;
    try { active = Boolean(one.page.isActive && one.page.isActive(one.store)); } catch (error) { console.error(error); }
    const source = Boolean(one.page.source);
    if (active && !one.wasActive) { leaveSettings(); current = source ? "overview" : id; if (source) mesh = id; }
    if (!active && Date.now() - lastTouch > HOME_AFTER_MS && current === id && !one.wasActive) current = "overview";
    if (active !== one.wasActive) lastTouch = Date.now();
    one.wasActive = active;
    const shown = source ? (current === "overview" && !tool && (!demo || heard())) || (current === "messages" && heard() && heard().id === id) : current === id;
    if (shown || (current === "map" && one.page.layers && map.asks())) draw(); // an open card on the map tells what a tap has done
  }

  /** For addon.js: { label, render(store, helpers) => nodes, isActive?(store), layers?(store), source?, card?, small?, messages?, news?, reset? }, see docs/ADDONS.md. helpers has el, head, row and value, and the
      addresses of this add-on: data to read its numbers, ask to hand its program what somebody has tapped. */
  window.statusPanelAddon = (page) => {
    const name = ((document.currentScript && document.currentScript.src) || "").match(/\/addons\/([a-z0-9-]+)\/addon\.js$/);
    const id = name ? `addon ${name[1]}` : "addon";
    const place = name ? `/addons/${name[1]}` : "";
    if (addons.has(id)) clearInterval(addons.get(id).timer);
    addons.set(id, { page, store: { ageS: null, data: null }, wasActive: false, timer: setInterval(refreshAddon, 2000, id), data: `${place}/addon.json`, ask: name ? `${place}/ask` : "/addon" });
    refreshAddon(id).then(draw);
  };

  /** Each add-on with a folder of its own is loaded once, also when it is installed later. One that is removed goes at once. */
  const loaded = new Set();
  function loadAddons() {
    const names = store.addons || [];
    for (const [id, one] of addons) {
      if (id === "addon" || names.includes(id.slice(6))) continue;
      clearInterval(one.timer);
      addons.delete(id);
      if (mesh === id) mesh = "";
      loaded.delete(id.slice(6));
    }
    for (const name of names.filter((n) => !loaded.has(n))) {
      loaded.add(name);
      const script = el("script", "");
      script.src = `/addons/${name}/addon.js`;
      script.addEventListener("error", () => loaded.delete(name)); // the next look tries again
      document.head.append(script);
    }
  }

  /* The start: the page is there, so the bar gets full and gives way to the numbers. */
  const START_LIMIT_MS = 15_000; // whatever happens, it must not hide the numbers

  function started() {
    const cover = $("start");
    if (!cover || cover.className) return;
    cover.className = "full";
    setTimeout(() => { cover.className = "full gone"; }, 350);
    setTimeout(() => cover.remove(), 700);
  }

  addEventListener("pointerdown", () => { lastTouch = Date.now(); clearTimeout(lifted); pressed = true; }, true);
  for (const end of ["pointerup", "pointercancel"]) addEventListener(end, () => { lifted = setTimeout(letGo, AFTER_MS); }, true);
  addEventListener("click", () => { clearTimeout(lifted); pressed = false; setTimeout(() => { if (late) draw(); }); }, true); // what the key does may draw at once
  /* A mouse without a wheel moves a list as a finger does: hold and pull. The browser does that for fingers only. */
  const PULL_FROM = 8; // pixels, less is a click
  let pull = null;
  let pulled = false;
  addEventListener("pointerdown", (event) => {
    const node = event.pointerType === "mouse" && event.button === 0 ? event.target.closest(".list, .threads, .meshes") : null;
    if (!node || (event.target === node && event.offsetX >= node.clientWidth)) return; // the bar at the right moves by itself
    pull = { node, x: event.clientX, y: event.clientY, left: node.scrollLeft, top: node.scrollTop, scale: node.getBoundingClientRect().width / node.offsetWidth || 1 };
  });
  addEventListener("pointermove", (event) => {
    if (!pull) return;
    const [x, y] = [event.clientX - pull.x, event.clientY - pull.y];
    if (!event.buttons || !pull.node.isConnected) pull = null;
    else if (pulled || Math.hypot(x, y) >= PULL_FROM) {
      pulled = true;
      pull.node.scrollLeft = pull.left - x / pull.scale;
      pull.node.scrollTop = pull.top - y / pull.scale;
    }
  });
  addEventListener("pointerup", () => { pull = null; setTimeout(() => { pulled = false; }); });
  addEventListener("click", (event) => { if (pulled) event.stopPropagation(); }, true); // whoever has pulled did not mean the key under the mouse
  /* From four sources on, a finger that goes sideways turns to the next one, in the order of the line at the top, or to the next large cards. Pictures, lines that move by themselves and keys to type with keep their own moves. */
  const SWIPE_FROM = 60; // pixels
  let swipe = null;
  let swiped = false;
  addEventListener("pointerdown", (event) => {
    const free = event.isPrimary && event.target.closest("#main") && !event.target.closest("canvas, input, .threads, .pad, .keyboard");
    swipe = free && many() && choosing() && current !== "map" && !reply && !tool ? [event.clientX, event.clientY] : null;
  });
  addEventListener("pointercancel", () => { swipe = null; });
  addEventListener("pointerup", (event) => {
    if (!swipe || !event.isPrimary) return;
    const scale = ($("stage").getBoundingClientRect().width / $("stage").offsetWidth || 1) * (store.turned ? -1 : 1);
    const [x, y] = [(event.clientX - swipe[0]) / scale, (event.clientY - swipe[1]) / scale];
    swipe = null;
    if (Math.abs(x) < SWIPE_FROM || Math.abs(x) < 2 * Math.abs(y)) return;
    const way = x < 0 ? 1 : -1;
    swiped = true; // a mouse still clicks at the end, and did not mean the card under it
    setTimeout(() => {
      swiped = false;
      if (current === "overview" && !mesh && store.show && store.show.large) return turnSheet(sheet + way);
      const ids = ["", ...sources().map((s) => s.id)];
      const next = ids[ids.indexOf(mesh) + way];
      if (next !== undefined) turnTo(next, way);
    }, AFTER_MS); // until then nothing is drawn
  });
  addEventListener("click", (event) => { if (swiped) event.stopPropagation(); }, true);
  /* A list that is longer than its place gets keys for up and down beside it, on every page and for every add-on. They stay while the page is drawn again, so no tap gets lost. */
  const rail = $("rail");
  let gliding = 0; // counts up, so that a new tap ends the old way

  const longList = () => [...$("main").querySelectorAll(".list")].filter((node) => node.clientHeight > 0 && node.scrollHeight > node.clientHeight + 4).pop();

  function drawRail() {
    const main = $("main");
    const places = [...main.querySelectorAll(".list")].map((node) => [node, node.scrollTop]);
    main.classList.remove("long"); // measured without the keys, or they would come and go
    const long = Boolean(longList());
    main.classList.toggle("long", long);
    for (const [node, top] of places) if (node.scrollTop !== top) node.scrollTop = top;
    rail.hidden = !long;
    if (!long) return;
    const node = longList();
    let [left, top] = [node.offsetWidth - 3 - 44, 0]; // the list is 3 pixels wider than what is in it
    for (let at = node; at && at !== $("stage"); at = at.offsetParent) [left, top] = [left + at.offsetLeft, top + at.offsetTop];
    Object.assign(rail.style, { left: `${left}px`, top: `${top}px`, height: `${node.clientHeight}px` });
    lookRail();
  }

  /** From which to which line a list shows, and how many it has. Only for a list of equal things, which says so with data-count. */
  function inSight(node) {
    if (!("count" in node.dataset)) return null;
    const lines = [...(node.children.length === 1 ? node.children[0] : node).children].filter((line) => !/^(k|text|hint)$/.test(line.className));
    const { top, bottom } = node.getBoundingClientRect();
    const seen = lines.map((line, i) => [line.getBoundingClientRect(), i + 1]).filter(([place]) => { // at least three quarters of the line
      const spare = (place.bottom - place.top) / 4;
      return place.top >= top - spare && place.bottom <= bottom + spare;
    });
    return seen.length ? [seen[0][1], seen[seen.length - 1][1], lines.length] : null;
  }

  function lookRail() {
    const node = longList();
    if (rail.hidden || !node) return;
    const [up, way, where, down] = rail.children;
    [up.disabled, down.disabled] = [node.scrollTop < 2, node.scrollTop > node.scrollHeight - node.clientHeight - 2];
    way.style.setProperty("--from", `${100 * node.scrollTop / node.scrollHeight}%`);
    way.style.setProperty("--part", `${100 * node.clientHeight / node.scrollHeight}%`);
    const count = node.clientHeight < 154 ? null : inSight(node); // two keys and two lines of text need that much. With less room, the bar shows the place
    [way.hidden, where.hidden] = [Boolean(count) || node.clientHeight < 130, !count]; // and the bar needs the two keys and a little way between them, or it lies on a key
    const words = count ? `${count[0]}–${count[1]}\nof ${count[2]}` : "";
    if (where.textContent !== words) where.textContent = words;
  }

  /** Most of a page up or down. It asks for the list at every step, because new numbers put a new one in its place. */
  function glide(way) {
    const first = longList();
    if (!first) return;
    const mine = ++gliding;
    const goal = Math.max(0, Math.min(first.scrollHeight - first.clientHeight, first.scrollTop + way * first.clientHeight * 0.8));
    const step = () => {
      const node = longList();
      if (mine !== gliding || !node) return;
      const rest = goal - node.scrollTop;
      const before = node.scrollTop;
      node.scrollTop += Math.abs(rest) < 4 ? rest : Math.sign(rest) * Math.ceil(Math.abs(rest) * 0.3);
      if (Math.abs(rest) >= 4 && node.scrollTop !== before) requestAnimationFrame(step);
    };
    step();
  }

  const railKey = (sign, name, way) => {
    const button = key(sign, () => glide(way), "small");
    button.setAttribute("aria-label", name);
    return button;
  };
  rail.append(railKey("▲", "Up", -1), el("i", ""), el("span", ""), railKey("▼", "Down", 1));
  $("main").addEventListener("scroll", lookRail, true);
  addEventListener("pointerdown", (event) => { if (!rail.contains(event.target)) gliding += 1; }, true); // the finger is stronger
  new MutationObserver(drawRail).observe($("main"), { childList: true, subtree: true });
  new ResizeObserver(drawRail).observe($("main"));

  addEventListener("contextmenu", (event) => event.preventDefault());
  addEventListener("resize", fit);
  fit();
  setTimeout(started, START_LIMIT_MS);
  refresh().then(() => { current = firstPage(); draw(); requestAnimationFrame(() => requestAnimationFrame(started)); }); // after the first page is drawn
  setInterval(refresh, 10_000);
  setInterval(async () => {
    if (current !== "overview" || !tool || tool.step !== "work" || tool.waiting) return;
    await loadBench();
    if (current === "overview" && tool && tool.step === "work" && Date.now() - lastTouch > 1000) draw(); // a redraw must not swallow a tap
  }, 2000);
  setInterval(() => { // often until the internet has answered, then now and then
    if (current === "connection" && connection.at && Date.now() - connection.at > (connection.data && connection.data.internet === null && !connection.data.failed ? 1500 : 10_000)) loadConnection();
    if (gpsOpen() && Date.now() - radioGps.at > 1900) loadRadioGps();
    if (nodeGpsOpen() && Date.now() - nodeGps.at > 4900) loadNodeGps();
  }, 1000);
  setInterval(() => { if (store.settings) { refreshFlash(); refreshJob(); } }, 2000);
})();
