// The office at night. Each coding agent is a robot with a desk. It works there, carries what it made
// to the manager, waits while the check runs, and takes it back or has a rest. You can walk in too.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { Robot, Floor, mat, turn } from "./robot.js";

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
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const FONT = '"Avenir Next", "Segoe UI", system-ui, sans-serif';

function box(w, h, d, material, x = 0, y = 0, z = 0, r = 0.04) {
  const m = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2, h / 2, d / 2)), material);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  return m;
}
function round(rt, rb, h, material, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, 32), material);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  return m;
}
function canvas(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw?.(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}
const glowing = (map) => new THREE.MeshBasicMaterial({ map, toneMapped: false });

export class Office {
  constructor(host, labels) {
    this.host = host; this.labels = labels;
    this.people = new Map(); this.keys = new Set(); this.pace = 1;
    this.onNear = () => {};
    const r = this.renderer = new THREE.WebGLRenderer({ antialias: true });
    r.setPixelRatio(Math.min(devicePixelRatio, 2));
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFSoftShadowMap;
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.12;
    host.prepend(r.domElement);
    const s = this.scene = new THREE.Scene();
    s.background = canvas(8, 512, (c, w, h) => {
      const g = c.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, "#16202e"); g.addColorStop(1, "#263240");
      c.fillStyle = g; c.fillRect(0, 0, w, h);
    });
    s.environment = new THREE.PMREMGenerator(r).fromScene(new RoomEnvironment(), 0.04).texture;
    this.camera = new THREE.PerspectiveCamera(28, 1, 0.5, 140);
    this.controls = new OrbitControls(this.camera, r.domElement);
    Object.assign(this.controls, { enableDamping: true, enablePan: false, minPolarAngle: 0.35, maxPolarAngle: 1.42, minDistance: 9, maxDistance: 60,
      minAzimuthAngle: -0.25, maxAzimuthAngle: 1.25 });
    this.floor = new Floor(-11.7, 11.7, -7.2, 6.6);
    this.fixed = [];
    this.room();
    this.lounge();
    this.checker();
    this.manager = this.person("manager");
    this.manager.desk = this.desk("manager", 0, -4.5, 0);
    this.manager.robot.put(this.manager.desk.seat);
    this.walkable();
    this.composer = new EffectComposer(r, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 }));
    this.composer.addPass(new RenderPass(s, this.camera));
    this.composer.addPass(new UnrealBloomPass(new THREE.Vector2(1, 1), 0.28, 0.5, 1));
    this.composer.addPass(new OutputPass());
    new ResizeObserver(() => this.resize()).observe(host);
    this.resize();
    this.input();
    this.clock = new THREE.Clock();
    r.setAnimationLoop(() => this.frame());
  }

  // --- the room -------------------------------------------------------------
  room() {
    const s = this.scene;
    s.add(new THREE.HemisphereLight(0xc3d2ee, 0x5a4636, 0.75));
    const key = new THREE.DirectionalLight(0xffe2bd, 1.25); // the soft light of the room itself
    key.position.set(9, 16, 13);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.bias = -0.0004; key.shadow.normalBias = 0.03; key.shadow.radius = 6;
    Object.assign(key.shadow.camera, { left: -17, right: 17, top: 14, bottom: -14, far: 50 });
    const moon = new THREE.DirectionalLight(0x9dbcff, 2.6); // falls in through the window
    moon.position.set(-22, 13, -3.4); moon.target.position.set(-5, 0, -0.6);
    moon.castShadow = true;
    moon.shadow.mapSize.set(2048, 2048);
    moon.shadow.bias = -0.0004; moon.shadow.normalBias = 0.03;
    Object.assign(moon.shadow.camera, { left: -11, right: 11, top: 11, bottom: -11, far: 50 });
    s.add(key, moon, moon.target);

    const boards = canvas(1024, 1024, (c) => {
      for (let y = 0; y < 16; y++) for (let x = -1; x < 4; x++) {
        c.fillStyle = `hsl(${27 + ((x * 5 + y * 3) % 5)} ${25 + ((x * 7 + y * 13) % 6)}% ${46 + ((x * 11 + y * 5) % 8)}%)`;
        c.fillRect(x * 340 + ((y * 170) % 340), y * 64, 338, 62.5);
      }
    });
    boards.wrapS = boards.wrapT = THREE.RepeatWrapping;
    boards.repeat.set(0.21, 0.21);
    const top = new THREE.Mesh(new THREE.ShapeGeometry(roundRect(24.4, 14.9, 0.5)), mat(0xffffff, { map: boards, roughness: 0.55 }));
    top.rotation.x = -Math.PI / 2; top.position.set(0, 0.001, -0.35); top.receiveShadow = true;
    s.add(top, box(24.4, 0.5, 14.9, mat(0x6b4a36), 0, -0.255, -0.35, 0.2));

    const wall = mat(0x4c6b6e, { roughness: 0.95 }), trim = mat(0xf0e8d8), H = 6.6;
    s.add(box(24.4, H, 0.3, wall, 0, H / 2, -7.65, 0.02), box(24.4, 0.3, 0.12, trim, 0, 0.15, -7.46, 0.02));
    // left wall, with a real opening: the moonlight on the floor comes through it
    const [a, b, low, high] = [-4.9, 1.3, 1.75, 5.5], x = -12.05;
    s.add(box(0.3, H, a + 7.8, wall, x, H / 2, (a - 7.8) / 2, 0.02), box(0.3, H, 7.1 - b, wall, x, H / 2, (b + 7.1) / 2, 0.02),
      box(0.3, low, b - a, wall, x, low / 2, (a + b) / 2, 0.02), box(0.3, H - high, b - a, wall, x, (H + high) / 2, (a + b) / 2, 0.02));
    for (const z of [a, (a * 2 + b) / 3, (a + b * 2) / 3, b]) s.add(box(0.2, high - low, 0.11, trim, x, (low + high) / 2, z, 0.02));
    for (const y of [low, high, 4.3]) s.add(box(0.2, 0.11, b - a + 0.1, trim, x, y, (a + b) / 2, 0.02));
    s.add(box(0.55, 0.1, b - a + 0.5, trim, x + 0.28, low - 0.02, (a + b) / 2, 0.03));
    const city = new THREE.Mesh(new THREE.PlaneGeometry(9.4, 4.7), glowing(canvas(2048, 1024, drawCity)));
    city.position.set(-12.9, 3.75, -2.3); city.rotation.y = Math.PI / 2;
    s.add(city);

    const rug = (w, d, color, px, pz) => {
      const m = new THREE.Mesh(new THREE.ShapeGeometry(roundRect(w, d, 0.6)), mat(color, { roughness: 1 }));
      m.rotation.x = -Math.PI / 2; m.position.set(px, 0.012, pz); m.receiveShadow = true; s.add(m);
      const inner = new THREE.Mesh(new THREE.ShapeGeometry(roundRect(w - 0.5, d - 0.5, 0.45)), mat(new THREE.Color(color).offsetHSL(0, 0.02, 0.05), { roughness: 1 }));
      inner.rotation.x = -Math.PI / 2; inner.position.set(px, 0.018, pz); inner.receiveShadow = true; s.add(inner);
    };
    this.rug = rug;
    rug(6.2, 4, 0x8c4a3c, 0, -4.1);

    this.boardTexture = canvas(1920, 800);
    const board = new THREE.Mesh(new THREE.PlaneGeometry(10.8, 4.5), new THREE.MeshBasicMaterial({ map: this.boardTexture, color: 0xd6d6d6 }));
    board.position.set(-0.45, 4.15, -7.4);
    s.add(board, box(11.1, 4.8, 0.12, trim, -0.45, 4.15, -7.47, 0.06), box(10.2, 0.08, 0.26, trim, -0.45, 1.8, -7.33, 0.03));
    this.drawBoard({ goal: "", tasks: [] });

    // shelves and a door on the right
    const oak = mat(0xa9784f), dark = mat(0x2d3542);
    for (const y of [1.1, 2.3, 3.5]) {
      s.add(box(2.5, 0.09, 0.5, oak, 7.15, y, -7.2, 0.02));
      let n = y * 97; const rnd = () => (n = (n * 16807 + 11) % 2147483647) / 2147483647;
      for (let bx = 6; bx < 7.9;) {
        const w = 0.1 + rnd() * 0.09, h = 0.5 + rnd() * 0.3;
        s.add(box(w, h, 0.34, mat([0xe07a4f, 0x2fae95, 0xf0e8d8, 0x5a8df0, 0xdba52e, 0x8c4a3c][Math.floor(rnd() * 6)]), bx + w / 2, y + 0.05 + h / 2, -7.2, 0.015));
        bx += w + 0.02;
      }
    }
    this.fixed.push([7.15, -7.2, 2.6, 0.6]);
    s.add(box(1.9, 3.9, 0.16, trim, 10.1, 1.95, -7.48, 0.03), box(1.6, 3.7, 0.12, mat(0xb0593f), 10.1, 1.85, -7.42, 0.03),
      round(0.07, 0.07, 0.1, mat(0xdba52e, { metalness: 0.7, roughness: 0.3 }), 9.5, 1.75, -7.32));
    for (const [px, pz, k] of [[-11.1, -6.7, 1.15], [5.45, -6.8, 0.9], [11, 1.6, 1.2]]) { this.plant(px, pz, k); this.fixed.push([px, pz, 0.8, 0.8]); }
  }

  plant(x, z, k) {
    const p = new THREE.Group();
    p.add(round(0.4, 0.3, 0.66, mat(0xf0e8d8), 0, 0.33));
    for (let i = 0; i < 13; i++) {
      const a = i * 2.4, tall = 0.9 + (i % 4) * 0.22;
      const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.5, 14, 10), mat(i % 3 ? 0x4f9a63 : 0x2f7a55));
      leaf.scale.set(0.24, tall, 0.07);
      leaf.position.set(Math.cos(a) * 0.3, 0.75 + tall * 0.42, Math.sin(a) * 0.3);
      leaf.rotation.set(Math.sin(a) * 0.55, -a, -Math.cos(a) * 0.55);
      leaf.castShadow = true;
      p.add(leaf);
    }
    p.position.set(x, 0, z); p.scale.setScalar(k);
    this.scene.add(p);
  }

  lounge() {
    const s = this.scene, cloth = mat(0xd9a441, { roughness: 1 }), oak = mat(0xa9784f), dark = mat(0x2d3542);
    this.rug(4.2, 5.4, 0x2f5f63, -8.9, -1.9);
    s.add(box(1.3, 0.42, 4.3, cloth, -10.55, 0.33, -1.9, 0.12), box(0.4, 1.15, 4.3, cloth, -11.15, 0.72, -1.9, 0.16),
      box(1.3, 0.75, 0.36, cloth, -10.55, 0.5, -4.1, 0.14), box(1.3, 0.75, 0.36, cloth, -10.55, 0.5, 0.3, 0.14),
      box(0.2, 0.5, 0.6, mat(0xb0593f), -10.88, 0.86, 0, 0.09));
    s.add(round(0.6, 0.6, 0.08, oak, -8, 0.5, -1.9), round(0.07, 0.07, 0.5, dark, -8, 0.25, -1.9), round(0.36, 0.36, 0.04, dark, -8, 0.03, -1.9),
      round(0.08, 0.07, 0.14, mat(0xe07a4f), -7.8, 0.61, -1.7), round(0.08, 0.07, 0.14, mat(0xf0e8d8), -8.2, 0.61, -2.05));
    // coffee corner
    s.add(box(2.6, 1.05, 0.8, mat(0xf0e8d8), -8, 0.52, -6.95, 0.05), box(2.75, 0.08, 0.92, oak, -8, 1.08, -6.93, 0.03),
      box(0.62, 0.78, 0.5, mat(0xb0593f), -8.6, 1.5, -6.98, 0.08), box(0.46, 0.1, 0.36, dark, -8.6, 1.17, -6.75, 0.02));
    for (const x of [-7.8, -7.5, -7.2]) s.add(round(0.09, 0.075, 0.17, mat(0xe9e0cf), x, 1.2, -6.9));
    // floor lamp
    const lit = new THREE.MeshStandardMaterial({ color: 0xffe3b0, emissive: 0xffb861, emissiveIntensity: 1.1, side: THREE.DoubleSide });
    const shade = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.46, 0.55, 32, 1, true), lit);
    shade.position.set(-10.9, 3, 1.25);
    const glow = new THREE.PointLight(0xffbd70, 13, 9, 1.7);
    glow.position.set(-10.6, 2.8, 1.25);
    s.add(round(0.03, 0.03, 2.8, dark, -10.9, 1.4, 1.25), round(0.28, 0.3, 0.06, dark, -10.9, 0.03, 1.25), shade, glow);
    this.fixed.push([-10.7, -1.9, 1.5, 4.7], [-8, -1.9, 0.9, 0.9], [-8, -6.95, 2.7, 0.9], [-10.9, 1.25, 0.5, 0.5]);
    this.rest = [-1.9, -3.1, -0.7].map((z) => ({ x: -10.4, z, face: Math.PI / 2, sit: 0.5, exit: { x: -9.4, z } }));
    this.rest.push({ x: -7.6, z: -5.9, face: Math.PI }, { x: -6.4, z: -5.9, face: -2.2 }, { x: -6.4, z: -1.2, face: -1.4 });
  }

  // the machine that runs the user's check: its light is the only thing that decides
  checker() {
    const g = new THREE.Group(), dark = mat(0x2d3542), cream = mat(0xf0e8d8, { roughness: 0.45 });
    this.checkTexture = canvas(320, 240);
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.98, 0.735), glowing(this.checkTexture));
    screen.position.set(0, 1.5, 0.43);
    this.beacon = new THREE.MeshStandardMaterial({ color: 0x8a94a3, emissive: 0x8fc4ff, emissiveIntensity: 0.25, roughness: 0.3 });
    const dome = new THREE.Mesh(new THREE.SphereGeometry(0.22, 28, 14, 0, Math.PI * 2, 0, Math.PI / 2), this.beacon);
    dome.position.y = 2.2;
    this.beam = new THREE.PointLight(0x8fc4ff, 0, 6, 1.6);
    this.beam.position.set(0, 2.5, 0.6);
    g.add(box(1.4, 2.1, 0.8, cream, 0, 1.1, 0, 0.1), box(1.12, 0.87, 0.06, dark, 0, 1.5, 0.4, 0.05), box(1, 0.09, 0.1, dark, 0, 0.72, 0.38, 0.03),
      round(0.27, 0.27, 0.08, dark, 0, 2.18), dome, screen, this.beam);
    g.position.set(3.6, 0, -5.3); g.rotation.y = -0.22;
    this.scene.add(g);
    this.fixed.push([3.6, -5.3, 1.6, 1]);
    this.check(null);
  }
  check(entry) {
    const key = entry ? `${entry.seq}` : "";
    if (this.checked === key) return;
    this.checked = key;
    const ok = entry?.data?.ok, css = !entry ? "#8fc4ff" : ok ? "#86dba2" : "#ff8080", c = this.checkTexture.image.getContext("2d");
    c.fillStyle = "#131a26"; c.fillRect(0, 0, 320, 240);
    c.textAlign = "center"; c.fillStyle = css;
    c.font = `600 40px ${FONT}`; c.fillText("Check", 160, entry ? 58 : 134);
    if (entry) {
      c.font = `700 62px ${FONT}`; c.fillText(ok ? "passes" : "fails", 160, 140);
      c.fillStyle = "#a9b3bd"; c.font = `500 34px ${FONT}`; c.fillText(entry.task_id || (entry.text.includes("combined") ? "all together" : "at the start"), 160, 200);
    }
    this.checkTexture.needsUpdate = true;
    this.beacon.emissive.set(css); this.beam.color.set(css);
    this.flash = entry ? 1 : 0;
  }

  drawBoard(state) {
    const key = JSON.stringify([state.goal, state.tasks.map((t) => [t.id, t.status, t.assignee, t.title])]);
    if (key === this.boardKey) return;
    this.boardKey = key;
    const c = this.boardTexture.image.getContext("2d"), W = 1920;
    const cut = (text, width) => { let t = text; while (t && c.measureText(t).width > width) t = t.slice(0, -1); return t === text ? t : t.trimEnd() + "…"; };
    const lines = (text, width, most) => {
      const out = [""];
      for (const word of text.split(" ")) {
        if (c.measureText(`${out.at(-1)} ${word}`).width > width && out.at(-1)) { if (out.length === most) { out[most - 1] = cut(`${out[most - 1]} ${word}…`, width - 20); break; } out.push(word); }
        else out[out.length - 1] = `${out.at(-1)} ${word}`.trim();
      }
      return out;
    };
    c.fillStyle = "#f6f2e8"; c.fillRect(0, 0, W, 800);
    c.textAlign = "left"; c.fillStyle = "#25303f"; c.font = `700 52px ${FONT}`;
    c.fillText(cut(state.goal || "Waiting for a goal", W - 120), 60, 88);
    const cols = [["To do", ["open"], "#8b95a3"], ["Working", ["claimed", "sent_back"], "#e0a020"], ["Accepted", ["done"], "#36a562"], ["Needs you", ["failed", "skipped"], "#d85a5a"]];
    const size = Math.max(1, ...cols.map(([, kinds]) => state.tasks.filter((t) => kinds.includes(t.status)).length));
    const step = Math.min(178, 590 / size), tall = step - 16, two = tall > 128;
    cols.forEach(([name, kinds, ink], i) => {
      const x = 60 + i * 456, mine = state.tasks.filter((t) => kinds.includes(t.status));
      c.fillStyle = ink; c.beginPath(); c.arc(x + 12, 146, 11, 0, 7); c.fill();
      c.fillStyle = "#4b5666"; c.font = `600 38px ${FONT}`; c.fillText(name, x + 36, 159);
      mine.forEach((t, j) => {
        const y = 192 + j * step;
        c.fillStyle = { sent_back: "#ffb48c", failed: "#ff9f9a", skipped: "#cfd3d8", done: "#9fdcb2", claimed: "#ffd061" }[t.status] || "#cfd5dd";
        c.beginPath(); c.roundRect(x, y, 428, tall, 14); c.fill();
        c.fillStyle = "#25303f"; c.font = `600 38px ${FONT}`;
        const text = lines(t.title, 390, two ? 2 : 1);
        text.forEach((l, k) => c.fillText(l, x + 20, y + (two ? 46 : 42) + k * 42));
        if (tall > 78) {
          c.fillStyle = paintOf(t.assignee); c.beginPath(); c.arc(x + 32, y + tall - 28, 11, 0, 7); c.fill();
          c.fillStyle = "#4b5666"; c.font = `500 30px ${FONT}`; c.fillText(cut(t.assignee, 330), x + 52, y + tall - 18);
        }
      });
    });
    this.boardTexture.needsUpdate = true;
  }

  // --- desks and people -----------------------------------------------------
  desk(name, x, z, face) {
    const g = new THREE.Group(), wood = mat(0xc08b5c, { roughness: 0.5 }), dark = mat(0x2d3542), paint = mat(paintOf(name)), wide = name === "manager" ? 3 : 2.5;
    g.position.set(x, 0, z); g.rotation.y = face;
    g.add(box(wide, 0.1, 1.15, wood, 0, 0.98, 0, 0.04));
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) g.add(box(0.09, 0.95, 0.09, dark, sx * (wide / 2 - 0.14), 0.47, sz * 0.45, 0.02));
    g.add(box(wide - 0.5, 0.34, 0.05, paint, 0, 0.77, 0.45, 0.02));
    // laptop, its back to the visitor, lighting the agent
    const metal = mat(0xc9ced8, { metalness: 0.5, roughness: 0.35 });
    const glow = new THREE.MeshStandardMaterial({ color: 0x556070, emissive: 0xffffff, emissiveIntensity: 0 });
    const lid = box(0.86, 0.56, 0.04, metal, 0, 1.31, 0.2, 0.03), mark = new THREE.Mesh(new THREE.CircleGeometry(0.075, 24), glow);
    lid.rotation.x = 0.22; mark.position.z = 0.025; lid.add(mark);
    g.add(lid, box(0.86, 0.035, 0.54, metal, 0, 1.05, -0.1, 0.015));
    // lamp with a bent arm, mug, papers
    const shade = new THREE.MeshStandardMaterial({ color: paintOf(name), emissive: 0xffa53d, emissiveIntensity: 0, roughness: 0.5 });
    const bulb = new THREE.MeshBasicMaterial({ color: 0x776a55, toneMapped: false }), side = wide / 2 - 0.3;
    const hood = new THREE.Group(), cone = new THREE.Mesh(new THREE.ConeGeometry(0.23, 0.26, 28, 1, true), shade), dot = new THREE.Mesh(new THREE.SphereGeometry(0.085, 16, 12), bulb);
    shade.side = THREE.DoubleSide; cone.castShadow = true; dot.position.y = -0.08;
    hood.add(cone, dot); hood.position.set(side - 0.36, 1.86, 0.02); hood.rotation.z = -0.45;
    const low = box(0.04, 0.5, 0.04, dark, side + 0.05, 1.27, 0.02, 0.01), up = box(0.04, 0.52, 0.04, dark, side - 0.11, 1.7, 0.02, 0.01);
    low.rotation.z = -0.25; up.rotation.z = 0.85;
    g.add(round(0.15, 0.17, 0.05, dark, side, 1.05, 0.02), low, up, hood);
    g.add(round(0.075, 0.065, 0.16, paint, -side, 1.11, 0.12), box(0.42, 0.05, 0.55, mat(0xf6f2e8), -side + 0.42, 1.05, -0.1, 0.01));
    const lamp = new THREE.PointLight(0xffb765, 0, 6, 1.6);
    lamp.position.set(side - 0.45, 1.75, 0);
    g.add(lamp);
    // chair
    const seat = new THREE.Group();
    seat.add(round(0.3, 0.28, 0.1, paint, 0, 0.44), round(0.04, 0.04, 0.36, dark, 0, 0.24), round(0.27, 0.3, 0.05, dark, 0, 0.04),
      box(0.46, 0.42, 0.08, paint, 0, 0.86, -0.36, 0.04), box(0.06, 0.4, 0.05, dark, 0, 0.6, -0.35, 0.02));
    seat.position.z = -1;
    g.add(seat);
    this.scene.add(g);
    const spot = (lx, lz) => ({ x: x + lx * Math.cos(face) + lz * Math.sin(face), z: z - lx * Math.sin(face) + lz * Math.cos(face) });
    const chair = spot(0, -1.1);
    return { g, lamp, shade, bulb, glow, level: 0, blocks: [[x, z, wide, 1.2], [chair.x, chair.z, 0.4, 0.4]],
      seat: { ...spot(0, -0.98), face, sit: 0.5, exit: spot(-1, -1.25) } };
  }

  person(name) {
    const robot = new Robot(paintOf(name));
    robot.root.traverse((o) => { o.userData.who = name; });
    this.scene.add(robot.root);
    const tag = document.createElement("div"), word = document.createElement("span"), say = document.createElement("p"), title = document.createElement("b");
    tag.className = "tag"; tag.style.setProperty("--who", paintOf(name)); say.hidden = true; title.textContent = name;
    tag.append(say, title, word);
    this.labels.append(tag);
    const d = { name, robot, tag, word, say, sayUntil: 0, state: "", desk: null };
    this.people.set(name, d);
    this.set(d, "idle");
    return d;
  }

  set(d, state) {
    if (d.state === state) return;
    d.state = state; d.look = LOOK[state] || LOOK.idle;
    d.word.textContent = d.name === "you" ? "" : d.look.word;
    d.word.style.color = d.look.css;
    d.robot.light.color.set(state === "out" ? 0x5b6472 : d.name === "you" ? 0xfff0cf : d.look.css);
    d.wide = 0; // measure the label again
  }

  walkable() {
    const all = [...this.fixed];
    for (const d of this.people.values()) if (d.desk) all.push(...d.desk.blocks);
    this.floor.set(all);
  }

  seat(names) {
    const key = names.join();
    if (key === this.seated) return;
    this.seated = key;
    for (const [n, d] of this.people) if (n !== "manager" && n !== "you") {
      this.scene.remove(d.desk.g, ...(names.includes(n) ? [] : [d.robot.root]));
      if (!names.includes(n)) { d.tag.remove(); this.people.delete(n); }
    }
    const gap = Math.min(4.6, 17.5 / Math.max(1, names.length));
    names.forEach((n, i) => {
      const off = i - (names.length - 1) / 2, d = this.people.get(n) || this.person(n);
      d.desk = this.desk(n, 1.1 + off * gap, 2.9 - Math.abs(off) * 0.35, -off * 0.1);
      d.front = { x: off * 1.55, z: -2.95, face: Math.PI };
      d.brief = { x: off * 1.55 + 0.2, z: -1.3 + Math.abs(off) * -0.25, face: Math.PI };
      d.party = { ...d.brief, face: 0.35 };
      d.robot.put(d.brief);
    });
    this.walkable();
  }

  place(d, s, state) {
    const where = d.look.at;
    if (where === "desk") return d.desk.seat;
    if (where === "front") return d.front;
    if (where === "brief") return d.party;
    if (!s.task) return state.tasks.length ? this.lie(d) : d.brief; // nothing to do yet
    return this.lie(d);
  }
  /** A place in the lounge, kept until the agent gets work again. */
  lie(d) {
    const taken = [...this.people.values()].filter((o) => o !== d).map((o) => o.robot.goal);
    return this.rest.includes(d.robot.goal) ? d.robot.goal : this.rest.find((r) => !taken.includes(r)) || d.brief;
  }

  show(state, fresh, jumped) {
    this.seat(state.desks.map((d) => d.name));
    const people = [...state.desks, { ...state.manager, name: "manager" }];
    for (const s of people) {
      const d = this.people.get(s.name), was = d.state;
      this.set(d, s.state);
      const place = d === this.manager ? d.desk.seat : this.place(d, s, state);
      d.red = s.state === "working" && was === "sent back" || (d.red && s.state === "working");
      if (jumped || calm) d.robot.put(place); else d.robot.send(place);
    }
    this.drawBoard(state);
    this.check(state.check || null);
    for (const e of fresh.slice(-4)) if (!["claim", "goal", "assign", "message", "check"].includes(e.kind)) this.say(e.actor, e);
  }

  say(name, e) {
    const d = this.people.get(name);
    if (!d || this.host.clientWidth < 600) return; // no room for speech on a phone; the log has it
    const text = (e.kind === "result" && e.data?.ok === false ? "I can't do this right now" : e.kind === "merge" ? `Accepted ${e.task_id}` : e.text.split("\n")[0])
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").replace(/[*`]/g, "");
    d.say.textContent = text.length > 90 ? text.slice(0, 87) + "…" : text;
    d.say.hidden = !text;
    d.sayWide = d.say.offsetWidth; d.sayTall = d.say.offsetHeight;
    d.sayUntil = performance.now() + 4500;
  }

  // --- you ------------------------------------------------------------------
  join() {
    if (this.you) return;
    const you = this.you = this.person("you");
    you.robot.put({ x: 10.1, z: -6.7, face: 0 });
    you.robot.send({ x: 7.6, z: -1.6, face: -0.9 });
    this.host.classList.add("joined");
  }
  leave() {
    if (!this.you) return;
    this.scene.remove(this.you.robot.root); this.you.tag.remove(); this.people.delete("you");
    this.you = this.following = null; this.keys.clear(); this.near = null; this.onNear(null);
    this.host.classList.remove("joined");
    this.resize();
  }
  input() {
    const typing = (e) => /INPUT|SELECT|TEXTAREA/.test(e.target.tagName);
    const way = { KeyW: "up", ArrowUp: "up", KeyS: "down", ArrowDown: "down", KeyA: "left", ArrowLeft: "left", KeyD: "right", ArrowRight: "right" };
    addEventListener("keydown", (e) => {
      if (!this.you || typing(e) || !way[e.code] || e.metaKey || e.ctrlKey || e.altKey) return;
      this.keys.add(way[e.code]); e.preventDefault();
    });
    addEventListener("keyup", (e) => this.keys.delete(way[e.code]));
    addEventListener("blur", () => this.keys.clear());
    const el = this.renderer.domElement, ray = new THREE.Raycaster(), ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    let down = null;
    el.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
    el.addEventListener("pointerup", (e) => { // a click, not a drag: walk there
      if (!this.you || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const r = el.getBoundingClientRect(), hit = new THREE.Vector3();
      ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), this.camera);
      const who = ray.intersectObjects([...this.people.values()].filter((d) => d !== this.you).map((d) => d.robot.root))[0]?.object.userData.who;
      if (who) return this.visit(who);
      if (!ray.ray.intersectPlane(ground, hit)) return;
      const p = this.floor.path(this.you.robot, hit).at(-1);
      this.go({ ...p, face: Math.atan2(p.x - this.you.robot.x, p.z - this.you.robot.z) });
    });
    this.ring = new THREE.Mesh(new THREE.RingGeometry(0.24, 0.32, 40), new THREE.MeshBasicMaterial({ color: 0xffc76b, transparent: true, opacity: 0, toneMapped: false }));
    this.ring.rotation.x = -Math.PI / 2; this.ring.position.y = 0.03;
    this.scene.add(this.ring);
  }
  go(place) {
    this.following = null;
    this.you.robot.at = null;
    this.you.robot.send(place);
    this.ring.position.set(place.x, 0.03, place.z); this.ring.material.opacity = 1;
  }
  /** Walk up to someone and face them. */
  visit(name) {
    const d = this.people.get(name);
    if (!d || !this.you) return;
    const o = d.robot, me = this.you.robot, seated = o.sit > 0.5, spots = [];
    for (let i = 0; i < 16; i++) { const a = i / 16 * Math.PI * 2, r = seated ? 1.35 : 1.05; spots.push({ x: o.x + Math.sin(a) * r, z: o.z + Math.cos(a) * r }); }
    const free = spots.filter((p) => !this.floor.inside(p.x, p.z)).sort((p, q) => Math.hypot(p.x - me.x, p.z - me.z) - Math.hypot(q.x - me.x, q.z - me.z))[0];
    if (free) this.go({ ...free, face: Math.atan2(o.x - free.x, o.z - free.z) });
    this.following = { d, x: o.x, z: o.z };
  }
  steer(dt) {
    const me = this.you.robot, f = +this.keys.has("up") - +this.keys.has("down"), r = +this.keys.has("right") - +this.keys.has("left");
    const to = this.following;
    if (f || r || (to && to.d === this.near && !me.route)) this.following = null; // met, or walking somewhere else now
    else if (to && Math.hypot(to.d.robot.x - to.x, to.d.robot.z - to.z) > 0.7) this.visit(to.d.name); // it walked on
    if (f || r) {
      const yaw = this.controls.getAzimuthalAngle(), a = Math.atan2(r, -f) + yaw, off = turn(me.heading, a);
      me.goal = me.at = me.route = null;
      me.heading += THREE.MathUtils.clamp(off, -dt * 10, dt * 10);
      me.speed += (3 * Math.max(0, Math.cos(off)) - me.speed) * Math.min(1, dt * 10);
      me.x += Math.sin(me.heading) * me.speed * dt; me.z += Math.cos(me.heading) * me.speed * dt;
      this.floor.keepOut(me);
    } else if (!me.goal) me.speed += -me.speed * Math.min(1, dt * 14);
    for (const d of this.people.values()) if (d !== this.you) { // nobody walks through anybody
      const dx = me.x - d.robot.x, dz = me.z - d.robot.z, m = Math.hypot(dx, dz);
      if (m < 0.68 && m > 0.001 && (f || r)) { me.x += dx / m * (0.68 - m); me.z += dz / m * (0.68 - m); }
    }
    let near = null, least = 1.9;
    for (const d of this.people.values()) if (d !== this.you) {
      const m = Math.hypot(me.x - d.robot.x, me.z - d.robot.z);
      if (m < least) { least = m; near = d; }
    }
    if (near !== this.near) {
      if (this.near) this.near.robot.look = null;
      this.near = near;
      if (near) near.robot.look = me;
      this.onNear(near?.name || null);
    }
    me.look = near?.robot || null;
  }

  // --- drawing --------------------------------------------------------------
  resize() {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.composer?.setPixelRatio(this.renderer.getPixelRatio());
    this.composer?.setSize(w, h);
    this.camera.aspect = w / h;
    // stand back far enough for the whole room
    const half = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)), narrow = w < 700;
    const back = Math.max(6.6 / half, (narrow ? 10.4 : 12.4) / (half * this.camera.aspect));
    const yaw = 0.3, tilt = 0.47, t = this.controls.target.set(narrow ? -1.6 : 0.1, 1.05, -0.7);
    this.camera.position.set(t.x + Math.sin(yaw) * Math.cos(tilt) * back, t.y + Math.sin(tilt) * back, t.z + Math.cos(yaw) * Math.cos(tilt) * back);
    this.camera.updateProjectionMatrix();
    for (const d of this.people.values()) d.wide = 0;
  }

  frame() {
    const dt = Math.min(0.05, this.clock.getDelta());
    this.tick(dt);
    this.controls.update();
    if (this.host.clientWidth < 700) this.renderer.render(this.scene, this.camera); else this.composer.render();
  }

  tick(dt) {
    const t = this.time = (this.time || 0) + dt, now = performance.now(), robots = [...this.people.values()].map((d) => d.robot);
    if (this.you) this.steer(dt);
    for (const d of this.people.values()) {
      const r = d.robot, mine = d === this.you, there = r.at && r.at === r.goal;
      r.travel(dt, mine ? 1.15 : this.pace, this.floor, robots);
      r.act = there ? d.look.act || "stand" : "stand";
      r.sheet.visible = !mine && !there && (d.look.at === "front" || d.state === "working");
      r.sheet.material.color.set(d.red || d.state === "sent back" ? 0xffb092 : 0xfff6dc);
      r.pose(dt, t, calm);
      if (d.desk) {
        const k = d.desk, on = d.look.lamp === 1 && !there ? 0.25 : d.look.lamp;
        k.level += (on - k.level) * Math.min(1, dt * 5);
        k.lamp.intensity = k.level * 6.5;
        k.shade.emissiveIntensity = k.level * 0.5;
        k.bulb.color.setRGB(0.4 + k.level * 1.4, 0.36 + k.level * 0.95, 0.3 + k.level * 0.4);
        k.glow.emissive.set(d.look.css); k.glow.emissiveIntensity = 0.15 + k.level;
      }
    }
    this.flash = Math.max(0, (this.flash || 0) - dt / 3);
    this.beacon.emissiveIntensity = 0.35 + (this.checked ? 0.5 : 0) + this.flash * (1.2 + Math.sin(t * 12) * 0.8);
    this.beam.intensity = (this.checked ? 2 : 0) + this.flash * 26;
    this.ring.material.opacity = Math.max(0, this.ring.material.opacity - dt * (this.you?.robot.walking ? 0.35 : 2));
    this.name(now);
  }

  /** Put every name above its robot, moving names up where they would cover each other or somebody's speech. */
  name(now) {
    const w = this.host.clientWidth, h = this.host.clientHeight, v = new THREE.Vector3(), placed = [];
    const list = [...this.people.values()].map((d) => {
      v.set(d.robot.x, d.robot.body.position.y + 1.78, d.robot.z).project(this.camera);
      if (!d.wide) { d.wide = d.tag.offsetWidth; d.tall = d.tag.offsetHeight; }
      const talks = !d.say.hidden;
      return { d, x: (v.x + 1) / 2 * w, y: (1 - v.y) / 2 * h, wide: talks ? Math.max(d.wide, d.sayWide) : d.wide, tall: d.tall + (talks ? d.sayTall + 7 : 0) };
    }).sort((a, b) => b.y - a.y);
    for (const it of list) {
      const d = it.d, own = it.y;
      for (const p of placed) if (Math.abs(p.x - it.x) < (p.wide + it.wide) / 2 + 4 && it.y > p.y - p.tall - 3 && it.y - it.tall < p.y + 3) it.y = p.y - p.tall - 3;
      placed.push(it);
      d.lift = d.lift === undefined ? own - it.y : d.lift + (own - it.y - d.lift) * 0.25; // glide, don't jump
      d.tag.style.transform = `translate(${it.x.toFixed(1)}px, ${(own - d.lift).toFixed(1)}px) translate(-50%, -100%)`;
      d.tag.style.zIndex = d.say.hidden ? 1 : 2;
      if (!d.say.hidden && now > d.sayUntil) d.say.hidden = true;
    }
  }
}

function roundRect(w, d, r) {
  const s = new THREE.Shape(), x = -w / 2, y = -d / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r); s.lineTo(x + w, y + d - r);
  s.quadraticCurveTo(x + w, y + d, x + w - r, y + d); s.lineTo(x + r, y + d); s.quadraticCurveTo(x, y + d, x, y + d - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
  return s;
}

function drawCity(c, w, h) {
  const g = c.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, "#14234a"); g.addColorStop(0.55, "#3c5590"); g.addColorStop(0.85, "#b07f92"); g.addColorStop(1, "#e0a184");
  c.fillStyle = g; c.fillRect(0, 0, w, h);
  let n = 7; const rnd = () => (n = (n * 16807) % 2147483647) / 2147483647;
  c.fillStyle = "#fff";
  for (let i = 0; i < 160; i++) { c.globalAlpha = 0.25 + rnd() * 0.7; const s = 1 + rnd() * 2.4; c.fillRect(rnd() * w, rnd() * h * 0.5, s, s); }
  c.globalAlpha = 1;
  c.fillStyle = "#fff1cf"; c.beginPath(); c.arc(w * 0.46, h * 0.3, 46, 0, 7); c.fill();
  for (const [ink, least, most, lit] of [["#33466f", 240, 220, 0], ["#1c2947", 120, 260, 0.36]]) for (let x = -10; x < w;) {
    const bw = 60 + rnd() * 80, bh = least + rnd() * most;
    c.fillStyle = ink; c.fillRect(x, h - bh, bw, bh);
    c.fillStyle = "#ffd28f";
    for (let y = h - bh + 16; lit && y < h - 12; y += 22) for (let wx = x + 10; wx < x + bw - 12; wx += 17) if (rnd() < lit) c.fillRect(wx, y, 8, 11);
    x += bw + 3;
  }
}
