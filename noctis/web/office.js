// The office at night: a desk per coding agent, its lamp on while it works. The manager
// sits at the back under the shared whiteboard, and work travels between desks as paper.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

// how each state looks: label, colour, lamp brightness, and whether the agent is typing
export const LOOK = {
  idle: { word: "Free", css: "#9ba5b5", lamp: 0 },
  working: { word: "Working", css: "#ffc476", lamp: 1, busy: true },
  "handing in": { word: "Handing in", css: "#ffc476", lamp: 1 },
  "being checked": { word: "Being checked", css: "#9fc2ff", lamp: 0.55 },
  waiting: { word: "Waiting", css: "#9fc2ff", lamp: 0.4 },
  "sent back": { word: "Sent back", css: "#ff9466", lamp: 0.8 },
  done: { word: "Done", css: "#8fd6a4", lamp: 0.3 },
  failed: { word: "Needs you", css: "#ff7d7d", lamp: 0.2 },
  out: { word: "Can't continue", css: "#ff7d7d", lamp: 0 },
  managing: { word: "Managing", css: "#d8c8ff", lamp: 0.7, busy: true },
};
const SHIRT = { claude: 0xc9714c, codex: 0x4f9d8c, gemini: 0x5b7fd1, aider: 0x7fa650, opencode: 0xcfa53a, manager: 0x7d6bb0,
  "fake-coder": 0x4f9d8c, "fake-writer": 0xc9714c, "fake-checker": 0x5b7fd1 };
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

const mat = (color, more) => new THREE.MeshStandardMaterial({ color, roughness: 0.75, ...more });
function box(w, h, d, material, x = 0, y = 0, z = 0, r = 0.04) {
  const m = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2, h / 2, d / 2)), material);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  return m;
}
function picture(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

export class Office {
  constructor(host, labels) {
    this.host = host; this.labels = labels;
    this.desks = new Map(); this.papers = [];
    const r = this.renderer = new THREE.WebGLRenderer({ antialias: true });
    r.setPixelRatio(Math.min(devicePixelRatio, 2));
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFSoftShadowMap;
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.15;
    host.prepend(r.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x0c111b);
    this.camera = new THREE.PerspectiveCamera(36, 1, 0.1, 120);
    this.controls = new OrbitControls(this.camera, r.domElement);
    Object.assign(this.controls, { enableDamping: true, enablePan: false, maxPolarAngle: 1.45, minDistance: 9, maxDistance: 34,
      minAzimuthAngle: -0.8, maxAzimuthAngle: 0.8 });
    this.controls.target.set(0, 3.1, -2.5);
    this.room();
    this.manager = this.desk("manager", new THREE.Vector3(0, 0.9, -5.7));
    new ResizeObserver(() => this.resize()).observe(host);
    this.resize();
    this.clock = new THREE.Clock();
    r.setAnimationLoop(() => this.frame());
  }

  room() {
    const s = this.scene;
    s.add(new THREE.HemisphereLight(0x8fa8d8, 0x2c2430, 0.85));
    const moon = new THREE.DirectionalLight(0xa9c1ff, 1.5);
    moon.position.set(-9, 13, 9);
    moon.castShadow = true;
    moon.shadow.mapSize.set(2048, 2048);
    moon.shadow.bias = -0.0005;
    moon.shadow.normalBias = 0.03;
    Object.assign(moon.shadow.camera, { left: -15, right: 15, top: 13, bottom: -13, far: 45 });
    s.add(moon);

    const planks = picture(1024, 1024, (c, w, h) => {
      for (let y = 0; y < 16; y++) for (let x = -1; x < 3; x++) {
        c.fillStyle = `hsl(24 ${22 + ((x * 7 + y * 13) % 6)}% ${24 + ((x * 11 + y * 5) % 7)}%)`;
        c.fillRect(x * 420 + ((y * 170) % 420), y * 64, 417, 62);
      }
    });
    planks.wrapS = planks.wrapT = THREE.RepeatWrapping;
    planks.repeat.set(5.3, 5);
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(60, 40), new THREE.MeshStandardMaterial({ map: planks, roughness: 0.7 }));
    floor.rotation.x = -Math.PI / 2;
    floor.position.z = 11;
    floor.receiveShadow = true;
    s.add(floor);
    s.add(box(9, 0.9, 4.2, mat(0x4a3a35), 0, 0.45, -6.4, 0.08)); // the manager's platform
    const rug = new THREE.Mesh(new THREE.CircleGeometry(4.6, 64), mat(0x35506b, { roughness: 1 }));
    rug.rotation.x = -Math.PI / 2; rug.position.set(0, 0.02, 2.2); rug.scale.x = 1.7; rug.receiveShadow = true;
    s.add(rug);

    const wall = mat(0x34435c, { roughness: 1 });
    s.add(box(60, 16, 0.3, wall, 0, 8, -8.6, 0.01));
    s.add(box(60, 0.35, 0.12, mat(0x232d40), 0, 0.18, -8.38, 0.01));

    const city = picture(512, 640, (c, w, h) => {
      const g = c.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, "#0d1836"); g.addColorStop(0.65, "#34487f"); g.addColorStop(1, "#8b6f8f");
      c.fillStyle = g; c.fillRect(0, 0, w, h);
      let n = 7; const rnd = () => (n = (n * 16807) % 2147483647) / 2147483647;
      c.fillStyle = "#fff";
      for (let i = 0; i < 70; i++) { c.globalAlpha = 0.3 + rnd() * 0.7; c.fillRect(rnd() * w, rnd() * h * 0.5, 2, 2); }
      c.globalAlpha = 1;
      for (let x = 0; x < w;) {
        const bw = 40 + rnd() * 50, bh = 110 + rnd() * 190;
        c.fillStyle = "#141c33"; c.fillRect(x, h - bh, bw, bh);
        c.fillStyle = "#ffcf8a";
        for (let wy = h - bh + 12; wy < h - 10; wy += 18) for (let wx = x + 8; wx < x + bw - 10; wx += 14)
          if (rnd() > 0.66) c.fillRect(wx, wy, 6, 8);
        x += bw + 4;
      }
    });
    for (const x of [-10.4, 10.4]) {
      const pane = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 5.4), new THREE.MeshBasicMaterial({ map: city, toneMapped: false }));
      pane.position.set(x, 4.7, -8.4);
      s.add(pane);
      const frame = mat(0xd9d0c0);
      for (const dx of [-2.25, 0, 2.25]) s.add(box(0.12, 5.6, 0.16, frame, x + dx, 4.7, -8.35));
      for (const dy of [-2.75, 0.6, 2.75]) s.add(box(4.6, 0.12, 0.16, frame, x, 4.7 + dy, -8.35));
      s.add(box(5, 0.14, 0.6, frame, x, 1.9, -8.15));
    }
    const moonDisc = new THREE.Mesh(new THREE.CircleGeometry(0.42, 40), new THREE.MeshBasicMaterial({ color: 0xfff3d6, toneMapped: false }));
    moonDisc.position.set(-11.3, 6.3, -8.38);
    s.add(moonDisc);

    for (const [x, z, k] of [[-7.6, -7.2, 1], [7.6, -7.2, 1.15]]) { // plants
      const p = new THREE.Group();
      const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.32, 0.7, 24), mat(0xc9714c));
      pot.position.y = 0.35; pot.castShadow = true; p.add(pot);
      for (let i = 0; i < 9; i++) {
        const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.5, 12, 8), mat(i % 2 ? 0x4f7d57 : 0x3f6a4d));
        const a = i * 2.4;
        leaf.scale.set(0.3, 1.25, 0.12);
        leaf.position.set(Math.cos(a) * 0.32, 1.25 + (i % 3) * 0.2, Math.sin(a) * 0.32);
        leaf.rotation.set(Math.sin(a) * 0.6, -a, -Math.cos(a) * 0.6);
        leaf.castShadow = true;
        p.add(leaf);
      }
      p.position.set(x, 0, z); p.scale.setScalar(k);
      s.add(p);
    }

    this.boardCanvas = document.createElement("canvas");
    this.boardCanvas.width = 1536; this.boardCanvas.height = 640;
    this.boardTexture = new THREE.CanvasTexture(this.boardCanvas);
    this.boardTexture.colorSpace = THREE.SRGBColorSpace;
    this.boardTexture.anisotropy = 8;
    const board = new THREE.Mesh(new THREE.PlaneGeometry(11.5, 4.79), new THREE.MeshBasicMaterial({ map: this.boardTexture, toneMapped: false }));
    board.position.set(0, 7.1, -8.3);
    s.add(board, box(11.8, 5.1, 0.12, mat(0xd9d0c0), 0, 7.1, -8.4, 0.05));
    this.drawBoard({ goal: "", tasks: [] });
  }

  drawBoard(state) {
    const key = JSON.stringify([state.goal, state.tasks.map((t) => [t.id, t.status, t.assignee, t.title])]);
    if (key === this.boardKey) return;
    this.boardKey = key;
    const c = this.boardCanvas.getContext("2d"), font = (w, px) => { c.font = `${w} ${px}px "Avenir Next", "Segoe UI", system-ui, sans-serif`; };
    const fit = (text, width) => { let t = text; while (t && c.measureText(t).width > width) t = t.slice(0, -1); return t === text ? t : t.trimEnd() + "…"; };
    c.fillStyle = "#eeece4"; c.fillRect(0, 0, 1536, 640);
    c.fillStyle = "#28324a"; font(600, 46); c.fillText(fit(state.goal || "Waiting for a goal", 1430), 52, 82);
    const cols = [["To do", ["open"]], ["Working", ["claimed", "sent_back"]], ["Accepted", ["done"]], ["Needs you", ["failed", "skipped"]]];
    cols.forEach(([name, kinds], i) => {
      const x = 52 + i * 364, mine = state.tasks.filter((t) => kinds.includes(t.status));
      c.fillStyle = "#66708a"; font(600, 32); c.fillText(name, x, 152);
      const step = Math.min(128, 440 / Math.max(1, mine.length));
      mine.forEach((t, j) => {
        const y = 180 + j * step;
        c.fillStyle = { sent_back: "#ffc3a3", failed: "#ffb9b5", skipped: "#dcdde2", done: "#bfe5c9", claimed: "#ffe09a" }[t.status] || "#dcdde2";
        c.fillRect(x, y, 336, 112);
        c.fillStyle = "#28324a"; font(600, 28); c.fillText(fit(t.title, 306), x + 15, y + 46);
        font(500, 26); c.fillText(fit(t.assignee, 306), x + 15, y + 86);
      });
    });
    this.boardTexture.needsUpdate = true;
  }

  desk(name, pos) {
    const g = new THREE.Group(), wood = mat(0xa87a55), dark = mat(0x2b3040);
    g.position.copy(pos);
    g.add(box(3, 0.12, 1.4, wood, 0, 1.18, 0), box(0.12, 1.12, 1.2, dark, -1.35, 0.56, 0), box(0.12, 1.12, 1.2, dark, 1.35, 0.56, 0),
      box(2.6, 0.6, 0.06, dark, 0, 0.8, 0.45));
    // laptop, its back to us, glowing on the agent
    const glow = new THREE.MeshStandardMaterial({ color: 0x3a4256, emissive: 0xffffff, emissiveIntensity: 0, roughness: 0.4 });
    const lid = box(0.95, 0.62, 0.05, mat(0xb9bfcb, { metalness: 0.4, roughness: 0.4 }), 0, 1.57, 0.26);
    lid.rotation.x = 0.18;
    const mark = new THREE.Mesh(new THREE.CircleGeometry(0.09, 24), glow);
    mark.position.z = 0.03; lid.add(mark);
    g.add(lid, box(0.95, 0.04, 0.6, mat(0xb9bfcb, { metalness: 0.4 }), 0, 1.26, -0.06));
    // lamp
    const shade = new THREE.MeshStandardMaterial({ color: 0xf0d9ae, emissive: 0xffb04a, emissiveIntensity: 0, side: THREE.DoubleSide });
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.3, 0.36, 28, 1, true), shade);
    cone.position.set(1.08, 2.12, -0.1);
    g.add(box(0.4, 0.05, 0.4, dark, 1.08, 1.26, -0.1), box(0.05, 0.8, 0.05, dark, 1.08, 1.65, -0.1), cone);
    const lamp = new THREE.PointLight(0xffb765, 0, 7, 1.7);
    lamp.position.set(0.85, 2.15, 0.35);
    g.add(lamp);
    // the agent: a small round robot in a coloured jumper
    const who = new THREE.Group(), shirt = mat(SHIRT[name] ?? 0x8a93a6), face = mat(0xf0e6d6, { roughness: 0.55 });
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.42, 0.5, 8, 24), shirt);
    body.position.y = 1.3; body.castShadow = true;
    const head = new THREE.Group();
    head.position.y = 2.24;
    head.add(box(0.92, 0.74, 0.7, face, 0, 0, 0, 0.26), box(0.7, 0.4, 0.06, mat(0x1d2434, { roughness: 0.25 }), 0, 0, 0.35, 0.03));
    const eyeMat = new THREE.MeshBasicMaterial({ color: 0xfff1d0, toneMapped: false });
    const eyes = [-0.15, 0.15].map((x) => {
      const e = new THREE.Mesh(new THREE.CapsuleGeometry(0.045, 0.07, 4, 12), eyeMat);
      e.position.set(x, 0, 0.39); head.add(e); return e;
    });
    const arms = [-1, 1].map((side) => {
      const a = new THREE.Mesh(new THREE.CapsuleGeometry(0.11, 0.5, 4, 12), shirt);
      a.position.set(side * 0.45, 1.36, 0.36); a.rotation.set(-1.25, 0, side * -0.25); a.castShadow = true;
      return a;
    });
    who.add(body, head, ...arms);
    who.position.z = -0.95;
    g.add(who);
    this.scene.add(g);

    const tag = document.createElement("div"), word = document.createElement("span"), say = document.createElement("p");
    tag.className = "tag"; say.hidden = true;
    tag.append(say, name, word);
    this.labels.append(tag);
    const d = { name, g, who, head, eyes, eyeMat, arms, lamp, shade, glow, tag, word, say, sayUntil: 0, state: "", level: 0, phase: this.desks.size * 1.7 };
    this.desks.set(name, d);
    this.set(d, "idle");
    return d;
  }

  set(d, state) {
    if (d.state === state) return;
    d.state = state;
    d.look = LOOK[state] || LOOK.idle;
    d.word.textContent = d.look.word;
    d.word.style.color = d.look.css;
    d.glow.emissive.set(d.look.css);
    d.eyeMat.color.set(state === "idle" || state === "out" ? 0x67718a : d.look.css);
  }

  seat(names) {
    const key = names.join();
    if (key === this.seated) return;
    this.seated = key;
    for (const [n, d] of this.desks) if (n !== "manager" && !names.includes(n)) {
      this.scene.remove(d.g); d.tag.remove(); this.desks.delete(n);
    }
    const gap = Math.min(5, 15 / Math.max(1, names.length));
    names.forEach((n, i) => {
      const off = i - (names.length - 1) / 2, d = this.desks.get(n) || this.desk(n, new THREE.Vector3());
      d.g.position.set(off * gap, 0, 2.6 - Math.abs(off) * 0.55);
      d.g.rotation.y = -off * 0.13;
    });
    this.wide = Math.max(1, names.length) * gap;
    this.resize();
  }

  show(state, fresh) {
    this.seat(state.desks.map((d) => d.name));
    for (const s of state.desks) this.set(this.desks.get(s.name), s.state);
    this.set(this.manager, state.manager.state);
    this.drawBoard(state);
    for (const e of fresh.slice(-4)) {
      const owner = state.tasks.find((t) => t.id === e.task_id)?.assignee;
      if (e.kind === "claim") this.paper("manager", e.actor, 0xffe09a);
      if (e.kind === "result") this.paper(e.actor, "manager", e.data?.ok === false ? 0xffb9b5 : 0xf4efe4);
      if (e.kind === "sent_back" && owner) this.paper("manager", owner, 0xffc3a3);
      if (e.kind === "handoff") this.paper(e.data.old, e.data.new, 0xffc3a3);
      if (!["claim", "goal", "assign", "message"].includes(e.kind)) this.say(e.actor, e);
    }
  }

  say(name, e) {
    const d = this.desks.get(name);
    if (!d || this.host.clientWidth < 600) return; // no room for speech on a phone; the log has it
    const text = (e.kind === "result" && e.data?.ok === false ? "I can't do this right now" : e.text.split("\n")[0])
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").replace(/[*`]/g, "");
    d.say.textContent = text.length > 90 ? text.slice(0, 87) + "…" : text;
    d.say.hidden = false;
    d.sayUntil = performance.now() + 4500;
  }

  paper(from, to, color) {
    const a = this.desks.get(from), b = this.desks.get(to);
    if (!a || !b || calm) return;
    const m = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.02, 0.66), mat(color, { emissive: color, emissiveIntensity: 0.35 }));
    m.castShadow = true;
    this.scene.add(m);
    this.papers.push({ m, a: a.g.position.clone().setY(1.7), b: b.g.position.clone().setY(1.7), t: 0 });
  }

  resize() {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    // stand back far enough to fit the board and every desk
    const span = Math.max(13, (this.wide || 0) + 1.5), fov = THREE.MathUtils.degToRad(this.camera.fov / 2);
    const back = Math.max(14.5, span / 2 / (Math.tan(fov) * this.camera.aspect) + 1.5);
    this.controls.maxDistance = Math.max(34, back + 8);
    const t = this.controls.target;
    this.camera.position.set(t.x, t.y + back * 0.36, t.z + back);
    this.camera.updateProjectionMatrix();
  }

  frame() {
    const dt = Math.min(0.05, this.clock.getDelta()), t = this.clock.elapsedTime, now = performance.now(), v = new THREE.Vector3();
    for (const d of this.desks.values()) {
      const busy = d.look.busy && !calm, p = t + d.phase;
      d.level += (d.look.lamp - d.level) * Math.min(1, dt * 5);
      d.lamp.intensity = d.level * 26;
      d.shade.emissiveIntensity = d.level * 1.5;
      d.glow.emissiveIntensity = 0.2 + d.level;
      d.head.rotation.x += ((d.state === "out" ? 0.45 : busy ? 0.16 + Math.sin(p * 2) * 0.04 : 0) - d.head.rotation.x) * Math.min(1, dt * 6);
      d.head.rotation.y = busy ? Math.sin(p * 0.9) * 0.14 : 0;
      d.arms.forEach((a, i) => { a.position.y = 1.36 + (busy ? Math.max(0, Math.sin(p * 13 + i * Math.PI)) * 0.07 : 0); });
      const blink = d.state === "out" ? 0.15 : !calm && (p % 4.3) < 0.13 ? 0.1 : 1;
      d.eyes.forEach((e) => { e.scale.y = blink; });
      d.g.getWorldPosition(v);
      v.y += 2.75; v.z -= 0.95;
      v.project(this.camera);
      d.tag.style.transform = `translate(${((v.x + 1) / 2) * this.host.clientWidth}px, ${((1 - v.y) / 2) * this.host.clientHeight}px) translate(-50%, -100%)`;
      if (!d.say.hidden && now > d.sayUntil) d.say.hidden = true;
    }
    this.papers = this.papers.filter((p) => {
      p.t = Math.min(1, p.t + dt * 0.85);
      const k = p.t * p.t * (3 - 2 * p.t);
      p.m.position.lerpVectors(p.a, p.b, k);
      p.m.position.y += Math.sin(k * Math.PI) * 1.6;
      p.m.rotation.set(Math.sin(k * 6) * 0.3, k * Math.PI * 2, 0);
      if (p.t < 1) return true;
      this.scene.remove(p.m); p.m.geometry.dispose(); p.m.material.dispose();
      return false;
    });
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }
}
