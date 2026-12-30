// How agents and their states look, shared by the 3D office and the plain view.
// each state: label, colour, desk lamp, and where the agent goes
export const LOOK = {
  idle: { word: "Free", css: "#a9b3bd", lamp: 0 },
  working: { word: "Working", css: "#ffc76b", lamp: 1, at: "desk", act: "type" },
  "handing in": { word: "Handing in", css: "#ffc76b", lamp: 0.25, at: "front" },
  "being checked": { word: "Being checked", css: "#8fc4ff", lamp: 0.25, at: "front" },
  waiting: { word: "Waiting", css: "#8fc4ff", lamp: 0.25, at: "front" },
  "sent back": { word: "Sent back", css: "#ff9b70", lamp: 0.25, at: "front" },
  done: { word: "Done", css: "#86dba2", lamp: 0, at: "brief", act: "cheer" },
  failed: { word: "Needs you", css: "#ff8080", lamp: 0.25, at: "front" },
  out: { word: "Can't continue", css: "#ff8080", lamp: 0, at: "desk", act: "off" },
  managing: { word: "Managing", css: "#d3bdff", lamp: 0.8, act: "type" },
};
const PAINT = { claude: "#e07a4f", codex: "#2fae95", gemini: "#5a8df0", aider: "#86b049", opencode: "#dba52e", manager: "#9a7fe0",
  "fake-coder": "#2fae95", "fake-writer": "#e07a4f", "fake-checker": "#5a8df0", you: "#ffc76b" };
const SPARE = ["#cf6d9d", "#4fb0c6", "#a98a5c"];
export const paintOf = (name) => PAINT[name] || SPARE[[...String(name)].reduce((n, c) => n + c.charCodeAt(0), 0) % SPARE.length];
