// The office at night. Each coding agent is a robot with a desk. It works there, carries what it made
// to the manager, waits while the check runs, and takes it back or has a rest. You can walk in too.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { clone } from "three/addons/utils/SkeletonUtils.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { Robot, Floor, turn } from "./robot.js";
import { LOOK, paintOf } from "./looks.js";

const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const FONT = '"Avenir Next", "Segoe UI", system-ui, sans-serif';

function canvas(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw?.(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}
const BOARD = 712; // height of the whiteboard's picture; it is 1920 wide
const glowing = (map) => new THREE.MeshBasicMaterial({ map, toneMapped: false });

const draco = new DRACOLoader().setDecoderPath("https://unpkg.com/three@0.160.0/examples/jsm/libs/draco/gltf/");
const load = (file) => new GLTFLoader().setDRACOLoader(draco).loadAsync(new URL(`models/${file}.glb`, import.meta.url).href);
const WINDOW = { z: -1.4, y: 3.42 };

export class Office {
  /** Loads the models, then builds the room. */
  static async open(host, labels) {
    const [things, room, light] = await Promise.all([load("things"), load("room"),
      new THREE.TextureLoader().loadAsync(new URL("models/light.webp", import.meta.url).href)]);
    return new Office(host, labels, things, room.scene, light);
  }
  constructor(host, labels, things, room, light) {
    this.host = host; this.labels = labels; this.things = things;
    this.people = new Map(); this.keys = new Set(); this.pace = 1; this.mixers = new Set(); this.paints = new Map();
    this.onNear = this.onPick = () => {};
    const r = this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.sharp = Math.min(devicePixelRatio, 2);
    r.setPixelRatio(this.sharp);
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFSoftShadowMap;
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.12;
    host.prepend(r.domElement);
    const s = this.scene = new THREE.Scene();
    s.background = canvas(8, 512, (c, w, h) => {
      const g = c.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, "#121a27"); g.addColorStop(1, "#263043");
      c.fillStyle = g; c.fillRect(0, 0, w, h);
    });
    s.environment = new THREE.PMREMGenerator(r).fromScene(new RoomEnvironment(), 0.04).texture;
    this.camera = new THREE.PerspectiveCamera(28, 1, 0.5, 140);
    this.controls = new OrbitControls(this.camera, r.domElement);
    Object.assign(this.controls, { enableDamping: true, enablePan: false, minPolarAngle: 0.35, maxPolarAngle: 1.42, minDistance: 9, maxDistance: 60,
      minAzimuthAngle: -0.25, maxAzimuthAngle: 1.25 });
    this.floor = new Floor(-11.7, 11.7, -7.2, 6.6);
    this.fixed = [];
    this.room(room, light);
    this.checker();
    this.manager = this.person("manager");
    this.manager.desk = this.desk("manager", 0, -4.5, 0);
    this.manager.robot.put(this.manager.desk.seat);
    this.walkable();
    this.composer = new EffectComposer(r, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 }));
    this.composer.addPass(new RenderPass(s, this.camera));
    this.composer.addPass(new UnrealBloomPass(new THREE.Vector2(1, 1), 0.26, 0.5, 1));
    this.composer.addPass(new OutputPass());
    new ResizeObserver(() => this.resize()).observe(host);
    this.resize();
    this.input();
    this.clock = new THREE.Clock();
    this.run(true);
  }
  /** Draw, or rest while another view is on screen. */
  run(on) { this.clock.getDelta(); this.renderer.setAnimationLoop(on ? () => this.frame() : null); }

  // --- models ---------------------------------------------------------------
  /** A copy of a modelled part. "paint" and "light" are the surfaces that take an agent's colour. */
  take(name, { paint, light } = {}) {
    const node = this.things.scene.getObjectByName(name);
    if (!node) throw new Error(`no model called ${name}`);
    const copy = clone(node);
    if (!node.animations?.length && !/^(plant|machine)_/.test(name)) copy.position.set(0, 0, 0);
    copy.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = o.receiveShadow = true;
      o.material.envMapIntensity = 0.5;
      if (o.material.name === "light" && light) o.material = light;
      if (o.material.name === "paint" && paint) {
        if (!this.paints.has(paint)) { const m = o.material.clone(); m.color.set(paint); this.paints.set(paint, m); }
        o.material = this.paints.get(paint);
      }
    });
    return copy;
  }
  /** Play the Blender animations whose names start with `prefix` on what is in `group`. */
  animate(group, prefix) {
    const mixer = new THREE.AnimationMixer(group);
    const actions = this.things.animations.filter((c) => c.name.startsWith(prefix) && group.getObjectByName(c.name.slice(prefix.length + 1))).map((c) => mixer.clipAction(c));
    this.mixers.add(mixer);
    return { mixer, actions };
  }

  // --- the room -------------------------------------------------------------
  room(room, light) {
    const s = this.scene;
    s.add(new THREE.HemisphereLight(0xc3d2ee, 0x5a4538, 0.6));
    const key = new THREE.DirectionalLight(0xffe2bd, 2.1);
    key.position.set(5, 17, 11);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.bias = -0.0004; key.shadow.normalBias = 0.03; key.shadow.radius = 7;
    Object.assign(key.shadow.camera, { left: -15, right: 15, top: 12, bottom: -12, far: 40 });
    const moon = new THREE.DirectionalLight(0x9dbcff, 1.5);
    moon.position.set(-22, 13, -3.4);
    s.add(key, moon);

    // Everything that never moves carries its light with it, worked out in Blender. Only shadows of
    // what does move and the lamps on the desks are added here.
    light.flipY = false; light.channel = 1; light.colorSpace = THREE.SRGBColorSpace;
    room.traverse((o) => {
      if (!o.isMesh) return;
      o.receiveShadow = true;
      Object.assign(o.material, { lightMap: light, lightMapIntensity: 2 * Math.PI * 0.66, envMapIntensity: /plank|glass|steel|brass|bookred/.test(o.material.name) ? 0.4 : 0.12 });
      baked(o.material);
    });
    s.add(room);
    const city = new THREE.Mesh(new THREE.PlaneGeometry(9.6, 4.8), glowing(canvas(2048, 1024, drawCity)));
    city.position.set(-13, WINDOW.y, WINDOW.z); city.rotation.y = Math.PI / 2;
    s.add(city);

    this.boardTexture = canvas(1920, BOARD);
    this.board = new THREE.Mesh(new THREE.PlaneGeometry(10.8, 4), new THREE.MeshBasicMaterial({ map: this.boardTexture, color: 0xdadada }));
    this.board.position.set(-0.45, 3.98, -7.4);
    s.add(this.board);
    this.drawBoard({ goal: "", tasks: [] });

    // floor lamp
    const shade = new THREE.Mesh(new THREE.CylinderGeometry(0.27, 0.42, 0.5, 36, 1, true),
      new THREE.MeshStandardMaterial({ color: 0xffe3b0, emissive: 0xffb861, emissiveIntensity: 1.15, side: THREE.DoubleSide }));
    shade.position.set(-10.9, 2.75, -4.3);
    const glow = new THREE.PointLight(0xffbd70, 5, 6, 1.7);
    glow.position.set(-10.7, 2.5, -4.1);
    s.add(shade, glow);
    for (const [kind, x, z, k, spin] of [["fig", -11.2, -2.4, 1.15, 0], ["snake", 6.05, -6.9, 0.95, 0.4], ["monstera", 11.1, 1.6, 1.25, 1.1]]) {
      const g = new THREE.Group();
      g.add(this.take(`plant_${kind}`), this.take(`plant_${kind}_leaves`));
      g.position.set(x, 0, z); g.rotation.y = spin; g.scale.setScalar(k);
      s.add(g);
      if (!calm) for (const a of this.animate(g, "sway").actions) { a.time = Math.random() * 5; a.play(); }
      this.fixed.push([x, z, 0.8, 0.8]);
    }
    this.fixed.push([7.35, -7.25, 2.8, 0.5], [-8.6, -5.8, 5.1, 1.6], [-8.6, -3.1, 1.9, 1], [-11.3, -4.3, 0.5, 0.5], [-11.4, 3.6, 1.1, 2.9]);
    this.rest = [-8.6, -10, -7.2].map((x) => ({ x, z: -5.24, face: 0.12, sit: 0.5, exit: { x, z: -4.4 } }));
    this.rest.push({ x: -10.3, z: 3, face: -Math.PI / 2 }, { x: -10.3, z: 4.4, face: -Math.PI / 2 }, { x: -6.2, z: -2.6, face: -0.9 });
  }

  // the machine that runs the user's check: its light is the only thing that decides
  checker() {
    const g = this.machine = new THREE.Group();
    this.checkTexture = canvas(512, 384);
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(1.02, 0.765), glowing(this.checkTexture));
    screen.position.set(0, 1.5, 0.452); // clear of the bezel behind it, which ends at 0.445
    this.scan = new THREE.Mesh(new THREE.PlaneGeometry(1.02, 0.03), new THREE.MeshBasicMaterial({ color: 0x8fc4ff, transparent: true, opacity: 0, toneMapped: false }));
    this.scan.position.set(0, 1.5, 0.456);
    this.beacon = new THREE.MeshStandardMaterial({ color: 0xaab6c8, emissive: 0x8fc4ff, emissiveIntensity: 0.25, roughness: 0.25, transparent: true, opacity: 0.86 });
    this.paper = this.take("machine_paper"); this.paper.visible = false;
    const dome = this.take("machine_dome");
    dome.traverse((o) => { if (o.isMesh) o.material = this.beacon; });
    this.beam = new THREE.PointLight(0x8fc4ff, 0, 6, 1.6);
    this.beam.position.set(0, 2.6, 0.6);
    g.add(this.take("machine"), dome, this.take("machine_roller"), this.take("machine_reflector"), this.paper, screen, this.scan, this.beam);
    g.position.set(4.7, 0, -5.7); g.rotation.y = -0.2;
    g.traverse((o) => { o.userData.check = true; });
    this.scene.add(g);
    this.fixed.push([4.7, -5.7, 1.7, 1.2]);
    this.turning = this.animate(g, "scan").actions;
    this.check(null, null);
  }
  /** Shows the check that is running now (`task`), or else what the last one said (`entry`). */
  check(entry, task) {
    const key = task ? `run ${task}` : entry ? `${entry.seq}` : "";
    if (this.checked === key) return;
    this.checked = key; this.checking = !!task;
    const ok = entry?.data?.ok, css = task || !entry ? "#8fc4ff" : ok ? "#86dba2" : "#ff8080", c = this.checkTexture.image.getContext("2d");
    c.fillStyle = "#0f1622"; c.fillRect(0, 0, 512, 384);
    c.textAlign = "center"; c.fillStyle = "#a9b3bd"; c.font = `600 46px ${FONT}`;
    c.fillText(task ? "Running your check" : entry ? "Your check" : "Check machine", 256, 78);
    c.fillStyle = css;
    if (!task && entry) {
      c.lineWidth = 26; c.lineCap = c.lineJoin = "round"; c.strokeStyle = css; c.beginPath();
      if (ok) { c.moveTo(196, 180); c.lineTo(240, 222); c.lineTo(322, 134); } else { c.moveTo(212, 134); c.lineTo(300, 222); c.moveTo(300, 134); c.lineTo(212, 222); }
      c.stroke();
    }
    c.font = `700 62px ${FONT}`;
    c.fillText(task ? "on " + task : entry ? (ok ? "Passes" : "Fails") : "Ready", 256, task || !entry ? 215 : 302);
    if (entry && !task) {
      c.fillStyle = "#a9b3bd"; c.font = `500 36px ${FONT}`;
      c.fillText(entry.task_id || (entry.text.includes("combined") ? "all work together" : "before any work"), 256, 354);
    }
    this.checkTexture.needsUpdate = true;
    this.beacon.emissive.set(css); this.beam.color.set(css);
    this.paper.visible = this.checking;
    for (const a of this.turning) if (this.checking && !calm) a.reset().play(); else a.stop();
    this.flash = entry && !task ? 1 : 0;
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
    c.fillStyle = "#f6f2e8"; c.fillRect(0, 0, W, BOARD);
    c.textAlign = "left"; c.fillStyle = "#25303f"; c.font = `700 52px ${FONT}`;
    c.fillText(cut(state.goal || "Waiting for a goal", W - 120), 60, 88);
    const cols = [["To do", ["open"], "#8b95a3"], ["Working", ["claimed", "sent_back"], "#e0a020"], ["Accepted", ["done"], "#36a562"], ["Needs you", ["failed", "skipped"], "#d85a5a"]];
    this.cards = [];
    const size = Math.max(1, ...cols.map(([, kinds]) => state.tasks.filter((t) => kinds.includes(t.status)).length));
    const step = Math.min(178, (BOARD - 210) / size), tall = step - 16, two = tall > 128;
    cols.forEach(([name, kinds, ink], i) => {
      const x = 60 + i * 456, mine = state.tasks.filter((t) => kinds.includes(t.status));
      c.fillStyle = ink; c.beginPath(); c.arc(x + 12, 146, 11, 0, 7); c.fill();
      c.fillStyle = "#4b5666"; c.font = `600 38px ${FONT}`; c.fillText(name, x + 36, 159);
      mine.forEach((t, j) => {
        const y = 192 + j * step;
        this.cards.push({ id: t.id, x, y, w: 428, h: tall });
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
    const g = new THREE.Group(), color = paintOf(name), boss = name === "manager", wide = boss ? 3 : 2.5, side = wide / 2 - 0.3;
    const glow = new THREE.MeshStandardMaterial({ color: 0x556070, emissive: 0xffffff, emissiveIntensity: 0 });
    const bulb = new THREE.MeshBasicMaterial({ color: 0x776a55, toneMapped: false });
    const put = (part, px = 0, pz = 0, ry = 0, look = { paint: color }) => { const m = this.take(part, look); m.position.set(px, 0, pz); m.rotation.y = ry; g.add(m); return m; };
    g.position.set(x, 0, z); g.rotation.y = face;
    put(boss ? "desk_manager" : "desk");
    put("laptop"); put("laptop_mark", 0, 0, 0, { light: glow });
    const screen = put("laptop_screen");
    screen.traverse((o) => { if (o.isMesh) o.material = glow; });
    put("lamp", side, 0.05); put("lamp_bulb", side, 0.05, 0, { light: bulb });
    const hood = put("lamp_shade", side, 0.05);
    let shade;
    hood.traverse((o) => { if (o.isMesh) { shade = o.material = o.material.clone(); Object.assign(shade, { side: THREE.DoubleSide }); shade.emissive.set(0xffa53d); shade.emissiveIntensity = 0; } });
    put("mug", -side - 0.02, 0.3); put("papers", -side + 0.32, -0.12, 0.1);
    if (this.people.size % 2 || boss) put("succulent", -side - 0.02, -0.3);
    put("chair", 0, -1.06);
    const lamp = new THREE.PointLight(0xffb765, 0, 6, 1.6);
    lamp.position.set(side - 0.45, 1.75, 0);
    g.add(lamp);
    this.scene.add(g);
    const spot = (lx, lz) => ({ x: x + lx * Math.cos(face) + lz * Math.sin(face), z: z - lx * Math.sin(face) + lz * Math.cos(face) });
    const chair = spot(0, -1.1);
    return { g, lamp, shade, bulb, glow, level: 0, blocks: [[x, z, wide, 1.2], [chair.x, chair.z, 0.4, 0.4]],
      seat: { ...spot(0, -0.98), face, sit: 0.5, exit: spot(-1, -1.25) } };
  }

  person(name) {
    const robot = new Robot(name, paintOf(name), (part, look) => this.take(part, look));
    robot.root.traverse((o) => { o.userData.who = name; });
    this.scene.add(robot.root);
    const tag = document.createElement("div"), word = document.createElement("span"), say = document.createElement("p"), title = document.createElement("b");
    tag.className = "tag"; tag.style.setProperty("--who", paintOf(name)); say.hidden = true; title.textContent = name;
    const doing = document.createElement("small");
    tag.append(say, title, word, doing);
    this.labels.append(tag);
    const d = { name, robot, tag, word, say, doing, sayUntil: 0, state: "", desk: null };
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
      let doing = s.state === "working" && this.host.clientWidth > 700 ? (s.doing || s.title || "").split("\n")[0] : "";
      if (doing.length > 38) doing = doing.slice(0, 37).trimEnd() + "…";
      if (doing !== d.doing.textContent) { d.doing.textContent = doing; d.wide = 0; }
      if (jumped || calm) d.robot.put(place); else d.robot.send(place);
    }
    this.drawBoard(state);
    this.check(state.check || null, state.desks.find((d) => d.state === "handing in")?.task || null);
    for (const e of fresh.slice(-4)) if (!["claim", "goal", "assign", "message", "check", "step"].includes(e.kind)) this.say(e.actor, e);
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
    const aim = (e) => { const r = el.getBoundingClientRect(); ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), this.camera); };
    const under = (e) => { // what can be opened there: an agent, the check machine, or a card on the whiteboard
      aim(e);
      const hit = ray.intersectObjects([...[...this.people.values()].filter((d) => d !== this.you).map((d) => d.robot.root), this.machine, this.board])[0];
      if (!hit) return null;
      if (hit.object !== this.board) return hit.object.userData.who ? { agent: hit.object.userData.who } : { check: true };
      const x = hit.uv.x * 1920, y = (1 - hit.uv.y) * BOARD, card = this.cards.find((c) => x > c.x && x < c.x + c.w && y > c.y && y < c.y + c.h);
      return card ? { task: card.id } : null;
    };
    el.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
    el.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" && !e.buttons) el.style.cursor = under(e) ? "pointer" : ""; });
    el.addEventListener("pointerup", (e) => { // a click, not a drag
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const what = under(e), hit = new THREE.Vector3();
      if (what) { this.onPick(what); if (this.you && what.agent) this.visit(what.agent); return; }
      if (!this.you || !ray.ray.intersectPlane(ground, hit)) return;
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
  /** Walk up to someone and stay with them until you walk elsewhere. */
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
    if (f || r) this.following = null; // walking somewhere else now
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
  sized() {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    this.renderer.setSize(w, h);
    this.composer?.setPixelRatio(this.sharp);
    this.composer?.setSize(w, h);
  }
  resize() {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    this.sized();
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
    if (this.host.clientWidth < 700 || this.plain) this.renderer.render(this.scene, this.camera); else this.composer.render();
    this.keepUp(dt);
  }

  /** Give up sharpness, then the glow, when this computer can't draw 40 pictures a second. */
  keepUp(dt) {
    this.slow = (this.slow || 0) * 0.98 + dt * 0.02; this.drawn = (this.drawn || 0) + 1;
    if (this.drawn < 150 || this.slow < 1 / 40) return;
    if (this.sharp > 1) { this.sharp = Math.max(1, this.sharp - 0.35); this.renderer.setPixelRatio(this.sharp); this.sized(); } else if (!this.plain) this.plain = true; else return;
    this.drawn = this.slow = 0;
  }

  tick(dt) {
    const t = this.time = (this.time || 0) + dt, now = performance.now(), robots = [...this.people.values()].map((d) => d.robot);
    if (this.you) this.steer(dt);
    for (const d of this.people.values()) {
      const r = d.robot, mine = d === this.you, there = r.at && r.at === r.goal;
      r.travel(dt, mine ? 1.15 : this.pace, this.floor, robots);
      r.act = there ? d.look.act || "stand" : "stand";
      r.sheet.visible = !mine && !there && (d.look.at === "front" || d.state === "working");
      const red = d.red || d.state === "sent back";
      if (red !== r.red) { r.red = red; r.sheet.traverse((o) => { if (o.isMesh && o.material.name.startsWith("paper")) { o.material = o.material.clone(); o.material.color.set(red ? 0xffb092 : 0xfff6dc); } }); }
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
    for (const m of this.mixers) m.update(dt);
    // the lamp breathes while a check runs and swells once when it is over; it never flickers
    this.flash = Math.max(0, (this.flash || 0) - dt / 2.4);
    const swell = this.checking && !calm ? 0.5 + 0.5 * Math.sin(t * 3.2) : ease(this.flash);
    this.beacon.emissiveIntensity = (this.checked ? 0.75 : 0.35) + swell * 1.5;
    this.beam.intensity = (this.checked ? 2 : 0) + swell * 13;
    this.scan.material.opacity = this.checking ? 0.75 : 0;
    this.scan.position.y = 1.5 + Math.sin(t * 2.1) * 0.35;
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

const ease = (u) => u * u * (3 - 2 * u);

/** Lets a surface keep its baked light: moving things only darken it, and lamps on the desks add to it. */
function baked(material) {
  material.onBeforeCompile = (shader) => {
    const chunk = THREE.ShaderChunk.lights_fragment_begin, at = chunk.indexOf("#if ( NUM_DIR_LIGHTS > 0 )"), end = chunk.indexOf("#if ( NUM_RECT_AREA_LIGHTS > 0 )");
    const sun = chunk.slice(at, end).replace(/directLight\.color \*= \(([^?]*)\) \? getShadow\(/, "shade *= ($1) ? 0.5 + 0.5 * getShadow(").replace(/RE_Direct\([^;]*;/, "");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <lights_fragment_begin>", `float shade = 1.0;\n${chunk.slice(0, at)}${sun}${chunk.slice(end)}\nirradiance = vec3( 0.0 );`)
      .replace("#include <lights_fragment_maps>", THREE.ShaderChunk.lights_fragment_maps.replace("iblIrradiance += getIBLIrradiance( geometryNormal );", ""))
      .replace("#include <aomap_fragment>", "reflectedLight.indirectDiffuse *= shade; reflectedLight.indirectSpecular *= shade;");
  };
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
