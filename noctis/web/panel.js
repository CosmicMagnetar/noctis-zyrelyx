// The Noctis app. Shows a run as a 3D office or as a plain board, with a panel for tasks, agents and
// the whiteboard. The run is live (polls /api/state) or a recording (one frame per whiteboard entry).
import { LOOK, paintOf } from "./looks.js";

const $ = (id) => document.getElementById(id);
/** An element: h("p.note", "text") or h("button", { onclick }, "text", other). */
function h(tag, ...rest) {
  const [name, ...classes] = tag.split("."), node = document.createElement(name || "div");
  if (classes.length) node.className = classes.join(" ");
  if (rest[0] && Object.getPrototypeOf(rest[0]) === Object.prototype) {
    for (const [k, v] of Object.entries(rest.shift())) {
      if (k === "style") for (const [p, x] of Object.entries(v)) node.style.setProperty(p, x);
      else if (k in node) node[k] = v; else node.setAttribute(k, v);
    }
  }
  node.append(...rest.flat().filter((x) => x != null && x !== false && x !== ""));
  return node;
}
const flat = (s) => (s || "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/[*`]/g, "").replace(/\s+/g, " ").trim();
const clock = (s) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.floor(Math.max(0, s) % 60)).padStart(2, "0")}`;
const tail = (e) => h("pre", e.data.tail.split("\n").filter((l) => /\w/.test(l)).join("\n")); // without the rows of dashes
const get = async (url) => { const r = await fetch(url, { cache: "no-store" }); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status); return r.json(); };
const send = async (url, body = {}) => {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => null);
  const said = await r?.json().catch(() => ({}));
  if (!r?.ok) throw new Error(said?.error || "Noctis isn't answering.");
  return said;
};

const SAYS = {
  goal: "asked for", plan: "made a plan", assign: "assigned", claim: "started", note: "noted", message: "told", result: "handed in",
  check: "ran the check", review: "reviewed", sent_back: "sent it back", handoff: "passed it on", merge: "accepted",
  throttle: "slowed down", final: "finished", error: "stopped",
};
const TASK = { open: ["Waiting", "idle"], claimed: ["Working", "working"], sent_back: ["Sent back", "sent back"],
  done: ["Accepted", "done"], failed: ["Needs you", "failed"], skipped: ["Not started", "failed"] };
const COLUMNS = [["To do", ["open"]], ["Working", ["claimed", "sent_back"]], ["Accepted", ["done"]], ["Needs you", ["failed", "skipped"]]];
const BUSY = ["working", "handing in", "being checked", "sent back"];

const player = { data: null, at: 0, playing: false, speed: 1, timer: 0 };
const page = { state: null, entries: [], isLive: false, hosted: false, agents: [], remedy: {}, tab: "tasks", open: null, view: "", drawn: "" };
let office = null;

// --- pieces both views use ----------------------------------------------------------------
const dot = (name) => h("i.dot", { style: { "--who": paintOf(name) } });
const look = (state) => LOOK[state] || LOOK.idle;
const mark = (word, css) => h("span.mark", { style: { color: css } }, word);
const info = (name) => page.agents.find((a) => a.name === name);
const now = () => (page.isLive ? Date.now() / 1000 : page.entries.at(-1)?.at || 0);
function copyable(command) {
  const b = h("button", { type: "button", onclick: async () => {
    b.textContent = await navigator.clipboard.writeText(command).then(() => "Copied", () => "Select it");
    setTimeout(() => { b.textContent = "Copy"; }, 1600);
  } }, "Copy");
  return h("div.command", h("code", command), b);
}
function doing(d) { // what this agent is busy with, in a few words
  if (d.state === "being checked") return `Your check is running on ${d.task}`;
  if (d.state === "handing in") return `Handing in ${d.task}`;
  if (d.state === "sent back") return `${d.task} came back: it starts again with the reason`;
  if (d.state === "working") return flat(d.doing) || `Starting on ${d.title}`;
  if (d.state === "out") return page.remedy[d.why] || "It stopped, so its tasks went to another agent.";
  return d.done ? `${d.done} ${d.done === 1 ? "task" : "tasks"} accepted` : "Waiting for a task";
}

function line(e) {
  const bad = e.data?.ok === false || e.kind === "error", check = e.kind === "check";
  const to = e.kind === "message" ? ` ${e.data?.to || "everyone"}` : "";
  const color = check ? `var(--${bad ? "fail" : "done"})` : bad ? "var(--fail)" : e.kind === "sent_back" ? "var(--back)" : "";
  // the check entry above a "sent back" already shows the output
  const text = e.kind === "final" ? e.text.split("\n\n")[0] : e.kind === "sent_back" ? e.text.split("\n")[0] : e.text;
  return h("div.entry", { style: { "--who": check ? color : paintOf(e.actor === "user" ? "you" : e.actor) } },
    h("b", { style: { color } }, `${e.actor} ${SAYS[e.kind] || e.kind}${to}`),
    e.task_id && h("button.id", { type: "button", onclick: () => open({ task: e.task_id }) }, e.task_id),
    h("p", flat(text).slice(0, 420) + (e.data?.seconds >= 1 ? ` (${clock(e.data.seconds)})` : "")),
    check && bad && e.data?.tail && tail(e));
}
function taskCard(t, tag = "button.task") {
  const [word, l] = TASK[t.status] || [t.status, "idle"];
  const at = page.state.desks.find((d) => d.task === t.id && BUSY.includes(d.state));
  return h(tag, { type: "button", onclick: () => open({ task: t.id }), style: { "--who": paintOf(t.assignee) } },
    h("span.name", t.title), mark(at ? look(at.state).word : word, LOOK[at ? at.state : l].css),
    h("small", dot(t.assignee), t.assignee, t.needs?.length && t.status === "open" ? `, after ${t.needs.join(" and ")}` : ""),
    at && h("small.now", doing(at)));
}
function agentCard(d) {
  const l = look(d.state);
  return h("button.agent", { type: "button", onclick: () => open({ agent: d.name }), style: { "--who": paintOf(d.name) } },
    h("span.name", dot(d.name), d.name), mark(l.word, l.css),
    BUSY.includes(d.state) && d.title && h("small", `${d.task}: ${d.title}`), h("small.now", doing(d)));
}

// --- the panel ----------------------------------------------------------------------------
const PANELS = {
  tasks() {
    const { tasks } = page.state;
    if (!tasks.length) return [h("p.empty", page.state.goal ? "The planner is splitting the goal." : "The to-do list of a run shows up here.")];
    return [h("div.bar", { ariaHidden: "true" }, tasks.map((t) => h("i", { style: { background: t.status === "open" ? "" : LOOK[(TASK[t.status] || TASK.open)[1]].css } }))),
      ...tasks.map((t) => taskCard(t))];
  },
  agents() {
    const here = page.state.desks, others = page.agents.filter((a) => !here.some((d) => d.name === a.name));
    const ready = others.filter((a) => a.installed), missing = others.filter((a) => !a.installed);
    const row = (a, word) => h("button.agent", { type: "button", onclick: () => open({ agent: a.name }), style: { "--who": paintOf(a.name) } },
      h("span.name", dot(a.name), a.label), mark(word, "var(--muted)"), h("small", `Good at ${a.skills.slice(0, 3).join(", ")}`));
    return [...here.map(agentCard),
      ready.length > 0 && h("h3", here.length ? "Installed, not in this run" : "Ready on this computer"), ...ready.map((a) => row(a, "Ready")),
      missing.length > 0 && h("h3", page.hosted ? "Agents Noctis can run" : "Not connected"), ...missing.map((a) => row(a, "How to connect"))];
  },
  log() { const said = page.entries.filter((e) => e.kind !== "step"); return said.length ? said.map(line) : [h("p.empty", "Everything the agents and the manager tell each other shows up here.")]; },
};
function back(title) { return h("div.back", h("button", { type: "button", onclick: () => open(null) }, "Back"), h("h2", title)); }

function taskDetail(id) {
  const t = page.state.tasks.find((x) => x.id === id);
  if (!t) return [back(id), h("p.empty", "This task isn't on the board at this point of the run.")];
  const [word, l] = TASK[t.status] || [t.status, "idle"], mine = page.entries.filter((e) => e.task_id === id);
  const at = page.state.desks.find((d) => d.task === id && BUSY.includes(d.state));
  const result = mine.findLast((e) => e.kind === "result"), check = mine.findLast((e) => e.kind === "check");
  return [back(t.title),
    h("dl", h("dt", "Status"), h("dd", mark(at ? look(at.state).word : word, LOOK[at ? at.state : l].css)),
      h("dt", "Agent"), h("dd", h("button.link", { type: "button", onclick: () => open({ agent: t.assignee }) }, dot(t.assignee), t.assignee)),
      ...(t.needs?.length ? [h("dt", "Starts after"), h("dd", ...t.needs.map((n) => h("button.link", { type: "button", onclick: () => open({ task: n }) }, n)))] : []),
      ...(t.files?.length ? [h("dt", "Changed"), h("dd.files", t.files.map((f) => h("code", f)))] : [])),
    at && h("div.live", h("small", "Right now"), h("p", doing(at))),
    t.instructions && h("div", h("h3", "What it was asked"), h("p.text", t.instructions)),
    check && h("div", h("h3", "Your check"), h("p", mark(check.data?.ok ? "Passes" : "Fails", check.data?.ok ? "var(--done)" : "var(--fail)"), ` ${flat(check.text)}`), !check.data?.ok && check.data?.tail && tail(check)),
    result && h("div", h("h3", result.data?.ok === false ? "Why it stopped" : "What it handed in"), h("p.text", flat(result.text).slice(0, 1200))),
    h("h3", "History"), ...mine.filter((e) => e.kind !== "step").map(line)];
}

function agentDetail(name) {
  const d = page.state.desks.find((x) => x.name === name), a = info(name), l = d && look(d.state);
  if (name === "manager") {
    const m = page.state.manager;
    return [back("manager"), h("p.text", "Splits the goal, runs your check on every piece, sends back what fails and merges what passes."),
      m.last && h("div.live", h("small", "Last"), h("p", flat(m.last).slice(0, 300))), h("h3", "History"),
      ...page.entries.filter((e) => e.actor === "manager").slice(-40).map(line)];
  }
  const steps = page.entries.filter((e) => e.actor === name && ["step", "note"].includes(e.kind)).slice(-40).reverse();
  const connect = a && [h("ol.steps", h("li", "Install it", copyable(a.install)), h("li", a.how, copyable(a.signin)),
    h("li", "Start your goal again. Noctis finds the agent by itself.")), h("p", h("a", { href: a.docs, target: "_blank", rel: "noreferrer" }, `${a.label} documentation`))];
  const trouble = d?.state === "out";
  return [back(a?.label || name),
    d && h("div.live", { style: { "--who": paintOf(name) } }, h("small", mark(l.word, l.css), BUSY.includes(d.state) && d.since ? ` for ${clock(now() - d.since)}` : ""),
      h("p", doing(d)), BUSY.includes(d.state) && d.task && h("button.link", { type: "button", onclick: () => open({ task: d.task }) }, `${d.task}: ${d.title}`)),
    trouble && a && h("div", h("h3", "Get it working again"), h("p", a.how), copyable(a.signin)),
    d && !trouble && h("button", { type: "button", onclick: () => { $("to").value = name; $("msg").focus(); }, hidden: !page.isLive || !page.state.goal }, `Write to ${name}`),
    !d && a?.installed && h("p.text", "Installed on this computer and ready. Choose it when you start a goal."),
    !d && a && !a.installed && h("div", h("h3", page.hosted ? "Connect it on your computer" : "Connect it"), ...connect),
    d && h("h3", "What it did"), ...(d ? steps.length ? steps.map((e) => h("div.step", h("time", clock(e.at - page.entries[0].at)), h("p", flat(e.text)))) : [h("p.empty", "No steps yet.")] : [])];
}
function checkDetail() {
  const checks = page.entries.filter((e) => e.kind === "check").reverse();
  return [back("Check machine"), h("p.text", "Runs the command you gave, on every piece of work and on all of it together. Only a pass is accepted."),
    ...(checks.length ? checks.map(line) : [h("p.empty", "No check has run yet.")])];
}
function open(what) {
  page.open = what; page.drawn = "";
  if (!what && !page.tab) page.tab = "tasks";
  draw();
  $("panel").scrollTop = 0;
  if (innerWidth <= 860 && what) $("panel").scrollIntoView({ block: "start", behavior: "smooth" });
}

/** Redraw the panel and the board, but only when something in them changed. */
function draw() {
  if (!page.state) return;
  const { open: at, tab } = page, last = page.entries.at(-1)?.seq || 0;
  const busy = page.state.desks.some((d) => BUSY.includes(d.state)) && at?.agent ? Math.floor(now()) : 0; // its clock runs
  const key = JSON.stringify([at, tab, last, page.state.goal, page.state.tasks.map((t) => [t.status, t.assignee]), page.state.desks.map((d) => [d.state, d.doing]), page.agents.length, busy]);
  if (key === page.drawn) return;
  page.drawn = key;
  for (const b of $("tabs").children) b.setAttribute("aria-selected", !at && b.dataset.tab === tab);
  const p = $("panel"), low = tab === "log" && !at && p.scrollHeight - p.scrollTop - p.clientHeight < 60, keep = p.scrollTop, focus = p.contains(document.activeElement);
  p.className = at ? "detail" : tab;
  p.replaceChildren(...(at?.task ? taskDetail(at.task) : at?.agent ? agentDetail(at.agent) : at?.check ? checkDetail() : PANELS[tab]()).filter(Boolean));
  p.scrollTop = low || (tab === "log" && !at && keep === 0) ? p.scrollHeight : keep;
  if (focus) p.focus({ preventScroll: true });
  if (page.view !== "board") return;
  $("team").replaceChildren(...page.state.desks.map(agentCard));
  $("columns").replaceChildren(...COLUMNS.map(([title, kinds]) => {
    const mine = page.state.tasks.filter((t) => kinds.includes(t.status));
    return h("section", h("h2", title, h("span", mine.length || "")), ...mine.map((t) => taskCard(t)));
  }));
}

function show(state, entries, animate) {
  const fresh = animate ? entries.filter((e) => e.seq > (page.entries.at(-1)?.seq || 0)) : [];
  state.check = entries.findLast((e) => e.kind === "check");
  Object.assign(page, { state, entries });
  $("goal").textContent = state.goal; $("goal").title = state.goal;
  const done = state.tasks.filter((t) => t.status === "done").length;
  $("count").textContent = state.tasks.length ? `${done}/${state.tasks.length}` : "";
  const names = ["", ...state.desks.map((d) => d.name)];
  if ([...$("to").options].map((o) => o.value).join() !== names.join()) $("to").replaceChildren(...names.map((n) => new Option(n || "everyone", n)));
  draw();
  if (page.view === "office") office?.show(state, fresh, !animate);
}

// --- views --------------------------------------------------------------------------------
async function view(name) {
  page.view = name; page.drawn = "";
  try { localStorage.noctisView = name; } catch { /* private window */ }
  for (const b of $("views").children) b.setAttribute("aria-pressed", b.dataset.view === name);
  $("office").hidden = name !== "office"; $("board").hidden = name !== "board";
  document.body.dataset.view = name;
  if (name === "office" && !office) {
    try { // the 3D parts are fetched only by those who want them
      const { Office } = await import("./office.js");
      office ||= await Office.open($("office"), $("labels"));
      window.office = office;
      office.onNear = meet; office.onPick = open;
      office.pace = pace();
      $("loading").hidden = true;
    } catch (e) {
      console.error(e);
      $("loading").textContent = "";
      if (page.view === "office") view("board");
      return badge("The 3D office needs WebGL and a connection, so this is the board.");
    }
  }
  office?.run(page.view === "office");
  if (page.state) { draw(); if (page.view === "office") office?.show(page.state, [], true); }
}
for (const b of $("views").children) b.onclick = () => view(b.dataset.view);
for (const b of $("tabs").children) b.onclick = () => { page.tab = b.dataset.tab; open(null); };
document.addEventListener("visibilitychange", () => office?.run(!document.hidden && page.view === "office"));

function badge(text) {
  $("badge").hidden = !text; $("badge").textContent = text;
  $("transport").hidden = !text && !player.data;
  $("transport").classList.toggle("bare", !player.data);
}

// --- live ---------------------------------------------------------------------------------
async function live() {
  page.isLive = true;
  let first = true;
  for (;;) {
    if (!player.data) {
      try {
        const s = await get("/api/state");
        if (!player.data) { // a recording may have been opened meanwhile
          $("say").hidden = !s.goal || (s.app && !s.app.running);
          if (s.app) hub(s);
          show(s, s.entries, !first);
          badge(s.demo ? "Demo: scripted stand-ins, no AI model" : "");
          first = false;
        }
      } catch {
        badge("Can't reach Noctis. Is it still running?");
      }
    }
    await new Promise((r) => setTimeout(r, 700));
  }
}
$("say").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("msg").value.trim();
  if (!text) return;
  try { await send("/api/message", { to: $("to").value, text }); $("msg").value = ""; $("sayNote").textContent = "Posted. Read at the next task or try."; }
  catch (e) { $("sayNote").textContent = e.message; }
});

// --- starting work, in the app -------------------------------------------------------------
let homeOpen = false, asked = "";
function hub(s) {
  const a = s.app;
  $("stop").hidden = !a.running; $("new").hidden = a.running || homeOpen;
  if (!s.goal && !a.running && !homeOpen) home(a.problem);
  if (a.running && homeOpen) home(null);
  const key = a.waiting ? "plan" : !a.running && a.branch && !s.demo ? a.branch : "";
  if (key === asked) return;
  asked = key;
  $("ask").hidden = !key;
  if (key === "plan") plan(s); else if (key) result(s, a);
}
$("stop").onclick = () => send("/api/stop").catch((e) => badge(e.message));
$("new").onclick = () => home("");

function plan(s) {
  const moves = {}, note = h("input", { placeholder: "Anything every agent should know (optional)", autocomplete: "off" }), said = h("p.error");
  const answer = (yes) => send("/api/approve", { yes, moves, note: note.value }).then(() => { $("ask").hidden = true; }, (e) => { said.textContent = e.message; });
  $("ask").replaceChildren(h("h2", "Run this plan?"),
    ...s.tasks.map((t) => h("div.row", h("div", h("b", t.title), h("p", t.instructions)),
      h("select", { ariaLabel: `Agent for ${t.title}`, onchange: (e) => { moves[t.id] = e.target.value; } }, s.desks.map((d) => new Option(d.name, d.name, false, d.name === t.assignee))))),
    note, said, h("div.actions", h("button.main", { type: "button", onclick: () => answer(true) }, "Run plan"), h("button", { type: "button", onclick: () => answer(false) }, "Cancel")));
}
function result(s, a) {
  const said = h("p.error"), pre = h("pre", { hidden: true }), done = s.tasks.filter((t) => t.status === "done").length;
  const merge = h("button.main", { type: "button", onclick: async () => {
    try { said.textContent = (await send("/api/merge")).text; said.className = "good"; merge.hidden = true; } catch (e) { said.textContent = e.message; }
  } }, "Merge into my branch");
  $("ask").replaceChildren(h("h2", `${done} of ${s.tasks.length} tasks accepted`),
    h("p", "Your branch is unchanged. The result is on ", h("code", a.branch), "."), pre, said,
    h("div.actions", merge, h("button", { type: "button", onclick: async () => { pre.hidden = !pre.hidden; if (!pre.hidden) pre.textContent = await get("/api/diff").then((d) => d.diff || "No changes.", (e) => e.message); } }, "Show changes"),
      h("button", { type: "button", onclick: () => { $("ask").hidden = true; } }, "Close")));
}

async function home(problem) {
  homeOpen = problem !== null;
  $("home").hidden = !homeOpen;
  if (!homeOpen) return;
  $("new").hidden = true;
  await roster();
  const [project, recent] = await Promise.all([get("/api/project"), get("/api/runs")]);
  const goal = h("textarea", { rows: 3, placeholder: "Add a CSV export to the members page, with tests", ariaLabel: "Goal" });
  const folder = h("input", { value: project.folder, placeholder: "/path/to/your/project", spellcheck: false, ariaLabel: "Project folder" });
  const check = h("input", { value: project.check, placeholder: "npm test", spellcheck: false, ariaLabel: "Check command" });
  const about = h("small"), said = h("p.error", problem || "");
  const ready = page.agents.filter((a) => a.installed), chosen = new Set(ready.map((a) => a.name));
  const brain = h("select", { ariaLabel: "Planner" }, ready.map((a) => new Option(`${a.label} plans and reviews`, a.name)), new Option("Plain rules, no model", "rules"));
  const tell = (p) => { about.textContent = !p.folder ? "" : !p.exists ? "There is no such folder." : p.git ? "A git project: every task gets its own copy, your branch stays as it is."
    : "No git commit here, so agents would share this folder and could overwrite each other."; if (p.check && !check.value) check.value = p.check; };
  const ask = async () => tell(await get(`/api/project?folder=${encodeURIComponent(folder.value.trim())}`));
  folder.onchange = () => { check.value = ""; ask(); };
  tell(project);
  const start = async (demo) => {
    said.textContent = "";
    try {
      await send("/api/run", { goal: goal.value || (demo ? "Add a CSV export to the members page" : ""), folder: folder.value.trim(), check: check.value, agents: [...chosen], brain: brain.value, demo });
      asked = ""; $("ask").hidden = true; player.data = null; clearTimeout(player.timer); page.entries = []; open(null); home(null);
    } catch (e) { said.textContent = e.message; }
  };
  const chip = (a) => a.installed
    ? h("button.chip", { type: "button", ariaPressed: "true", style: { "--who": paintOf(a.name) }, onclick: (e) => { const b = e.currentTarget, on = !chosen.has(a.name); on ? chosen.add(a.name) : chosen.delete(a.name); b.setAttribute("aria-pressed", on); } }, dot(a.name), a.label)
    : h("button.chip.off", { type: "button", onclick: () => open({ agent: a.name }) }, `${a.label}: connect`);
  $("home").replaceChildren(h("div.sheet", h("h1", "What should your agents do?"), goal,
    h("label", "Project"), h("div.pick", folder, h("button", { type: "button", onclick: async () => {
      try { const p = await send("/api/folder"); if (p.folder) { folder.value = p.folder; check.value = ""; ask(); } } catch (e) { said.textContent = e.message; }
    } }, "Choose…")), about,
    h("label", "Agents"), h("div.chips", page.agents.map(chip)),
    h("div.two", h("div", h("label", "Check that must pass"), check), h("div", h("label", "Planner"), brain)), said,
    h("div.actions", h("button.main", { type: "button", onclick: () => start(false) }, "Make a plan"), h("button", { type: "button", onclick: () => start(true) }, "Try a demo without AI"),
      page.state?.goal && h("button", { type: "button", onclick: () => home(null) }, "Close")),
    recent.length > 0 && h("div.recent", h("h2", "Earlier runs"), ...recent.slice(0, 5).map((r) => h("button", { type: "button", onclick: async () => {
      home(null); begin(await get(`/api/replay?run=${encodeURIComponent(r.id)}`), r.demo ? "Replay of a demo: scripted stand-ins, no AI model" : "Replay of an earlier run");
    } }, h("span", r.goal), h("small", `${r.done} of ${r.tasks} accepted, ${new Date(r.at * 1000).toLocaleDateString()}`))))));
  if (innerWidth > 860) goal.focus();
}

// --- you, in the office ---------------------------------------------------------------------
let near = null;
const touch = matchMedia("(pointer: coarse)").matches;
$("join").onclick = () => {
  if (!office) return;
  if (office.you) office.leave(); else office.join();
  $("join").textContent = office.you ? "Leave" : "Walk in";
  $("talk").hidden = !office.you;
  meet(null);
};
function meet(name) {
  near = name;
  $("help").textContent = touch ? "Tap the floor to walk. Tap an agent to go to it." : "Walk with W A S D or the arrow keys, or click the floor. Click an agent to go to it.";
  $("help").hidden = !!name; $("chat").hidden = !name;
  if (!name) { if (document.activeElement === $("chatText")) $("chatText").blur(); return; }
  $("chatTo").textContent = name === "manager" ? "Tell every agent" : `Tell ${name}`;
  $("chatText").placeholder = touch ? "" : "Press Enter to type";
  $("chatNote").textContent = listening() ? "Read at the next task or try." : "This is a recording, so nobody receives it. In your own office they do.";
}
const listening = () => page.isLive && !player.data;
$("chat").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("chatText").value.trim();
  if (!text) return $("chatText").blur();
  if (listening()) {
    try { await send("/api/message", { to: near === "manager" ? "" : near, text }); } catch (e) { $("chatNote").textContent = e.message; return; }
    $("chatNote").textContent = "Posted on the whiteboard. Read at the next task or try.";
  }
  office.say("you", { kind: "message", text });
  $("chatText").value = ""; $("chatText").blur();
});
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if (document.activeElement !== document.body) document.activeElement.blur(); else if (page.open) open(null); }
  if (e.key === "Enter" && near && document.activeElement === document.body) { $("chatText").focus(); e.preventDefault(); }
});

// --- recordings -----------------------------------------------------------------------------
const pace = () => Math.sqrt(player.speed) * (player.speed > 1 ? 1.15 : 1);
function step(n, animate) {
  player.at = Math.max(1, Math.min(n, player.data.frames.length));
  const { entries, frames } = player.data;
  show(frames[player.at - 1], entries.slice(0, player.at), animate);
  $("seek").value = player.at;
  $("when").textContent = `${clock(entries[player.at - 1].at - entries[0].at)} of ${clock(entries.at(-1).at - entries[0].at)}`;
}
function play(on) {
  clearTimeout(player.timer);
  player.playing = on;
  const { frames, entries } = player.data;
  const over = player.at >= frames.length;
  $("play").textContent = on ? "Pause" : over ? "Again" : "Play";
  if (!on) return;
  if (over) return play(false);
  // long waits are cut to a few seconds; the clock keeps the real time
  const gap = (entries[player.at].at - entries[player.at - 1].at) * 1000, least = entries[player.at].kind === "step" ? 450 : 900;
  player.timer = setTimeout(() => { step(player.at + 1, true); play(true); }, Math.max(least, Math.min(entries[player.at].kind === "step" ? 1500 : 3200, gap)) / player.speed);
}
function begin(data, note) {
  player.data = data; page.entries = [];
  $("seek").max = data.frames.length;
  $("ask").hidden = $("say").hidden = true;
  badge(note);
  step(1, false);
  play(true);
}
$("play").onclick = () => { if (player.at >= player.data.frames.length) step(1, false); play(!player.playing); };
$("seek").oninput = (ev) => { play(false); step(+ev.target.value, false); play(false); };
$("speed").onclick = () => {
  player.speed = { 1: 2, 2: 4, 4: 1 }[player.speed];
  $("speed").textContent = `${player.speed}×`;
  if (office) office.pace = pace();
  if (player.playing) play(true);
};

async function roster() {
  const said = await get(page.hosted ? "agents.json" : "/api/agents").catch(() => null);
  if (said) { Object.assign(page, said); page.drawn = ""; draw(); }
}
async function hosted(site) {
  page.hosted = true; $("logo").href = "/"; $("runs").hidden = $("get").hidden = false;
  roster();
  const buttons = site.runs.map((run) => {
    const b = h("button", { type: "button", onclick: async () => {
      buttons.forEach((x) => { x.disabled = true; x.setAttribute("aria-pressed", x === b); });
      if (run.live) badge("Running Noctis on the server…");
      try {
        const r = await fetch(run.url, run.live ? { method: "POST" } : {});
        if (!r.ok) throw new Error(r.status);
        begin(await r.json(), run.note);
      } catch {
        badge("That run didn't load. Try again, or pick the other one.");
      }
      buttons.forEach((x) => { x.disabled = false; });
    } }, run.name);
    return b;
  });
  $("runs").replaceChildren(...buttons);
  (buttons[+new URLSearchParams(location.search).get("run") || 0] || buttons[0]).click();
}

Object.assign(window, { player, page, step, play }); // for looking around from the console
let liked;
try { liked = localStorage.noctisView; } catch { /* private window */ }
const asks = new URLSearchParams(location.search);
view(asks.get("view") || liked || (innerWidth <= 860 ? "board" : "office"));
const site = await fetch("runs.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
if (site) hosted(site);
else {
  roster();
  if (asks.has("replay")) {
    const data = await get("/api/replay");
    begin(data, data.frames[0]?.demo ? "Replay of a demo: scripted stand-ins, no AI model" : "Replay of a real run");
  } else live();
}
