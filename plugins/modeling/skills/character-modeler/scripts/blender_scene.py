"""Blender-side helpers for character-modeler: scene setup, reference boards, renders, saves.

Runs only inside Blender (it imports bpy). Two ways to use it:

  Headless, one command per step:
    blender --background --python blender_scene.py -- setup --run-dir RUN --height 1.8
    blender --background RUN/iterations/03/model.blend --python blender_scene.py -- render --out RUN/iterations/03/renders
    blender --background RUN/iterations/03/model.blend --python blender_scene.py -- export --out RUN/final/hero.glb

  Live session (Blender MCP "execute code" tool): load the functions once, then call them:
    exec(open("<skill_dir>/scripts/blender_scene.py").read()); setup_scene("RUN", height=1.8)
    render_views("RUN/iterations/03/renders")

Conventions (the playbook relies on them): Z up, metres, feet on Z=0, the character
centred on X=0 and facing -Y (Blender's front view), every character object in the
collection "Character", reference boards in "References" (never rendered).
"""
import json, math, os, sys

import bpy
from mathutils import Vector

CHARACTER, REFERENCES, RIG = "Character", "References", "CompareRig"
# view -> (camera rotation in degrees, direction from the character to the camera)
CAMERAS = {
    "front": ((90, 0, 0), (0, -1, 0)),
    "back":  ((90, 0, 180), (0, 1, 0)),
    "side":  ((90, 0, 90), (1, 0, 0)),      # the character's left side, seen from +X
    "top":   ((0, 0, 0), (0, 0, 1)),        # the character faces the bottom of the picture
}

def collection(name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col

def character_objects():
    col = bpy.data.collections.get(CHARACTER)
    objs = [o for o in (col.all_objects if col else bpy.context.scene.objects)
            if o.type in {"MESH", "CURVE", "SURFACE", "META", "FONT"} and not o.hide_render]
    if not objs:
        raise RuntimeError('nothing to render: no visible geometry in collection "%s"' % CHARACTER)
    return objs

def bounds(objs=None):
    """World-space bounding box of the character with modifiers applied: (min, max)."""
    deps = bpy.context.evaluated_depsgraph_get()
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in objs or character_objects():
        ev = o.evaluated_get(deps)
        for corner in ev.bound_box:
            p = ev.matrix_world @ Vector(corner)
            lo, hi = Vector(map(min, lo, p)), Vector(map(max, hi, p))
    return lo, hi

def setup_scene(run_dir, height=1.8, clear=True):
    """Empty scene in metres with the two collections and one board per reference view.

    Reads RUN/refs/<view>.png and RUN/refs/<view>_profile.json (written by
    image_metrics.py profile) so each board is scaled and placed to put the drawn
    figure at `height` metres, feet on Z=0, centred."""
    if clear:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    collection(CHARACTER)
    refs = collection(REFERENCES)
    refs.hide_render = True
    ref_dir = os.path.join(run_dir, "refs")
    for view, (rot, direction) in CAMERAS.items():
        prof_path = os.path.join(ref_dir, view + "_profile.json")
        if not os.path.isfile(prof_path):
            continue
        prof = json.load(open(prof_path))
        img = bpy.data.images.load(prof["image"], check_existing=True)
        w, h = prof["size_px"]
        b = prof["figure_bbox_px"]
        fig_h = b["bottom"] - b["top"]
        fig_w = b["right"] - b["left"]
        # Front, side and back: the figure's height is the character's height. Top: its
        # extent across the picture is the arm span, unknown yet, so match the front width.
        if view == "top":
            front = os.path.join(ref_dir, "front_profile.json")
            span = json.load(open(front))["width_over_height"] * height if os.path.isfile(front) else height
            m_per_px = span / fig_w
        else:
            m_per_px = height / fig_h
        board = bpy.data.objects.new("ref_" + view, None)
        board.empty_display_type = "IMAGE"
        board.data = img
        board.empty_display_size = max(w, h) * m_per_px      # an image empty is sized by its larger side
        # Image-space offset: move the board so the figure's bottom-centre (centre for top) sits on the origin.
        cx = (b["left"] + b["right"]) / 2.0
        cy = (b["top"] + b["bottom"]) / 2.0 if view == "top" else b["bottom"]
        board.empty_image_offset = (-cx / w, -(h - cy) / h)
        board.rotation_euler = [math.radians(a) for a in rot]
        # Stand the board behind the character as seen from that view's camera.
        board.location = Vector(direction) * (-2.0 * height) if view != "top" else Vector((0, 0, 0))
        board.color[3] = 0.6
        board.hide_render = True
        refs.objects.link(board)
    return {"height_m": height, "boards": [o.name for o in refs.objects]}

def _set_engine(scene, mode):
    scene.view_settings.view_transform = "Standard"      # Blender's default (AgX/Filmic) desaturates the colours
    if mode == "flat":
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "FLAT"
        scene.display.shading.color_type = "TEXTURE"
        return
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):     # the name changed between Blender versions
        try:
            scene.render.engine = engine
            break
        except TypeError:
            continue
    # Even white light from every direction and no lamps: surfaces show their base colour.
    world = scene.world or bpy.data.worlds.new("CompareWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (1, 1, 1, 1)
        bg.inputs[1].default_value = 1.0

def render_views(out_dir, views=("front", "side", "back", "top"), resolution=1024, mode="ambient", margin=1.08):
    """Render orthographic views of the "Character" collection on a transparent background.

    mode "ambient": EEVEE, white world light only, Standard view transform (colours close
    to the base colours, comparable with flat reference art). mode "flat": Workbench with
    flat lighting and texture colour, for when shading still hides the colours."""
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    lo, hi = bounds()
    centre, size = (lo + hi) / 2, hi - lo
    reach = size.length + 1.0
    _set_engine(scene, mode)
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = resolution
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    lamps_hidden = [o for o in scene.objects if o.type == "LIGHT" and not o.hide_render]
    for lamp in lamps_hidden:
        lamp.hide_render = True
    rig = collection(RIG)
    written = {}
    try:
        for view in views:
            rot, direction = CAMERAS[view]
            cam = bpy.data.objects.get("cam_" + view)
            if cam is None:
                cam = bpy.data.objects.new("cam_" + view, bpy.data.cameras.new("cam_" + view))
                rig.objects.link(cam)
            cam.data.type = "ORTHO"
            across = {"front": max(size.x, size.z), "back": max(size.x, size.z),
                      "side": max(size.y, size.z), "top": max(size.x, size.y)}[view]
            cam.data.ortho_scale = max(across, 1e-3) * margin
            cam.data.clip_start, cam.data.clip_end = 0.01, 2 * reach
            cam.rotation_euler = [math.radians(a) for a in rot]
            cam.location = centre + Vector(direction) * reach
            scene.camera = cam
            scene.render.filepath = os.path.join(out_dir, view + ".png")
            bpy.ops.render.render(write_still=True)
            written[view] = scene.render.filepath
    finally:
        for lamp in lamps_hidden:
            lamp.hide_render = False
    return {"renders": written, "size_m": [round(v, 4) for v in size], "mode": mode}

def render_turntable(out_dir, frames=8, resolution=768):
    """Perspective stills around the character, for the report and for the visual review."""
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    lo, hi = bounds()
    centre, size = (lo + hi) / 2, hi - lo
    _set_engine(scene, "ambient")
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = resolution
    cam = bpy.data.objects.get("cam_turn")
    if cam is None:
        cam = bpy.data.objects.new("cam_turn", bpy.data.cameras.new("cam_turn"))
        collection(RIG).objects.link(cam)
    cam.data.type, cam.data.lens = "PERSP", 85
    dist = max(size) * 3.2
    out = []
    for i in range(frames):
        ang = 2 * math.pi * i / frames
        cam.location = centre + Vector((math.sin(ang) * dist, -math.cos(ang) * dist, size.z * 0.15))
        cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.camera = cam
        scene.render.filepath = os.path.join(out_dir, "turn_%02d.png" % i)
        bpy.ops.render.render(write_still=True)
        out.append(scene.render.filepath)
    return out

def stats():
    """Facts for the iteration log: size, object list, polygon count, materials, images."""
    deps = bpy.context.evaluated_depsgraph_get()
    lo, hi = bounds()
    objs = character_objects()
    polys = sum(len(o.evaluated_get(deps).to_mesh().polygons) for o in objs if o.type == "MESH")
    return {"size_m": [round(v, 4) for v in hi - lo], "feet_z": round(lo.z, 4), "centre_x": round((lo.x + hi.x) / 2, 4),
            "objects": [o.name for o in objs], "polygons": polys,
            "materials": sorted({s.material.name for o in objs for s in o.material_slots if s.material}),
            "images": sorted(i.name for i in bpy.data.images if i.users and not i.name.startswith("ref_"))}

def save_blend(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    bpy.ops.file.pack_all()                                   # keep painted and baked textures inside the file
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(path), copy=False)
    return os.path.abspath(path)

def export_model(path):
    """Export the "Character" collection as .glb, .fbx or .obj (by file extension)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in character_objects():
        o.select_set(True)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.export_scene.gltf(filepath=path, use_selection=True, export_apply=True,
                                  export_format="GLB" if ext == ".glb" else "GLTF_SEPARATE")
    elif ext == ".fbx":
        bpy.ops.export_scene.fbx(filepath=path, use_selection=True, use_mesh_modifiers=True, path_mode="COPY", embed_textures=True)
    elif ext == ".obj":
        bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True, apply_modifiers=True)
    else:
        raise ValueError("unsupported export format: " + ext)
    return os.path.abspath(path)

def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="blender_scene.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup"); s.add_argument("--run-dir", required=True); s.add_argument("--height", type=float, default=1.8)
    s.add_argument("--save", help="where to save the new .blend (default RUN/iterations/00/model.blend)")
    r = sub.add_parser("render"); r.add_argument("--out", required=True); r.add_argument("--views", default="front,side,back,top")
    r.add_argument("--resolution", type=int, default=1024); r.add_argument("--mode", choices=("ambient", "flat"), default="ambient")
    t = sub.add_parser("turntable"); t.add_argument("--out", required=True); t.add_argument("--frames", type=int, default=8)
    sub.add_parser("stats")
    e = sub.add_parser("export"); e.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "setup":
        out = setup_scene(a.run_dir, a.height)
        out["blend"] = save_blend(a.save or os.path.join(a.run_dir, "iterations", "00", "model.blend"))
    elif a.cmd == "render":
        out = render_views(a.out, tuple(a.views.split(",")), a.resolution, a.mode)
    elif a.cmd == "turntable":
        out = render_turntable(a.out, a.frames)
    elif a.cmd == "stats":
        out = stats()
    else:
        out = export_model(a.out)
    print("CM_RESULT " + json.dumps(out))

def _run_as_script():
    """True only when Blender was started with `--python blender_scene.py`, not when a step
    file loads these helpers with exec() (it shares __name__ and may have its own "--" arguments)."""
    if __name__ != "__main__" or "--" not in sys.argv or "--python" not in sys.argv:
        return False
    return os.path.basename(sys.argv[sys.argv.index("--python") + 1]) == "blender_scene.py"

if _run_as_script():
    _cli(sys.argv[sys.argv.index("--") + 1:])
