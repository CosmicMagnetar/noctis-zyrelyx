// The Noctis app. Shows a run in the office and the side panel, from one of two sources:
// live (polls /api/state) or a replay (runs.json lists them; one frame per whiteboard entry).
import { Office, LOOK, paintOf } from "./office.js";

const $ = (id) => document.getElementById(id);
const office = new Office($("office"), $("labels"));
const flat = (s) => (s || "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").trim(); // links to plain names
const SAYS = {
  goal: "asked for", plan: "made a plan", assign: "assigned", claim: "started", note: "noted", message: "told", result: "handed in",
  check: "ran the check", review: "reviewed", sent_back: "sent it back", handoff: "passed it on", merge: "accepted",
  throttle: "slowed down", final: "finished", error: "stopped",
};
const TASK = { open: ["Waiting", "idle"], claimed: ["Working", "working"], sent_back: ["Sent back", "sent back"],
  done: ["Accepted", "done"], failed: ["Needs you", "failed"], skipped: ["Not started", "failed"] };

const player = { data: null, at: 0, playing: false, speed: 1, timer: 0 };
let shown = 0; // how many log entries are on the page

function line(e) {
  const div = document.createElement("div");
  const who = document.createElement("b"), dot = document.createElement("i");
  dot.style.background = e.kind === "check" ? `var(--${e.data?.ok === false ? "fail" : "done"})` : paintOf(e.actor === "user" ? "you" : e.actor);
  const to = e.kind === "message" ? ` ${e.data?.to || "everyone"}` : "";
  who.textContent = `${e.actor} ${SAYS[e.kind] || e.kind}${to}${e.task_id ? ` (${e.task_id})` : ""}: `;
  const bad = e.data?.ok === false || e.kind === "error";
  who.style.color = e.kind === "check" ? `var(--${bad ? "fail" : "done"})` : bad ? "var(--fail)" : e.kind === "sent_back" ? "var(--back)" : "";
  // the check entry above a "sent back" already shows the output
  const text = e.kind === "final" ? e.text.split("\n\n")[0] : e.kind === "sent_back" ? e.text.split("\n")[0] : e.text;
  div.append(dot, who, flat(text).slice(0, 420) + (e.data?.seconds >= 1 ? ` (${Math.round(e.data.seconds)}s)` : ""));
  if (e.kind === "check" && bad && e.data?.tail) {
    const pre = document.createElement("pre");
    pre.textContent = e.data.tail;
    div.append(pre);
  }
  return div;
}

function show(state, entries, animate) {
  $("goal").textContent = state.goal || "Waiting for a run…";
  $("cpu").hidden = state.cpu == null;
  if (state.cpu != null) {
    $("cpuText").textContent = `Processor ${Math.round(state.cpu)}%` + (state.throttled ? ", so agents run one at a time" : "");
    const bar = $("cpu").querySelector("b");
    bar.style.transform = `scaleX(${Math.min(1, state.cpu / 100)})`;
    bar.style.background = state.cpu > 85 ? "var(--fail)" : state.cpu > 60 ? "var(--lamp)" : "";
  }
  const done = state.tasks.filter((t) => t.status === "done").length;
  $("count").textContent = state.tasks.length ? `${done} of ${state.tasks.length} accepted` : "";
  $("bar").replaceChildren(...state.tasks.map((t) => {
    const piece = document.createElement("i");
    piece.style.background = t.status === "open" ? "" : LOOK[(TASK[t.status] || TASK.open)[1]].css;
    return piece;
  }));
  $("tasks").replaceChildren(...state.tasks.map((t) => {
    const row = document.createElement("div"), title = document.createElement("span");
    const st = document.createElement("span"), more = document.createElement("small");
    const [word, look] = TASK[t.status] || [t.status, "idle"];
    row.className = "task"; st.className = "st"; row.style.setProperty("--who", paintOf(t.assignee));
    title.textContent = t.title; st.textContent = word; st.style.color = LOOK[look].css;
    more.textContent = [`${t.id}, ${t.assignee}`, t.needs?.length && t.status === "open" ? `after ${t.needs.join(" and ")}` : "",
      t.files?.length ? `changed ${t.files.join(", ")}` : ""].filter(Boolean).join(", ");
    row.append(title, st, more);
    return row;
  }));
  const names = ["", ...state.desks.map((d) => d.name)];
  if ($("to").options.length !== names.length) $("to").replaceChildren(...names.map((n) => new Option(n || "everyone", n)));

  const last = entries.at(-1)?.seq || 0;
  if (last < shown) { $("log").replaceChildren(); shown = 0; } // jumped back in a replay
  const fresh = entries.filter((e) => e.seq > shown);
  $("log").append(...fresh.map(line));
  if (fresh.length) $("log").scrollTop = $("log").scrollHeight;
  shown = last;
  state.check = entries.findLast((e) => e.kind === "check");
  office.show(state, animate ? fresh : [], !animate);
}

// --- live -------------------------------------------------------------------------------
async function post(to, text) {
  const r = await fetch("/api/message", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ to, text }) }).catch(() => null);
  return !!r?.ok;
}

async function live() {
  $("say").hidden = false; isLive = true;
  $("say").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const text = $("msg").value.trim();
    if (!text) return;
    if (await post($("to").value, text)) $("msg").value = "";
    else badge("Message not posted: Noctis isn't answering.");
  });
  let first = true;
  for (;;) {
    try {
      const s = await (await fetch("/api/state", { cache: "no-store" })).json();
      show(s, s.entries, !first);
      badge(s.demo ? "Demo: scripted stand-ins, no AI model" : "");
      first = false;
    } catch {
      badge("Can't reach Noctis. Is the run still open in your terminal?");
    }
    await new Promise((r) => setTimeout(r, 700));
  }
}

function badge(text) {
  $("badge").hidden = !text; $("badge").textContent = text;
  $("transport").hidden = !text && !player.data;
  $("transport").classList.toggle("bare", !player.data);
}

// --- you, in the office -------------------------------------------------------------------
let isLive = false, near = null;
const touch = matchMedia("(pointer: coarse)").matches;
$("join").onclick = () => {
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
  $("chatNote").textContent = isLive ? "Read at the next task or try." : "This is a recording, so nobody receives it. In your own office they do.";
}
office.onNear = meet;
$("chat").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("chatText").value.trim();
  if (!text) return $("chatText").blur();
  if (isLive && !(await post(near === "manager" ? "" : near, text))) return void ($("chatNote").textContent = "Not sent: Noctis isn't answering.");
  office.say("you", { kind: "message", text });
  if (isLive) $("chatNote").textContent = "Posted on the whiteboard. Read at the next task or try.";
  $("chatText").value = ""; $("chatText").blur();
});
addEventListener("keydown", (e) => {
  if (e.key === "Escape") document.activeElement?.blur();
  if (e.key === "Enter" && near && document.activeElement === document.body) { $("chatText").focus(); e.preventDefault(); }
});

// --- replay -----------------------------------------------------------------------------
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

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
  const ended = player.at >= frames.length;
  $("play").textContent = on ? "Pause" : ended ? "Again" : "Play";
  if (!on) return;
  if (ended) return play(false);
  // long waits are cut to a few seconds; the clock keeps the real time
  const gap = entries[player.at].at - entries[player.at - 1].at;
  player.timer = setTimeout(() => { step(player.at + 1, true); play(true); },
    Math.max(900, Math.min(3200, gap * 1000)) / player.speed);
}
function start(data, note) {
  player.data = data;
  $("seek").max = data.frames.length;
  badge(note);
  step(1, false);
  play(true);
}
$("play").onclick = () => { if (player.at >= player.data.frames.length) step(1, false); play(!player.playing); };
$("seek").oninput = (ev) => { play(false); step(+ev.target.value, false); play(false); };
$("speed").onclick = () => {
  player.speed = { 1: 2, 2: 4, 4: 1 }[player.speed];
  $("speed").textContent = `${player.speed}×`;
  office.pace = Math.sqrt(player.speed) * (player.speed > 1 ? 1.15 : 1);
  if (player.playing) play(true);
};

async function hosted(site) {
  $("pitch").hidden = $("runs").hidden = $("connect").hidden = false;
  const copy = $("connect").querySelector("button");
  copy.onclick = async () => {
    await navigator.clipboard.writeText(copy.previousElementSibling.textContent).then(() => { copy.textContent = "Copied"; }, () => { copy.textContent = "Select it"; });
    setTimeout(() => { copy.textContent = "Copy"; }, 1600);
  };
  if (site.source) { $("source").href = site.source; $("source").hidden = false; }
  const buttons = site.runs.map((run) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = run.name;
    b.onclick = async () => {
      buttons.forEach((x) => { x.disabled = true; x.setAttribute("aria-pressed", x === b); });
      if (run.live) badge("Running Noctis on the server…");
      try {
        const r = await fetch(run.url, run.live ? { method: "POST" } : {});
        if (!r.ok) throw new Error(r.status);
        start(await r.json(), run.note);
      } catch {
        badge("That run didn't load. Try again, or pick the other one.");
      }
      buttons.forEach((x) => { x.disabled = false; });
    };
    return b;
  });
  $("runs").replaceChildren(...buttons);
  const wanted = +new URLSearchParams(location.search).get("run") || 0;
  (buttons[wanted] || buttons[0]).click();
}

window.office = office; window.player = player; // for looking around from the console
const site = await fetch("runs.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
if (site) hosted(site);
else if (new URLSearchParams(location.search).has("replay")) {
  const data = await (await fetch("/api/replay")).json();
  start(data, data.frames[0]?.demo ? "Replay of a demo: scripted stand-ins, no AI model" : "Replay of a real run");
} else live();
