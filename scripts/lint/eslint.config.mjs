// The rules for all JavaScript of this repository. They look for faults: a name that does not exist, something nobody uses, a key that
// is there twice, a line that is never reached. How the code looks is not their business. To run it, see CONTRIBUTING.md.
import js from "@eslint/js";

// What the pages use of the browser. A new name belongs here only after a look: the browser also has global variables such as "name",
// "status" and "event", and with the complete list, a forgotten one of our own with such a name would not be noticed.
const BROWSER = ["AbortSignal", "Image", "MutationObserver", "Path2D", "ResizeObserver", "TextEncoder", "URL", "addEventListener", "atob", "clearInterval", "clearTimeout", "console",
  "devicePixelRatio", "document", "fetch", "getComputedStyle", "innerHeight", "innerWidth", "location", "matchMedia", "requestAnimationFrame", "setInterval", "setTimeout",
  "structuredClone", "window"];
const NODE = ["console", "fetch", "process"];
const known = (names) => Object.fromEntries(names.map((name) => [name, "readonly"]));

export default [
  { ignores: [".venv/", "click-pictures/"] },
  { linterOptions: { reportUnusedDisableDirectives: "error" } },
  js.configs.recommended,
  { rules: { "array-callback-return": "error", "no-self-compare": "error", "no-template-curly-in-string": "error", "no-unreachable-loop": "error" } },
  { files: ["**/*.js"], languageOptions: { sourceType: "script", globals: known(BROWSER) } },
  { files: ["**/*.mjs"], languageOptions: { sourceType: "module", globals: known(NODE) } },
  // panel.html loads chinese.js before panel.js, and panel.js calls its only function
  { files: ["station/chinese.js"], rules: { "no-unused-vars": ["error", { vars: "local" }] } },
  { files: ["station/panel.js"], languageOptions: { globals: known(["chinese"]) } },
];
