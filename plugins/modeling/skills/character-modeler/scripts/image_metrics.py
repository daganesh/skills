#!/usr/bin/env python3
"""Measure reference images and compare renders against them.

Runs in plain Python (needs numpy and Pillow) or inside Blender's Python (needs only
the numpy that ships with Blender; images are read and written through bpy):

    python3 image_metrics.py profile refs/front.png --out front_profile.json
    python3 image_metrics.py compare refs/front.png renders/front.png --view front --out-dir cmp/
    python3 image_metrics.py compare-all --refs refs/ --renders renders/ --out-dir cmp/ --quality standard
    python3 image_metrics.py selftest
    blender --background --python image_metrics.py -- compare-all --refs refs/ --renders renders/ --out-dir cmp/

Views are matched by file name: front, side, back, top (png, jpg, jpeg or webp).
Every image is cut out from its background (alpha if it has one, otherwise the border
colour), cropped to the figure and scaled to a common size, so the numbers do not depend
on resolution, framing or margins. Full description: references/verification.md.
"""
import argparse, json, os, sys

VIEWS = ("front", "side", "back", "top")
EXTS = (".png", ".jpg", ".jpeg", ".webp")
VIEW_WEIGHT = {"front": 0.35, "side": 0.30, "back": 0.20, "top": 0.15}
# Starting thresholds, not tuned on real runs: adjust in run.json when they prove off.
QUALITY = {
    "draft":    {"min_iou": 0.80, "max_delta_e": 25.0},
    "standard": {"min_iou": 0.88, "max_delta_e": 18.0},
    "high":     {"min_iou": 0.93, "max_delta_e": 12.0},
}
S = 256          # the figure's larger side after normalising
ROWS, COLS = 8, 4

np = None

def need_numpy():
    global np
    if np is None:
        import numpy
        np = numpy
    return np

# ---------- image io (bpy inside Blender, Pillow outside) ----------

def load(path):
    """Return an HxWx4 float32 array in 0..1, top row first."""
    need_numpy()
    try:
        import bpy
    except ImportError:
        from PIL import Image
        return np.asarray(Image.open(path).convert("RGBA"), dtype=np.float32) / 255.0
    img = bpy.data.images.load(os.path.abspath(path), check_existing=False)
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return buf.reshape(h, w, 4)[::-1].copy()

def save(path, arr):
    """Write an HxWx3 or HxWx4 float array in 0..1 as PNG."""
    need_numpy()
    arr = np.clip(arr, 0, 1)
    if arr.shape[2] == 3:
        arr = np.concatenate([arr, np.ones(arr.shape[:2] + (1,), arr.dtype)], axis=2)
    try:
        import bpy
    except ImportError:
        from PIL import Image
        Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGBA").save(path)
        return
    h, w = arr.shape[:2]
    img = bpy.data.images.new("cm_out", w, h, alpha=True)
    img.pixels.foreach_set(arr[::-1].astype(np.float32).ravel())
    img.filepath_raw = os.path.abspath(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)

# ---------- cut-out and normalising ----------

def shrink(arr, max_dim=640):
    h, w = arr.shape[:2]
    k = max(1, -(-max(h, w) // max_dim))
    return arr[::k, ::k], k

def figure_mask(arr, tol=0.12):
    """Foreground mask plus how it was found ('alpha' or the background colour)."""
    a = arr[..., 3]
    if a.min() < 0.98:
        return a > 0.5, "alpha"
    rgb = arr[..., :3]
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(border, axis=0)
    like = np.sqrt(((rgb - bg) ** 2).sum(axis=2)) < tol
    # Background = background-coloured pixels connected to the border, so a white shirt
    # on a white page stays part of the figure as long as an outline closes it.
    reach = np.zeros_like(like)
    reach[0], reach[-1], reach[:, 0], reach[:, -1] = like[0], like[-1], like[:, 0], like[:, -1]
    for _ in range(4 * max(like.shape)):
        grow = reach.copy()
        grow[1:] |= reach[:-1]; grow[:-1] |= reach[1:]
        grow[:, 1:] |= reach[:, :-1]; grow[:, :-1] |= reach[:, 1:]
        grow &= like
        if (grow == reach).all():
            break
        reach = grow
    return ~reach, "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in bg)

def bbox(mask):
    ys, xs = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
    if len(ys) == 0:
        raise ValueError("no figure found in image (empty mask)")
    return int(ys[0]), int(ys[-1]) + 1, int(xs[0]), int(xs[-1]) + 1

def resize_nearest(arr, h, w):
    yi = np.minimum((np.arange(h) + 0.5) * arr.shape[0] / h, arr.shape[0] - 1).astype(int)
    xi = np.minimum((np.arange(w) + 0.5) * arr.shape[1] / w, arr.shape[1] - 1).astype(int)
    return arr[yi][:, xi]

def normalised(path, tol):
    """Figure cropped to its bounding box and scaled so its larger side is S pixels."""
    arr, _ = shrink(load(path))
    mask, how = figure_mask(arr, tol)
    y0, y1, x0, x1 = bbox(mask)
    rgb, mask = arr[y0:y1, x0:x1, :3], mask[y0:y1, x0:x1]
    k = S / max(mask.shape)
    h, w = max(1, round(mask.shape[0] * k)), max(1, round(mask.shape[1] * k))
    return resize_nearest(rgb, h, w), resize_nearest(mask, h, w), how

def on_canvas(rgb, mask, H, W):
    out_rgb = np.zeros((H, W, 3), np.float32)
    out_mask = np.zeros((H, W), bool)
    y, x = (H - mask.shape[0]) // 2, (W - mask.shape[1]) // 2
    out_rgb[y:y + mask.shape[0], x:x + mask.shape[1]] = rgb
    out_mask[y:y + mask.shape[0], x:x + mask.shape[1]] = mask
    return out_rgb, out_mask

def transforms(view):
    """Orientations to try: a side reference may face either way, a top one any way up."""
    ident = ("as-is", lambda a: a)
    if view == "side":
        return [ident, ("mirrored", lambda a: a[:, ::-1])]
    if view == "top":
        out = []
        for r in range(4):
            out.append(("rot%d" % (r * 90), lambda a, r=r: np.rot90(a, r)))
            out.append(("rot%d-mirrored" % (r * 90), lambda a, r=r: np.rot90(a, r)[:, ::-1]))
        return out
    return [ident]

# ---------- colour ----------

def to_lab(rgb):
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)

def blur(rgb, mask, r=2):
    """Mean colour over a (2r+1)^2 window, counting figure pixels only."""
    acc = np.zeros_like(rgb); cnt = np.zeros(mask.shape, np.float32)
    m = mask.astype(np.float32)
    src = rgb * m[..., None]
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            acc += np.roll(np.roll(src, dy, 0), dx, 1)
            cnt += np.roll(np.roll(m, dy, 0), dx, 1)
    return acc / np.maximum(cnt, 1)[..., None]

def hexcol(c):
    return "#%02x%02x%02x" % tuple(int(round(float(v) * 255)) for v in c)

def palette(rgb, mask, n=8):
    px = rgb[mask]
    if len(px) == 0:
        return []
    q = (px * 7.999).astype(int)                       # 8 levels a channel
    keys = q[:, 0] * 64 + q[:, 1] * 8 + q[:, 2]
    ids, counts = np.unique(keys, return_counts=True)
    order = np.argsort(-counts)[:n]
    return [{"hex": hexcol(px[keys == ids[i]].mean(axis=0)), "share": round(float(counts[i]) / len(px), 3)} for i in order]

# ---------- commands ----------

def profile(path, tol=0.12, rows=20):
    full = load(path)
    arr, k = shrink(full)
    mask, how = figure_mask(arr, tol)
    y0, y1, x0, x1 = bbox(mask)
    H, W = mask.shape
    crop = mask[y0:y1, x0:x1]
    h, w = crop.shape
    cx = w / 2.0
    prof = []
    for i in range(rows):
        a, b = int(i * h / rows), max(int(i * h / rows) + 1, int((i + 1) * h / rows))
        cols = np.where(crop[a:b].any(axis=0))[0]
        row = {"from_top": round((i + 0.5) / rows, 3)}
        if len(cols):
            row.update(left=round((cols[0] - cx) / h, 3), right=round((cols[-1] + 1 - cx) / h, 3),
                       filled=round(float(crop[a:b].mean()) * w / h, 3))
        prof.append(row)
    return {
        "image": os.path.abspath(path), "size_px": [full.shape[1], full.shape[0]],
        "cutout": how,
        "figure_bbox_px": {"left": x0 * k, "top": y0 * k, "right": x1 * k, "bottom": y1 * k},
        "width_over_height": round(w / h, 3),
        "touches_border": bool(y0 == 0 or x0 == 0 or y1 == H or x1 == W),
        "figure_share_of_image": round(float(mask.mean()), 3),
        "profile_note": "per slice from the top: left/right edge and filled width, as fractions of figure height, x measured from the bounding-box centre",
        "profile": prof,
        "palette": palette(arr[y0:y1, x0:x1, :3], crop),
    }

def compare(ref_path, render_path, view="front", out_dir=None, tol=0.12):
    r_rgb, r_mask, r_how = normalised(ref_path, tol)
    base_rgb, base_mask, _ = normalised(render_path, tol)
    best = None
    for name, fn in transforms(view):
        m_rgb, m_mask = fn(base_rgb), fn(base_mask)
        H, W = max(r_mask.shape[0], m_mask.shape[0]) + 2, max(r_mask.shape[1], m_mask.shape[1]) + 2
        a_rgb, a = on_canvas(r_rgb, r_mask, H, W)
        b_rgb, b = on_canvas(m_rgb, m_mask, H, W)
        iou = float((a & b).sum()) / max(1, int((a | b).sum()))
        if best is None or iou > best[0]:
            best = (iou, name, a_rgb, a, b_rgb, b)
    iou, orient, a_rgb, a, b_rgb, b = best
    both = a & b
    if both.any():
        de = np.sqrt(((to_lab(blur(a_rgb, a)) - to_lab(blur(b_rgb, b))) ** 2).sum(axis=2))
        delta_e = float(de[both].mean())
    else:
        de, delta_e = np.zeros(a.shape), 100.0
    H, W = a.shape
    cells = []
    for i in range(ROWS):
        ys = slice(i * H // ROWS, (i + 1) * H // ROWS)
        for j in range(COLS):
            xs = slice(j * W // COLS, (j + 1) * W // COLS)
            ca, cb = a[ys, xs], b[ys, xs]
            union = int((ca | cb).sum())
            if union == 0:
                continue
            ov = ca & cb
            cells.append({
                "row": i + 1, "col": j + 1,
                "iou": round(float(ov.sum()) / union, 3),
                "missing": round(float((ca & ~cb).sum()) / union, 3),   # in the reference, not in the render
                "extra": round(float((cb & ~ca).sum()) / union, 3),     # in the render, not in the reference
                "delta_e": round(float(de[ys, xs][ov].mean()), 1) if ov.any() else None,
                "ref_colour": hexcol(a_rgb[ys, xs][ca].mean(axis=0)) if ca.any() else None,
                "render_colour": hexcol(b_rgb[ys, xs][cb].mean(axis=0)) if cb.any() else None,
            })
    worst_shape = sorted(cells, key=lambda c: c["iou"])[:5]
    worst_colour = sorted([c for c in cells if c["delta_e"] is not None], key=lambda c: -c["delta_e"])[:5]
    res = {
        "view": view, "reference": os.path.abspath(ref_path), "render": os.path.abspath(render_path),
        "orientation_used": orient, "reference_cutout": r_how,
        "iou": round(iou, 4), "delta_e": round(delta_e, 2),
        "width_over_height": {"reference": round(r_mask.shape[1] / r_mask.shape[0], 3),
                              "render": round(base_mask.shape[1] / base_mask.shape[0], 3)},
        "score": round(100 * (0.65 * iou + 0.35 * max(0.0, 1 - delta_e / 50.0)), 1),
        "grid_note": "%d rows (1 = top) x %d columns (1 = left) over the aligned figure" % (ROWS, COLS),
        "worst_shape_cells": worst_shape, "worst_colour_cells": worst_colour, "cells": cells,
    }
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        grey = np.full((H, W, 3), 0.5, np.float32)
        left = np.where(a[..., None], a_rgb, grey)
        mid = np.where(b[..., None], b_rgb, grey)
        over = grey.copy()
        over[both] = (0.85, 0.85, 0.85)
        over[a & ~b] = (0.9, 0.15, 0.15)     # red: missing from the render
        over[b & ~a] = (0.15, 0.35, 0.95)    # blue: extra in the render
        gap = np.ones((H, 6, 3), np.float32)
        sheet = np.concatenate([left, gap, mid, gap, over], axis=1)
        res["sheet"] = os.path.abspath(os.path.join(out_dir, view + "_compare.png"))
        save(res["sheet"], sheet)
        with open(os.path.join(out_dir, view + ".json"), "w") as f:
            json.dump(res, f, indent=1)
    return res

def find_views(folder):
    found = {}
    for name in sorted(os.listdir(folder)):
        stem, ext = os.path.splitext(name)
        if stem.lower() in VIEWS and ext.lower() in EXTS:
            found.setdefault(stem.lower(), os.path.join(folder, name))
    return found

def compare_all(refs, renders, out_dir, quality="standard", min_iou=None, max_delta_e=None, tol=0.12):
    th = dict(QUALITY[quality])
    if min_iou is not None: th["min_iou"] = min_iou
    if max_delta_e is not None: th["max_delta_e"] = max_delta_e
    r, m = find_views(refs), find_views(renders)
    views, missing = {}, [v for v in r if v not in m]
    for v in VIEWS:
        if v in r and v in m:
            c = compare(r[v], m[v], v, out_dir, tol)
            # The top view of a figure is small and mostly hair and shoulders: hold it to a looser shape bar.
            need = th["min_iou"] - (0.08 if v == "top" else 0.0)
            views[v] = {k: c[k] for k in ("iou", "delta_e", "score", "orientation_used", "sheet", "worst_shape_cells", "worst_colour_cells")}
            views[v]["shape_ok"] = c["iou"] >= need
            views[v]["colour_ok"] = c["delta_e"] <= th["max_delta_e"]
    wsum = sum(VIEW_WEIGHT[v] for v in views) or 1.0
    summary = {
        "quality": quality, "thresholds": th,
        "overall_score": round(sum(VIEW_WEIGHT[v] * views[v]["score"] for v in views) / wsum, 1),
        "min_iou": min([views[v]["iou"] for v in views], default=0.0),
        "shape_passed": bool(views) and not missing and all(x["shape_ok"] for x in views.values()),
        "colour_passed": bool(views) and not missing and all(x["colour_ok"] for x in views.values()),
        "renders_missing_for": missing, "views": views,
    }
    summary["passed"] = summary["shape_passed"] and summary["colour_passed"]
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    return summary

def selftest():
    try:
        need_numpy()
        from PIL import Image  # noqa: F401
    except ImportError as e:
        print("selftest skipped: %s (run it inside Blender, or pip install numpy pillow)" % e)
        return 0
    import tempfile
    d = tempfile.mkdtemp(prefix="cm_selftest_")
    def figure(w, h, body, colour, bg=None, legs=True):
        yy, xx = np.mgrid[0:h, 0:w]
        m = ((xx - w / 2) / (w * body)) ** 2 + ((yy - h * 0.35) / (h * 0.28)) ** 2 < 1
        if legs:
            m |= (abs(xx - w / 2) < w * 0.08) & (yy > h * 0.5) & (yy < h * 0.95)
        img = np.zeros((h, w, 4), np.float32)
        img[..., :3] = bg if bg else 0
        img[..., 3] = 1.0 if bg else m
        img[m, :3] = colour
        img[m, 3] = 1
        return img
    save(os.path.join(d, "ref.png"), figure(400, 600, 0.20, (0.8, 0.2, 0.2), bg=(1, 1, 1)))
    save(os.path.join(d, "same.png"), figure(800, 1200, 0.20, (0.8, 0.2, 0.2)))
    save(os.path.join(d, "fat.png"), figure(400, 600, 0.32, (0.2, 0.2, 0.8)))
    same = compare(os.path.join(d, "ref.png"), os.path.join(d, "same.png"), "front", d)
    fat = compare(os.path.join(d, "ref.png"), os.path.join(d, "fat.png"), "front")
    p = profile(os.path.join(d, "ref.png"))
    assert same["iou"] > 0.97 and same["delta_e"] < 3, same["iou"]
    assert fat["iou"] < 0.9 and fat["delta_e"] > 30, (fat["iou"], fat["delta_e"])
    assert p["cutout"] == "#ffffff" and not p["touches_border"] and p["palette"][0]["hex"] == "#cc3333", p
    assert os.path.isfile(same["sheet"])
    print("selftest ok (same: iou %.3f dE %.1f; different: iou %.3f dE %.1f)" % (same["iou"], same["delta_e"], fat["iou"], fat["delta_e"]))
    return 0

def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("profile", help="measure one reference image")
    p.add_argument("image"); p.add_argument("--out"); p.add_argument("--tolerance", type=float, default=0.12)
    c = sub.add_parser("compare", help="compare one render with its reference")
    c.add_argument("reference"); c.add_argument("render")
    c.add_argument("--view", choices=VIEWS, default="front"); c.add_argument("--out-dir")
    c.add_argument("--tolerance", type=float, default=0.12)
    a = sub.add_parser("compare-all", help="compare every view found in both folders")
    a.add_argument("--refs", required=True); a.add_argument("--renders", required=True); a.add_argument("--out-dir", required=True)
    a.add_argument("--quality", choices=sorted(QUALITY), default="standard")
    a.add_argument("--min-iou", type=float); a.add_argument("--max-delta-e", type=float)
    a.add_argument("--tolerance", type=float, default=0.12)
    sub.add_parser("selftest", help="check the maths on generated images")
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "profile":
        out = profile(args.image, args.tolerance)
        if args.out:
            with open(args.out, "w") as f: json.dump(out, f, indent=1)
    elif args.cmd == "compare":
        out = compare(args.reference, args.render, args.view, args.out_dir, args.tolerance)
        out.pop("cells")
    else:
        out = compare_all(args.refs, args.renders, args.out_dir, args.quality, args.min_iou, args.max_delta_e, args.tolerance)
    print(json.dumps(out, indent=1))
    return 0

if __name__ == "__main__":
    # Under `blender --python image_metrics.py -- <args>` our arguments follow the "--".
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    sys.exit(main(argv))
