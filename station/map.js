/* The page Map of the mesh monitor station: distance and direction of the stations around the own radio.
   The display never learns a coordinate. If there is a street map or a satellite picture, a button puts it behind the stations.
   It lies on this computer, this page loads nothing from the internet. panel.js shows the page. */
"use strict";
window.stationMap = ({ el, key, said, duration, redraw }) => {
  const SPANS = [[1, "1 h"], [24, "24 h"], [168, "7 d"]];
  const TOGETHER = 36; // pixels. Stations closer than this become one group, so that a finger can hit it
  const BESIDE = 32; // the own radio stays visible, so what is right at it moves this far to the side
  const APART = 5; // km. A station with the same name in the lists of two nodes, and not further away, is one that has moved or tells its place less exactly
  const REACH = 28; // how far beside a mark a finger may land
  const CLOSEST = 200; // pixels per km. Positions come in steps of 100 m, so more would only look exact
  const CLOSEST_STREETS = 1600; // the page is half a km wide then. Only with every street on the map. There it is the streets that somebody wants to see
  const SIGNS = 150; // pixels per km. From here on, the streets have their names
  const NAMED = 40; // with more squares than this on the picture, their names would only be in the way
  const LIMITS = [300, 500]; // stations of one mesh that the skill sends, before version 1.4.0 and since
  const WINDS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
  const canvas = el("canvas", "");
  const root = el("div", "map");
  const fingers = new Map();
  let networks = [];
  let both = null; // all meshes on one map, as if they were one
  let mesh = null; // empty shows all meshes on one map
  let hours = 24;
  let view = null; // { x, y, scale }: km east and north in the middle of the picture, pixels per km. null is the start view
  let whole = 0; // the button All: every station of the first mesh is inside, with the next tap those of the second. 0 is off
  let allKey = null;
  let chosen = null; // one station, or a list of stations at one place
  let moved = false;
  let waiting = false;
  let colours = null;
  let onPhoto = null; // the colours on a satellite picture, which is dark by day, too
  const cuts = { streets: null, "streets-own": null }; // { id, levels } as the gateway has cut it out, or the station itself for the nodes that it reads
  let satellite = null; // { id, pictures }, loaded only when somebody wants to see it
  const versions = {}; // of what is loaded
  let sent = {}; // the versions on this computer
  let layers = []; // from add-ons, like { id, label, word, shape, on, marks }. Their marks are no stations of a mesh and count nowhere
  const switched = new Map(); // which of them somebody has switched on or off
  let packed = {}; // the squares as groups, until the numbers or the scale change
  let wanted = "Map"; // the button: Map, Sat or Rings
  let sheet = null; // the ground as a finished picture, larger than the page, so that a finger can move it
  let settle = 0;

  const distance = (s) => Math.hypot(s.east, s.north);
  const own = (s) => ({ east: s.east - s.home[0], north: s.north - s.home[1] }); // from the radio that has heard it
  const near = (km) => (km < 0.1 ? "under 0.1 km" : `${km < 10 ? km.toFixed(1) : Math.round(km)} km`);
  const wind = (s) => WINDS[Math.round(((Math.atan2(s.east, s.north) * 180) / Math.PI + 360) / 45) % 8];
  const meshOf = (id) => id.split("-")[0]; // meshtastic-2 is one more node of meshtastic
  const same = (a, b) => a.layer || b.layer ? a.mesh === b.mesh && a.id === b.id : a.name === b.name && meshOf(a.mesh) === meshOf(b.mesh) && a.east === b.east && a.north === b.north;

  const network = () => networks.find((n) => n.id === mesh) || both || networks[0];
  const second = (s) => networks.length > 1 && !s.layer && meshOf(s.mesh) !== meshOf(networks[0].id); // its colour and shape

  /** The meshes that fit on one map with this one, and how far away their centres are. */
  function around(base) {
    return networks.map((n) => {
      if (n === base) return { n, east: 0, north: 0 };
      // Both know how far the same point is away: the centre of the first mesh, or the middle of the street map.
      const point = ["first", "streets", "satellite"].find((k) => base.map[k] && n.map[k] && (k === "first" || base.map[k][0] === n.map[k][0]));
      const [a, b] = point ? [base, n].map((one) => one.map[point].slice(-2)) : [];
      return point ? { n, east: a[0] - b[0], north: a[1] - b[1] } : null;
    }).filter(Boolean);
  }

  /** As many meshes as possible around the centre of one of them, or null when nobody knows how far the centres are apart. */
  function together() {
    const bases = [...networks.filter((n) => n.map.centre !== "middle"), ...networks.filter((n) => n.map.centre === "middle")];
    const best = bases.map((base) => ({ base, meshes: around(base) })).reduce((a, b) => (b.meshes.length > a.meshes.length ? b : a), { meshes: [] });
    const { base, meshes } = best;
    if (meshes.length < 2) return null;
    const lists = meshes.map(({ n, east, north }) => n.map.stations.map(([name, x, y, ageS, hops, blurKm]) => [name, x + east, y + north, ageS === null ? null : ageS + (n.map.ageS || 0), hops, blurKm, n.id, east, north]));
    const list = meshes.map(({ n }) => n);
    return { id: "", networks: list, offsets: new Map(meshes.map(({ n, east, north }) => [n.id, [east, north]])), map: { ...base.map, ageS: 0, stations: joined(lists), total: list.reduce((sum, n) => sum + n.map.total, 0),
      homes: meshes.filter(({ n }) => n.map.centre !== "middle").map(({ east, north }) => [east, north]) } };
  }

  const shownNow = () => (network() === both ? both.networks : [network()]);

  /** One mark for a station that two nodes of a mesh know: as the node tells it that has heard it last. The others stay with it, for its card. lists: the stations of each node. */
  function joined(lists) {
    const marks = [];
    for (const list of lists) {
      const before = marks.slice(); // two stations with the same name at one node are two stations
      for (const s of list) {
        const away = ([, east, north]) => Math.hypot(east - s[1], north - s[2]);
        const [twin] = before.filter((m) => m[0] === s[0] && meshOf(m[6]) === meshOf(s[6]) && away(m) <= (s[0] ? APART : 0.2)).sort((a, b) => away(a) - away(b));
        if (!twin) { marks.push([...s, [s]]); continue; }
        before.splice(before.indexOf(twin), 1);
        const all = [...twin[9], s];
        twin.splice(0, 10, ...all.reduce((last, one) => ((one[3] ?? Infinity) < (last[3] ?? Infinity) ? one : last)), all);
      }
    }
    return marks;
  }

  function stations() {
    const from = network();
    return from.map.stations.map(([name, east, north, ageS, hops, blurKm, id = from.id, homeEast = 0, homeNorth = 0, all = []]) => ({ name: name || "no name", mesh: id, by: all.length ? all.map((one) => one[6]) : [id],
      direct: hops === 0 || all.some((one) => one[4] === 0), home: [homeEast, homeNorth], east, north, ageS: ageS === null ? Infinity : ageS + (from.map.ageS || 0), hops, blurKm }))
      .filter((s) => s.ageS <= hours * 3600).sort((a, b) => b.direct - a.direct || a.ageS - b.ageS);
  }

  /** Where the add-ons stand on this map: beside the node of the first mesh that knows its place. null when that is unknown. */
  function beside() {
    const from = network();
    const first = (from === both ? both.networks : networks).find((n) => n.map.centre !== "middle");
    if (!first || from.map.centre === "middle") return null;
    if (from === first) return [0, 0];
    const [a, b] = [first, from].map((n) => (n === both ? [0, 0] : both && both.offsets.get(n.id)));
    return a && b ? [a[0] - b[0], a[1] - b[1]] : null;
  }

  const isOn = (layer) => switched.get(layer.id) ?? layer.on;

  /** The marks of the layers that are switched on: with a square, or all others. They stay out of stations(). */
  function extras(square) {
    const home = beside();
    return !home ? [] : layers.filter((l) => isOn(l) && (l.shape === "square") === square).flatMap((l) => l.marks
      .filter((m) => m.ageS === null || m.ageS <= hours * 3600)
      .map((m) => ({ ...m, mesh: l.id, layer: l, home, east: m.east + home[0], north: m.north + home[1] })));
  }

  /** The start view: four of five stations are inside, so that one far away does not make all others tiny. */
  function startView(list) {
    const others = list.length ? [] : [extras(false), extras(true)].find((marks) => marks.length) || []; // without a mesh, the nearest marks count
    const far = [...list, ...others].map(distance).sort((a, b) => a - b);
    const reach = Math.max(0.5, far[Math.max(0, Math.ceil(far.length * 0.8) - 1)] || 5);
    return { x: 0, y: 0, scale: Math.min(CLOSEST, (Math.min(canvas.clientWidth, canvas.clientHeight) / 2 - 34) / reach) };
  }

  /** The meshes that ALL goes through, one after the other. */
  const turns = shownNow;

  /** Every station of one mesh and its radio, however far, and none of them under a button. The marks of the add-ons that are switched on belong to the first one. */
  function allView(list) {
    const { id, map: { centre } } = turns()[whole - 1] || turns()[0];
    const mine = [...list.filter((s) => s.by.includes(id)), ...(whole === 1 ? [...extras(false), ...extras(true)] : [])];
    const [homeEast, homeNorth] = (network() === both && both.offsets.get(id)) || [0, 0];
    const spots = centre === "middle" && mine.length ? mine : [...mine, { east: homeEast, north: homeNorth }];
    const upright = canvas.clientHeight > canvas.clientWidth;
    const [left, right, top, bottom] = [92, 34, layers.length ? 124 : 76, upright ? 100 : 80]; // room for the buttons at the edges
    const ends = (axis) => [Math.min(...spots.map((s) => s[axis])), Math.max(...spots.map((s) => s[axis]))];
    const [[west, east], [south, north]] = [ends("east"), ends("north")];
    const room = [canvas.clientWidth - left - right, canvas.clientHeight - top - bottom];
    const scale = Math.min(CLOSEST, room[0] / Math.max(east - west, 0.5), room[1] / Math.max(north - south, 0.5));
    return { x: (west + east) / 2 + (right - left) / 2 / scale, y: (south + north) / 2 + (top - bottom) / 2 / scale, scale };
  }

  /** What is shown now. */
  const current = (list) => view || (whole ? allView(list) : startView(list));

  /** A finger or a button has chosen another part of the map. */
  function moveTo(place) {
    view = place;
    whole = 0;
    if (allKey) allKey.textContent = "All";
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

  /** Where the own radios are, as far as it is known. */
  const homes = () => network().map.homes || (network().map.centre === "middle" ? [] : [[0, 0]]);

  /** The squares lie apart: they never join a group of stations. Moving the map does not group them anew. */
  function squares(now) {
    const key = [now.scale, hours, mesh, layers.map(isOn)].join();
    if (packed.key !== key || packed.layers !== layers) packed = { key, layers, groups: groups(extras(true), now.scale) };
    return marks(null, now, packed.groups);
  }

  /** The groups with their place in the picture. */
  function marks(list, { x, y, scale }, ready = groups(list, scale)) {
    const at = (east, north) => [canvas.clientWidth / 2 + (east - x) * scale, canvas.clientHeight / 2 - (north - y) * scale];
    return ready.map((g) => {
      const off = ([east, north]) => Math.hypot(g.east - east, g.north - north) * scale;
      const [home] = homes().sort((a, b) => off(a) - off(b));
      if (!home || off(home) >= BESIDE) return { ...g, at: at(g.east, g.north) };
      const push = BESIDE / off(home);
      return { ...g, at: push === Infinity ? at(home[0], home[1] - BESIDE / scale) : at(home[0] + (g.east - home[0]) * push, home[1] + (g.north - home[1]) * push) };
    });
  }

  function ringStep(scale) {
    const raw = 75 / scale;
    const power = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw);
  }

  const streets = () => cuts[shownNow()[0].direct ? "streets-own" : "streets"];

  /** How far the street map or the picture is moved against the centre of this mesh, or null if it does not belong here. */
  const shift = (ground, kind) => {
    const [id, east, north] = network().map[kind] || [];
    return ground && ground.id === id ? [east, north] : null;
  };

  /** What the button can show for this mesh, and what it shows now. */
  const looks = () => ["Map", "Sat", "Rings"].filter((name) => name === "Rings" || (name === "Map" ? shift(streets(), "streets") : sent.satellite && network().map.satellite));
  const look = () => (looks().includes(wanted) ? wanted : looks()[0]);

  /** Loads a file from this station when there is a new one. */
  async function load(kind, unpack) {
    const now = sent[kind];
    if (now === versions[kind]) return;
    versions[kind] = now;
    sheet = null;
    if (!now) return void unpack(null);
    try {
      const response = await fetch(`/${kind}.json`, { cache: "no-store" });
      if (!response.ok) throw new Error(String(response.status));
      const found = await response.json();
      if (versions[kind] !== now) return;
      await unpack(found);
      sheet = null;
      redraw();
    } catch {
      versions[kind] = null; // again with the next numbers
    }
  }

  async function unpackSatellite(found) {
    if (!found) return void (satellite = null);
    const pictures = await Promise.all(found.pictures.map(async ([km, jpeg]) => {
      const picture = new Image();
      picture.src = `data:image/jpeg;base64,${jpeg}`;
      await picture.decode();
      return { km, picture };
    }));
    satellite = { id: found.id, pictures: pictures.sort((a, b) => b.km - a.km) }; // the near one lies on top
  }

  const unpackStreets = (kind) => (found) => {
    if (!found) return void (cuts[kind] = null);
    const { id, levels } = found;
    const line = (perKm) => (steps) => {
      const points = new Float32Array(steps.length);
      const box = [Infinity, Infinity, -Infinity, -Infinity];
      for (let i = 0; i < steps.length; i++) {
        points[i] = steps[i] / perKm + (i > 1 ? points[i - 2] : 0);
        box[i % 2] = Math.min(box[i % 2], points[i]);
        box[(i % 2) + 2] = Math.max(box[(i % 2) + 2], points[i]);
      }
      return { points, box };
    };
    /** The streets with a name, each with its line. A map that was loaded earlier has only one place for a name, so a short line stands for it. */
    const called = ({ perKm, titles, titled, signs = [] }, lines) => (titles ? ["motor", "road", "street"].flatMap((kind) => titled[kind].map((number, i) => ({ name: titles[number], ...lines[kind][i] })))
      : signs.map(([name, east, north, turn, long]) => {
        const [dx, dy] = [Math.cos, Math.sin].map((part) => part((turn * Math.PI) / 180) * Math.min(long, 0.12) * perKm / 2);
        return { name, ...line(perKm)([east * perKm - dx, north * perKm - dy, 2 * dx, 2 * dy]) };
      }));
    const clean = levels.map(({ km, names, perKm = 100, titles, titled, signs, ...kinds }) => {
      const lines = Object.fromEntries(Object.entries(kinds).map(([kind, all]) => [kind, all.map(line(perKm))]));
      return { km, names, ...lines, called: called({ perKm, titles, titled, signs }, lines) };
    });
    cuts[kind] = { id, levels: clean.sort((a, b) => a.km - b.km) };
  };

  const between = (low, value, high) => Math.min(high, Math.max(low, value));

  /** Draws the street map or the satellite picture once for the place that is shown, half a page larger than the page. */
  function lay(W, H, sharp, x, y, scale, name, key) {
    const paper = document.createElement("canvas");
    const [wide, high] = [W * 1.5, H * 1.5];
    Object.assign(paper, { width: Math.round(wide * sharp), height: Math.round(high * sharp) });
    const pen = paper.getContext("2d");
    pen.setTransform(sharp, 0, 0, sharp, 0, 0);
    pen.lineJoin = "round";
    const photo = name === "Sat" ? shift(satellite, "satellite") : null;
    if (photo) {
      pen.fillStyle = onPhoto.bg; // around the picture
      pen.fillRect(0, 0, wide, high);
      for (const { km, picture } of satellite.pictures) {
        pen.drawImage(picture, wide / 2 + (photo[0] - km - x) * scale, high / 2 - (photo[1] + km - y) * scale, 2 * km * scale, 2 * km * scale);
      }
    }
    const moved = shift(streets(), "streets");
    sheet = { paper, x, y, scale, sharp, W, H, key, names: [], called: [], moved };
    if (!moved) return;
    const [cx, cy] = [x - moved[0], y - moved[1]]; // the middle of the picture on the street map
    const [halfW, halfH] = [wide / 2 / scale, high / 2 / scale];
    // The finest level that covers the page, else the next one.
    const covers = (l) => Math.abs(cx) + W / 2 / scale <= l.km && Math.abs(cy) + H / 2 / scale <= l.km;
    const { levels } = streets();
    const level = levels.find(covers) || levels[levels.length - 1];
    const trace = (lines) => {
      pen.beginPath();
      for (const { points, box } of lines) {
        if (box[0] > cx + halfW || box[2] < cx - halfW || box[1] > cy + halfH || box[3] < cy - halfH) continue;
        for (let i = 0; i < points.length; i += 2) pen[i ? "lineTo" : "moveTo"]((points[i] - cx + halfW) * scale, (cy + halfH - points[i + 1]) * scale);
      }
    };
    if (!photo) {
      trace(level.water);
      pen.fillStyle = colours.water;
      pen.fill();
    }
    const roads = level.street ? [["street", "motorway", between(0.5, scale / 200, 2), []], ["road", "motorway", between(1.5, scale / 70, 5), []], ["motor", "motorway", between(2, scale / 50, 7), []]]
      : [["road", "road", 1, []], ["motor", "motorway", 2, []]];
    for (const [kind, colour, width, dash] of [...(photo ? [] : [["river", "water", 1.5, []], ...roads.slice(0, -1)]), roads[roads.length - 1], ["border", "border", 1, [6, 5]]]) {
      trace(level[kind]);
      pen.strokeStyle = photo ? onPhoto.muted : colours[colour];
      pen.lineWidth = photo ? 1 : width;
      pen.setLineDash(dash);
      pen.stroke();
    }
    Object.assign(sheet, { names: level.names, called: level.called });
  }

  /** Puts that picture under the stations. While fingers zoom, the finished picture is stretched. */
  function under(pen, W, H, sharp, { x, y, scale }) {
    const name = look();
    if (name === "Rings") return null;
    const key = [name, W, H, sharp, (streets() || {}).id, shift(streets(), "streets"), shift(satellite, "satellite")].join();
    const fits = sheet && sheet.key === key;
    const stretch = fits ? scale / sheet.scale : 0;
    const inside = fits && Math.abs(sheet.x - x) * scale <= (W * (1.5 * stretch - 1)) / 2 && Math.abs(sheet.y - y) * scale <= (H * (1.5 * stretch - 1)) / 2;
    if (!inside || stretch > 2) lay(W, H, sharp, x, y, scale, name, key);
    clearTimeout(settle);
    if (sheet.scale !== scale) settle = setTimeout(() => { sheet = null; later(); }, 150);
    const zoomed = scale / sheet.scale;
    const [wide, high] = [W * 1.5 * zoomed, H * 1.5 * zoomed];
    pen.drawImage(sheet.paper, W / 2 + (sheet.x - x) * scale - wide / 2, H / 2 - (sheet.y - y) * scale - high / 2, wide, high);
    return { names: sheet.names, called: sheet.called, moved: sheet.moved, photo: name === "Sat" };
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

  const AGAIN = 260; // pixels. A long street has its name again after this
  const BEND = 9; // pixels. So far a street may be beside its name, where it bends

  /** The best place for a name along its street, as near as possible to the middle of what is seen of it: { at, angle, boxes } or null. */
  function along(line, wide, W, H, free, others) {
    const ways = [0];
    for (let i = 1; i < line.length; i++) ways.push(ways[i - 1] + Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]));
    const whole = ways[ways.length - 1];
    if (wide > whole * 1.3) return null; // much longer than its street
    const point = (way) => {
      let i = 1;
      while (i < ways.length - 1 && ways[i] < way) i++;
      const part = (way - ways[i - 1]) / (ways[i] - ways[i - 1] || 1); // under 0 and over 1 it goes on straight
      return [line[i - 1][0] + (line[i][0] - line[i - 1][0]) * part, line[i - 1][1] + (line[i][1] - line[i - 1][1]) * part];
    };
    const spare = Math.max(0, whole - wide);
    const middles = Array.from({ length: Math.ceil(spare / 16) + 1 }, (_, i, all = Math.ceil(spare / 16)) => (spare ? wide / 2 + (spare * i) / all : whole / 2));
    const seen = middles.map((way) => [way, point(way)]).filter(([, [px, py]]) => px > 0 && py > 0 && px < W && py < H);
    if (!seen.length) return null;
    const centre = seen[Math.floor(seen.length / 2)][0];
    let best = null;
    for (const [way, middle] of seen.sort((a, b) => Math.abs(a[0] - centre) - Math.abs(b[0] - centre))) {
      const [[ax, ay], [bx, by]] = [point(way - wide / 2), point(way + wide / 2)];
      const long = Math.hypot(bx - ax, by - ay);
      if (long < wide * 0.85) continue;
      const beside = ([px, py]) => ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / long;
      const off = [middle, ...line.filter((_, i) => ways[i] > way - wide / 2 && ways[i] < way + wide / 2)].map(beside);
      const [low, high] = [Math.min(0, ...off), Math.max(0, ...off)];
      if (high - low > 2 * BEND || (best && high - low >= best.bend - 2)) continue;
      const [dx, dy, aside] = [(bx - ax) / long, (by - ay) / long, (low + high) / 2];
      const spot = [(ax + bx) / 2 - dy * aside, (ay + by) / 2 + dx * aside];
      if (others.some(([ox, oy]) => Math.hypot(spot[0] - ox, spot[1] - oy) < AGAIN)) continue;
      const count = Math.ceil(wide / 14); // small boxes along the name, because one around it would be far too large for a name that runs at an angle
      const boxes = Array.from({ length: count + 1 }, (_, i) => (i / count - 0.5) * wide).map((far) => [spot[0] + dx * far - 7, spot[1] + dy * far - 7, spot[0] + dx * far + 7, spot[1] + dy * far + 7]);
      if (!boxes.every(free)) continue;
      const angle = Math.atan2(dy, dx);
      best = { at: spot, angle: angle > Math.PI / 2 ? angle - Math.PI : angle <= -Math.PI / 2 ? angle + Math.PI : angle, boxes, bend: high - low };
      if (best.bend < 3) break;
    }
    return best;
  }

  function paint() {
    const W = canvas.clientWidth, H = canvas.clientHeight;
    const sharp = Math.max(1, canvas.getBoundingClientRect().width / W) * devicePixelRatio;
    if (canvas.width !== Math.round(W * sharp) || canvas.height !== Math.round(H * sharp)) Object.assign(canvas, { width: Math.round(W * sharp), height: Math.round(H * sharp) });
    if (!colours) {
      const style = getComputedStyle(document.documentElement);
      colours = Object.fromEntries(["bg", "line", "ink", "muted", "accent", "water", "road", "motorway", "border", "second", "third"].map((name) => [name, style.getPropertyValue(`--${name}`).trim()]));
      onPhoto = { ...colours, ...Object.fromEntries(["bg", "ink", "muted", "second", "third"].map((name) => [name, style.getPropertyValue(`--photo-${name}`).trim()])) };
      onPhoto.accent = onPhoto.ink;
    }
    const pen = canvas.getContext("2d");
    pen.setTransform(sharp, 0, 0, sharp, 0, 0);
    pen.clearRect(0, 0, W, H);
    const list = stations();
    const now = current(list);
    const { x, y, scale } = now;
    const at = (s) => [W / 2 + (s.east - x) * scale, H / 2 - (s.north - y) * scale];
    const circle = (cx, cy, r) => { pen.beginPath(); pen.arc(cx, cy, r, 0, 2 * Math.PI); };
    const [hx, hy] = at({ east: 0, north: 0 });

    const ground = under(pen, W, H, sharp, now);
    const photo = ground && ground.photo;
    const tone = photo ? onPhoto : colours;
    // On a satellite picture, every word gets a dark edge, because snow and towns are bright.
    const write = (text, tx, ty) => {
      if (photo) {
        const colour = pen.strokeStyle;
        Object.assign(pen, { strokeStyle: tone.bg, lineWidth: 4, lineJoin: "round" });
        pen.strokeText(text, tx, ty);
        Object.assign(pen, { strokeStyle: colour, lineWidth: 1 });
      }
      pen.fillText(text, tx, ty);
    };

    // Rings around the own radio, only the ones that cross the picture.
    const step = ringStep(scale);
    const corners = [[0, 0], [W, 0], [0, H], [W, H]].map(([cx, cy]) => Math.hypot(cx - hx, cy - hy));
    const inside = Math.hypot(hx - Math.max(0, Math.min(W, hx)), hy - Math.max(0, Math.min(H, hy)));
    pen.strokeStyle = photo ? tone.muted : tone.line;
    pen.fillStyle = tone.muted;
    pen.font = '14px Inter, "DejaVu Sans", sans-serif';
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    const taken = [];
    const free = (box) => box[0] >= 0 && box[1] >= 0 && box[2] <= W && box[3] <= H && !taken.some((t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1]);
    // The buttons lie over the picture. No label goes under them.
    for (const part of root.querySelectorAll(".over")) taken.push([part.offsetLeft, part.offsetTop, part.offsetLeft + part.offsetWidth, part.offsetTop + part.offsetHeight]);
    const visible = ({ at: [gx, gy] }) => gx > -20 && gy > -20 && gx < W + 20 && gy < H + 20;
    const seen = marks([...list, ...extras(false)], now).filter(visible);
    const below = squares(now).filter(visible);
    for (const { members, at: [gx, gy] } of [...seen, ...below]) {
      const half = members.length > 1 ? 20 : 12;
      taken.push([gx - half, gy - half, gx + half, gy + half]);
    }
    for (let i = Math.max(1, Math.floor(inside / scale / step)); i * step * scale < Math.max(...corners); i++) {
      const r = i * step * scale;
      circle(hx, hy, r);
      pen.stroke();
      const text = step < 0.1 ? `${Math.round(i * step * 1000)} m` : `${Math.round(i * step * 10) / 10} km`;
      const half = pen.measureText(text).width / 2 + 4;
      // On the ring at the top, or where it is still in the picture.
      for (const turn of [0, 0.25, -0.25, 0.5, 1, 0.75, -0.75, -0.5]) {
        const [tx, ty] = [hx + r * Math.sin(turn * Math.PI), hy - r * Math.cos(turn * Math.PI)];
        const box = [tx - half, ty - 10, tx + half, ty + 10];
        if (!free(box)) continue;
        pen.fillStyle = tone.bg;
        pen.fillRect(box[0], box[1], box[2] - box[0], 20);
        pen.fillStyle = tone.muted;
        pen.fillText(text, tx, ty);
        taken.push(box);
        break;
      }
    }

    /** A circle, a diamond for the second mesh, or the shape of a layer. */
    const CORNERS = { diamond: [[0, -1.3], [1.3, 0], [0, 1.3], [-1.3, 0]], triangle: [[0, -1.25], [1.25, 0.9], [-1.25, 0.9]], square: [[-0.9, -0.9], [0.9, -0.9], [0.9, 0.9], [-0.9, 0.9]] };
    const shape = (cx, cy, r, kind) => {
      if (!CORNERS[kind]) return circle(cx, cy, r);
      pen.beginPath();
      for (const [dx, dy] of CORNERS[kind]) pen.lineTo(cx + dx * r, cy + dy * r);
      pen.closePath();
    };

    const one = chosen && !Array.isArray(chosen) ? chosen : null;
    if (one && one.blurKm) {
      circle(...at(one), one.blurKm * scale);
      pen.fillStyle = tone.accent;
      pen.globalAlpha = 0.14;
      pen.fill();
      pen.globalAlpha = 1;
    }

    for (const { members, at: [gx, gy] } of below) { // always hollow, and under the stations
      const size = members.length > 1 ? 13 : 7;
      const picked = one && members.some((s) => same(s, one));
      shape(gx, gy, size, "square");
      if (photo) {
        Object.assign(pen, { strokeStyle: tone.bg, lineWidth: 6 });
        pen.stroke();
      }
      Object.assign(pen, { fillStyle: tone.bg, strokeStyle: picked ? tone.ink : tone.muted, lineWidth: picked ? 4 : 2 });
      pen.fill();
      pen.stroke();
      if (members.length > 1) {
        Object.assign(pen, { fillStyle: tone.muted, font: `600 ${members.length > 99 ? 11 : 14}px Inter, "DejaVu Sans", sans-serif` });
        pen.fillText(String(members.length), gx, gy + 1);
      }
    }

    for (const { members, at: [gx, gy] } of seen) {
      const fresh = members.some((s) => s.ageS <= 3600);
      const size = members.length > 1 ? 15 : 7;
      const others = members.filter(second).length;
      const single = members.length === 1 && members[0].layer;
      const diamond = others === members.length;
      const kind = single ? single.shape : diamond ? "diamond" : "";
      const colour = single ? tone.third : diamond ? tone.second : tone.accent;
      const ring = members.some((s) => s.direct) || (one && members.some((s) => same(s, one)));
      if (photo) { // a dark edge, like the words
        shape(gx, gy, size + (ring ? 4.5 : 0), kind);
        Object.assign(pen, { strokeStyle: tone.bg, lineWidth: 6 });
        pen.stroke();
      }
      shape(gx, gy, size, kind);
      pen.fillStyle = fresh ? colour : tone.bg;
      pen.fill();
      pen.lineWidth = 2;
      pen.strokeStyle = colour;
      pen.stroke();
      if (others && !diamond && !members.some((s) => s.layer)) { // stations of both meshes: the right half has the other colour
        pen.beginPath();
        pen.arc(gx, gy, size, -Math.PI / 2, Math.PI / 2);
        if (fresh) { pen.fillStyle = tone.second; pen.fill(); }
        pen.strokeStyle = tone.second;
        pen.stroke();
      }
      if (members.length > 1) {
        pen.fillStyle = fresh ? tone.bg : others && !diamond ? tone.ink : colour;
        pen.font = `600 ${members.length > 99 ? 12 : 15}px Inter, "DejaVu Sans", sans-serif`;
        pen.fillText(String(members.length), gx, gy + 1);
      }
      if (ring) {
        shape(gx, gy, size + 4.5, kind);
        pen.strokeStyle = tone.ink;
        pen.stroke();
      }
    }

    for (const [km, up] of homes().filter(([a, b], i) => !homes().slice(0, i).some(([c, d]) => Math.hypot(a - c, b - d) * scale < 14))) {
      const [hx, hy] = at({ east: km, north: up });
      pen.fillStyle = tone.ink;
      pen.strokeStyle = tone.bg;
      pen.lineWidth = 3;
      pen.beginPath();
      for (const [dx, dy] of [[0, -11], [11, 0], [7, 0], [7, 9], [-7, 9], [-7, 0], [-11, 0]]) pen.lineTo(hx + dx, hy + dy);
      pen.closePath();
      pen.stroke();
      pen.fill();
      taken.push([hx - 13, hy - 13, hx + 13, hy + 13]);
    }

    // Names where there is room. Direct stations come first, the squares last.
    pen.font = '500 15px Inter, "DejaVu Sans", sans-serif';
    pen.textAlign = "left";
    pen.direction = "ltr";
    for (const { members, at: [gx, gy] } of [...seen, ...(below.length > NAMED ? [] : below)]) {
      if (members.length > 1) continue;
      pen.fillStyle = members[0].layer && members[0].layer.shape === "square" ? tone.muted : tone.ink;
      const text = shorten(pen, members[0].name, 130);
      const wide = pen.measureText(text).width;
      const place = [gx + 16, gx - 16 - wide].find((left) => free([left - 2, gy - 9, left + wide + 2, gy + 9]));
      if (place === undefined) continue;
      write(text, place, gy);
      taken.push([place - 2, gy - 9, place + wide + 2, gy + 9]);
    }

    // Towns come last and only a few of them: they help to find the way, the stations are what counts.
    if (ground && ground.moved) {
      pen.fillStyle = photo ? tone.ink : tone.muted;
      pen.font = '13px Inter, "DejaVu Sans", sans-serif';
      pen.textAlign = "center";
      let left = 14;
      for (const [name, east, north] of ground.names) {
        if (!left) break;
        const [tx, ty] = at({ east: east + ground.moved[0], north: north + ground.moved[1] });
        if (tx < 0 || ty < 0 || tx > W || ty > H) continue;
        const half = pen.measureText(name).width / 2 + 5;
        const box = [tx - half, ty - 9, tx + half, ty + 9];
        if (!free(box)) continue;
        write(name, tx, ty);
        taken.push(box);
        left--;
      }
    }
    if (ground && ground.moved && !photo && scale >= SIGNS) {
      pen.font = '12px Inter, "DejaVu Sans", sans-serif';
      Object.assign(pen, { fillStyle: tone.ink, strokeStyle: tone.bg, lineWidth: 4, lineJoin: "round" });
      const spot = ({ points }) => Array.from({ length: points.length / 2 }, (_, i) => at({ east: points[2 * i] + ground.moved[0], north: points[2 * i + 1] + ground.moved[1] }));
      const [cx, cy] = [x - ground.moved[0], y - ground.moved[1]];
      const near = ground.called.filter(({ box }) => box[0] < cx + W / 2 / scale && box[2] > cx - W / 2 / scale && box[1] < cy + H / 2 / scale && box[3] > cy - H / 2 / scale)
        .map((street) => ({ name: street.name, wide: pen.measureText(street.name).width, line: spot(street) }));
      const written = new Map(); // where each name stands
      for (const again of [false, true]) { // first every street once, then long ones a second time
        for (const { name, wide, line } of near) {
          const others = written.get(name) || [];
          if (Boolean(others.length) !== again) continue;
          const found = along(line, wide, W, H, (box) => free(box), others);
          if (!found) continue;
          taken.push(...found.boxes);
          written.set(name, [...others, found.at]);
          pen.save();
          pen.translate(...found.at);
          pen.rotate(found.angle);
          pen.strokeText(name, 0, 0);
          pen.fillText(name, 0, 0);
          pen.restore();
        }
      }
    }
    pen.lineWidth = 1;
  }

  /** Keeps the place under the finger where it is. */
  function zoom(factor, px = canvas.clientWidth / 2, py = canvas.clientHeight / 2) {
    const old = current(stations());
    const near = look() === "Map" && streets().levels.some((level) => level.street);
    const scale = Math.min(near ? CLOSEST_STREETS : CLOSEST, Math.max(Math.min(0.15, old.scale), old.scale * factor));
    const [dx, dy] = [px - canvas.clientWidth / 2, py - canvas.clientHeight / 2];
    moveTo({ x: old.x + dx / old.scale - dx / scale, y: old.y - dy / old.scale + dy / scale, scale });
    later();
  }

  function pan(dx, dy) {
    const old = current(stations());
    moveTo({ ...old, x: old.x - dx / old.scale, y: old.y + dy / old.scale });
    later();
  }

  function tap(px, py) {
    const list = stations();
    const now = current(list);
    const { scale } = now;
    const away = (g) => Math.hypot(g.at[0] - px, g.at[1] - py);
    const nearest = (found) => found.filter((g) => away(g) <= REACH).sort((a, b) => away(a) - away(b))[0];
    const hit = nearest(marks(list, now)) || nearest(marks(extras(false), now)) || nearest(squares(now));
    chosen = null;
    if (hit) {
      const { members } = hit;
      const spread = Math.max(...members.map((s) => Math.hypot(s.east - hit.east, s.north - hit.north)));
      if (members.length === 1) chosen = members[0];
      else if (spread * CLOSEST < TOGETHER || scale >= CLOSEST) chosen = members; // no zoom can part them
      else {
        const middle = (axis) => (Math.min(...members.map((s) => s[axis])) + Math.max(...members.map((s) => s[axis]))) / 2;
        moveTo({ x: middle("east"), y: middle("north"), scale: Math.min(CLOSEST, Math.max(scale * 2, 110 / spread)) });
      }
    }
    if (chosen) clear(chosen[0] || chosen);
    redraw();
  }

  /** The card covers the right side, or the lower part of an upright display. What it tells about moves out from under it. */
  function clear(s) {
    const now = current(stations());
    const [W, H] = [canvas.clientWidth, canvas.clientHeight];
    if (W > H && W / 2 + (s.east - now.x) * now.scale > W - 350) moveTo({ ...now, x: s.east - (W - 420 - W / 2) / now.scale });
    if (W <= H && H / 2 - (s.north - now.y) * now.scale > H * 0.4) moveTo({ ...now, y: s.north - (H * 0.2) / now.scale });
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
    const close = key("Close", () => { chosen = null; redraw(); }, "small");
    if (Array.isArray(chosen)) {
      return el("section", "over place", el("div", "head", el("h2", "", `${chosen.length} ${chosen.every((s) => s.layer && s.layer.shape === "square") ? chosen[0].layer.label.toLowerCase() : "stations"}`), close),
        el("div", "list", chosen.map((s) => {
          const line = el("button", "row station", el("span", "", said(s.name)), el("small", "", s.note || heard(s)));
          line.addEventListener("click", () => { chosen = s; redraw(); });
          return line;
        })));
    }
    const line = (label, text) => el("div", "row", el("div", "k", label), el("div", "v", text));
    if (chosen.layer) {
      const far = distance(own(chosen));
      return el("section", "over place", el("div", "head", el("h2", "", said(chosen.name)), close), el("div", "list",
        chosen.lines.map(([label, text]) => line(label, said(text))), line("Distance", `${chosen.blurKm ? "about " : ""}${near(far)}${far <= Math.max(0.1, chosen.blurKm) ? "" : ` ${wind(own(chosen))}`}`),
        chosen.ageS === null ? null : line("Heard", heard(chosen)), chosen.blurKm ? line("Position", `± ${near(chosen.blurKm)}`) : null),
      chosen.keys.length ? el("div", "range taps", chosen.keys.map(({ label, tap, off, on }) => { const button = choice(label, on, tap); button.disabled = Boolean(off); return button; })) : null);
    }
    const from = networks.find((n) => n.id === chosen.mesh) || network();
    const middle = from.map.centre === "middle";
    return el("section", "over place", el("div", "head", el("h2", "", said(chosen.name)), close),
      networks.length > 1 ? line(chosen.by.length > 1 ? "Heard by" : "Mesh", networks.filter((n) => chosen.by.includes(n.id)).map((n) => n.label).join(", ")) : null,
      line(middle ? "From middle" : "Distance", near(distance(own(chosen)))), line("Direction", distance(own(chosen)) < 0.1 ? "–" : wind(own(chosen))), line("Heard", heard(chosen)), line("Way", way(chosen)),
      line("Position", chosen.blurKm === null ? "–" : chosen.blurKm ? `± ${near(chosen.blurKm)}` : "as reported"));
  }

  function reset() {
    view = chosen = null;
    whole = 0;
  }

  /** Says that no station of a mesh was heard in the chosen time, and when the last one was. Else an empty map looks like a fault. */
  function silence(from) {
    const all = (from === both ? both.networks : [from]).filter((n) => n.map.stations.length)
      .map((n) => ({ n, last: Math.min(...n.map.stations.map((s) => s[3] ?? Infinity)) + (n.map.ageS || 0) }));
    const quiet = all.filter(({ last }) => last > hours * 3600);
    if (!quiet.length) return null;
    const last = Math.min(...quiet.map((one) => one.last));
    const text = last === Infinity ? "no station with a time" : `last station ${duration(last)} ago`;
    return quiet.length < all.length ? `${quiet[0].n.label}: ${text}` : text;
  }

  /** Why the gateway knows more stations than it has sent: no position, or more than it sends for one mesh. */
  function leftOut(from) {
    const full = Math.max(...(from === both ? both.networks : [from]).map((n) => n.map.stations.length).filter((n) => LIMITS.includes(n)));
    // Two nodes of a mesh know mostly the same stations, so the one that lacks more counts for both.
    const lacks = new Map();
    for (const { id, map } of from === both ? both.networks : [from]) lacks.set(meshOf(id), Math.max(lacks.get(meshOf(id)) || 0, map.total - map.stations.length));
    return `${[...lacks.values()].reduce((sum, count) => sum + count, 0)} ${full > 0 ? `left out, ${full} at most for a mesh` : "without a usable position"}`;
  }

  /** What is missing to join the two maps: the centre of one mesh, or a skill that sends how far they are apart. */
  function apart(from) {
    if (new Set(networks.map((n) => Boolean(n.direct))).size > 1) return `Only ${from.label}. The other mesh has a map of its own`;
    const lost = networks.find((n) => n.map.centre === "middle");
    if (from.direct) return lost ? `${lost.label} has no position of its own` : `Only ${from.label}. The nodes are too far apart for one map`;
    return lost ? `${lost.label} has no centre yet, ask your agent` : `Only ${from.label}. Ask your agent to update the skill`;
  }

  /** The whole page. `more` are the layers of the add-ons, checked by panel.js. The canvas stays the same one, so that the view survives new numbers. Another mesh starts with its start view. */
  function render(list, id, now, more = []) {
    if (id !== mesh) reset();
    mesh = id;
    networks = list;
    both = together();
    sent = now;
    layers = more;
    const choices = beside() ? layers : [];
    const legend = choices.filter(isOn).map((l) => [el("i", l.shape), l.word]);
    const upright = innerHeight > innerWidth; // there the legend needs a second line
    for (const kind of Object.keys(cuts)) load(kind, unpackStreets(kind));
    if (look() === "Sat") load("satellite", unpackSatellite);
    fingers.clear(); // the canvas is put in again, and a finger on it is lost
    const from = network();
    if (chosen && !Array.isArray(chosen)) chosen = chosen.layer ? [...extras(false), ...extras(true)].find((s) => same(s, chosen)) || null : stations().find((s) => same(s, chosen)) || chosen;
    const change = (action) => () => { action(); redraw(); };
    const shown = stations().length;
    const quiet = silence(from);
    const apartFrom = from === both ? networks.filter((n) => !both.networks.includes(n)).map((n) => n.label) : [];
    const centred = whole && from === both ? turns()[whole - 1] : null;
    const facts = from.alone ? { far: "The street map belongs to another place. Settings, What to show, Map", none: "No street map yet. Settings, What to show, Map" }[from.ground] || "The station is in the middle" : (centred && silence(centred) ? [quiet] : [centred ? `${centred.label} in the centre` : null, `${shown} on the map`, whole ? null : quiet || (apartFrom.length ? `${apartFrom.join(", ")} on a map of its own` : leftOut(from))]).filter(Boolean).join(", ");
    const after = looks()[(looks().indexOf(look()) + 1) % looks().length]; // the button names what the next tap shows
    const credit = look() === "Rings" ? [] : [shift(streets(), "streets") && "© OpenStreetMap", look() === "Sat" && "ESA WorldCover, Sentinel Hub"].filter(Boolean);
    allKey = key(whole < turns().length ? "All" : "Near", change(() => { const next = whole < turns().length ? whole + 1 : 0; reset(); whole = next; }), "word"); // names what the next tap shows
    root.classList.toggle("sat", look() === "Sat");
    root.replaceChildren(...[
      canvas,
      ...[chosen ? card() : el("div", "over range right", SPANS.map(([h, label]) => choice(label, h === hours, change(() => { hours = h; }))))],
      chosen || !choices.length ? null : el("div", "over range layers", choices.map((l) => choice(l.label, isOn(l), change(() => { switched.set(l.id, !isOn(l)); })))),
      el("div", "over zoom", key("+", () => zoom(1.6)), key("−", () => zoom(1 / 1.6)), allKey,
        looks().length > 1 ? key(after, change(() => { wanted = after; }), "word") : null),
      ...(credit.length ? [el("div", "over credit", credit.join(", "))] : []),
      el("div", "over facts", from === both ? [...new Set(both.networks.map((n) => meshOf(n.id)))].map((one) => [el("i", second({ mesh: one }) ? "second" : ""), both.networks.filter((n) => meshOf(n.id) === one).map((n) => n.label).join(", ")]) : null, from.alone ? "north is up" : [el("i", "fresh"), "last hour", from === both ? null : [el("i", ""), "earlier"], el("i", "direct"), from === both || choices.some(isOn) ? "direct" : "direct, north is up"], upright ? null : legend),
      upright && legend.length ? el("div", "over facts more", legend) : null,
      el("div", "over facts below", !mesh && !both && networks.length > 1 ? apart(from)
        : from.map.centre === "middle" && !quiet ? (from.direct ? "Your node has no position. Show it under Settings, What to show, Map" : "No own position, ask your agent to set the centre") : facts),
    ].filter(Boolean));
    later();
    return [root];
  }

  /** Bright or dark has changed. */
  function recolour() {
    colours = sheet = null;
    later();
  }

  /** Where the middle of the picture is on the street map: its number, km east, km north. For the settings, to show where the node is. */
  function middle() {
    const { x, y } = current(stations());
    const moved = look() === "Map" && shift(streets(), "streets");
    return moved ? { id: streets().id, east: x - moved[0], north: y - moved[1] } : null;
  }

  return { render, busy: () => fingers.size > 0, reset, middle, recolour, asks: () => Boolean(chosen && chosen.layer) };
};
