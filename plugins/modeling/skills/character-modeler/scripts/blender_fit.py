"""Coarse-to-fine sculpting of one joined mesh against the reference silhouettes, and
projection of the reference drawings onto it as vertex colours.

Runs only inside Blender. Load after blender_scene.py:
    exec(open("<skill_dir>/scripts/blender_fit.py").read())

The method (playbook, "Joined mesh, coarse to fine"):
    body = join_remesh(voxel=0.02 * H)              # every part fused into one coarse mesh
    reg = fit_silhouettes(body, run_dir, iterations=12)   # big moves on big polygons
    body = subdivide(body)                          # break into smaller polygons
    fit_silhouettes(body, run_dir, iterations=8, registration=reg)
    body = join_remesh(voxel=0.008 * H)             # rejoin: an even, clean mesh again
    fit_silhouettes(body, run_dir, iterations=8, registration=reg)
    body = subdivide(body)                          # break again, for colour detail
    project_colours(body, run_dir, registration=reg)

fit_silhouettes moves the vertices on the mesh's outline, as seen from each reference
view, onto the reference's outline, and lets their neighbours follow with a falloff, like
a grab brush. It needs RUN/refs/<view>.png; nothing else. Conventions as blender_scene.py.
"""
import json, math, os, sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

FIT_SCRIPTS = None   # set to the scripts folder when this file is loaded with exec() from a step file
FIT_PX = 256        # reference height in pixels while fitting
TEX_PX = 512        # reference height in pixels while projecting colours
# view -> (world axis across the picture, sign of that axis towards picture-right, direction to the camera)
VIEW_AXES = {"front": (0, 1, (0, -1, 0)), "back": (0, -1, (0, 1, 0)), "side": (1, 1, (1, 0, 0))}

def _metrics():
    """image_metrics.py from the same folder (cut-out, loading)."""
    here = FIT_SCRIPTS or os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import image_metrics
    image_metrics.need_numpy()
    return image_metrics

def _reference(run_dir, view, px):
    """Reference figure cropped to its bounding box and scaled to `px` high: (rgb, mask)."""
    m = _metrics()
    folder = os.path.join(run_dir, "refs")
    path = m.find_views(folder).get(view)
    if path is None:
        return None
    arr, _ = m.shrink(m.load(path), max_dim=1400)
    mask, _ = m.figure_mask(arr)
    y0, y1, x0, x1 = m.bbox(mask)
    w = max(1, round((x1 - x0) * px / (y1 - y0)))
    return m.resize_nearest(arr[y0:y1, x0:x1, :3], px, w), m.resize_nearest(mask[y0:y1, x0:x1], px, w)

def _edt(mask):
    """Distance in pixels from every pixel to the nearest True pixel (exact, numpy only)."""
    h, w = mask.shape
    big = float(h + w)
    g = np.where(mask, 0.0, big)
    for y in range(1, h):
        g[y] = np.minimum(g[y], g[y - 1] + 1)
    for y in range(h - 2, -1, -1):
        g[y] = np.minimum(g[y], g[y + 1] + 1)
    xs = np.arange(w)
    dx2 = (xs[:, None] - xs[None, :]) ** 2
    out = np.empty((h, w))
    for y in range(h):
        out[y] = np.sqrt((dx2 + g[y][None, :] ** 2).min(axis=1))
    return out

def _sdf(mask):
    """Signed distance to the outline: positive outside the figure, negative inside."""
    return _edt(mask) - _edt(~mask)

def _mesh_arrays(obj):
    me = obj.data
    n = len(me.vertices)
    co = np.empty(n * 3); me.vertices.foreach_get("co", co)
    no = np.empty(n * 3); me.vertices.foreach_get("normal", no)
    ed = np.empty(len(me.edges) * 2, dtype=np.int64); me.edges.foreach_get("vertices", ed)
    return co.reshape(n, 3), no.reshape(n, 3), ed.reshape(-1, 2)

def _neighbour_mean(values, edges, n):
    """Mean of each vertex's neighbours' values (values: n x k)."""
    acc = np.zeros_like(values)
    cnt = np.zeros(n)
    for a, b in ((0, 1), (1, 0)):
        np.add.at(acc, edges[:, a], values[edges[:, b]])
        np.add.at(cnt, edges[:, a], 1)
    return acc / np.maximum(cnt, 1)[:, None]

def _bvh(obj):
    me = obj.data
    return BVHTree.FromPolygons([v.co[:] for v in me.vertices], [p.vertices[:] for p in me.polygons])

def _model_mask(bvh, view, scale, height, lo, hi):
    """Silhouette of the mesh from a view, by one ray per pixel. Returns (mask, world coordinate of column 0)."""
    axis, sign, cam = VIEW_AXES[view]
    a0, a1 = lo[axis] - 2 / scale, hi[axis] + 2 / scale
    w = int(math.ceil((a1 - a0) * scale))
    h = int(round(height * scale))
    mask = np.zeros((h, w), bool)
    cam = Vector(cam)
    far = (hi - lo).length + 1.0
    for r in range(h):
        z = height - (r + 0.5) / scale
        for c in range(w):
            a = a0 + (c + 0.5) / scale if sign > 0 else a1 - (c + 0.5) / scale
            p = Vector((0.0, 0.0, z)); p[axis] = a
            if bvh.ray_cast(p + cam * far, -cam)[0] is not None:
                mask[r, c] = True
    return mask, (a0 if sign > 0 else a1)

def _register(ref_mask, model_mask, flips=(False,)):
    """Best sideways placement of the reference over the model mask: (offset in pixels, flipped, iou)."""
    best = (-1.0, 0, False)
    wm = model_mask.shape[1]
    h = min(ref_mask.shape[0], model_mask.shape[0])
    for flip in flips:
        r = ref_mask[:h, ::-1] if flip else ref_mask[:h]
        wr = r.shape[1]
        canvas = np.zeros((h, wm + 2 * wr), bool)
        canvas[:, wr:wr + wm] = model_mask[:h]
        area = int(r.sum()) + int(model_mask.sum())
        for x in range(0, wm + wr + 1):
            inter = int((canvas[:, x:x + wr] & r).sum())
            iou = inter / max(1, area - inter)
            if iou > best[0]:
                best = (iou, x - wr, flip)
    return best[1], best[2], best[0]

def _sample(img, u, v):
    """Nearest-pixel lookup with clamping. img: h x w (x k); u, v: arrays of pixel coordinates."""
    ui = np.clip(np.floor(u).astype(int), 0, img.shape[1] - 1)
    vi = np.clip(np.floor(v).astype(int), 0, img.shape[0] - 1)
    return img[vi, ui]

def _replace(obj, mesh):
    old = obj.data
    obj.data = mesh
    for m in list(obj.modifiers):
        obj.modifiers.remove(m)
    if old.users == 0:
        bpy.data.meshes.remove(old)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj

def join_remesh(voxel, name="body", drop=()):
    """Fuse every mesh in "Character" into one watertight mesh of even polygons about `voxel`
    metres across. First call: joins the separate parts. Later calls: rebuild the sculpted
    mesh cleanly ("rejoin") before it is broken into smaller polygons again. Objects whose
    name starts with a prefix in `drop` are deleted first (parts that textures will carry)."""
    import bmesh
    col = bpy.data.collections["Character"]
    deps = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for o in list(col.objects):
        if o.type != "MESH":
            continue
        if any(o.name.startswith(p) for p in drop):
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        ev = o.evaluated_get(deps)
        tmp = bpy.data.meshes.new_from_object(ev)
        tmp.transform(o.matrix_world)
        bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        bpy.data.objects.remove(o, do_unlink=True)
    merged = bpy.data.meshes.new(name + "_merged")
    bm.to_mesh(merged); bm.free()
    obj = bpy.data.objects.new(name, merged)
    col.objects.link(obj)
    mod = obj.modifiers.new("Remesh", "REMESH")
    mod.mode = "VOXEL"
    mod.voxel_size = voxel
    mod.adaptivity = 0.0
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    return _replace(obj, bpy.data.meshes.new_from_object(obj.evaluated_get(deps)))

def subdivide(obj, levels=1):
    """Break every polygon into four (Catmull-Clark), keeping the shape."""
    mod = obj.modifiers.new("Subdivision", "SUBSURF")
    mod.levels = mod.render_levels = levels
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    return _replace(obj, bpy.data.meshes.new_from_object(obj.evaluated_get(deps)))

def fit_silhouettes(obj, run_dir, views=("front", "side"), iterations=10, strength=0.6, max_step=0.03,
                    falloff=4, relax=0.15, side_slab=0.11, registration=None, height=None):
    """Sculpt the mesh so its outline matches the reference outline in each view.

    Per iteration and view: find the vertices on the mesh's outline in that view, move each
    towards the nearest point of the reference outline (at most max_step x height), spread
    the move to neighbours over `falloff` edge-hops, then relax the surface a little.
    side_slab: in the side view only vertices within this fraction of the height from the
    centre plane are moved, so arms held out sideways are left alone.
    registration: pass the dict a previous call returned to keep the reference pinned in
    place between levels (it is found once, on the first call). Returns that dict."""
    me = obj.data
    co, no, edges = _mesh_arrays(obj)
    n = len(co)
    lo, hi = Vector(co.min(axis=0)), Vector(co.max(axis=0))
    H = height or float(hi.z)
    scale = FIT_PX / H
    reg = dict(registration or {})
    refs = {}
    for view in views:
        ref = _reference(run_dir, view, FIT_PX)
        if ref is None:
            continue
        mask = ref[1]
        if view not in reg:
            mm, origin = _model_mask(_bvh(obj), view, scale, H, lo, hi)
            off, flip, iou = _register(mask, mm, flips=(False, True) if view == "side" else (False,))
            axis, sign, _ = VIEW_AXES[view]
            # world coordinate (along the view's horizontal axis) of the reference's column 0
            reg[view] = {"origin": origin + sign * off / scale, "flip": bool(flip), "iou_at_start": round(iou, 4)}
        if reg[view]["flip"]:
            mask = mask[:, ::-1]
        sdf = _sdf(mask)
        gy, gx = np.gradient(sdf)
        norm = np.maximum(np.hypot(gx, gy), 1e-6)
        refs[view] = (sdf, gx / norm, gy / norm)
    log = []
    for it in range(iterations):
        for view, (sdf, gx, gy) in refs.items():
            axis, sign, cam = VIEW_AXES[view]
            lo, hi = Vector(co.min(axis=0)), Vector(co.max(axis=0))
            mm, m_origin = _model_mask(_bvh(obj), view, scale, H, lo, hi)
            msdf = _sdf(mm)
            # vertex positions in the model mask's pixels and in the reference's pixels
            mu = sign * (co[:, axis] - m_origin) * scale
            ru = sign * (co[:, axis] - reg[view]["origin"]) * scale
            v = (H - co[:, 2]) * scale
            facing = np.abs(no @ np.array(cam, float))
            outline = (np.abs(_sample(msdf, mu, v)) <= 1.6) & (facing < 0.6)
            if view == "side":
                outline &= np.abs(co[:, 0]) < side_slab * H
            d = _sample(sdf, ru, v)                       # pixels outside (+) or inside (-) the reference outline
            step = np.clip(np.abs(d) * strength, 0, max_step * H * scale)
            # Outside the reference: pull in towards its outline. Inside it: push out along the
            # vertex's own normal, not towards the nearest reference edge, which for a gap the
            # reference does not have (arm against body) lies across the limb and would crush it.
            nu, nv = sign * no[:, axis], -no[:, 2]
            nl = np.maximum(np.hypot(nu, nv), 1e-6)
            du = np.where(d > 0, -_sample(gx, ru, v), nu / nl)
            dv = np.where(d > 0, -_sample(gy, ru, v), nv / nl)
            move = np.zeros((n, 3))
            move[:, axis] = sign * step * du / scale
            move[:, 2] = -step * dv / scale
            move[~outline] = 0
            spread = move.copy()
            for _ in range(falloff):                       # neighbours follow, outline vertices keep their own move
                spread = _neighbour_mean(spread, edges, n)
                spread[outline] = move[outline]
            co += spread
            if relax:
                co += relax * (_neighbour_mean(co, edges, n) - co)
            me.vertices.foreach_set("co", co.ravel())
            me.update()
            no = np.empty(n * 3); me.vertices.foreach_get("normal", no); no = no.reshape(n, 3)
            log.append((view, it, round(float(np.abs(d[outline]).mean()) if outline.any() else 0.0, 2)))
    reg["_last_outline_error_px"] = {v: e for v, _, e in log[-len(refs):]}
    return reg

def project_colours(obj, run_dir, views=("front", "side", "back"), registration=None, attribute="Col", prefer=1.0, min_facing=0.35, exclude=None):
    """Paint the mesh from the reference drawings: each vertex takes its colour from the
    one view it faces most directly (front and back favoured by `prefer`), where that
    view's drawing covers it and nothing is in the way; vertices no drawing covers are
    filled in from their neighbours.
    exclude: {view: [(left, top, right, bottom), ...]} in fractions of that drawing's figure
    box, as drawn: areas not to paint from, e.g. an arm the side view draws hanging in front
    of the body when the model's arm is posed as in the front view. Stored as a
    colour attribute and wired into the material (exports to glTF as vertex colour)."""
    me = obj.data
    co, no, edges = _mesh_arrays(obj)
    n = len(co)
    lo, hi = Vector(co.min(axis=0)), Vector(co.max(axis=0))
    H = float(hi.z)
    scale = TEX_PX / H
    reg = dict(registration or {})
    bvh = _bvh(obj)
    far = (hi - lo).length + 1.0
    best = np.zeros(n); colour = np.zeros((n, 3)); source = np.full(n, -1)
    used, covered = {}, {}
    def offer(w, rgb_at, tag):
        nonlocal best
        take = w > best
        colour[take] = rgb_at[take]; best = np.where(take, w, best); source[take] = tag
    for k, view in enumerate(views):
        ref = _reference(run_dir, view, TEX_PX)
        if ref is None:
            continue
        rgb, mask = ref
        axis, sign, cam = VIEW_AXES[view]
        if view not in reg:                                # e.g. the back view, which is not fitted
            fs = FIT_PX / H
            small = _reference(run_dir, view, FIT_PX)[1]
            mm, origin = _model_mask(bvh, view, fs, H, lo, hi)
            off, flip, iou = _register(small, mm, flips=(False, True) if view == "side" else (False,))
            reg[view] = {"origin": origin + sign * off / fs, "flip": bool(flip), "iou_at_start": round(iou, 4)}
        mask = mask.copy()
        for l, tp, r, b in (exclude or {}).get(view, ()):
            mask[int(tp * mask.shape[0]):int(b * mask.shape[0]), int(l * mask.shape[1]):int(r * mask.shape[1])] = False
        if reg[view]["flip"]:
            rgb, mask = rgb[:, ::-1], mask[:, ::-1]
        inner = mask.copy()                                 # stay off the very edge of the drawing
        for _ in range(2):                                  # two pixels: the drawn outline and the page bleed
            e = inner.copy()
            e[1:] &= inner[:-1]; e[:-1] &= inner[1:]; e[:, 1:] &= inner[:, :-1]; e[:, :-1] &= inner[:, 1:]
            inner = e
        u = sign * (co[:, axis] - reg[view]["origin"]) * scale
        v = (H - co[:, 2]) * scale
        inside = (u >= 0) & (u < mask.shape[1]) & (v >= 0) & (v < mask.shape[0]) & _sample(inner, u, v)
        rgb_at = _sample(rgb, u, v)
        covered[view] = (inside, rgb_at)
        cams = [np.array(cam, float)] if view != "side" else [np.array((1.0, 0, 0)), np.array((-1.0, 0, 0))]
        for c in cams:                                      # one side drawing serves both sides
            w = np.clip(no @ c, 0, 1) * (prefer if view in ("front", "back") else 1.0)
            cand = np.where(inside & (w > min_facing))[0]
            cv = Vector(c)
            seen = np.zeros(n, bool)
            for i in cand:
                p = Vector(co[i]) + Vector(no[i]) * 1e-3
                seen[i] = bvh.ray_cast(p, cv, far)[0] is None
            offer(w * seen, rgb_at, k)                      # each vertex keeps the one view it faces best: no ghosting
            used[view] = used.get(view, 0) + int(seen.sum())
    # A vertex that faces a view whose drawing does not cover it (a limb posed differently
    # in the back view) takes the opposite view's drawing at the same place instead.
    for a, b in (("front", "back"), ("back", "front")):
        if a in covered and b in covered:
            axis, sign, cam = VIEW_AXES[a]
            w = np.clip(no @ np.array(cam, float), 0, 1) * 0.5
            inside_b, rgb_b = covered[b]
            w = np.where((best <= 1e-4) & ~covered[a][0] & inside_b & (w > min_facing * 0.5), w, 0)
            offer(w, rgb_b, 10 + views.index(b))
    done = best > 1e-4
    filled = done.copy()
    for _ in range(200):                                    # grow colour into uncovered vertices
        if filled.all():
            break
        acc = np.zeros((n, 3)); cnt = np.zeros(n)
        for a, b in ((0, 1), (1, 0)):
            src = filled[edges[:, b]]
            np.add.at(acc, edges[src, a], colour[edges[src, b]])
            np.add.at(cnt, edges[src, a], 1)
        new = ~filled & (cnt > 0)
        colour[new] = acc[new] / cnt[new][:, None]
        filled |= new
    for _ in range(30):                                     # soften the filled-in areas; painted vertices stay as drawn
        colour[~done] = _neighbour_mean(colour, edges, n)[~done]
    lin = np.where(colour <= 0.04045, colour / 12.92, ((colour + 0.055) / 1.055) ** 2.4)
    rgba = np.concatenate([lin, np.ones((n, 1))], axis=1).astype(np.float32)
    if attribute in me.color_attributes:
        me.color_attributes.remove(me.color_attributes[attribute])
    layer = me.color_attributes.new(attribute, "FLOAT_COLOR", "POINT")
    layer.data.foreach_set("color", rgba.ravel())
    me.color_attributes.active_color = layer
    mat = bpy.data.materials.get("projected") or bpy.data.materials.new("projected")
    if mat.node_tree is None:
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    node = nodes.get("ProjectedColour") or nodes.new("ShaderNodeVertexColor")
    node.name = "ProjectedColour"
    node.layer_name = attribute
    links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 1.0
    me.materials.clear()
    me.materials.append(mat)
    me.update()
    reg["_colour"] = {"vertices": n, "from_drawings": int(done.sum()), "filled_from_neighbours": int(n - done.sum()), "per_view": used}
    return reg
