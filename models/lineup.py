# Renders the agents side by side for the landing page, from the exported models.
#   blender -b --factory-startup -P models/lineup.py -- OUT.png [samples]
import math, os, sys
import bpy
from mathutils import Vector

out, samples = os.path.abspath(sys.argv[sys.argv.index("--") + 1]), int((sys.argv[sys.argv.index("--") + 2:] or [160])[0])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "noctis", "web", "models", "things.glb"))
scene, parts = bpy.context.scene, {o.name: o for o in bpy.context.scene.objects}
for o in parts.values():
    o.hide_render = True
P = lambda x, y, z: Vector((x, -z, y))


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c] + [1]


def paint(name, color):
    m = next(m for m in bpy.data.materials if m.name == "paint").copy()
    m.name = f"paint_{name}"
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = srgb(color)
    return m


def put(part, parent, at, mat, turn=(0, 0, 0)):
    o = parts[part].copy(); o.data = parts[part].data.copy(); o.hide_render = False
    scene.collection.objects.link(o)
    o.animation_data_clear(); o.parent = parent; o.location = P(*at); o.rotation_mode = "XYZ"; o.rotation_euler = turn
    for i, m in enumerate(o.data.materials):
        if m.name == "paint":
            o.data.materials[i] = mat
    return o


def group(parent, at, turn=(0, 0, 0)):
    e = bpy.data.objects.new("e", None); scene.collection.objects.link(e)
    e.parent = parent; e.location = P(*at); e.rotation_euler = turn
    return e


glow = bpy.data.materials.new("glow"); glow.use_nodes = True
b = glow.node_tree.nodes["Principled BSDF"]; b.inputs["Emission Color"].default_value = (1, 1, 1, 1); b.inputs["Emission Strength"].default_value = 3

# pose: (lean of each shoulder forward, out), elbow; turn of the head
CAST = [("claude", "#e07a4f", (-0.25, 2.35), (0.15, 0.12), -0.25, 0.1), ("codex", "#2fae95", (0.1, 0.12), (0.1, 0.12), -0.3, -0.12), ("gemini", "#5a8df0", (0.1, 0.15), (0.05, 0.7), -0.3, 0.16),
        ("opencode", "#dba52e", (0.1, 0.2), (0.1, 0.2), -0.5, -0.1), ("aider", "#86b049", (0.15, 0.12), (-0.25, 2.3), -0.25, 0.12)]
for i, (name, color, right, left, bend, look) in enumerate(CAST):
    m = paint(name, color)
    root = group(None, ((i - 2) * 1.62, 0.86, 0 if i % 2 else 0.35), (0, 0, (2 - i) * 0.09))
    put("hips", root, (0, 0, 0), m)
    put(f"chest_{name}", root, (0, 0, 0), m)
    head = group(root, (0, 1.02, 0), (0.05, look * 0.5, look))
    put(f"head_{name}", head, (0, 0, 0), m)
    for x in (-0.13, 0.13):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=24, ring_count=16)
        eye = bpy.context.object; eye.scale = (0.042, 0.02, 0.08); eye.parent = head
        eye.location = P(x, -0.05 if name == "aider" else 0, 0.335); eye.data.materials.append(glow)
        bpy.ops.object.shade_smooth()
    for s, (swing, out_) in ((-1, right), (1, left)):
        arm = group(root, (s * 0.37, 0.56, 0), (swing, -s * out_, 0))
        put("upper", arm, (0, 0, 0), m)
        elbow = group(arm, (0, -0.29, 0), (bend, 0, 0))
        put("fore", elbow, (0, 0, 0), m); put("hand", elbow, (0, 0, 0), m)
        leg = group(root, (s * 0.14, 0, 0), (0, -s * 0.03, 0))
        put("thigh", leg, (0, 0, 0), m)
        knee = group(leg, (0, -0.4, 0)); put("shin", knee, (0, 0, 0), m); put("foot", knee, (0, -0.4, 0), m)

bpy.ops.mesh.primitive_plane_add(size=60); floor = bpy.context.object; floor.is_shadow_catcher = True
for at, power, size, color in (((-5, 6, 6), 620, 4, "#ffd9a8"), ((6, 4, 5), 260, 4, "#a9c6ff"), ((0, 5, -5), 700, 5, "#ffc27a"), ((0, 2, 9), 120, 6, "#ffffff")):
    d = bpy.data.lights.new("l", "AREA"); d.energy, d.size, d.color = power, size, srgb(color)[:3]
    o = bpy.data.objects.new("l", d); scene.collection.objects.link(o); o.location = P(*at)
    o.rotation_euler = (P(0, 1, 0) - P(*at)).to_track_quat("-Z", "Y").to_euler()
w = bpy.data.worlds.new("w"); w.use_nodes = True; scene.world = w; w.node_tree.nodes["Background"].inputs[0].default_value = srgb("#4a5b78"); w.node_tree.nodes["Background"].inputs[1].default_value = 0.35
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); scene.collection.objects.link(cam); scene.camera = cam
cam.data.lens = 70; cam.location = P(0, 1.75, 17.4); cam.rotation_euler = (P(0, 1.2, 0) - cam.location).to_track_quat("-Z", "Y").to_euler()
r = scene.render
r.engine = "CYCLES"; scene.cycles.device = "CPU"; scene.cycles.samples = samples; scene.cycles.use_denoising = True
r.film_transparent = True; r.resolution_x, r.resolution_y = 2400, 900; r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGBA"
r.threads_mode = "FIXED"; r.threads = 5
scene.view_settings.view_transform = "AgX"; scene.view_settings.look = "AgX - Medium High Contrast"
r.filepath = out
bpy.ops.render.render(write_still=True)
