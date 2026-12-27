// Noctis 3D office: a desk per harness, the manager at the front, the shared
// whiteboard on the back wall. Reads /api/state and animates each handoff.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const COLORS = {
  idle: 0x59636e, working: 0x3fb6ff, "handing in": 0x3fb6ff, waiting: 0xe3b341,
  "sent back": 0xf0883e, done: 0x3fb950, failed: 0xf85149, managing: 0xa371f7,
};
const CSS = (state) => "#" + (COLORS[state] ?? 0x59636e).toString(16).padStart(6, "0");

const host = document.getElementById("office");
const labels = document.getElementById("labels");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
host.prepend(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0e1116);
scene.fog = new THREE.Fog(0x0e1116, 28, 60);
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
camera.position.set(0, 13, 19);
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 1, -2);
controls.maxPolarAngle = Math.PI * 0.47;
controls.enableDamping = true;

scene.add(new THREE.HemisphereLight(0xbfd4ff, 0x1a1f26, 0.9));
const sun = new THREE.DirectionalLight(0xffffff, 1.1);
sun.position.set(8, 16, 10);
sun.castShadow = true;
sun.shadow.mapSize.set(1024, 1024);
Object.assign(sun.shadow.camera, { left: -20, right: 20, top: 20, bottom: -20 });
scene.add(sun);

// room
const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 30), new THREE.MeshStandardMaterial({ color: 0x1b2129 }));
floor.rotation.x = -Math.PI / 2;
floor.receiveShadow = true;
scene.add(floor);
const grid = new THREE.GridHelper(40, 40, 0x2a313c, 0x20262e);
grid.position.y = 0.01;
scene.add(grid);
const wallMat = new THREE.MeshStandardMaterial({ color: 0x161b22 });
const back = new THREE.Mesh(new THREE.BoxGeometry(40, 8, 0.3), wallMat);
back.position.set(0, 4, -10);
scene.add(back);

// whiteboard on the back wall, drawn from the task list
const wbCanvas = document.createElement("canvas");
wbCanvas.width = 1024; wbCanvas.height = 512;
const wbCtx = wbCanvas.getContext("2d");
const wbTex = new THREE.CanvasTexture(wbCanvas);
wbTex.colorSpace = THREE.SRGBColorSpace;
const wb = new THREE.Mesh(new THREE.PlaneGeometry(14, 7), new THREE.MeshBasicMaterial({ map: wbTex }));
wb.position.set(0, 4.2, -9.8);
scene.add(wb);

function drawWhiteboard(state) {
  const c = wbCtx;
  c.fillStyle = "#f4f6f8"; c.fillRect(0, 0, 1024, 512);
  c.fillStyle = "#24292f"; c.font = "bold 34px system-ui"; c.fillText("WHITEBOARD", 30, 52);
  c.font = "22px system-ui"; c.fillStyle = "#57606a";
  c.fillText((state.goal || "no goal yet").slice(0, 70), 30, 88);
  const cols = [["To do", ["open"]], ["Working", ["claimed", "sent_back"]], ["Done", ["done"]], ["Stuck", ["failed"]]];
  cols.forEach(([name, sts], i) => {
    const x = 30 + i * 248;
    c.fillStyle = "#24292f"; c.font = "bold 24px system-ui"; c.fillText(name, x, 140);
    c.strokeStyle = "#d0d7de"; c.beginPath(); c.moveTo(x, 152); c.lineTo(x + 225, 152); c.stroke();
    state.tasks.filter((t) => sts.includes(t.status)).slice(0, 5).forEach((t, j) => {
      const y = 168 + j * 64;
      c.fillStyle = t.status === "sent_back" ? "#ffe2c6" : t.status === "failed" ? "#ffd3d1" : "#fff8c5";
      c.fillRect(x, y, 225, 54);
      c.fillStyle = "#24292f"; c.font = "bold 18px system-ui"; c.fillText(`${t.id} ${t.title}`.slice(0, 22), x + 8, y + 22);
      c.font = "16px system-ui"; c.fillStyle = "#57606a"; c.fillText(t.assignee.slice(0, 24), x + 8, y + 44);
    });
  });
  wbTex.needsUpdate = true;
}

// desks
const desks = new Map(); // name -> { group, screen, body, head, light, tag, pos }
function makeDesk(name, pos, isManager = false) {
  const g = new THREE.Group();
  g.position.copy(pos);
  const wood = new THREE.MeshStandardMaterial({ color: isManager ? 0x3b2f4a : 0x2d3540 });
  const top = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.15, 1.6), wood);
  top.position.y = 1.1; top.castShadow = true; g.add(top);
  for (const [x, z] of [[-1.45, -0.65], [1.45, -0.65], [-1.45, 0.65], [1.45, 0.65]]) {
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.1, 1.1, 0.1), wood);
    leg.position.set(x, 0.55, z); g.add(leg);
  }
  const screen = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.95, 0.08),
    new THREE.MeshStandardMaterial({ color: 0x111111, emissive: COLORS.idle, emissiveIntensity: 0.6 }));
  screen.position.set(0, 1.75, -0.45); g.add(screen);
  const person = new THREE.MeshStandardMaterial({ color: isManager ? 0xa371f7 : 0xc9d1d9 });
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.35, 0.8, 4, 12), person);
  body.position.set(0, 1.1, 1.25); body.castShadow = true; g.add(body);
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.3, 20, 16), person);
  head.position.set(0, 2.05, 1.25); head.castShadow = true; g.add(head);
  const light = new THREE.Mesh(new THREE.SphereGeometry(0.16, 16, 12),
    new THREE.MeshBasicMaterial({ color: COLORS.idle }));
  light.position.set(0, 2.9, 0); g.add(light);
  scene.add(g);
  const tag = document.createElement("div");
  tag.className = "tag";
  labels.appendChild(tag);
  const d = { group: g, screen, body, head, light, tag, pos, state: "idle", phase: Math.random() * 6 };
  desks.set(name, d);
  return d;
}
const manager = makeDesk("manager", new THREE.Vector3(0, 0, 6), true);

function layout(names) {
  const n = names.length;
  names.forEach((name, i) => {
    const x = (i - (n - 1) / 2) * 5;
    if (!desks.has(name)) makeDesk(name, new THREE.Vector3(x, 0, -3));
  });
}

// handoff packets
const packets = [];
function send(from, to, color) {
  const a = desks.get(from), b = desks.get(to);
  if (!a || !b) return;
  const m = new THREE.Mesh(new THREE.OctahedronGeometry(0.22), new THREE.MeshBasicMaterial({ color }));
  scene.add(m);
  packets.push({ m, a: a.pos.clone().setY(2.4), b: b.pos.clone().setY(2.4), t: 0 });
}

function setState(d, state) {
  d.state = state;
  const c = COLORS[state] ?? COLORS.idle;
  d.screen.material.emissive.setHex(c);
  d.light.material.color.setHex(c);
}

// side panel
const $ = (id) => document.getElementById(id);
let lastSeq = 0;
let primed = false; // don't replay old handoffs when the page first opens
function updatePanel(s) {
  $("goal").textContent = s.goal || "Waiting for a run…";
  const cpu = s.cpu ?? 0;
  $("cpu").firstElementChild.style.width = Math.min(100, cpu) + "%";
  $("cpu").firstElementChild.style.background = cpu > 85 ? "var(--fail)" : cpu > 60 ? "var(--wait)" : "var(--done)";
  $("cpuText").textContent = `CPU ${s.cpu == null ? "?" : Math.round(cpu) + "%"}` + (s.throttled ? " · queuing one at a time" : "");
  $("tasks").innerHTML = "";
  for (const t of s.tasks) {
    const row = document.createElement("div");
    row.className = "task";
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = t.status;
    pill.style.color = CSS({ done: "done", failed: "failed", sent_back: "sent back", claimed: "working" }[t.status] || "idle");
    const txt = document.createElement("span");
    txt.textContent = `${t.id} ${t.title} → ${t.assignee}`;
    row.append(pill, txt);
    $("tasks").appendChild(row);
  }
  const sel = $("to");
  const names = ["", ...s.desks.map((d) => d.name)];
  if (sel.options.length !== names.length) {
    sel.innerHTML = "";
    names.forEach((n) => sel.add(new Option(n || "everyone", n)));
  }
  for (const e of s.entries) {
    if (e.seq <= lastSeq) continue;
    lastSeq = e.seq;
    const div = document.createElement("div");
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = `${e.actor} ${e.kind}${e.task_id ? " " + e.task_id : ""}: `;
    div.append(who, document.createTextNode(e.text.replace(/\s+/g, " ").slice(0, 300)));
    $("log").appendChild(div);
    $("log").scrollTop = $("log").scrollHeight;
    // animate the handoff this entry stands for
    const task = s.tasks.find((t) => t.id === e.task_id);
    if (!primed) continue;
    if (e.kind === "claim" && task) send("manager", task.assignee, COLORS.working);
    if (e.kind === "result") send(e.actor, "manager", COLORS.done);
    if (e.kind === "sent_back" && task) send("manager", task.assignee, COLORS["sent back"]);
  }
}

async function poll() {
  try {
    const s = await (await fetch("/api/state", { cache: "no-store" })).json();
    layout(s.desks.map((d) => d.name));
    for (const d of s.desks) {
      const desk = desks.get(d.name);
      setState(desk, d.state);
      desk.info = d;
    }
    setState(manager, s.manager.state === "managing" ? "managing" : s.manager.state);
    manager.info = { name: "manager", state: s.manager.state, title: "", last: s.manager.last };
    updatePanel(s);
    primed = true;
    drawWhiteboard(s);
  } catch (err) {
    $("goal").textContent = "Can't reach Noctis: " + err.message;
  }
  setTimeout(poll, 800);
}

$("say").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("msg").value.trim();
  if (!text) return;
  await fetch("/api/message", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ to: $("to").value, text }) });
  $("msg").value = "";
});

function resize() {
  const w = host.clientWidth, h = host.clientHeight;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
addEventListener("resize", resize);
resize();

const clock = new THREE.Clock();
const v = new THREE.Vector3();
function frame() {
  const dt = clock.getDelta(), t = clock.elapsedTime;
  for (const d of desks.values()) {
    const busy = d.state === "working" || d.state === "handing in" || d.state === "managing";
    d.head.position.y = 2.05 + (busy ? Math.sin(t * 6 + d.phase) * 0.06 : 0);
    d.body.rotation.z = busy ? Math.sin(t * 3 + d.phase) * 0.05 : 0;
    d.light.scale.setScalar(busy ? 1 + Math.sin(t * 5) * 0.25 : 1);
    // label above each desk
    v.copy(d.pos).setY(3.3).project(camera);
    const info = d.info || { name: "manager", state: d.state, last: "" };
    d.tag.style.left = ((v.x + 1) / 2) * host.clientWidth + "px";
    d.tag.style.top = ((1 - v.y) / 2) * host.clientHeight + "px";
    d.tag.style.display = v.z < 1 ? "block" : "none";
    d.tag.innerHTML = "";
    const b = document.createElement("b"); b.textContent = info.name;
    const st = document.createElement("div"); st.className = "st"; st.style.color = CSS(d.state);
    st.textContent = d.state + (info.task ? ` · ${info.task} ${info.title || ""}` : "");
    const last = document.createElement("div"); last.className = "last";
    last.textContent = (info.last || "").replace(/\s+/g, " ").slice(0, 80);
    d.tag.append(b, st, last);
  }
  for (let i = packets.length - 1; i >= 0; i--) {
    const p = packets[i];
    p.t += dt * 0.9;
    p.m.position.lerpVectors(p.a, p.b, Math.min(1, p.t));
    p.m.position.y += Math.sin(Math.min(1, p.t) * Math.PI) * 2;
    p.m.rotation.y += dt * 6;
    if (p.t >= 1) { scene.remove(p.m); packets.splice(i, 1); }
  }
  controls.update();
  renderer.render(scene, camera);
  requestAnimationFrame(frame);
}
frame();
