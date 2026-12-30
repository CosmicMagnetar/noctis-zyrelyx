// A small robot that sits, stands and walks. Its legs are solved from where the feet should be:
// a foot on the ground moves back exactly as fast as the body moves forward, so it never slides.
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

const THIGH = 0.4, SHIN = 0.4, SOLE = 0.09, STAND = 0.86, CYCLE = 1.25; // CYCLE: ground covered by two steps
const TAU = Math.PI * 2;
const lerp = THREE.MathUtils.lerp, clamp = THREE.MathUtils.clamp;
const ease = (u) => u * u * (3 - 2 * u);
export const turn = (from, to) => { const d = (to - from) % TAU; return d > Math.PI ? d - TAU : d < -Math.PI ? d + TAU : d; };
export const mat = (color, more) => new THREE.MeshStandardMaterial({ color, roughness: 0.65, envMapIntensity: 0.45, ...more });

function part(geometry, material, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(geometry, material);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  return m;
}
const G = { // shared by every robot
  chest: new RoundedBoxGeometry(0.62, 0.6, 0.44, 5, 0.17), band: new RoundedBoxGeometry(0.635, 0.17, 0.455, 4, 0.08),
  hips: new RoundedBoxGeometry(0.44, 0.22, 0.34, 4, 0.1), pack: new RoundedBoxGeometry(0.38, 0.38, 0.16, 4, 0.07),
  head: new RoundedBoxGeometry(0.78, 0.6, 0.6, 6, 0.24), face: new RoundedBoxGeometry(0.62, 0.38, 0.08, 5, 0.04),
  ear: new THREE.CylinderGeometry(0.11, 0.11, 0.07, 24), stalk: new THREE.CylinderGeometry(0.015, 0.015, 0.16, 8),
  bulb: new THREE.SphereGeometry(0.055, 16, 12), eye: new THREE.CapsuleGeometry(0.042, 0.075, 4, 12),
  thigh: new THREE.CapsuleGeometry(0.095, THIGH - 0.1, 4, 14), shin: new THREE.CapsuleGeometry(0.085, SHIN - 0.12, 4, 14),
  foot: new RoundedBoxGeometry(0.21, 0.12, 0.34, 4, 0.055), upper: new THREE.CapsuleGeometry(0.075, 0.2, 4, 12),
  fore: new THREE.CapsuleGeometry(0.07, 0.18, 4, 12), hand: new THREE.SphereGeometry(0.095, 16, 12),
  sheet: new THREE.BoxGeometry(0.4, 0.012, 0.52),
};

export class Robot {
  constructor(color) {
    const shell = mat(0xf3ede1, { roughness: 0.42 }), joint = mat(0x3a4150), paint = mat(color, { roughness: 0.5 });
    this.light = new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false });
    this.root = new THREE.Group();
    this.body = new THREE.Group();
    this.torso = new THREE.Group();
    this.torso.add(part(G.chest, shell, 0, 0.38), part(G.band, paint, 0, 0.36), part(G.pack, paint, 0, 0.42, -0.26));
    this.head = new THREE.Group();
    this.head.position.y = 1.02;
    this.head.add(part(G.head, shell), part(G.face, mat(0x151b28, { roughness: 0.18 }), 0, -0.01, 0.285));
    for (const s of [-1, 1]) {
      const ear = part(G.ear, paint, s * 0.4, 0, 0);
      ear.rotation.z = Math.PI / 2;
      this.head.add(ear);
    }
    this.eyes = [-0.13, 0.13].map((x) => { const e = new THREE.Mesh(G.eye, this.light); e.position.set(x, 0, 0.33); this.head.add(e); return e; });
    const bulb = new THREE.Mesh(G.bulb, this.light);
    bulb.position.y = 0.47;
    this.head.add(part(G.stalk, joint, 0, 0.37), bulb);
    this.torso.add(this.head);
    this.arms = [-1, 1].map((s) => {
      const shoulder = new THREE.Group(), elbow = new THREE.Group();
      shoulder.position.set(s * 0.37, 0.56, 0);
      elbow.position.y = -0.29;
      elbow.add(part(G.fore, shell, 0, -0.13), part(G.hand, paint, 0, -0.28));
      shoulder.add(part(G.upper, paint, 0, -0.13), elbow);
      this.torso.add(shoulder);
      return { shoulder, elbow, s };
    });
    this.sheet = part(G.sheet, mat(0xfff6dc), 0, 0.3, 0.5);
    this.sheet.rotation.x = 0.35;
    this.sheet.visible = false;
    this.torso.add(this.sheet);
    this.body.add(part(G.hips, joint, 0, 0.02), this.torso);
    this.legs = [-1, 1].map((s) => {
      const hip = new THREE.Group(), knee = new THREE.Group(), foot = new THREE.Group();
      hip.position.set(s * 0.14, 0, 0);
      knee.position.y = -THIGH;
      foot.position.y = -SHIN;
      foot.add(part(G.foot, paint, 0, -0.03, 0.06));
      knee.add(part(G.shin, shell, 0, -SHIN / 2), foot);
      hip.add(part(G.thigh, joint, 0, -THIGH / 2), knee);
      this.body.add(hip);
      return { hip, knee, foot };
    });
    this.root.add(this.body);

    this.x = 0; this.z = 0; this.heading = 0; this.speed = 0;
    this.phase = Math.random(); this.sit = 0; this.seatHeight = 0.5;
    this.offset = Math.random() * 10;
    this.goal = null; this.at = null; this.route = null; this.stuck = 0;
    this.act = "stand"; // stand, type, cheer, off
    this.look = null; // something to turn the head to
    this.arm = 0; this.nod = 0; this.gaze = 0;
  }

  // --- getting around -------------------------------------------------------
  /** Head for a place: {x, z, face, sit?, exit?}. `exit` is the free spot next to a seat. */
  send(place) {
    if (this.goal === place) return;
    if (this.route?.[0]?.free) this.between = true; // halfway in or out of a seat: go back out by the same side
    this.goal = place;
    this.route = null;
    this.stuck = 0;
  }
  /** Be there at once, for jumping around in a replay. */
  put(place) {
    this.goal = this.at = place; this.route = null; this.between = false; this.speed = 0;
    this.x = place.x; this.z = place.z; this.heading = place.face;
    this.sit = place.sit ? 1 : 0; this.seatHeight = place.sit || this.seatHeight;
  }
  get walking() { return this.speed > 0.05; }

  travel(dt, pace, floor, others) {
    const goal = this.goal;
    if (!goal) return;
    if (this.at === goal) {
      this.speed = 0;
      this.heading += turn(this.heading, goal.face) * Math.min(1, dt * 7);
      const settled = Math.abs(turn(this.heading, goal.face)) < 0.25;
      if (goal.sit) { this.seatHeight = goal.sit; this.sit = Math.min(1, this.sit + (settled ? dt * 2.6 * pace : 0)); }
      return;
    }
    if (this.sit > 0) { this.sit = Math.max(0, this.sit - dt * 3 * pace); return; } // get up first
    if (!this.route) {
      const out = this.at?.exit || (this.between && this.door), from = out || this, to = goal.exit || goal;
      this.between = false; this.door = out || goal.exit;
      this.route = [...(out ? [{ x: out.x, z: out.z, free: true }] : []), ...floor.path(from, to), ...(goal.exit ? [{ x: goal.x, z: goal.z, free: true }] : [])];
      this.at = null;
    }
    const next = this.route[0], last = this.route.length === 1;
    let dx = next.x - this.x, dz = next.z - this.z;
    const far = Math.hypot(dx, dz);
    if (far < (last ? 0.04 : 0.16)) {
      this.route.shift();
      if (this.route.length === 1 && this.route[0].free) this.door = goal.exit;
      if (!this.route.length) { this.route = null; this.at = goal; this.x = goal.x; this.z = goal.z; }
      return;
    }
    dx /= far; dz /= far;
    if (!next.free && this.stuck < 1.5) for (const o of others) { // keep right when someone is in the way
      const ox = o.x - this.x, oz = o.z - this.z, d = Math.hypot(ox, oz);
      if (o === this || o.sit > 0.5 || d > 1.5 || d < 0.01) continue;
      const ahead = (ox * dx + oz * dz) / d;
      if (ahead > 0.2) { const k = (1.5 - d) * ahead * 1.3; dx += -oz / d * k; dz += ox / d * k; }
    }
    const len = Math.hypot(dx, dz), want = Math.atan2(dx, dz), off = turn(this.heading, want);
    this.heading += clamp(off, -dt * 8 * pace, dt * 8 * pace);
    const wish = 2.5 * pace * Math.max(0, Math.cos(off)) ** 2 * (last ? clamp(far * 2.2, 0.25, 1) : 1);
    this.speed += (wish - this.speed) * Math.min(1, dt * 9);
    const step = Math.min(far, this.speed * dt);
    this.x += dx / len * step; this.z += dz / len * step;
    if (!next.free) floor.keepOut(this);
    this.stuck = far - Math.hypot(next.x - this.x, next.z - this.z) < step * 0.3 ? this.stuck + dt : Math.max(0, this.stuck - dt);
    if (this.stuck > 3) { this.route = null; this.stuck = 0; } // look for another way
  }

  // --- posture --------------------------------------------------------------
  pose(dt, t, calm) {
    const w = Math.min(1, this.speed / 0.6), sit = ease(this.sit), p = t + this.offset, still = calm ? 0 : 1;
    this.phase = (this.phase + this.speed * dt / CYCLE) % 1;
    const swing = Math.cos(this.phase * TAU), bob = Math.cos(this.phase * TAU * 2);
    const hop = this.act === "cheer" && !this.walking && sit < 0.1 ? Math.abs(Math.sin(p * 5)) * 0.16 * still : 0;
    const hipY = lerp(STAND - w * (0.045 + bob * 0.02), this.seatHeight + 0.06, sit) + hop;
    this.root.position.set(this.x, 0, this.z);
    this.root.rotation.y = this.heading;
    this.body.position.y = hipY;

    this.legs.forEach((leg, i) => {
      const ph = (this.phase + i * 0.5) % 1;
      let z, lift = 0;
      if (ph < 0.5) z = CYCLE / 4 - ph * CYCLE; // on the ground
      else { const u = (ph - 0.5) * 2; z = CYCLE / 4 * (2 * ease(u) - 1); lift = Math.sin(u * Math.PI) * 0.15; }
      z = lerp(z * w, 0.42, sit);
      const y = SOLE + lift * w + hop - hipY, d = clamp(Math.hypot(z, y), 0.2, THIGH + SHIN - 0.002);
      const bend = Math.PI - Math.acos(clamp((THIGH ** 2 + SHIN ** 2 - d * d) / (2 * THIGH * SHIN), -1, 1));
      const lead = Math.atan2(z, -y) + Math.acos(clamp((THIGH ** 2 + d * d - SHIN ** 2) / (2 * THIGH * d), -1, 1));
      leg.hip.rotation.x = -lead;
      leg.knee.rotation.x = bend;
      leg.foot.rotation.x = lead - bend + (ph < 0.5 ? 0 : Math.sin((ph - 0.5) * TAU) * 0.35 * w);
    });

    const typing = this.act === "type" && sit > 0.9, carry = this.sheet.visible && !typing, cheer = hop > 0 || (this.act === "cheer" && !this.walking && sit < 0.1);
    const breathe = Math.sin(p * 1.6) * 0.012 * still, k = Math.min(1, dt * 9);
    this.torso.rotation.set(w * 0.09 + (typing ? 0.1 : this.act === "off" ? 0.3 : 0), swing * 0.1 * w, 0);
    this.torso.position.y = breathe;
    this.torso.rotation.z = Math.sin(this.phase * TAU) * 0.035 * w;
    this.arms.forEach((a, i) => {
      const way = i ? -1 : 1;
      let up = swing * 0.6 * w * way, low = -0.25 - 0.25 * w, out = 0.1;
      if (carry) { up = -0.5; low = -1.05; out = -0.12; }
      else if (typing) { const tap = Math.max(0, Math.sin(p * 14 + i * 2.2)) * 0.1 * still; up = -0.62 + tap * 0.3; low = -0.98 + tap; out = -0.12; }
      else if (cheer) { up = -2.7 + Math.sin(p * 10 + i) * 0.2 * still; low = -0.3; out = 0.35; }
      else if (sit > 0.5) { up = -0.45; low = -0.75; out = 0; }
      const s = a.shoulder.rotation;
      if (w > 0.3 && !carry) s.x = up; else s.x += (up - s.x) * k; // while walking the arms follow the legs exactly
      s.z += (a.s * out - s.z) * k;
      a.elbow.rotation.x += (low - a.elbow.rotation.x) * k;
    });

    let yaw = typing ? Math.sin(p * 0.8) * 0.12 * still : 0, nod = this.act === "off" ? 0.45 : typing ? 0.14 : 0;
    if (this.look && this.act !== "off") yaw = clamp(turn(this.heading, Math.atan2(this.look.x - this.x, this.look.z - this.z)), -1, 1);
    this.gaze += (yaw - this.gaze) * Math.min(1, dt * 6);
    this.nod += (nod - this.nod) * Math.min(1, dt * 6);
    this.head.rotation.set(this.nod - w * 0.06, this.gaze - this.torso.rotation.y, 0);
    const blink = this.act === "off" ? 0.12 : still && p % 4.3 < 0.13 ? 0.1 : cheer ? 0.55 : 1;
    this.eyes.forEach((e) => { e.scale.y = blink; });
  }
}

/** The walkable floor: finds ways around furniture and keeps walkers out of it. */
export class Floor {
  constructor(x0, x1, z0, z1, cell = 0.35) {
    Object.assign(this, { x0, x1, z0, z1, cell, blocks: [] });
    this.w = Math.ceil((x1 - x0) / cell); this.h = Math.ceil((z1 - z0) / cell);
  }
  set(blocks, room = 0.36) {
    this.blocks = blocks.map(([x, z, w, d]) => ({ x0: x - w / 2 - room, x1: x + w / 2 + room, z0: z - d / 2 - room, z1: z + d / 2 + room }));
    this.shut = new Uint8Array(this.w * this.h).map((_, i) => +this.inside(...this.spot(i)));
  }
  inside(x, z) { return this.blocks.some((b) => x > b.x0 && x < b.x1 && z > b.z0 && z < b.z1); }
  spot(i) { return [this.x0 + ((i % this.w) + 0.5) * this.cell, this.z0 + (Math.floor(i / this.w) + 0.5) * this.cell]; }
  cellOf(x, z) {
    const cx = clamp(Math.floor((x - this.x0) / this.cell), 0, this.w - 1), cz = clamp(Math.floor((z - this.z0) / this.cell), 0, this.h - 1);
    let best = cz * this.w + cx;
    if (!this.shut[best]) return best;
    let least = Infinity; // the nearest free cell
    for (let i = 0; i < this.shut.length; i++) if (!this.shut[i]) {
      const [a, b] = this.spot(i), d = (a - x) ** 2 + (b - z) ** 2;
      if (d < least) { least = d; best = i; }
    }
    return best;
  }
  clear(a, b) {
    const n = Math.ceil(Math.hypot(b.x - a.x, b.z - a.z) / 0.12);
    for (let i = 1; i < n; i++) if (this.inside(lerp(a.x, b.x, i / n), lerp(a.z, b.z, i / n))) return false;
    return true;
  }
  path(from, to) {
    const end = this.inside(to.x, to.z) ? (([x, z]) => ({ x, z }))(this.spot(this.cellOf(to.x, to.z))) : { x: to.x, z: to.z };
    if (this.clear(from, end)) return [end];
    const start = this.cellOf(from.x, from.z), goal = this.cellOf(end.x, end.z), w = this.w;
    const cost = new Float32Array(this.shut.length).fill(Infinity), came = new Int32Array(this.shut.length).fill(-1), open = [start];
    const guess = (i) => Math.hypot(i % w - goal % w, Math.floor(i / w) - Math.floor(goal / w));
    cost[start] = 0;
    while (open.length) {
      let k = 0;
      for (let i = 1; i < open.length; i++) if (cost[open[i]] + guess(open[i]) < cost[open[k]] + guess(open[k])) k = i;
      const at = open.splice(k, 1)[0], cx = at % w, cz = Math.floor(at / w);
      if (at === goal) break;
      for (const [dx, dz] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]]) {
        const nx = cx + dx, nz = cz + dz, n = nz * w + nx;
        if (nx < 0 || nz < 0 || nx >= w || nz >= this.h || this.shut[n]) continue;
        if (dx && dz && (this.shut[cz * w + nx] || this.shut[nz * w + cx])) continue; // no cutting corners
        const c = cost[at] + (dx && dz ? 1.414 : 1);
        if (c < cost[n]) { if (cost[n] === Infinity) open.push(n); cost[n] = c; came[n] = at; }
      }
    }
    if (came[goal] < 0) return [end];
    const cells = [end];
    for (let i = came[goal]; i !== start && i >= 0; i = came[i]) cells.unshift((([x, z]) => ({ x, z }))(this.spot(i)));
    const out = []; // straighten: skip every point that can be walked past
    let here = from, i = 0;
    while (i < cells.length) {
      let far = i;
      for (let j = cells.length - 1; j > i; j--) if (this.clear(here, cells[j])) { far = j; break; }
      out.push(here = cells[far]);
      i = far + 1;
    }
    return out;
  }
  keepOut(p) {
    p.x = clamp(p.x, this.x0 + 0.3, this.x1 - 0.3); p.z = clamp(p.z, this.z0 + 0.3, this.z1 - 0.3);
    for (const b of this.blocks) if (p.x > b.x0 && p.x < b.x1 && p.z > b.z0 && p.z < b.z1) {
      const l = p.x - b.x0, r = b.x1 - p.x, n = p.z - b.z0, f = b.z1 - p.z, m = Math.min(l, r, n, f);
      if (m === l) p.x = b.x0; else if (m === r) p.x = b.x1; else if (m === n) p.z = b.z0; else p.z = b.z1;
    }
  }
}
