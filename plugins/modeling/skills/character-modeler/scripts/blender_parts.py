"""Tested building blocks for character parts, so a step file is mostly numbers.

Runs only inside Blender. Load after blender_scene.py:
    exec(open("<skill_dir>/scripts/blender_parts.py").read())

Every function creates one object in the "Character" collection and returns it. Sizes are
in metres; write them as fractions of the character's height H. Axes: X across (the
character's left is +X), Y depth (front is -Y), Z up.

    ball("head", (0, 0, 0.9*H), (0.11*H, 0.10*H, 0.10*H))
    loft("torso", [(0.45*H, (0, 0), 0.13*H, 0.11*H), (0.60*H, (0, 0.01*H), 0.17*H, 0.15*H)], smooth=2)
    limb("arm.L", [(0.13*H, 0, 0.76*H), (0.20*H, 0, 0.33*H)], [0.035*H, 0.025*H])
    paint(obj, material("skin", "#eec7ab"));  paint_bands(torso, [(0.44*H, 0.50*H, dark), (0.50*H, 0.56*H, light)])
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

def _finish(name, bm, smooth=0, shade_smooth=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if shade_smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True
    old = bpy.data.objects.get(name)
    if old is not None:                       # rebuilding a part replaces it
        bpy.data.objects.remove(old, do_unlink=True)
    obj = bpy.data.objects.new(name, mesh)
    col = bpy.data.collections.get("Character")
    if col is None:
        col = bpy.data.collections.new("Character")
        bpy.context.scene.collection.children.link(col)
    col.objects.link(obj)
    if smooth:
        mod = obj.modifiers.new("Subdivision", "SUBSURF")
        mod.levels = mod.render_levels = smooth
    return obj

def clear_character():
    """Remove every character object (before a full rebuild from parameters)."""
    col = bpy.data.collections.get("Character")
    for obj in list(col.objects) if col else []:
        bpy.data.objects.remove(obj, do_unlink=True)

def ball(name, centre, radii, turn_z=0.0, segments=24, rings=12, smooth=0):
    """Ellipsoid. radii = (x, y, z); turn_z rotates it about its own vertical axis (degrees)."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=1.0)
    rot = Matrix.Rotation(math.radians(turn_z), 3, "Z")
    for v in bm.verts:
        v.co = Vector(centre) + rot @ Vector((v.co.x * radii[0], v.co.y * radii[1], v.co.z * radii[2]))
    return _finish(name, bm, smooth)

def box(name, lo, hi, turn_z=0.0):
    """Box between two corners; turn_z rotates it about its own centre (degrees)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    lo, hi = Vector(lo), Vector(hi)
    mid, rot = (lo + hi) / 2, Matrix.Rotation(math.radians(turn_z), 3, "Z")
    for v in bm.verts:
        v.co = mid + rot @ Vector(((hi[i] - lo[i]) * v.co[i] for i in range(3)))
    return _finish(name, bm, shade_smooth=False)

def _resample(rings, count):
    """Smoothly interpolate rings (Catmull-Rom) to `count` evenly spaced ones."""
    flat = [(t, ca, cb, ra, rb) for t, (ca, cb), ra, rb in rings]
    def at(u):
        i = min(int(u), len(flat) - 2)
        f = u - i
        p0, p1, p2, p3 = flat[max(i - 1, 0)], flat[i], flat[i + 1], flat[min(i + 2, len(flat) - 1)]
        return [0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (3 * b - a - 3 * c + d) * f ** 3)
                for a, b, c, d in zip(p0, p1, p2, p3)]
    out = []
    for k in range(count):
        t, ca, cb, ra, rb = at(k * (len(flat) - 1) / (count - 1))
        out.append((t, (ca, cb), max(ra, 1e-4), max(rb, 1e-4)))
    return out

def loft(name, rings, segments=16, axis="Z", half=False, smooth=0, resample=0):
    """Tube through elliptical rings, for torsos, heads, straight limbs.

    rings: [(position along the axis, (centre a, centre b), radius a, radius b), ...]
    axis "Z": a is X, b is Y (an upright part). axis "X": a is Z, b is Y (a T-pose arm).
    half=True builds the +X side only, open on the mirror plane: add a Mirror modifier.
    resample=N interpolates the rings to N evenly spaced ones: a smooth profile from a few
    measured rings, and enough faces along the part for paint_bands stripes. Prefer it to
    `smooth`, which rounds the two ends inwards and opens gaps between stacked parts."""
    if resample:
        rings = _resample(rings, resample)
    bm = bmesh.new()
    loops = []
    count = segments // 2 + 1 if half else segments
    for t, (ca, cb), ra, rb in rings:
        loop = []
        for i in range(count):
            ang = (math.pi * i / (count - 1) - math.pi / 2) if half else 2 * math.pi * i / segments
            a, b = ca + ra * math.cos(ang), cb + rb * math.sin(ang)
            loop.append(bm.verts.new((a, b, t) if axis == "Z" else (t, b, a)))
        loops.append(loop)
    for a, b in zip(loops, loops[1:]):
        n = len(a)
        for i in range(n - 1 if half else n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    if not half:
        bm.faces.new(loops[0])
        bm.faces.new(loops[-1])
    return _finish(name, bm, smooth)

def limb(name, points, radii, segments=12, smooth=0):
    """Tube along a path of points, for arms and legs in any pose.

    radii: one per point, a number or (across, front-to-back)."""
    pts = [Vector(p) for p in points]
    bm = bmesh.new()
    loops = []
    for i, p in enumerate(pts):
        direction = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        frame = Vector((0, 0, 1)).rotation_difference(direction)
        r = radii[i]
        ra, rb = r if isinstance(r, (tuple, list)) else (r, r)
        loops.append([bm.verts.new(p + frame @ Vector((ra * math.cos(2 * math.pi * k / segments),
                                                       rb * math.sin(2 * math.pi * k / segments), 0)))
                      for k in range(segments)])
    for a, b in zip(loops, loops[1:]):
        for k in range(segments):
            bm.faces.new((a[k], a[(k + 1) % segments], b[(k + 1) % segments], b[k]))
    bm.faces.new(loops[0])
    bm.faces.new(loops[-1])
    return _finish(name, bm, smooth)

def srgb(hexcol):
    """'#rrggbb' as sampled from a reference -> Blender's linear RGBA."""
    v = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in v] + [1.0]

def material(name, hexcol, rough=0.9):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if m.node_tree is None:                   # Blender 4.x; in 5.x materials have nodes already
        m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = srgb(hexcol)
    bsdf.inputs["Roughness"].default_value = rough
    m.diffuse_color = srgb(hexcol)
    return m

def paint(obj, mat):
    """One material for the whole object."""
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj

def paint_bands(obj, bands, axis=2, base=None):
    """Materials by position: bands = [(from, to, material), ...] along an axis (2 = height).
    Faces outside every band get `base` (or the first band's material). For stripes, hems,
    sleeves and trouser legs on one mesh. A band narrower than the mesh's faces catches
    none of them: build the part with loft(..., resample=N) so faces are finer than the bands."""
    mats = ([base] if base else []) + [b[2] for b in bands]
    obj.data.materials.clear()
    slot = {}
    for m in mats:
        if m.name not in slot:
            slot[m.name] = len(slot)
            obj.data.materials.append(m)
    for poly in obj.data.polygons:
        c = poly.center[axis]
        poly.material_index = 0
        for lo, hi, m in bands:
            if lo <= c < hi:
                poly.material_index = slot[m.name]
                break
    return obj
