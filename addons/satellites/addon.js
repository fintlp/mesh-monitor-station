/* The page Satellites: which amateur radio satellite comes next, and its way across the sky.
   satellites.py calculates everything. This page shows it. If the page Radio is installed, a tap hands it the frequencies of one pass, and its program follows them. */
"use strict";
{
  const OLD_S = 1800; // the program writes every ten minutes
  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);
  const root = document.createElement("div");
  root.style.display = "contents";
  let tools = null;
  let store = { ageS: null, data: null };
  let picked = null; // the pass that somebody has tapped
  let inBand = 0.5; // the place in the band of an SSB satellite, from its lowest downlink to its highest
  let radio = null; // what the page Radio knows, if there is one
  let choosing = false; // which receiver shall follow
  let touching = false;

  let lifted = 0;
  root.addEventListener("pointerdown", () => { clearTimeout(lifted); touching = true; });
  for (const end of ["pointerup", "pointercancel"]) window.addEventListener(end, () => { clearTimeout(lifted); lifted = setTimeout(() => { touching = false; }, 60); });

  const RADIO = "/addon"; // the program of the page Radio, and with .json what it knows
  const EARLY_S = 600; // so long before a pass a receiver can begin to wait for it
  const now = () => Date.now() / 1000;
  const two = (number) => String(number).padStart(2, "0");
  const styled = (node, style) => { Object.assign(node.style, style); return node; };
  const box = (style, ...children) => styled(tools.el("div", "", ...children), style);
  const inZone = () => (store.data.zone ? { timeZone: store.data.zone } : {});
  const time = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", ...inZone() });
  const day = (at) => new Date(at * 1000).toLocaleDateString("en-GB", inZone());
  const left = (seconds) => { const s = Math.max(0, Math.round(seconds)); return s < 3600 ? `${Math.floor(s / 60)}:${two(s % 60)}` : `${Math.floor(s / 3600)} h ${two(Math.floor((s % 3600) / 60))} min`; };
  const side = (azimuth) => ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][Math.round(azimuth / 45) % 8];
  const same = (a, b) => a && b && a.id === b.id && Math.abs(a.top - b.top) < 900; // calculated anew, a time may move by a second
  const isUp = (pass) => pass.rise <= now() && now() < pass.set;

  const svg = (tag, attributes, ...children) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    node.append(...children);
    return node;
  };

  /** Between which two of the points of a pass a moment is, and how far. Before and after the pass, it is the first or the last. */
  function between(pass, points, at) {
    const place = Math.min(1, Math.max(0, (at - pass.rise) / (pass.set - pass.rise))) * (points.length - 1);
    const first = Math.min(points.length - 2, Math.floor(place));
    return [points[first], points[first + 1], place - first];
  }

  /** Direction and height at this moment. */
  function here(pass) {
    const [a, b, part] = between(pass, pass.way, now());
    const turn = ((b[0] - a[0] + 540) % 360) - 180; // the short way around, also across north
    return [(a[0] + turn * part + 360) % 360, a[1] + (b[1] - a[1]) * part];
  }

  /** What to set on the radio, in MHz. While the satellite comes closer, its signal arrives higher, and you send lower.
      An SSB satellite turns the band around, so both places in it add up to the same number. */
  function tuned(pass, at) {
    const [a, b, part] = between(pass, pass.shift, at);
    const shift = (a + (b - a) * part) / 1e6;
    const down = pass.mode === "FM" ? pass.down[0] : pass.down[0] + (pass.down[1] - pass.down[0]) * inBand;
    const up = pass.up[0] + pass.down[1] - down;
    const step = pass.mode === "FM" ? 0.005 : 0.0001;
    return [down * (1 + shift), up * (1 - shift)].map((mhz) => Math.round(mhz / step) * step);
  }

  /** The sky as you see it on a map: north above, the horizon is the circle, straight above you is the middle. */
  function sky(pass) {
    const spot = ([azimuth, height]) => { const r = 90 - height, a = (azimuth * Math.PI) / 180; return [r * Math.sin(a), -r * Math.cos(a)].map((n) => n.toFixed(1)); };
    const word = (x, y, text) => svg("text", { x, y, "text-anchor": "middle", "dominant-baseline": "central", style: "font: 600 14px var(--sans); fill: var(--muted)" }, text);
    const ring = (r) => svg("circle", { r, style: `fill: ${r === 90 ? "var(--panel)" : "none"}; stroke: var(--${r === 90 ? "border" : "line"}); stroke-width: ${r === 90 ? 1.4 : 1}` });
    const [from, to] = [spot(pass.way[0]), spot(pass.way[pass.way.length - 1])];
    const up = isUp(pass);
    const picture = svg("svg", { viewBox: "-114 -112 228 226", role: "img", "aria-label": `From ${side(pass.way[0][0])} to ${side(pass.way[pass.way.length - 1][0])}` },
      ring(90), ring(60), ring(30), svg("path", { d: "M-90 0H90M0-90V90", style: "stroke: var(--line); stroke-width: 1" }),
      word(0, -102, "N"), word(104, 0, "E"), word(0, 105, "S"), word(-104, 0, "W"),
      svg("polyline", { points: pass.way.map((p) => spot(p).join(",")).join(" "), style: "fill: none; stroke: var(--ink); stroke-width: 2.6; stroke-linejoin: round" }),
      svg("circle", { cx: from[0], cy: from[1], r: 4, style: "fill: var(--panel); stroke: var(--ink); stroke-width: 2.2" }),
      svg("circle", { cx: to[0], cy: to[1], r: 4, style: "fill: var(--ink)" }));
    if (up) {
      const [x, y] = spot(here(pass));
      picture.append(svg("circle", { cx: x, cy: y, r: 7, style: "fill: var(--fine); stroke: var(--panel); stroke-width: 2" }));
    }
    return picture;
  }

  /** What to set on the radio, large, and for SSB the place in the band. */
  function frequencies(pass) {
    const fm = pass.mode === "FM";
    const [down, up] = tuned(pass, now()).map((mhz) => mhz.toFixed(fm ? 3 : 4));
    const first = isUp(pass) ? "" : ", at first";
    const cell = (word, mhz, mode) => box({ minWidth: "0", whiteSpace: "nowrap" }, box({ fontSize: "15px", color: "var(--muted)" }, `${word} ${mode}`), box({ fontSize: "24px", fontWeight: "600", lineHeight: "1.25" }, mhz));
    const move = (label, by) => {
      const button = tools.el("button", "key small", label);
      button.addEventListener("click", () => { inBand = Math.min(1, Math.max(0, inBand + by)); paint(true); });
      return styled(button, { height: "42px", minWidth: "50px", margin: "0", padding: "0", fontSize: "20px" });
    };
    const quiet = { fontSize: "15px", lineHeight: "42px", color: "var(--muted)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" };
    return [box({ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px", marginTop: "4px" }, cell("Listen", down, `${fm ? "FM" : "USB"}${first}`), cell("Send", up, `${fm ? "FM" : "LSB"}${first}`)),
      fm ? follow(pass, quiet) : box({ display: "flex", justifyContent: "space-between", gap: "8px" }, move("–", -0.1), box(quiet, inBand === 0.5 ? "Middle of the band" : `${Math.round(inBand * 100)} % of the band`), move("+", 0.1))];
  }

  /** The frequencies of the rest of a pass, each with the second when it begins. The last one is the end. */
  function plan(pass) {
    const steps = [];
    for (let at = Math.floor(now()); at < pass.set; at += 5) {
      const hertz = Math.round(tuned(pass, at)[0] * 1e6);
      if (!steps.length || steps[steps.length - 1][1] !== hertz) steps.push([at, hertz]);
    }
    return [...steps, [Math.floor(pass.set), 0]];
  }

  const wish = (what) => { choosing = false; fetch(RADIO, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ do: "follow", ...what }) }).catch(() => {}); paint(true); };

  /** The line below an FM satellite: its tone, and the receivers of the radio, if there is one that can listen. */
  function follow(pass, quiet) {
    const small = (label, action, off = false) => {
      const button = tools.el("button", "key small", label);
      button.disabled = off;
      button.addEventListener("click", action);
      return styled(button, { height: "42px", minWidth: "50px", margin: "0", padding: "0 12px", fontSize: "16px", flex: "none" });
    };
    const line = (text, ...keys) => box({ display: "flex", justifyContent: "space-between", gap: "8px" }, box({ ...quiet, minWidth: "0" }, text), ...keys);
    const { follows, receivers } = radio || {};
    if (follows) {
      const one = receivers.find((r) => r.number === follows.receiver) || {};
      const words = follows.name !== pass.name ? `Receiver ${one.label} follows ${follows.name}` : one.tone ? `${one.label} follows, silent without tone ${one.tone}` : `Receiver ${one.label} follows`;
      return line(words, small("Stop", () => wish({ receiver: follows.receiver, steps: [] })));
    }
    if (!radio || pass.rise - now() > EARLY_S) return box(quiet, pass.hint);
    if (!choosing) return line(radio.message || pass.hint, small("Tune radio", () => { choosing = true; paint(true); }));
    return line("Which one?", ...receivers.map((r) => small(r.label, () => wish({ receiver: r.number, name: pass.name, steps: plan(pass) }), Boolean(r.locked) || r.sends || r.off || r.scans)), small("×", () => { choosing = false; paint(true); }));
  }

  function chosen(pass, upright) {
    const up = isUp(pass);
    const [azimuth, height] = here(pass);
    const words = box({ minWidth: "0" },
      box({ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "10px", whiteSpace: "nowrap", fontSize: "20px", fontWeight: "600" }, tools.el("span", "", pass.name), tools.el("span", "", up ? `${left(pass.set - now())} left` : `in ${left(pass.rise - now())}`)),
      box({ fontSize: "16px", lineHeight: "1.4", whiteSpace: "nowrap" }, up ? `Now ${side(azimuth)}, ${Math.round(height)}° high, until ${time(pass.set)}` : `From the ${side(azimuth)}, up to ${pass.highest}° high`),
      ...frequencies(pass));
    const picture = sky(pass);
    styled(picture, { display: "block", width: "100%", height: "100%", minHeight: "0", minWidth: "0" });
    return box({ display: "flex", flexDirection: "column", gap: "6px", minHeight: "0", minWidth: "0", height: upright ? "400px" : "auto", flex: "none" }, box({ flex: "1", minHeight: "0" }, picture), words);
  }

  function line(pass, on) {
    const cell = (text, style) => styled(tools.el("span", "", text), { whiteSpace: "nowrap", ...style });
    const up = isUp(pass);
    const button = tools.el("button", `key wide${on ? " on" : ""}`, box({ display: "grid", gridTemplateColumns: "58px minmax(0, 1fr) 52px 58px", gap: "8px", width: "100%", alignItems: "baseline", textAlign: "left" },
      cell(up ? "Now" : time(pass.rise), { fontWeight: "600" }), cell(pass.name, { overflow: "hidden", textOverflow: "ellipsis" }), cell(`${pass.highest}°`, { textAlign: "right" }), cell(`${Math.max(1, Math.round((pass.set - pass.rise) / 60))} min`, { textAlign: "right" })));
    button.addEventListener("click", () => { if (!same(pass, picked)) inBand = 0.5; picked = pass; choosing = false; paint(true); });
    return styled(button, { height: "46px", marginBottom: "6px", fontSize: "17px" });
  }

  function trouble() {
    const { ageS, data } = store;
    if (!data) return ["No data", "The program of this page is not running yet."];
    if (data.state === "clock") return ["No time", "Without the right time, nobody knows where a satellite is. The time comes from the network."];
    if (!isNumber(ageS) || ageS > OLD_S) return ["No data", "The program of this page has stopped. It starts again by itself."];
    if (data.state === "waiting") return ["No orbits yet", "The orbits come from CelesTrak on the internet, once a day. They are not here yet, or too old."];
    return null;
  }

  function page() {
    const wrong = trouble();
    if (wrong) return [tools.head("Satellites", tools.el("span", "state off", wrong[0])), tools.el("p", "hint", wrong[1])];
    const { data } = store;
    const upright = root.parentElement && root.parentElement.clientWidth < 600;
    const coming = data.passes.filter((p) => p.set > now());
    const state = data.state === "old" ? tools.el("span", "state off", `Orbits ${data.days} days old`) : null;
    if (!coming.length) return [tools.head("Satellites", state), tools.el("p", "hint", "None of the satellites comes higher than 10° in the next 24 hours.")];
    const one = coming.find((p) => same(p, picked)) || coming[0];
    const lines = coming.flatMap((p, i) => [i && day(p.rise) !== day(coming[i - 1].rise) ? tools.el("div", "k", "Tomorrow") : null, line(p, p === one)]);
    return [tools.head("Satellites", state),
      box({ display: "grid", gridTemplateColumns: upright ? "minmax(0, 1fr)" : "minmax(0, 1fr) 340px", gridTemplateRows: upright ? "auto minmax(0, 1fr)" : "minmax(0, 1fr)", gap: "10px 22px", flex: "1", minHeight: "0", margin: "10px 0" },
        ...(upright ? [chosen(one, true), styled(tools.el("div", "list", lines), { padding: "2px" })] : [styled(tools.el("div", "list", lines), { padding: "2px" }), chosen(one, false)]))];
  }

  function paint(tapped = false) {
    if (!tools || (touching && !tapped)) return;
    const list = root.querySelector(".list");
    const scrolled = list ? list.scrollTop : 0;
    (tools.steady || ((change) => change()))(() => root.replaceChildren(...page().filter(Boolean)));
    if (root.querySelector(".list")) root.querySelector(".list").scrollTop = scrolled;
  }

  setInterval(() => { if (root.isConnected) paint(); else { picked = null; inBand = 0.5; choosing = false; } }, 1000);

  /** Only a radio that is connected, may be tuned and knows how to follow is offered. */
  setInterval(async () => {
    if (!root.isConnected) return;
    let found = null;
    try {
      const response = await fetch(`${RADIO}.json`, { cache: "no-store" });
      const { ageS, data } = response.ok ? await response.json() : {};
      if (data && ageS < 30 && data.state === "ready" && data.tune && data.can.follow && data.receivers.length) found = data;
    } catch {
      // no page Radio
    }
    radio = found;
  }, 1500);

  window.statusPanelAddon({
    label: "Satellites",
    render(found, helpers) {
      tools = helpers;
      store = found;
      paint();
      return [root];
    },
  });
}
