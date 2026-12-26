"use strict";
/* The Chinese keys: letters (pinyin) to characters, on this computer only. The words come from chinese.txt, see scripts/make-chinese.py.
   Each line is one reading, a tab, and its words with how often they are used: "ni hao<tab>你好20725". */
function chinese(text) {
  const words = new Map(), initials = new Map();
  let total = 0;
  const put = (map, name, entry) => { const list = map.get(name); if (list) list.push(entry); else map.set(name, [entry]); };
  for (const line of text.split("\n")) {
    const [reading, list] = line.split("\t");
    if (!list) continue;
    const parts = reading.split(" ");
    for (const item of list.split(" ")) {
      const [, word, count] = /^(\D+)(\d+)$/.exec(item);
      const entry = [word, Number(count)];
      total += entry[1];
      put(words, parts.join(""), entry);
      if (parts.length > 1) put(initials, parts.map((p) => p[0]).join(""), entry);
    }
  }
  const byCount = (a, b) => b[1] - a[1];
  for (const map of [words, initials]) for (const list of map.values()) list.sort(byCount);
  const names = [...words.keys()].sort();
  const from = (start) => { let low = 0, high = names.length; while (low < high) { const mid = (low + high) >> 1; if (names[mid] < start) low = mid + 1; else high = mid; } return low; };
  /** The most used words that start with these letters. */
  function starting(letters, most) {
    const found = [];
    for (let i = from(letters); i < names.length && names[i].startsWith(letters); i++) found.push(words.get(names[i])[0]);
    return found.sort(byCount).slice(0, most);
  }
  /** [characters, how many letters they use], the best first. */
  return function suggest(letters, most = 120) {
    // best[i]: the likeliest words for the letters from i to the end, as [score, characters, number of words]. null: nothing fits.
    const n = letters.length, best = Array(n + 1).fill(null);
    if (!n) return [];
    best[n] = [0, "", 0];
    for (let i = n - 1; i >= 0; i--) {
      for (let j = i + 1; j <= Math.min(n, i + 24); j++) {
        const list = words.get(letters.slice(i, j));
        if (!list || !best[j]) continue;
        const score = Math.log(list[0][1] / total) + best[j][0];
        if (!best[i] || score > best[i][0]) best[i] = [score, list[0][0] + best[j][1], best[j][2] + 1];
      }
      // The last word may be unfinished.
      if (!best[i]) { const [end] = starting(letters.slice(i), 1); if (end && n - i < 7) best[i] = [Math.log(end[1] / total) - 3, end[0], 1]; }
    }
    const out = new Map(), add = (word, used) => { if (!out.has(word)) out.set(word, used); };
    if (best[0] && best[0][2] > 1) add(best[0][1], n);
    for (const [word] of words.get(letters) || []) add(word, n);
    for (const [word] of (initials.get(letters) || []).slice(0, 5)) add(word, n);
    for (const [word] of starting(letters, 8)) add(word, n);
    for (let j = n - 1; j > 0; j--) if (best[j]) for (const [word] of words.get(letters.slice(0, j)) || []) add(word, j);
    return [...out].slice(0, most);
  };
}
