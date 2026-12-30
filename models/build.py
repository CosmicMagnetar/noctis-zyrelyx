# Builds every model in the office, bakes the room's light, and writes noctis/web/models/*.
#   blender -b --factory-startup -P models/build.py            ("-- quick": a fast, noisy bake; "-- things": all but the room)
#
# Sizes are metres in the page's axes: x right, y up, z towards the viewer. P() turns them into Blender's.
import math, os, random, sys
import bmesh, bpy
from mathutils import Matrix, Vector

QUICK = "quick" in sys.argv
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "noctis", "web", "models")
os.makedirs(OUT, exist_ok=True)
TAU = math.pi * 2
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
P = lambda x, y, z: Vector((x, -z, y))


# --- materials -----------------------------------------------------------------------------
def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c] + [1]


MATS = {}
def mat(name, color="#ffffff", rough=0.6, metal=0.0, glow=None, power=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = srgb(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if glow:
        b.inputs["Emission Color"].default_value = srgb(glow)
        b.inputs["Emission Strength"].default_value = power
    MATS[name] = m
    return m


# robots: the page swaps "paint" and "light" for each agent's own colour
SHELL = mat("shell", "#f3ede1", 0.38); PAINT = mat("paint", "#e07a4f", 0.45); JOINT = mat("joint", "#343b49", 0.55)
GLASS = mat("glass", "#10151f", 0.12); LIGHT = mat("light", "#ffffff", 0.4, 0, "#ffffff", 1)
# room
OAK = mat("oak", "#a87449", 0.5); WALNUT = mat("walnut", "#6d4630", 0.5); CREAM = mat("cream", "#efe6d4", 0.55)
DARK = mat("dark", "#2b323e", 0.5); STEEL = mat("steel", "#c4c9d2", 0.32, 0.75); BRASS = mat("brass", "#d9a441", 0.3, 0.8)
WALL = mat("wall", "#5d8584", 0.95); PANEL = mat("panel", "#47696b", 0.85); BRICK = mat("clay", "#b0593f", 0.8)
CLOTH = mat("cloth", "#d39a35", 0.95); CLOTH2 = mat("cloth2", "#c0603f", 0.95); CLOTH3 = mat("cloth3", "#e8dcc4", 0.95)
RUG1 = mat("rug1", "#8e4637", 1); RUG2 = mat("rug2", "#c98a63", 1); RUG3 = mat("rug3", "#2d6268", 1); RUG4 = mat("rug4", "#7fb0a6", 1)
LEAF1 = mat("leaf1", "#3f8f5b", 0.5); LEAF2 = mat("leaf2", "#256b4a", 0.5); LEAF3 = mat("leaf3", "#86b85a", 0.5)
SOIL = mat("soil", "#3b2a20", 1); TERRA = mat("terra", "#c46f4b", 0.75); BLUE = mat("bookblue", "#4f7fd8", 0.7)
TEAL = mat("bookteal", "#2fae95", 0.7); RED = mat("bookred", "#c8553d", 0.7); PAPER = mat("paper", "#f7f2e6", 0.9)
WARM = mat("warm", "#ffe3b0", 0.6, 0, "#ffb861", 5); SCREEN = mat("screen", "#0e141d", 0.15); BEACON = mat("beacon", "#c8d4e6", 0.25)


# --- shapes --------------------------------------------------------------------------------
def link(me, name, material, smooth=40):
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    if material:
        me.materials.append(material)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
        me.set_sharp_from_angle(angle=math.radians(smooth))
    return ob


def from_bm(bm, name, material, smooth=40):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    return link(me, name, material, smooth)


def apply(ob):
    bpy.context.view_layer.objects.active = ob
    for m in list(ob.modifiers):
        with bpy.context.temp_override(object=ob):
            bpy.ops.object.modifier_apply(modifier=m.name)
    return ob


def at(ob, x=0, y=0, z=0, rx=0, ry=0, rz=0):
    """Put a shape somewhere, angles in the page's axes, and bake that into its points."""
    m = Matrix.Translation(P(x, y, z)) @ Matrix.Rotation(ry, 4, "Z") @ Matrix.Rotation(rx, 4, "X") @ Matrix.Rotation(-rz, 4, "Y")
    ob.data.transform(m)
    return ob


def box(w, h, d, material, x=0, y=0, z=0, r=0.03, seg=3, **turn):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
    r = min(r, w * 0.499, h * 0.499, d * 0.499)
    if r > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=seg, profile=0.5, affect="EDGES")
    return at(from_bm(bm, "b", material), x, y, z, **turn)


def soft(w, h, d, material, x=0, y=0, z=0, puff=0.6, level=3, hold=2.45, **turn):
    """A cushion: a box rounded by subdivision, fuller in the middle."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=2, use_grid_fill=True)
    for v in bm.verts:
        v.co = Vector((math.copysign(min(0.5, abs(v.co.x) * hold), v.co.x), math.copysign(min(0.5, abs(v.co.y) * hold), v.co.y), math.copysign(min(0.5, abs(v.co.z) * hold * 0.9), v.co.z)))
        mid = (abs(v.co.x) < 0.45) + (abs(v.co.y) < 0.45)
        v.co.z *= 1 + puff * 0.12 * mid
    bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
    ob = from_bm(bm, "c", material, 180)
    s = ob.modifiers.new("s", "SUBSURF"); s.levels = level
    return at(apply(ob), x, y, z, **turn)


def lathe(points, material, x=0, y=0, z=0, n=40, **turn):
    """Turn a profile of (radius, height) round the upright axis."""
    bm = bmesh.new()
    rings = [[bm.verts.new((r * math.cos(i / n * TAU), r * math.sin(i / n * TAU), h)) for i in range(n)] if r > 1e-5 else [bm.verts.new((0, 0, h))] for r, h in points]
    for a, b in zip(rings, rings[1:]):
        for i in range(n):
            j = (i + 1) % n
            q = [a[i % len(a)], a[j % len(a)], b[j % len(b)], b[i % len(b)]]
            q = [v for k, v in enumerate(q) if v not in q[:k]]
            if len(q) > 2:
                bm.faces.new(q)
    return at(from_bm(bm, "l", material, 35), x, y, z, **turn)


def smooth(points, k=6):
    """A rounder outline through the same points."""
    p = [Vector(q) for q in [points[0], *points, points[-1]]]
    out = [((2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3) / 2) for a, b, c, d in zip(p, p[1:], p[2:], p[3:]) for t in [i / k for i in range(k)]]
    return [(max(0, x), y) for x, y in [*out, p[-1]]]


def cyl(r1, r2, h, material, x=0, y=0, z=0, r=0.015, n=36, **turn):
    """r1 at the bottom, r2 at the top, centred, with softened rims."""
    r = min(r, h * 0.45, max(r1, r2) * 0.45)
    pts = [(0, -h / 2), (max(0, r1 - r), -h / 2), (r1 - r * 0.29, -h / 2 + r * 0.29), (r1, -h / 2 + r), (r2, h / 2 - r), (r2 - r * 0.29, h / 2 - r * 0.29), (max(0, r2 - r), h / 2), (0, h / 2)]
    return lathe(pts, material, x, y, z, n, **turn)


def ball(r, material, x=0, y=0, z=0, sx=1, sy=1, sz=1, n=32, **turn):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=n, v_segments=n // 2, radius=r)
    bmesh.ops.scale(bm, vec=(sx, sz, sy), verts=bm.verts)
    return at(from_bm(bm, "s", material, 180), x, y, z, **turn)


def blob(w, h, d, material, x=0, y=0, z=0, n=3.0, **turn):
    """Between a ball (n=2) and a box: full, with no flat sides."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=56, v_segments=32, radius=1)
    for v in bm.verts:
        k = sum(abs(c) ** n for c in v.co) ** (-1 / n)
        v.co = Vector((v.co.x * k * w / 2, v.co.y * k * d / 2, v.co.z * k * h / 2))
    return at(from_bm(bm, "s", material, 180), x, y, z, **turn)


def deep(ob, k):
    """Make a round shape shallower, front to back."""
    ob.data.transform(Matrix.Scale(k, 4, Vector((0, 1, 0))))
    return ob


def crescent(R):
    """Outline of a moon with its tips up."""
    arc = [(R * math.cos(a), R * math.sin(a)) for a in [math.radians(k) for k in range(50, 311, 10)]]
    arc += [(R * (0.45 + 0.79 * math.cos(a)), R * 0.79 * math.sin(a)) for a in [math.radians(k) for k in range(284, 75, -13)]]
    return [(-y, -x) for x, y in arc][::-1]


def pill(r, length, material, x=0, y=0, z=0, r2=None, n=24, **turn):
    """A limb: round ends, r at the top and r2 at the bottom."""
    r2 = r2 or r
    pts = [(math.sin(a) * r, length / 2 + math.cos(a) * r) for a in [k / 7 * math.pi / 2 for k in range(8)]]
    pts += [(math.cos(a) * r2, -length / 2 - math.sin(a) * r2) for a in [k / 7 * math.pi / 2 for k in range(8)]]
    return lathe([(p if i else (0, p[1])) for i, p in enumerate(pts[:-1])] + [(0, -length / 2 - r2)], material, x, y, z, n, **turn)


def torus(R, r, material, x=0, y=0, z=0, n=40, m=12, arc=TAU, **turn):
    bm = bmesh.new()
    full = arc > TAU - 0.01
    rings = [[bm.verts.new(((R + r * math.cos(j / m * TAU)) * math.cos(a), (R + r * math.cos(j / m * TAU)) * math.sin(a), r * math.sin(j / m * TAU))) for j in range(m)] for a in [i / n * arc for i in range(n if full else n + 1)]]
    for i in range(n):
        a, b = rings[i], rings[(i + 1) % len(rings)]
        for j in range(m):
            bm.faces.new((a[j], b[j], b[(j + 1) % m], a[(j + 1) % m]))
    if not full:
        bm.faces.new(rings[0]); bm.faces.new(rings[-1])
    return at(from_bm(bm, "t", material, 60), x, y, z, **turn)


def tube(points, r, material, m=10, taper=1.0):
    """A bent rod through points, smoothed."""
    cu = bpy.data.curves.new("u", "CURVE")
    cu.dimensions = "3D"; cu.bevel_depth = r; cu.bevel_resolution = max(1, m // 4); cu.use_fill_caps = True; cu.resolution_u = 8
    sp = cu.splines.new("NURBS"); sp.points.add(len(points) - 1)
    for i, p in enumerate(points):
        sp.points[i].co = (*P(*p), 1); sp.points[i].radius = 1 + (taper - 1) * i / (len(points) - 1)
    sp.use_endpoint_u = True; sp.order_u = min(4, len(points))
    ob = bpy.data.objects.new("u", cu); scene.collection.objects.link(ob)
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(ob)
    me.materials.clear()
    return link(me, "u", material, 60)


def slab(outline, h, material, x=0, y=0, z=0, r=0.02, **turn):
    """A flat shape cut to an outline of (x, z) points, h thick, with soft edges."""
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new((px, -pz, -h / 2)) for px, pz in outline])
    e = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, 0, h), verts=[v for v in e["geom"] if isinstance(v, bmesh.types.BMVert)])
    if r:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bmesh.ops.bevel(bm, geom=[g for g in bm.edges if abs(g.verts[0].co.z - g.verts[1].co.z) < 1e-6], offset=r, segments=2, affect="EDGES")
    return at(from_bm(bm, "o", material), x, y, z, **turn)


def rounded(w, d, r, n=8):
    pts = []
    for cx, cz, a in ((w / 2 - r, d / 2 - r, 0), (-w / 2 + r, d / 2 - r, 1), (-w / 2 + r, -d / 2 + r, 2), (w / 2 - r, -d / 2 + r, 3)):
        pts += [(cx + r * math.cos((a + k / n) * math.pi / 2), cz + r * math.sin((a + k / n) * math.pi / 2)) for k in range(n + 1)]
    return pts


def leaf(length, width, material, fold=0.25, droop=0.5, cuts=0, thick=0.0):
    """A leaf from the origin along +z (page axes), folded at the rib, hanging at the tip."""
    bm = bmesh.new()
    n, across = 14, 3
    def edge(t):
        w = math.sin(math.pi * min(1, t * 0.92 + 0.06)) ** 0.75 * (1 - 0.35 * t)
        if cuts and 0.2 < t < 0.92:
            w *= 0.62 + 0.38 * abs(math.cos(t * cuts * math.pi))
        return w * width / 2
    rows = []
    for i in range(n + 1):
        t = i / n
        y = math.sin(t * 1.2) * length * 0.22 - droop * length * t * t * 0.55
        rows.append([bm.verts.new(P(s / across * edge(t), y + abs(s / across) * edge(t) * fold, t * length * (1 - droop * 0.18 * t))) for s in range(-across, across + 1)])
    for a, b in zip(rows, rows[1:]):
        for j in range(across * 2):
            bm.faces.new((a[j], a[j + 1], b[j + 1], b[j]))
    return from_bm(bm, "f", material, 180)


def join(name, *obs, empty_at=None):
    obs = [o for o in obs if o]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    if len(obs) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = ob.data.name = name
    if empty_at:  # the point it turns around
        ob.data.transform(Matrix.Translation(-P(*empty_at)))
        ob.location = P(*empty_at)
    return ob


# --- robots --------------------------------------------------------------------------------
# Each part's origin is the joint it hangs from; the page bends them. The face plate of every head is at z 0.33.
def mirror(fn):
    return [fn(-1), fn(1)]


def limbs():
    join("upper", pill(0.082, 0.2, PAINT, 0, -0.13, 0, 0.07), ball(0.105, JOINT))
    join("fore", pill(0.066, 0.17, SHELL, 0, -0.12, 0, 0.082), torus(0.078, 0.018, PAINT, 0, -0.205), ball(0.07, JOINT))
    hand = [ball(0.085, JOINT, 0, -0.285, 0.005, 1, 1, 0.8)]
    hand += [pill(0.028, 0.055, JOINT, dx, -0.365, 0.02, 0.024, rx=-0.25) for dx in (-0.045, 0, 0.045)]
    hand += [pill(0.027, 0.045, JOINT, 0, -0.3, 0.085, 0.024, rx=-0.9)]
    join("hand", *hand)
    join("thigh", ball(0.115, JOINT), pill(0.1, 0.24, SHELL, 0, -0.2, 0, 0.082))
    join("shin", ball(0.088, JOINT), pill(0.078, 0.2, SHELL, 0, -0.19, 0, 0.096), box(0.1, 0.17, 0.05, PAINT, 0, -0.17, 0.07, 0.024))
    sole = rounded(0.215, 0.38, 0.1)
    join("foot", slab(sole, 0.05, JOINT, 0, -0.064, 0.07, 0.015), ball(0.12, PAINT, 0, -0.03, 0.1, 0.88, 0.62, 1.32), ball(0.09, SHELL, 0, -0.005, -0.01, 0.95, 0.8, 1))
    join("hips", box(0.42, 0.2, 0.32, JOINT, 0, 0.02, 0, 0.09, 5), cyl(0.19, 0.19, 0.05, PAINT, 0, 0.125))
    join("sheet", box(0.4, 0.012, 0.52, PAPER, r=0.004), *[box(0.28 - 0.06 * (i % 2), 0.004, 0.02, DARK, -0.02, 0.009, -0.16 + i * 0.075, 0.001) for i in range(5)])


def chest(name, shape, extra):
    core = {"round": lambda: [blob(0.62, 0.66, 0.48, SHELL, 0, 0.4, 0, 2.7), box(0.3, 0.16, 0.06, PAINT, 0, 0.42, 0.232, 0.05)],
            "boxy": lambda: [box(0.62, 0.58, 0.42, SHELL, 0, 0.4, 0, 0.07, 4), box(0.4, 0.2, 0.05, PAINT, 0, 0.44, 0.2, 0.02)],
            "taper": lambda: [lathe(smooth([(0, 0.08), (0.17, 0.09), (0.21, 0.14), (0.29, 0.42), (0.3, 0.55), (0.22, 0.67), (0, 0.7)]), SHELL), torus(0.262, 0.03, PAINT, 0, 0.36)],
            "barrel": lambda: [lathe(smooth([(0, 0.08), (0.2, 0.09), (0.28, 0.16), (0.315, 0.38), (0.28, 0.6), (0.18, 0.69), (0, 0.7)]), SHELL), torus(0.298, 0.028, PAINT, 0, 0.24), torus(0.295, 0.028, PAINT, 0, 0.52)]}[shape]()
    neck = cyl(0.1, 0.1, 0.1, JOINT, 0, 0.71)
    join(f"chest_{name}", *core, neck, *extra)


def pack(kind):
    if kind == "tank":
        return mirror(lambda s: pill(0.095, 0.24, PAINT, s * 0.11, 0.42, -0.29)) + [box(0.3, 0.06, 0.1, JOINT, 0, 0.42, -0.24, 0.02)]
    if kind == "box":
        return [box(0.4, 0.4, 0.17, PAINT, 0, 0.42, -0.27, 0.04), box(0.26, 0.05, 0.03, JOINT, 0, 0.5, -0.355, 0.012), box(0.26, 0.05, 0.03, JOINT, 0, 0.4, -0.355, 0.012)]
    if kind == "bag":
        return [soft(0.42, 0.46, 0.2, PAINT, 0, 0.4, -0.28, 0.5), box(0.26, 0.16, 0.08, SHELL, 0, 0.32, -0.38, 0.03)] + mirror(lambda s: box(0.055, 0.5, 0.03, PAINT, s * 0.17, 0.43, 0.215, 0.012))
    return [ball(0.17, PAINT, 0, 0.42, -0.22, 1, 1.1, 0.7), cyl(0.07, 0.07, 0.05, JOINT, 0, 0.42, -0.34, rx=math.pi / 2)]


def robots():
    limbs()
    half = math.pi / 2
    ears = lambda r, x: mirror(lambda s: cyl(r, r * 0.85, 0.09, PAINT, s * x, 0, 0, 0.02, rz=-s * half))
    # claude: soft and round, a ring of petals on top
    petals = [pill(0.034, 0.1, PAINT, math.sin(a) * 0.14, 0.4, math.cos(a) * 0.14, 0.024, rx=math.cos(a) * 0.95, rz=-math.sin(a) * 0.95) for a in [k / 8 * TAU for k in range(8)]]
    join("head_claude", blob(0.86, 0.68, 0.62, SHELL, 0, 0.02, 0, 2.7), box(0.62, 0.36, 0.1, GLASS, 0, 0, 0.275, 0.15, 6), *ears(0.12, 0.42), *petals, ball(0.05, LIGHT, 0, 0.4))
    chest("claude", "round", pack("orb"))
    # codex: a boxy little terminal with a hood over the screen
    vents = [box(0.02, 0.03, 0.26, JOINT, s * 0.395, y, -0.04, 0.008) for s in (-1, 1) for y in (-0.12, -0.05, 0.02, 0.09)]
    join("head_codex", box(0.78, 0.6, 0.54, SHELL, 0, 0.02, -0.01, 0.07, 4), box(0.66, 0.42, 0.1, GLASS, 0, 0, 0.275, 0.035, 4), box(0.76, 0.07, 0.16, PAINT, 0, 0.27, 0.31, 0.03),
         box(0.4, 0.05, 0.36, PAINT, 0, 0.335, -0.03, 0.02), cyl(0.014, 0.014, 0.2, JOINT, 0.27, 0.42, -0.12), ball(0.045, LIGHT, 0.27, 0.53, -0.12), *vents)
    chest("codex", "boxy", pack("box"))
    # gemini: a tall egg with two aerials that lean apart
    egg = lathe(smooth([(0, -0.31), (0.16, -0.3), (0.29, -0.23), (0.36, -0.08), (0.355, 0.08), (0.29, 0.25), (0.17, 0.36), (0, 0.4)]), SHELL)
    deep(egg, 0.82)
    aerials = [o for s in (-1, 1) for o in (tube([(s * 0.13, 0.3, 0), (s * 0.17, 0.42, 0), (s * 0.26, 0.52, 0)], 0.014, JOINT), ball(0.055, LIGHT, s * 0.27, 0.54), torus(0.085, 0.012, PAINT, s * 0.27, 0.54, 0, rz=s * 0.5))]
    join("head_gemini", egg, box(0.54, 0.34, 0.13, GLASS, 0, 0, 0.265, 0.16, 6), deep(torus(0.318, 0.024, PAINT, 0, 0.2), 0.82), *mirror(lambda s: ball(0.085, PAINT, s * 0.36, 0, 0, 0.5)), *aerials)
    chest("gemini", "taper", pack("orb"))
    # opencode: an open-fronted helmet with a crest
    dome = lathe(smooth([(0, -0.3), (0.2, -0.3), (0.33, -0.24), (0.4, -0.05), (0.38, 0.13), (0.28, 0.28), (0.13, 0.35), (0, 0.36)]), PAINT)
    deep(dome, 0.8)
    crest = [box(0.07, 0.12, 0.5, SHELL, 0, 0.35, -0.04, 0.03, rx=0.05)]
    join("head_opencode", dome, box(0.62, 0.4, 0.2, SHELL, 0, -0.01, 0.23, 0.1, 5), box(0.54, 0.31, 0.06, GLASS, 0, -0.01, 0.31, 0.07, 5), *crest, *ears(0.1, 0.41), ball(0.042, LIGHT, 0, 0.42, 0.19))
    chest("opencode", "barrel", pack("tank"))
    # aider: a workshop robot with goggles pushed up and a head lamp
    band = deep(torus(0.385, 0.035, JOINT, 0, 0.2), 0.82)
    goggles = [o for s in (-1, 1) for o in (cyl(0.1, 0.1, 0.09, PAINT, s * 0.12, 0.27, 0.3, rx=half - 0.3), cyl(0.075, 0.075, 0.1, GLASS, s * 0.12, 0.272, 0.306, rx=half - 0.3))]
    join("head_aider", deep(cyl(0.38, 0.36, 0.62, SHELL, 0, 0.02, 0, 0.14), 0.8), box(0.56, 0.28, 0.13, GLASS, 0, -0.05, 0.275, 0.08, 5), band, *goggles, *ears(0.11, 0.38), ball(0.05, LIGHT, 0, 0.36))
    chest("aider", "barrel", pack("box"))
    # manager: broad head, a crescent moon standing on it, and a tie
    moon = slab(crescent(0.2), 0.07, LIGHT, 0, 0.62, 0, 0, rx=half)
    tie = slab([(-0.035, 0), (0.035, 0), (0.06, 0.24), (0, 0.3), (-0.06, 0.24)], 0.03, PAINT, 0, 0.61, 0.245, 0.008, rx=half + 0.02)
    join("head_manager", blob(0.92, 0.66, 0.62, SHELL, 0, 0.01, 0, 3.0), box(0.66, 0.36, 0.1, GLASS, 0, -0.01, 0.275, 0.13, 6), deep(cyl(0.3, 0.24, 0.06, PAINT, 0, 0.32), 0.8), *ears(0.13, 0.45), moon, cyl(0.02, 0.02, 0.1, JOINT, 0, 0.38))
    lapels = mirror(lambda s: box(0.11, 0.38, 0.03, JOINT, s * 0.13, 0.47, 0.222, 0.012, rz=-s * 0.32))
    join("tie_tmp", tie, box(0.08, 0.07, 0.05, PAINT, 0, 0.63, 0.24, 0.02))
    chest("manager", "round", [bpy.data.objects["tie_tmp"], *lapels, *pack("orb")])
    # you: headphones, a scarf and a rucksack
    scarf = [torus(0.2, 0.06, PAINT, 0, 0.69, 0), soft(0.12, 0.3, 0.06, PAINT, 0.12, 0.53, 0.24, 0.3, 2, rz=0.12)]
    phones = [torus(0.42, 0.028, JOINT, 0, 0.0, 0, arc=math.pi, rx=half), *mirror(lambda s: cyl(0.15, 0.13, 0.11, PAINT, s * 0.43, 0, 0, 0.03, rz=-s * half)), *mirror(lambda s: torus(0.1, 0.014, LIGHT, s * 0.488, 0, 0, rz=half))]
    join("head_you", blob(0.84, 0.66, 0.62, SHELL, 0, 0.01, 0, 2.8), box(0.6, 0.35, 0.1, GLASS, 0, -0.01, 0.275, 0.14, 6), *phones)
    chest("you", "round", [*scarf, *pack("bag")])
    # anyone else
    join("head_spare", blob(0.84, 0.66, 0.62, SHELL, 0, 0.01, 0, 2.8), box(0.6, 0.35, 0.1, GLASS, 0, -0.01, 0.275, 0.12, 6), *ears(0.11, 0.41), cyl(0.014, 0.014, 0.16, JOINT, 0, 0.38), ball(0.05, LIGHT, 0, 0.48))
    chest("spare", "round", pack("box"))


# --- desks ---------------------------------------------------------------------------------
def desk_parts():
    half = math.pi / 2
    for name, w in (("desk", 2.5), ("desk_manager", 3.0)):
        top = [slab(rounded(w, 1.15, 0.14), 0.075, OAK, 0, 0.99, 0, 0.02), slab(rounded(w - 0.5, 0.5, 0.1), 0.012, DARK, 0, 1.032, -0.2, 0.004)]
        legs = [o for s in (-1, 1) for o in (tube([(s * (w / 2 - 0.2), 0.95, 0.4), (s * (w / 2 - 0.12), 0.5, 0.45), (s * (w / 2 - 0.08), 0.02, 0.48)], 0.036, DARK, taper=0.7),
                                            tube([(s * (w / 2 - 0.2), 0.95, -0.4), (s * (w / 2 - 0.12), 0.5, -0.45), (s * (w / 2 - 0.08), 0.02, -0.48)], 0.036, DARK, taper=0.7),
                                            cyl(0.045, 0.04, 0.03, BRASS, s * (w / 2 - 0.08), 0.015, 0.48), cyl(0.045, 0.04, 0.03, BRASS, s * (w / 2 - 0.08), 0.015, -0.48))]
        drawer = [box(0.52, 0.34, 0.8, WALNUT, w / 2 - 0.5, 0.78, 0, 0.02), *[box(0.46, 0.14, 0.02, OAK, w / 2 - 0.5, 0.7 + k * 0.155, -0.405, 0.008) for k in (0, 1)], *[pill(0.011, 0.12, BRASS, w / 2 - 0.5, 0.7 + k * 0.155, -0.425, rz=half) for k in (0, 1)]]
        front = [box(w - 0.7, 0.4, 0.035, PAINT, 0, 0.74, 0.43, 0.015), *[box(0.012, 0.34, 0.01, JOINT, -0.6 + i * 0.4, 0.74, 0.45, 0.003) for i in range(4)]]
        join(name, *top, *legs, *drawer, *front)
    # laptop: keys facing the agent (away from the viewer), lid towards the viewer
    keys = [box(0.062, 0.01, 0.045, DARK, -0.33 + i * 0.073, 1.066, -0.14 + j * 0.056, 0.005, 1) for i in range(10) for j in range(4)]
    lid = [box(0.88, 0.57, 0.028, STEEL, 0, 1.325, 0.235, 0.013, rx=0.2)]
    join("laptop", slab(rounded(0.88, 0.58, 0.05), 0.026, STEEL, 0, 1.048, -0.06, 0.006), *keys, box(0.26, 0.004, 0.14, DARK, 0, 1.063, -0.25, 0.002), *lid, pill(0.014, 0.7, DARK, 0, 1.06, 0.19, rz=half))
    join("laptop_screen", box(0.8, 0.49, 0.004, SCREEN, 0, 1.327, 0.219, 0.002, 1, rx=0.2))
    moon = crescent(0.075)
    join("laptop_mark", slab(moon, 0.006, LIGHT, 0, 1.33, 0.2515, 0, rx=half + 0.2))
    # lamp
    join("lamp", lathe([(0, 0), (0.17, 0), (0.175, 0.02), (0.15, 0.045), (0.03, 0.055), (0, 0.055)], DARK, 0, 1.03), tube([(0, 1.07, 0), (0.09, 1.3, 0), (0.1, 1.5, 0)], 0.019, BRASS), ball(0.036, DARK, 0.1, 1.51),
         tube([(0.1, 1.51, 0), (-0.08, 1.74, 0), (-0.28, 1.86, 0)], 0.017, BRASS), ball(0.032, DARK, -0.28, 1.865))
    shade = lathe([(0.05, 0.13), (0.075, 0.12), (0.1, 0.05), (0.21, -0.1), (0.222, -0.105), (0.205, -0.085), (0.09, 0.05), (0.05, 0.09)], PAINT)
    at(shade, -0.33, 1.83, 0, rz=-0.45)
    join("lamp_shade", shade)
    join("lamp_bulb", ball(0.062, LIGHT, -0.36, 1.79, 0))
    # small things
    mug = [lathe([(0, 0), (0.058, 0), (0.066, 0.012), (0.07, 0.15), (0.063, 0.15), (0.058, 0.03), (0, 0.025)], PAINT, 0, 1.03), torus(0.042, 0.011, PAINT, 0.082, 1.108, 0, rx=half), cyl(0.06, 0.06, 0.006, SOIL, 0, 1.155)]
    join("mug", *mug)
    rnd = random.Random(4)
    join("papers", *[box(0.36, 0.007, 0.48, PAPER, rnd.uniform(-0.02, 0.02), 1.032 + i * 0.008, rnd.uniform(-0.02, 0.02), 0.002, 1, ry=rnd.uniform(-0.12, 0.12)) for i in range(5)], pill(0.011, 0.2, PAINT, 0.08, 1.082, 0.02, rx=half, ry=0.5))
    # chair
    star = [o for k in range(5) for o in (tube([(0, 0.11, 0), (math.sin(k / 5 * TAU) * 0.18, 0.1, math.cos(k / 5 * TAU) * 0.18), (math.sin(k / 5 * TAU) * 0.33, 0.07, math.cos(k / 5 * TAU) * 0.33)], 0.026, DARK, taper=0.7), ball(0.04, JOINT, math.sin(k / 5 * TAU) * 0.34, 0.04, math.cos(k / 5 * TAU) * 0.34))]
    back = soft(0.5, 0.46, 0.1, PAINT, 0, 0.9, -0.38, 0.5, rx=-0.12)
    for v in back.data.vertices:  # curve it round the sitter
        v.co.y -= v.co.x ** 2 * 0.9
    join("chair", *star, cyl(0.035, 0.035, 0.3, STEEL, 0, 0.25), cyl(0.1, 0.13, 0.05, DARK, 0, 0.39), soft(0.58, 0.12, 0.54, PAINT, 0, 0.455, 0.0, 0.3), tube([(0, 0.4, -0.2), (0, 0.45, -0.36), (0, 0.75, -0.44)], 0.024, DARK), back)


# --- plants --------------------------------------------------------------------------------
def pot(style):
    if style == 0:
        return [lathe([(0, 0), (0.27, 0), (0.3, 0.03), (0.4, 0.55), (0.42, 0.6), (0.38, 0.61), (0.36, 0.55), (0, 0.52)], CREAM), torus(0.352, 0.012, BRASS, 0, 0.3), cyl(0.35, 0.35, 0.03, SOIL, 0, 0.54)]
    if style == 1:
        legs = [cyl(0.018, 0.024, 0.3, OAK, math.sin(a) * 0.28, 0.14, math.cos(a) * 0.28, rx=-math.cos(a) * 0.12, rz=math.sin(a) * 0.12) for a in [k / 4 * TAU + 0.4 for k in range(4)]]
        return [lathe([(0, 0.2), (0.2, 0.2), (0.3, 0.26), (0.36, 0.42), (0.33, 0.62), (0.3, 0.63), (0.31, 0.55), (0, 0.54)], TERRA), cyl(0.3, 0.3, 0.03, SOIL, 0, 0.555), *legs]
    return [lathe([(0, 0), (0.29, 0), (0.33, 0.05), (0.33, 0.5), (0.3, 0.53), (0.28, 0.5), (0, 0.48)], DARK), *[torus(0.332, 0.012, BRASS, 0, y) for y in (0.12, 0.42)], cyl(0.28, 0.28, 0.03, SOIL, 0, 0.485)]


def grow(ob, x, y, z, yaw, pitch):
    return at(ob, x, y, z, rx=-pitch, ry=yaw)


def plants():
    r = random.Random(11)
    # monstera: long stalks, wide split leaves
    parts = []
    for i in range(13):
        a, high = i * 2.4, 0.95 + (i % 5) * 0.2
        ex, ez = math.sin(a) * (0.26 + 0.05 * (i % 3)), math.cos(a) * (0.26 + 0.05 * (i % 3))
        parts.append(tube([(ex * 0.2, 0.55, ez * 0.2), (ex * 0.35, 0.55 + high * 0.45, ez * 0.35), (ex, 0.5 + high, ez)], 0.014, LEAF1, taper=0.7))
        parts.append(grow(leaf(0.62 + r.random() * 0.16, 0.52, LEAF1 if i % 3 else LEAF2, 0.18, 0.75, 6), ex, 0.5 + high, ez, a, 0.25 + r.random() * 0.3))
    join("plant_monstera_leaves", *parts, empty_at=(0, 0.55, 0)); join("plant_monstera", *pot(0))
    # snake plant: upright blades
    parts = []
    for i in range(15):
        a, k = i * 2.4, 0.05 + 0.018 * i
        b = leaf(0.85 + r.random() * 0.55, 0.15, LEAF2 if i % 3 else LEAF3, 0.35, -0.05)
        parts.append(grow(b, math.sin(a) * k * 0.7, 0.5, math.cos(a) * k * 0.7, a, 1.4 - k * 0.9))
    join("plant_snake_leaves", *parts, empty_at=(0, 0.5, 0)); join("plant_snake", *pot(1))
    # fig tree: trunk, branches, a round crown
    parts = [tube([(0, 0.45, 0), (0.05, 0.9, 0.02), (-0.04, 1.35, 0), (0.02, 1.75, 0.02)], 0.036, WALNUT, taper=0.55)]
    tips = [(0.02, 1.75, 0.02)]
    for i in range(6):
        a, y = i * 2.4, 1.15 + i * 0.1
        tip = (math.sin(a) * 0.36, y + 0.36, math.cos(a) * 0.36); tips.append(tip)
        parts.append(tube([(0, y, 0), (tip[0] * 0.5, y + 0.12, tip[2] * 0.5), tip], 0.016, WALNUT, taper=0.5))
    for t in tips:
        for j in range(9):
            a = j * 2.4 + t[0] * 7
            parts.append(grow(leaf(0.3 + r.random() * 0.1, 0.2, (LEAF1, LEAF3, LEAF2)[j % 3], 0.2, 0.5), t[0] + math.sin(a) * 0.05, t[1] - 0.16 + j * 0.045, t[2] + math.cos(a) * 0.05, a, 0.15 + j * 0.1))
    join("plant_fig_leaves", *parts, empty_at=(0, 0.5, 0)); join("plant_fig", *pot(2))
    # desk succulent
    ros = [grow(leaf(0.12 - k * 0.012, 0.055, LEAF3 if k % 2 else LEAF1, 0.3, -0.1), 0, 1.125 + k * 0.006, 0, i / 7 * TAU + k * 0.45, 0.3 + k * 0.28) for k in range(4) for i in range(7)]
    join("succulent", lathe([(0, 0), (0.06, 0), (0.085, 0.09), (0.075, 0.095), (0, 0.085)], TERRA, 0, 1.03), *ros)
    # they breathe a little: a slow sway, played on a loop by the page
    for name, turn, length in (("plant_monstera_leaves", 0.022, 150), ("plant_snake_leaves", 0.012, 190), ("plant_fig_leaves", 0.018, 170)):
        ob = bpy.data.objects[name]; ob.rotation_mode = "XYZ"
        for f in range(0, length + 1, 10):
            t = f / length * TAU
            ob.rotation_euler = (math.sin(t) * turn, math.cos(t * 2) * turn * 0.4, math.sin(t + 1) * turn * 0.8)
            ob.keyframe_insert("rotation_euler", frame=f)
        ob.animation_data.action.name = f"sway_{name}"


# --- the check machine ---------------------------------------------------------------------
def machine():
    half = math.pi / 2
    body = [box(1.5, 0.16, 1.0, DARK, 0, 0.09, 0, 0.04), box(1.44, 1.95, 0.84, CREAM, 0, 1.13, 0, 0.13, 6), box(1.46, 0.12, 0.86, PANEL, 0, 0.36, 0, 0.03),
            box(1.16, 0.88, 0.06, DARK, 0, 1.5, 0.415, 0.09, 5),  # screen surround
            box(1.02, 0.1, 0.12, DARK, 0, 0.82, 0.4, 0.03),  # paper slot
            box(0.92, 0.03, 0.34, STEEL, 0, 0.68, 0.53, 0.01, rx=0.18), *mirror(lambda s: box(0.02, 0.09, 0.34, STEEL, s * 0.46, 0.71, 0.53, 0.008, rx=0.18))]
    body += [box(0.03, 0.03, 0.44, DARK, s * 0.722, 0.75 + k * 0.09, 0, 0.01) for s in (-1, 1) for k in range(5)]
    body += [cyl(0.045, 0.045, 0.03, BRASS, 0.56, 1.02, 0.43, rx=half), cyl(0.3, 0.27, 0.07, DARK, 0, 2.13)]
    body += [o for s in (-1, 1) for o in (tube([(s * 0.5, 2.1, -0.15), (s * 0.5, 2.32, -0.15), (s * 0.3, 2.38, -0.2), (s * 0.12, 2.2, -0.2)], 0.035, BRASS),)]
    join("machine", *body)
    join("machine_dome", lathe([(0.23, 0), (0.232, 0.05), (0.2, 0.16), (0.12, 0.24), (0, 0.27)], BEACON, 0, 2.16))
    # parts that move while a check runs: rollers in the slot, a scan bar, a turning reflector
    join("machine_roller", cyl(0.035, 0.035, 0.9, STEEL, 0, 0, 0, 0.005, 12, rz=half), *[cyl(0.045, 0.045, 0.06, JOINT, x, 0, 0, 0.01, 10, rz=half) for x in (-0.3, 0, 0.3)]).location = P(0, 0.775, 0.45)
    join("machine_reflector", box(0.17, 0.1, 0.012, STEEL, 0, 0, 0.05, 0.004), cyl(0.02, 0.02, 0.16, DARK, 0, -0.01)).location = P(0, 2.25, 0)
    join("machine_paper", box(0.6, 0.006, 0.5, PAPER, 0, 0, 0, 0.002)).location = P(0, 0.79, 0.35)
    for name, path, keys in (("machine_roller", "rotation_euler", [(0, (0, 0, 0)), (30, (TAU, 0, 0))]), ("machine_reflector", "rotation_euler", [(0, (0, 0, 0)), (30, (0, 0, TAU))]),
                             ("machine_paper", "location", [(0, P(0, 0.8, 0.95)), (18, P(0, 0.79, 0.3)), (30, P(0, 0.79, 0.12))])):
        ob = bpy.data.objects[name]; ob.rotation_mode = "XYZ"
        for f, v in keys:
            setattr(ob, path, v); ob.keyframe_insert(path, frame=f)
        for c in ob.animation_data.action.fcurves:
            for k in c.keyframe_points:
                k.interpolation = "LINEAR"
        ob.animation_data.action.name = f"scan_{name}"


# --- the room (its light is baked) ---------------------------------------------------------
WX, WZ0, WZ1, H = 12.05, -7.5, 7.1, 6.4
WIN = (-4.6, 1.8, 1.55, 5.3)  # z from, z to, y from, y to


def planks():
    rnd, obs = random.Random(3), []
    tones = [mat(f"plank{i}", c, 0.48) for i, c in enumerate(("#8f6342", "#9b6d49", "#a6764f", "#865b3c", "#94694a"))]
    z, row = WZ0, 0
    while z < WZ1 - 0.01:
        x = -WX - rnd.uniform(0, 2.6)
        while x < WX:
            w = rnd.uniform(2.2, 3.6)
            a, b = max(x, -WX), min(x + w, WX)
            if b - a > 0.03:
                obs.append(box(b - a - 0.012, 0.06, 0.486 - 0.01, rnd.choice(tones), (a + b) / 2, -0.03, z + 0.243, 0.008, 1))
            x += w
        z += 0.4867; row += 1
    return obs


def room():
    half = math.pi / 2
    o = planks()
    o += [box(24.6, 0.5, 14.9, WALNUT, 0, -0.32, -0.2, 0.12, 4)]
    # back wall with panelling, side wall with the window
    o += [box(24.4, H, 0.3, WALL, 0, H / 2, -7.65, 0.02, 1), box(24.1, 0.09, 0.1, CREAM, 0, 1.52, -7.46, 0.02), box(24.1, 0.24, 0.08, CREAM, 0, 0.12, -7.46, 0.02), box(24.1, 1.3, 0.03, PANEL, 0, 0.88, -7.49, 0.005, 1), box(24.5, 0.12, 0.42, CREAM, 0, H + 0.03, -7.64, 0.03)]
    o += [box(0.05, 1.18, 0.03, WALL, -11.4 + i * 1.2, 0.88, -7.468, 0.008, 1) for i in range(20)]
    a, b, low, high = WIN; x = -12.15
    o += [box(0.3, H, a + 7.8, WALL, x, H / 2, (a - 7.8) / 2, 0.02, 1), box(0.3, H, 7.1 - b, WALL, x, H / 2, (b + 7.1) / 2, 0.02, 1), box(0.3, low, b - a, WALL, x, low / 2, (a + b) / 2, 0.02, 1), box(0.3, H - high, b - a, WALL, x, (H + high) / 2, (a + b) / 2, 0.02, 1)]
    o += [box(0.42, 0.12, 14.7, CREAM, x, H + 0.03, -0.3, 0.03), box(0.08, 0.24, 14.5, CREAM, -11.96, 0.12, -0.25, 0.02)]
    o += [box(0.22, high - low, 0.1, CREAM, x + 0.02, (low + high) / 2, z, 0.02) for z in (a, a + (b - a) / 3, a + (b - a) * 2 / 3, b)]
    o += [box(0.22, 0.1, b - a, CREAM, x + 0.02, y, (a + b) / 2, 0.02) for y in (low, low + 2.5, high)]
    o += [box(0.1, 0.16, b - a + 0.5, CREAM, -11.95, high + 0.1, (a + b) / 2, 0.02), box(0.62, 0.1, b - a + 0.6, OAK, -11.78, low - 0.03, (a + b) / 2, 0.03)]
    o += [box(0.1, high - low + 0.2, 0.16, CREAM, -11.95, (low + high) / 2, z, 0.02) for z in (a - 0.12, b + 0.12)]
    # rugs, two tones with a fringe
    for w, d, x, z, c1, c2 in ((6.4, 3.9, 0, -4.2, RUG1, RUG2), (5.6, 3.7, -8.6, -4.3, RUG3, RUG4)):
        o += [slab(rounded(w, d, 0.35), 0.03, c1, x, 0.015, z, 0.01), slab(rounded(w - 0.5, d - 0.5, 0.25), 0.032, c2, x, 0.017, z, 0.004), slab(rounded(w - 0.66, d - 0.66, 0.2), 0.034, c1, x, 0.019, z, 0.004)]
        o += [slab([(0, 0.2), (0.2, 0), (0, -0.2), (-0.2, 0)], 0.036, c2, x + dx, 0.021, z, 0.004) for dx in [k * 0.62 - (w - 1.6) / 2 for k in range(int((w - 1.6) / 0.62) + 1)]]
        o += [box(0.012, 0.01, 0.12, CLOTH3, x + s * (w / 2 + 0.04), 0.01, z - d / 2 + 0.35 + k * 0.1, 0.003, 1, ry=half) for s in (-1, 1) for k in range(int((d - 0.7) / 0.1) + 1)]
    # whiteboard frame and tray; the page draws the board itself
    o += [box(10.9, 4.1, 0.08, DARK, -0.45, 3.98, -7.46, 0.03)]
    o += [box(11.1, 0.12, 0.16, STEEL, -0.45, y, -7.42, 0.03) for y in (1.93, 6.03)] + [box(0.12, 4.2, 0.16, STEEL, -0.45 + s * 5.5, 3.98, -7.42, 0.03) for s in (-1, 1)]
    o += [box(3.2, 0.05, 0.24, STEEL, -0.45, 1.88, -7.28, 0.02)] + [pill(0.024, 0.22, m, -1.2 + i * 0.32, 1.935, -7.27, rz=half) for i, m in enumerate((RED, BLUE, TEAL))] + [box(0.3, 0.09, 0.12, DARK, 0.6, 1.95, -7.27, 0.02)]
    sofa(o)
    # coffee table with a magazine and cups
    o += [slab([(0.95 * math.cos(t), 0.52 * math.sin(t)) for t in [k / 40 * TAU for k in range(40)]], 0.06, OAK, -8.6, 0.46, -3.1, 0.02)]
    o += [tube([(-8.6 + sx * 0.5, 0.45, -3.1 + sz * 0.24), (-8.6 + sx * 0.62, 0.2, -3.1 + sz * 0.3), (-8.6 + sx * 0.68, 0.02, -3.1 + sz * 0.33)], 0.028, WALNUT, taper=0.6) for sx in (-1, 1) for sz in (-1, 1)]
    o += [box(0.34, 0.02, 0.44, BLUE, -8.95, 0.5, -3.05, 0.005, ry=0.3), box(0.33, 0.02, 0.43, CLOTH3, -8.93, 0.52, -3.06, 0.005, ry=0.1)]
    for cx, cz, m in ((-8.3, -3.22, TERRA), (-8.05, -2.95, CREAM)):
        o += [lathe([(0, 0), (0.05, 0), (0.07, 0.03), (0.075, 0.12), (0.066, 0.12), (0.055, 0.03), (0, 0.02)], m, cx, 0.49, cz)]
    # floor lamp behind the sofa's end
    o += [cyl(0.26, 0.24, 0.05, DARK, -11.3, 0.025, -4.3), tube([(-11.3, 0.03, -4.3), (-11.3, 1.6, -4.3), (-11.25, 2.5, -4.3), (-10.95, 2.85, -4.3)], 0.025, BRASS)]
    # coffee corner by the window side
    kitchen(o)
    # shelves
    rnd = random.Random(8)
    for y in (2.35, 3.45, 4.55):
        o += [box(2.7, 0.08, 0.46, OAK, 7.35, y, -7.24, 0.015), *[tube([(7.35 + s * 1.1, y - 0.04, -7.45), (7.35 + s * 1.1, y - 0.2, -7.4), (7.35 + s * 1.1, y - 0.05, -7.12)], 0.014, BRASS) for s in (-1, 1)]]
        bx, gap = 6.1, rnd.choice((0, 1, 2))
        while bx < 8.45:
            if rnd.random() < 0.1:
                bx += 0.25; continue
            w, h = 0.07 + rnd.random() * 0.09, 0.45 + rnd.random() * 0.28
            m = rnd.choice((TERRA, TEAL, CREAM, BLUE, BRASS, RED, PANEL))
            lean = 0.16 if rnd.random() < 0.1 else 0
            o += [box(w, h, 0.31, m, bx + w / 2 + lean * h / 2, y + 0.04 + h / 2, -7.23, 0.012, 2, rz=-lean), box(w + 0.003, 0.03, 0.312, BRASS if m is not BRASS else DARK, bx + w / 2 + lean * h * 0.8, y + 0.04 + h * 0.8, -7.23, 0.004, 1, rz=-lean)]
            bx += w + 0.008 + lean * h
    # door
    o += [box(1.95, 4.15, 0.12, CREAM, 10.2, 2.07, -7.47, 0.03), box(1.62, 3.9, 0.1, BRICK, 10.2, 1.95, -7.42, 0.02)]
    for dy, h in ((0.95, 1.3), (2.75, 1.7)):
        o += [box(1.2, h, 0.03, WALNUT, 10.2, dy, -7.372, 0.012), box(1.1, h - 0.1, 0.03, BRICK, 10.2, dy, -7.362, 0.03)]
    o += [cyl(0.05, 0.05, 0.02, BRASS, 9.58, 1.8, -7.36, rx=half), ball(0.06, BRASS, 9.58, 1.8, -7.29)]
    # clock over the door, hands drawn at ten past ten
    o += [cyl(0.42, 0.42, 0.08, BRASS, 10.2, 5.05, -7.45, rx=half), cyl(0.37, 0.37, 0.09, PAPER, 10.2, 5.05, -7.44, rx=half)]
    o += [box(0.025, 0.05, 0.02, DARK, 10.2 + math.sin(t) * 0.31, 5.05 + math.cos(t) * 0.31, -7.39, 0.004, 1, rz=-t) for t in [k / 12 * TAU for k in range(12)]]
    o += [box(0.03, 0.2, 0.02, DARK, 10.2 - 0.075, 5.05 + 0.06, -7.385, 0.006, 1, rz=0.9), box(0.022, 0.28, 0.02, DARK, 10.2 + 0.115, 5.05 + 0.07, -7.38, 0.006, 1, rz=-1.05)]
    # pictures on the left wall
    for z, m in ((4.0, TERRA), (5.6, TEAL)):
        o += [box(0.06, 1.3, 1.05, OAK, -11.97, 3.3, z, 0.02), box(0.03, 1.1, 0.85, PAPER, -11.93, 3.3, z, 0.004, 1), cyl(0.26, 0.26, 0.02, m, -11.91, 3.42, z, rz=half), box(0.02, 0.24, 0.7, PANEL, -11.91, 2.95, z, 0.01)]
    return join("room", *o)


def sofa(o):
    """Faces the viewer: seat top 0.5, front edge at z -4.93."""
    x, z = -8.6, -5.75
    o += [box(4.5, 0.2, 1.5, CLOTH, x, 0.24, z + 0.05, 0.08, 5), soft(4.7, 0.95, 0.42, CLOTH, x, 0.82, z - 0.72, 0.15)]
    o += [soft(0.42, 0.62, 1.55, CLOTH, x + s * 2.32, 0.52, z + 0.03, 0.15) for s in (-1, 1)]
    o += [soft(1.4, 0.22, 1.28, CLOTH, x + k * 1.41, 0.41, z + 0.12, 0.25) for k in (-1, 0, 1)]
    o += [soft(1.36, 0.62, 0.26, CLOTH, x + k * 1.41, 0.82, z - 0.47, 0.6, rx=-0.16) for k in (-1, 0, 1)]
    o += [soft(0.5, 0.5, 0.2, CLOTH2, x - 1.9, 0.78, z - 0.1, 0.9, 3, 1.7, rx=-0.3, rz=0.2), soft(0.46, 0.46, 0.2, CLOTH3, x + 1.9, 0.76, z - 0.1, 0.9, 3, 1.7, rx=-0.3, rz=-0.25)]
    o += [cyl(0.03, 0.04, 0.15, WALNUT, x + sx * 2.1, 0.075, z + sz * 0.6) for sx in (-1, 1) for sz in (-1, 1)]


def kitchen(o):
    half = math.pi / 2
    x, z = -11.45, 3.6
    o += [box(0.95, 0.95, 2.7, CREAM, x, 0.53, z, 0.03), box(0.85, 0.1, 2.6, DARK, x, 0.05, z, 0.01), box(1.05, 0.07, 2.85, OAK, x + 0.02, 1.04, z, 0.02)]
    for k in (-1, 0, 1):
        o += [box(0.03, 0.78, 0.82, PANEL, x + 0.485, 0.55, z + k * 0.88, 0.015), pill(0.012, 0.16, BRASS, x + 0.52, 0.8, z + k * 0.88, rx=half)]
    m = z - 0.6  # coffee machine
    o += [box(0.62, 0.72, 0.62, RED, x - 0.03, 1.44, m, 0.08, 5), box(0.36, 0.09, 0.56, DARK, x + 0.32, 1.12, m, 0.02), box(0.3, 0.16, 0.58, RED, x + 0.36, 1.71, m, 0.05), cyl(0.045, 0.03, 0.12, STEEL, x + 0.38, 1.58, m),
          pill(0.02, 0.16, DARK, x + 0.52, 1.55, m, rz=half), *[cyl(0.028, 0.028, 0.02, BRASS, x + 0.515, 1.72, m + d, rz=half) for d in (-0.16, 0, 0.16)], cyl(0.09, 0.12, 0.2, GLASS, x - 0.05, 1.89, m)]
    for dz in (0.15, 0.38, 0.61):
        o += [lathe([(0, 0), (0.055, 0), (0.072, 0.03), (0.078, 0.13), (0.068, 0.13), (0.058, 0.03), (0, 0.02)], (TERRA, TEAL, CREAM)[int(dz * 4) % 3], x + 0.15, 1.075, z + dz)]
    o += [lathe([(0, 0), (0.11, 0), (0.13, 0.05), (0.13, 0.26), (0.1, 0.3), (0, 0.31)], CLOTH3, x - 0.15, 1.075, z + 1.0), ball(0.03, OAK, x - 0.15, 1.4, z + 1.0)]


# --- light and bake ------------------------------------------------------------------------
def lamp(kind, x, y, z, power, color, size=0.3, toward=None):
    d = bpy.data.lights.new("l", kind)
    d.energy, d.color = power, srgb(color)[:3]
    if kind == "AREA":
        d.shape, d.size, d.size_y = "RECTANGLE", size[0], size[1]
    elif kind == "SUN":
        d.angle = size
    else:
        d.shadow_soft_size = size
    ob = bpy.data.objects.new("l", d); scene.collection.objects.link(ob)
    ob.location = P(x, y, z)
    if toward:
        ob.rotation_euler = (P(*toward) - P(x, y, z)).to_track_quat("-Z", "Y").to_euler()
    return ob


def bake(ob):
    me = ob.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")       # not used; three.js reads the light from the second set
    me.uv_layers.new(name="light"); me.uv_layers.active_index = 1; me.uv_layers["light"].active = True
    bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True); bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0006, area_weight=0.0, correct_aspect=True)
    bpy.ops.uv.select_all(action="SELECT"); bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(margin=0.0008, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    size = 1024 if QUICK else 4096
    img = bpy.data.images.new("light", size, size, float_buffer=True)
    for m in me.materials:
        n = m.node_tree.nodes.new("ShaderNodeTexImage"); n.image = img; n.select = True; m.node_tree.nodes.active = n
    # stand-ins for things the page adds, so the room has their contact shadows too
    ghosts = [box(1.5, 2.1, 1.0, CREAM, 4.75, 1.05, -5.6, 0.1)]
    for px, pz in ((-11.2, -2.4), (6.05, -6.9), (11.1, 1.6)):
        ghosts += [cyl(0.3, 0.4, 0.6, CREAM, px, 0.3, pz), ball(0.65, LEAF1, px, 1.4, pz)]
    lamp("SUN", -22, 13, -3.4, 2.6, "#a9c4ff", 0.02, (-5, 0, -0.6))
    lamp("AREA", -11.6, 3.4, -1.4, 160, "#8fb0ff", (6, 3.6), (0, 1, 0))
    lamp("AREA", 3, 11, 9, 1150, "#ffe2bd", (13, 8), (0, 0, -2))
    lamp("POINT", -10.85, 2.75, -4.3, 95, "#ffb768", 0.22)
    lamp("POINT", 7.35, 5.9, -6.4, 45, "#ffc98a", 0.2)
    lamp("POINT", -11.0, 2.6, 3.6, 40, "#ffc98a", 0.2)
    lamp("AREA", -0.45, 6.3, -6.7, 60, "#ffe9cc", (9, 0.2), (-0.45, 3.6, -7.5))
    w = bpy.data.worlds.new("w"); w.use_nodes = True; scene.world = w
    w.node_tree.nodes["Background"].inputs[0].default_value = srgb("#7f95b8"); w.node_tree.nodes["Background"].inputs[1].default_value = 0.22
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"  # Blender 4.2 crashes on the Mac's graphics chip here
    scene.cycles.samples = 48 if QUICK else 320
    scene.cycles.max_bounces = 6
    scene.render.bake.use_pass_direct = scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    scene.render.bake.margin = 6
    bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True); bpy.context.view_layer.objects.active = ob
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"})
    if not QUICK:
        size = 2048
        img.scale(size, size)
    # denoise and save, halved in strength so bright spots fit into an ordinary picture
    scene.use_nodes = True
    t = scene.node_tree; t.nodes.clear()
    i, d, mul, c = t.nodes.new("CompositorNodeImage"), t.nodes.new("CompositorNodeDenoise"), t.nodes.new("CompositorNodeMixRGB"), t.nodes.new("CompositorNodeComposite")
    i.image = img; mul.blend_type = "MULTIPLY"; mul.inputs[0].default_value = 1; mul.inputs[2].default_value = (0.5, 0.5, 0.5, 1)
    t.links.new(i.outputs[0], d.inputs[0]); t.links.new(d.outputs[0], mul.inputs[1]); t.links.new(mul.outputs[0], c.inputs[0])
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scene.collection.objects.link(cam); scene.camera = cam
    scene.render.resolution_x = scene.render.resolution_y = size; scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "WEBP"; scene.render.image_settings.quality = 88
    scene.render.filepath = os.path.join(OUT, "light.webp")
    scene.cycles.samples = 1
    bpy.ops.render.render(write_still=True)
    for g in ghosts:
        bpy.data.objects.remove(g)
    for m in me.materials:
        for n in [n for n in m.node_tree.nodes if n.type == "TEX_IMAGE"]:
            m.node_tree.nodes.remove(n)


def export(name, obs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    path = os.path.join(OUT, f"{name}.glb")
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_yup=True, export_apply=False, export_animations=True,
                              export_animation_mode="ACTIONS", export_optimize_animation_size=True, export_cameras=False, export_lights=False,
                              export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=7,
                              export_draco_position_quantization=14, export_draco_normal_quantization=9, export_draco_texcoord_quantization=14)
    print("wrote", path, os.path.getsize(path) // 1024, "KB")


robots(); desk_parts(); plants(); machine()
things = [o for o in scene.objects if o.type == "MESH"]
for o in things:  # nothing on these is textured
    while o.data.uv_layers:
        o.data.uv_layers.remove(o.data.uv_layers[0])
print("triangles", {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in things})
export("things", things)
if "things" in sys.argv:
    sys.exit()
for o in things:
    bpy.data.objects.remove(o)
r = room()
print("room triangles", sum(len(p.vertices) - 2 for p in r.data.polygons))
bake(r)
export("room", [r])
