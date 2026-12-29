/* Example data for the display: two invented meshes, for somebody without a node, or to try every page.
   It lives only in this page. panel.js shows it in the place of the real numbers and hands it every request that would
   go on the air, so nothing of it is stored and nothing is sent. No name or place here belongs to a real station. */
"use strict";
window.stationDemo = (start = Date.now()) => {
  const MINUTE = 60, HOUR = 3600, DAY = 24 * HOUR;
  const OWN = "Example node";
  const NOTHING = "Example, nothing was sent.";
  const QUICK = ["Yes", "No", "On my way", "Thank you"];
  const NUMBERS = ["day", "hour", "noise", "channel", "airtime", "battery"];
  const ANSWER_S = 3; // an invented station answers after this time

  // Name, seconds since it was heard, hops, kind, signal, battery, km to the east and to the north, how far off that can be.
  const MESHTASTIC = [
    ["Hilltop Router", 40, 0, "router", 6.5, 101, 3.2, 4.4, 0], ["Harbour", 300, 1, "client", null, 88, -6.4, -1.4, 0], ["Garden Weather", 420, 0, "sensor", 4.25, 64, 0.8, -1.9, 0],
    ["Quarry", 900, 2, "repeater", null, 97, 1.6, -6.9, 0.4], ["Red Bike", 1100, 0, "tracker", -3.5, 55, -1.7, 1.2, 0], ["Lake House", 1500, 1, "client", null, 73, 5.1, -2.6, 0],
    ["Old Mill", 1900, 3, "client", null, 42, -3, 5.5, 0], ["Sunny Side 🌞", 2300, 2, "client", null, 91], ["Lighthouse", 2900, 2, "router", null, 100, 7.7, -3.3, 0],
    ["Orchard Weather", 3300, 1, "sensor", null, 80, 4.3, 0.9, 0], ["Boat Shed", 5200, 1, "client", null, 67, -7.8, -3.6, 0], ["Bridge", 14000, 3, "client", null, 35, -9.5, 3.1, 0],
    ["Camping Site", 19000, 2, "client", null, null], ["Windmill", 26000, 3, "client", null, 78, 9.2, 6.8, 1.5], ["Far Ridge", 41000, 4, "router", null, 100, 14.6, 9.7, 0],
    ["Workshop", 52000, 1, "client", null, 101], ["Blue Van", 61000, 2, "tracker", null, 23], ["Tea House", 70000, "MQTT", "client", null, null]];
  const MESHCORE = [
    ["Summit Repeater", 120, 0, "repeater", null, null, -2.4, 6.1, 0], ["Valley Room", 1500, 1, "room", null, null, 5.8, 1.2, 0], ["Allotment", 3300, 1, "client", null, null, -0.9, -3.4, 0],
    ["Water Tower", 9800, 1, "repeater", null, null, -5.6, -5.2, 0], ["North Farm", 37000, 2, "client", null, null, 2.1, 10.4, 0], ["Forest Hut", 58000, 2, "repeater", null, null, -11.3, 7.5, 0]];
  const LISTS = { meshtastic: MESHTASTIC, meshcore: MESHCORE };

  const LONGFAST = { id: "example-longfast", mesh: "meshtastic", name: "LongFast" };
  const FAMILY = { id: "example-family", mesh: "meshtastic", name: "Family" };
  const PUBLIC = { id: "example-public", mesh: "meshcore", name: "Public" };
  // Minutes before the start, channel, name, text.
  const SAID = [[3, FAMILY, "Sam", "Dinner is ready! 🍝"], [9, LONGFAST, "Harbour", "Good reception down here today"], [21, FAMILY, "Alex", "Train is late 🚆"], [34, PUBLIC, "Allotment", "Blue sky up here ☀️"],
    [58, LONGFAST, "Old Mill", "Who hears me? I moved my antenna"], [61, LONGFAST, "Hilltop Router", "Old Mill, you are strong now"], [96, FAMILY, "Sam", "Bread is in the oven, please take it out at half past"], [190, PUBLIC, "North Farm", "Hello from the north side"]];
  // These come in while somebody looks: the first one soon, then one every few minutes, over and over.
  const NEXT = [[FAMILY, "Alex", "I am home in ten minutes"], [LONGFAST, "Lake House", "Test from the lake, 2 hops"], [PUBLIC, "Valley Room", "Welcome to the valley"], [FAMILY, "Sam", "Can you bring some milk? 🥛"], [LONGFAST, "Harbour", "Fog is coming in"]];
  const FIRST_S = 40, EVERY_S = 4 * MINUTE;

  const mine = []; // what somebody has written in this example
  let asked = null; // the last request of the page Tools
  const extra = []; // signals that came as an answer: [when, station]
  let count = 0;

  const WOBBLE = [0, 1, -1, 0, 2, 1, 0, -1, -2, 0, 1];

  const secondsNow = () => Date.now() / 1000;
  const began = start / 1000;
  const iso = (seconds) => new Date(seconds * 1000).toISOString();
  const wave = (i, middle, height) => middle + height * Math.sin(i / 3.4) + ((i * 7) % 5) - 2;
  const slug = (name) => name.toLowerCase().replace(/[^a-z]+/g, "-");
  const named = (mesh, id) => (LISTS[mesh] || []).find(([name]) => slug(name) === id);

  /** Rows like those of a real station: time, noise, stations heard, channel busy, packets, battery. */
  function history(now, noise, heard, busy) {
    const rows = (many, step) => Array.from({ length: many }, (_, i) => {
      const left = many - 1 - i;
      return [iso((Math.floor(now / step) - left) * step), noise(left, step) + WOBBLE[(i * 3) % 11], Math.max(1, Math.round(wave(i, heard * (step === DAY ? 2 : 1), heard / 3))), Math.round(10 * Math.max(0.3, busy + ((i * 3) % 5) / 2 - 1)) / 10,
        Math.max(4, Math.round(wave(i, busy * 11 + 20, busy * 3 + 5) + 4 * WOBBLE[(i * 4) % 11])) * (step === DAY ? 24 : 1), 101];
    });
    return { hours: rows(24, HOUR), days: rows(30, DAY) };
  }

  function around(list) {
    const stations = list.filter((s) => s.length > 6).map(([name, ageS, hops, , , , east, north, blur]) => [name, east, north, ageS, hops, blur]);
    return { ageS: 5, centre: "own", first: [0, 0], total: list.length, stations };
  }

  function network(id, label, now, more) {
    const list = LISTS[id].map(([name, ageS, hops, kind, snr, battery]) => ({ name, ageS, hops, kind, snr, battery }));
    const radio = list.filter((s) => s.hops !== "MQTT");
    return { id, label, ageS: 5, heard1h: radio.filter((s) => s.ageS <= HOUR).length, heard24h: radio.length, latest: radio.slice(0, 5), stations: { total: list.length, list }, map: around(LISTS[id]), battery: { usb: true }, ...more };
  }

  /** Meshtastic as a node that the station reads itself, MeshCore through OpenClaw, so that both ways can be seen. */
  function networks(now) {
    const mt = network("meshtastic", "Meshtastic", now, { direct: true, readAt: now, noiseDbm: -101, channelPercent: 11.2, ownPercent: 0.8, link: { connected: true, since: iso(began - 3 * DAY) },
      node: { name: OWN, model: "Example board", role: "Client", firmware: "2.7.0", uptimeS: 3 * DAY, memoryPercent: 41, region: "EU 868", preset: "Long fast", hopLimit: 3, powerDbm: 14 },
      packets: { received: 1840, sent: 96, damaged: 74, repeated: 61, doubled: 310, dropped: 0 }, packets1h: 143,
      kinds: { sinceS: DAY, counts: { position: 1210, telemetry: 980, name: 540, text: 86, request: 41, confirmation: 33, other: 12, hidden: 260 } }, history: history(now, () => -101, 9, 11) });
    mt.stations.weather = [{ name: "Garden Weather", ageS: 420, warmth: 18.4, humidity: 61, pressure: 1016 }, { name: "Orchard Weather", ageS: 3300, warmth: 17.1, humidity: 68, pressure: 1015 }];
    const noise = { kind: "noise", node: false, limit: -105 };
    const mc = network("meshcore", "MeshCore", now, { noiseDbm: -98, channelPercent: 1.4, botPercent: 0.2, botLimitPercent: 9, spreadingFactor: 8, link: { connected: true, since: iso(began - 26 * HOUR) },
      kinds: { sinceS: DAY, counts: { name: 96, text: 22, path: 14, request: 6, confirmation: 4 } }, history: history(now, (left, step) => (step === HOUR && left < 4 ? -98 : -112), 3, 1.5),
      warnings: { enabled: true, checks: { noise: "warning", reception: "ok" }, checkedAt: iso(now), nodes: [{ name: "Summit Repeater", silentHours: 0.1 }, { name: "Allotment", silentHours: 0.9, battery: 71, unit: "%" }],
        open: [{ ...noise, since: iso(began - 3 * HOUR), text: "Noise is higher than usual, -98 dBm" }],
        past: [{ kind: "quiet", node: true, since: iso(began - 2 * DAY), until: iso(began - 2 * DAY + 5 * HOUR), text: "Water Tower was not heard for 24 h" }] } });
    return [mt, mc];
  }

  function events() {
    const event = (id, kind, mesh, since, until, more = {}) => ({ id, kind, mesh, text: "", times: 1, end: null, open: false, since: began - since, until: began - until, names: [], ...more });
    return [event(4, "new", "meshtastic", 20 * HOUR, 5 * HOUR, { times: 3, names: ["Red Bike", "Lake House", "Orchard Weather"] }), event(3, "lost", "meshtastic", 30 * HOUR, 29.6 * HOUR, { text: "cannot reach the node" }),
      event(2, "network", null, 52 * HOUR, 51.8 * HOUR, { text: "WiFi" }), event(1, "start", null, 3 * DAY, 3 * DAY)];
  }

  function messages(now) {
    const one = (id, at, channel, name, text) => ({ id, at, mesh: channel.mesh, channel: channel.id, channelName: channel.name, name, text });
    const came = Math.floor((now - began - FIRST_S) / EVERY_S) + 1;
    const later = Array.from({ length: Math.max(0, Math.min(came, 12)) }, (_, i) => came - 1 - i).map((n) => one(`example-later-${n}`, began + FIRST_S + n * EVERY_S, ...NEXT[n % NEXT.length]));
    const before = SAID.map(([minutes, ...rest], i) => one(`example-${i}`, began - minutes * MINUTE, ...rest));
    return [...mine.filter((m) => !m.direct), ...later, ...before].filter((m) => m.at > now - DAY).sort((a, b) => b.at - a.at);
  }

  function direct() {
    const first = { id: "example-direct", mesh: "meshtastic", name: "Lake House", at: began - 14 * MINUTE, weak: false, direct: true, text: "Are you coming to the lake on Sunday?" };
    return { messages: [...mine.filter((m) => m.direct), first], send: { meshtastic: { name: OWN, limit: 200 } }, pin: false, quick: QUICK, first: true, ask: false };
  }

  /** The state of the real station with the invented meshes in it. Its clock, network, power, heat and look stay as they are. */
  function over(real) {
    const now = secondsNow();
    return { ...real, networks: networks(now), configured: { direct: ["meshtastic"], off: [], gateway: true }, messages: messages(now), channels: [FAMILY, LONGFAST, PUBLIC], events: events(), private: direct(), wakes: false, updates: {},
      reply: { pin: false, quick: QUICK, send: { meshtastic: { name: OWN, limit: 200, channels: [FAMILY.id, LONGFAST.id] } } }, tools: { on: true, pin: false },
      show: { ...real.show, first: "numbers", quiet: false, channel: "", map: true, stations: true, overview: [...NUMBERS, "message"], numbers: { meshtastic: NUMBERS, meshcore: NUMBERS } },
      mapSent: true, stationsSent: true, gpsSent: [], streets: null, satellite: null, streetsOwn: null, streetsJob: null };
  }

  function bench(station) {
    const now = secondsNow();
    const [, , hops, , snr] = named("meshtastic", station) || [];
    const heard = hops === 0 ? Array.from({ length: 27 }, (_, i) => [(26 - i) * 65 + (now % 65), snr + [0, 0.5, -0.25, -3, -4.5, -1, 1.75, 2.5, 1][i % 9]]) : [];
    const came = extra.filter(([at, of]) => of === station && at <= now).map(([at]) => [now - at, snr + 1.25]);
    const done = asked && now >= asked.at + ANSWER_S;
    return { stations: MESHTASTIC.filter(([, , way]) => way !== "MQTT").map(([name, ageS, way, kind]) => ({ id: slug(name), name, kind, hops: way, ageS })),
      samples: [...heard, ...came].sort((a, b) => b[0] - a[0]).map(([age, value]) => [Math.round(age), value, Math.round(-96 + value)]),
      asked: asked && { ...asked, state: done ? "done" : "waiting", ageS: Math.round(now - asked.at), leftS: Math.max(0, Math.ceil(asked.at + ANSWER_S - now)), ...(done ? {} : { there: [], back: [], found: [] }) } };
  }

  /** What the page would else read from the station. */
  function look(path) {
    const wanted = new URL(path, "http://station").searchParams;
    if (path.startsWith("/gps.json")) return { radios: [], nodes: [{ mesh: "meshtastic", state: "on", stored: false, ageS: Math.round(secondsNow() - began) % 900, readS: 5, lat: 51.4779, lon: -0.0015, height: 46, speed: 0, course: null, spread: 1.4, used: 11, blurKm: 0 }] };
    if (path.startsWith("/tools.json")) return wanted.get("mesh") === "meshtastic" ? bench(wanted.get("station")) : { stations: [], samples: [], asked: null };
    const people = wanted.get("mesh") === "meshtastic" ? MESHTASTIC.filter(([, , hops, kind]) => kind === "client" && hops !== "MQTT") : [];
    return { people: people.map(([name, ageS, hops], i) => ({ id: slug(name), name, hops, ageS, star: i === 1, twin: false, usable: name !== "Camping Site" })) };
  }

  /** What would else go to the station and on the air. It ends here. */
  function act(request) {
    const now = secondsNow();
    const id = `example-own-${++count}`;
    if (request.action === "reply") {
      const channel = [FAMILY, LONGFAST].find((c) => c.id === request.channel);
      const person = request.first ? (named("meshtastic", request.first) || ["Unknown"])[0] : "Lake House";
      mine.unshift({ id, mesh: "meshtastic", at: now, text: String(request.text), state: "example", ...(channel ? { channel: channel.id, channelName: channel.name, name: OWN } : { direct: true, weak: false, name: person }) });
      return { ok: true, message: NOTHING };
    }
    if (request.action === "tool") {
      const [name = "", , hops, , snr] = named("meshtastic", request.station) || [];
      const between = [["Hilltop Router", 6.25], ["Quarry", -4.5], ["Lighthouse", -7.75]].filter(([stop]) => stop !== name).slice(0, hops);
      asked = { id, at: now, tool: request.tool, station: request.station || "", name, ends: false,
        there: request.tool === "trace" ? [...between, [name, hops ? -6.5 : snr]] : [], back: request.tool === "trace" ? [...between.slice().reverse().map(([stop, value]) => [stop, value - 1.5]), [OWN, hops ? 5.75 : snr - 1]] : [],
        found: request.tool === "around" ? MESHTASTIC.filter(([, , way]) => way === 0).map(([stop, , , kind, value]) => [stop, kind, value, value - 1.5]) : [] };
      if (request.near) extra.push([now + ANSWER_S, request.station]);
      return { ok: true, message: NOTHING, id };
    }
    return { ok: true, message: "" };
  }

  return { over, look, act };
};
