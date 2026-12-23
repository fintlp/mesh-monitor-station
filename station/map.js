/* The page MAP of the mesh monitor station: distance and direction of the stations around the own radio.
   There is no map of streets behind it, and the station never learns where on earth this is. panel.js shows it. */
"use strict";
window.stationMap = ({ el, key, said, duration, redraw }) => {
  const SPANS = [[1, "1 H"], [24, "24 H"], [168, "7 D"]];
  const TOGETHER = 36; // pixels. Stations closer than this become one group, so that a finger can hit it
  const BESIDE = 32; // the own radio stays visible, so what is right at it moves this far to the side
  const REACH = 28; // how far beside a mark a finger may land
  const CLOSEST = 200; // pixels per km. Positions come in steps of 100 m, so more would only look exact
  const WINDS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
  const canvas = el("canvas", "");
  const root = el("div", "map");
  const fingers = new Map();
  let networks = [];
  let mesh = "";
  let hours = 24;
  let view = null; // { x, y, scale }: km east and north in the middle of the picture, pixels per km. null shows everything near
  let chosen = null; // one station, or a list of stations at one place
  let moved = false;
  let waiting = false;
  let colours = null;

  const distance = (s) => Math.hypot(s.east, s.north);
  const near = (km) => (km < 0.1 ? "under 0.1 km" : `${km < 10 ? km.toFixed(1) : Math.round(km)} km`);
  const wind = (s) => WINDS[Math.round(((Math.atan2(s.east, s.north) * 180) / Math.PI + 360) / 45) % 8];
  const same = (a, b) => a.name === b.name && a.east === b.east && a.north === b.north;

  const network = () => networks.find((n) => n.id === mesh) || networks[0];

  function stations() {
    const from = network();
    return from.map.stations.map(([name, east, north, ageS, hops, blurKm]) => ({ name: name || "no name", east, north, ageS: ageS === null ? Infinity : ageS + (from.map.ageS || 0), hops, blurKm }))
      .filter((s) => s.ageS <= hours * 3600).sort((a, b) => (b.hops === 0) - (a.hops === 0) || a.ageS - b.ageS);
  }

  /** The start view: four of five stations are inside, so that one far away does not make all others tiny. */
  function wholeView(list) {
    const far = list.map(distance).sort((a, b) => a - b);
    const reach = Math.max(0.5, far[Math.max(0, Math.ceil(far.length * 0.8) - 1)] || 5);
    return { x: 0, y: 0, scale: Math.min(CLOSEST, (Math.min(canvas.clientWidth, canvas.clientHeight) / 2 - 34) / reach) };
  }

  function groups(list, scale) {
    const found = [];
    for (const s of list) {
      const home = found.find((g) => Math.hypot(g.east - s.east, g.north - s.north) * scale < TOGETHER);
      if (home) home.members.push(s);
      else found.push({ east: s.east, north: s.north, members: [s] });
    }
    return found;
  }

  /** The groups with their place in the picture. */
  function marks(list, { x, y, scale }) {
    const at = (east, north) => [canvas.clientWidth / 2 + (east - x) * scale, canvas.clientHeight / 2 - (north - y) * scale];
    return groups(list, scale).map((g) => {
      const off = Math.hypot(g.east, g.north) * scale;
      const push = network().map.centre === "middle" || off >= BESIDE ? 1 : BESIDE / off;
      return { ...g, at: push === Infinity ? at(0, -BESIDE / scale) : at(g.east * push, g.north * push) };
    });
  }

  function ringStep(scale) {
    const raw = 75 / scale;
    const power = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw);
  }

  function later() {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => { waiting = false; if (canvas.isConnected) paint(); });
  }

  function shorten(pen, text, room) {
    const letters = [...text];
    if (pen.measureText(text).width <= room) return text;
    while (letters.length && pen.measureText(`${letters.join("")}…`).width > room) letters.pop();
    return `${letters.join("").trimEnd()}…`;
  }

  function paint() {
    const W = canvas.clientWidth, H = canvas.clientHeight;
    const sharp = Math.max(1, canvas.getBoundingClientRect().width / W) * devicePixelRatio;
    if (canvas.width !== Math.round(W * sharp) || canvas.height !== Math.round(H * sharp)) Object.assign(canvas, { width: Math.round(W * sharp), height: Math.round(H * sharp) });
    if (!colours) {
      const style = getComputedStyle(document.documentElement);
      colours = Object.fromEntries(["bg", "line", "ink", "muted", "accent"].map((name) => [name, style.getPropertyValue(`--${name}`).trim()]));
    }
    const pen = canvas.getContext("2d");
    pen.setTransform(sharp, 0, 0, sharp, 0, 0);
    pen.clearRect(0, 0, W, H);
    const list = stations();
    const now = view || wholeView(list);
    const { x, y, scale } = now;
    const at = (s) => [W / 2 + (s.east - x) * scale, H / 2 - (s.north - y) * scale];
    const circle = (cx, cy, r) => { pen.beginPath(); pen.arc(cx, cy, r, 0, 2 * Math.PI); };
    const [hx, hy] = at({ east: 0, north: 0 });

    // Rings around the own radio, only the ones that cross the picture.
    const step = ringStep(scale);
    const corners = [[0, 0], [W, 0], [0, H], [W, H]].map(([cx, cy]) => Math.hypot(cx - hx, cy - hy));
    const inside = Math.hypot(hx - Math.max(0, Math.min(W, hx)), hy - Math.max(0, Math.min(H, hy)));
    pen.strokeStyle = colours.line;
    pen.fillStyle = colours.muted;
    pen.font = '14px "JetBrains Mono"';
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    const taken = [];
    const free = (box) => box[0] >= 0 && box[1] >= 0 && box[2] <= W && box[3] <= H && !taken.some((t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1]);
    // The buttons lie over the picture. No label goes under them.
    for (const part of root.querySelectorAll(".over")) taken.push([part.offsetLeft, part.offsetTop, part.offsetLeft + part.offsetWidth, part.offsetTop + part.offsetHeight]);
    const seen = marks(list, now).filter(({ at: [gx, gy] }) => gx > -20 && gy > -20 && gx < W + 20 && gy < H + 20);
    for (const { members, at: [gx, gy] } of seen) {
      const half = members.length > 1 ? 20 : 12;
      taken.push([gx - half, gy - half, gx + half, gy + half]);
    }
    for (let i = Math.max(1, Math.floor(inside / scale / step)); i * step * scale < Math.max(...corners); i++) {
      const r = i * step * scale;
      circle(hx, hy, r);
      pen.stroke();
      const text = `${Math.round(i * step * 10) / 10} km`;
      const half = pen.measureText(text).width / 2 + 4;
      // On the ring at the top, or where it is still in the picture.
      for (const turn of [0, 0.25, -0.25, 0.5, 1, 0.75, -0.75, -0.5]) {
        const [tx, ty] = [hx + r * Math.sin(turn * Math.PI), hy - r * Math.cos(turn * Math.PI)];
        const box = [tx - half, ty - 10, tx + half, ty + 10];
        if (!free(box)) continue;
        pen.clearRect(box[0], box[1], box[2] - box[0], 20);
        pen.fillText(text, tx, ty);
        taken.push(box);
        break;
      }
    }

    const one = chosen && !Array.isArray(chosen) ? chosen : null;
    if (one && one.blurKm) {
      circle(...at(one), one.blurKm * scale);
      pen.fillStyle = colours.accent;
      pen.globalAlpha = 0.14;
      pen.fill();
      pen.globalAlpha = 1;
    }

    for (const { members, at: [gx, gy] } of seen) {
      const fresh = members.some((s) => s.ageS <= 3600);
      const size = members.length > 1 ? 15 : 7;
      circle(gx, gy, size);
      pen.fillStyle = fresh ? colours.accent : colours.bg;
      pen.fill();
      pen.lineWidth = 2;
      pen.strokeStyle = colours.accent;
      pen.stroke();
      if (members.length > 1) {
        pen.fillStyle = fresh ? "#06211d" : colours.accent;
        pen.font = `600 ${members.length > 99 ? 12 : 15}px "JetBrains Mono"`;
        pen.fillText(String(members.length), gx, gy + 1);
      }
      if (members.some((s) => s.hops === 0) || (one && members.some((s) => same(s, one)))) {
        circle(gx, gy, size + 4.5);
        pen.strokeStyle = colours.ink;
        pen.stroke();
      }
    }

    if (network().map.centre !== "middle") {
      pen.fillStyle = colours.ink;
      pen.strokeStyle = colours.bg;
      pen.lineWidth = 3;
      pen.beginPath();
      for (const [dx, dy] of [[0, -11], [11, 0], [7, 0], [7, 9], [-7, 9], [-7, 0], [-11, 0]]) pen.lineTo(hx + dx, hy + dy);
      pen.closePath();
      pen.stroke();
      pen.fill();
      taken.push([hx - 13, hy - 13, hx + 13, hy + 13]);
    }

    // Names where there is room. Direct stations come first.
    pen.fillStyle = colours.ink;
    pen.font = '500 15px Inter, "DejaVu Sans", sans-serif';
    pen.textAlign = "left";
    pen.direction = "ltr";
    for (const { members, at: [gx, gy] } of seen) {
      if (members.length > 1) continue;
      const text = shorten(pen, members[0].name, 130);
      const wide = pen.measureText(text).width;
      const place = [gx + 16, gx - 16 - wide].find((left) => free([left - 2, gy - 9, left + wide + 2, gy + 9]));
      if (place === undefined) continue;
      pen.fillText(text, place, gy);
      taken.push([place - 2, gy - 9, place + wide + 2, gy + 9]);
    }
    pen.lineWidth = 1;
  }

  /** Keeps the place under the finger where it is. */
  function zoom(factor, px = canvas.clientWidth / 2, py = canvas.clientHeight / 2) {
    const old = view || wholeView(stations());
    const scale = Math.min(CLOSEST, Math.max(0.15, old.scale * factor));
    const [dx, dy] = [px - canvas.clientWidth / 2, py - canvas.clientHeight / 2];
    view = { x: old.x + dx / old.scale - dx / scale, y: old.y - dy / old.scale + dy / scale, scale };
    later();
  }

  function pan(dx, dy) {
    const old = view || wholeView(stations());
    view = { ...old, x: old.x - dx / old.scale, y: old.y + dy / old.scale };
    later();
  }

  function tap(px, py) {
    const list = stations();
    const now = view || wholeView(list);
    const { scale } = now;
    const away = (g) => Math.hypot(g.at[0] - px, g.at[1] - py);
    const hit = marks(list, now).sort((a, b) => away(a) - away(b))[0];
    chosen = null;
    if (hit && away(hit) <= REACH) {
      const { members } = hit;
      const spread = Math.max(...members.map((s) => Math.hypot(s.east - hit.east, s.north - hit.north)));
      if (members.length === 1) chosen = members[0];
      else if (spread * CLOSEST < TOGETHER || scale >= CLOSEST) chosen = members; // no zoom can part them
      else {
        const middle = (axis) => (Math.min(...members.map((s) => s[axis])) + Math.max(...members.map((s) => s[axis]))) / 2;
        view = { x: middle("east"), y: middle("north"), scale: Math.min(CLOSEST, Math.max(scale * 2, 110 / spread)) };
      }
    }
    if (chosen) clear(chosen[0] || chosen);
    redraw();
  }

  /** The card covers the right side, or the lower part of an upright display. What it tells about moves out from under it. */
  function clear(s) {
    const now = view || wholeView(stations());
    const [W, H] = [canvas.clientWidth, canvas.clientHeight];
    if (W > H && W / 2 + (s.east - now.x) * now.scale > W - 350) view = { ...now, x: s.east - (W - 420 - W / 2) / now.scale };
    if (W <= H && H / 2 - (s.north - now.y) * now.scale > H * 0.4) view = { ...now, y: s.north - (H * 0.2) / now.scale };
  }

  const spot = () => {
    const all = [...fingers.values()];
    const middle = all.reduce(([a, b], [c, d]) => [a + c / all.length, b + d / all.length], [0, 0]);
    return { middle, apart: all.length > 1 ? Math.hypot(all[0][0] - all[1][0], all[0][1] - all[1][1]) : 0 };
  };
  canvas.addEventListener("pointerdown", (event) => {
    if (fingers.size === 0) moved = false;
    else moved = true;
    fingers.set(event.pointerId, [event.offsetX, event.offsetY]);
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!fingers.has(event.pointerId)) return;
    const before = spot();
    const [sx, sy] = fingers.get(event.pointerId);
    if (!moved && Math.hypot(event.offsetX - sx, event.offsetY - sy) < 8) return; // a finger is never quite still
    moved = true;
    fingers.set(event.pointerId, [event.offsetX, event.offsetY]);
    const now = spot();
    pan(now.middle[0] - before.middle[0], now.middle[1] - before.middle[1]);
    if (before.apart > 10 && now.apart > 10) zoom(now.apart / before.apart, ...now.middle);
  });
  const lift = (event) => {
    if (!fingers.delete(event.pointerId)) return;
    if (!moved && event.type === "pointerup") tap(event.offsetX, event.offsetY);
  };
  canvas.addEventListener("pointerup", lift);
  canvas.addEventListener("pointercancel", lift);

  function choice(label, on, action) {
    const button = el("button", on ? "on" : "", label);
    button.addEventListener("click", action);
    return button;
  }

  const way = (s) => (s.hops === "MQTT" ? "over the internet" : s.hops === 0 ? "direct" : typeof s.hops === "number" ? `${s.hops} hop${s.hops === 1 ? "" : "s"}` : "–");
  const heard = (s) => (s.ageS < 90 ? "now" : `${duration(s.ageS)} ago`);

  function card() {
    if (!chosen) return null;
    const close = key("CLOSE", () => { chosen = null; redraw(); }, "small");
    if (Array.isArray(chosen)) {
      return el("section", "over place", el("div", "head", el("h2", "", `${chosen.length} stations`), close),
        el("div", "list", chosen.map((s) => {
          const line = el("button", "row station", el("span", "", said(s.name)), el("small", "", heard(s)));
          line.addEventListener("click", () => { chosen = s; redraw(); });
          return line;
        })));
    }
    const line = (label, text) => el("div", "row", el("div", "k", label), el("div", "v", text));
    const middle = network().map.centre === "middle";
    return el("section", "over place", el("div", "head", el("h2", "", said(chosen.name)), close),
      line(middle ? "From middle" : "Distance", near(distance(chosen))), line("Direction", distance(chosen) < 0.1 ? "–" : wind(chosen)), line("Heard", heard(chosen)), line("Way", way(chosen)),
      line("Position", chosen.blurKm === null ? "–" : chosen.blurKm ? `± ${near(chosen.blurKm)}` : "as reported"));
  }

  /** The whole page. The canvas stays the same one, so that the view survives new numbers. */
  function render(list) {
    networks = list;
    fingers.clear(); // the canvas is put in again, and a finger on it is lost
    const from = network();
    if (chosen && !Array.isArray(chosen)) chosen = stations().find((s) => same(s, chosen)) || chosen;
    const change = (action) => () => { action(); redraw(); };
    const shown = from.map.stations.filter((s) => s[3] !== null && s[3] + (from.map.ageS || 0) <= hours * 3600).length;
    const facts = [`${shown} on the map`, `${from.map.total - from.map.stations.length} without a usable position`].join(", ");
    root.replaceChildren(canvas,
      el("div", "over range left", networks.length > 1 ? networks.map((n) => choice(n.label.toUpperCase(), n === from, change(() => { mesh = n.id; view = null; chosen = null; }))) : null),
      ...[chosen ? card() : el("div", "over range right", SPANS.map(([h, label]) => choice(label, h === hours, change(() => { hours = h; }))))],
      el("div", "over zoom", key("+", () => zoom(1.6)), key("−", () => zoom(1 / 1.6)), key("ALL", change(() => { view = null; chosen = null; }), "word")),
      el("div", "over facts", el("i", "fresh"), "last hour", el("i", ""), "earlier", el("i", "direct"), "direct, north is up"),
      el("div", "over facts second", from.map.centre === "middle" ? "No own position, ask your agent to set the centre" : facts));
    later();
    return [root];
  }

  return { render, busy: () => fingers.size > 0, reset: () => { view = null; chosen = null; } };
};
