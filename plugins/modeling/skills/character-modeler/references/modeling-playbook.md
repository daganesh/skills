# Modeling playbook

How to build the character in Blender through Python, stage by stage. The code blocks are patterns to adapt. The loft and material patterns were run on Blender 5.3 (headless); the texture projection in stage 4 is described but has not been run. On a `bpy` error, check the operator or property name for the installed version before changing the approach. Blender 5.x warns that `Material.use_nodes` is deprecated (materials have nodes by default there): harmless, drop the line when it becomes an error.

Scene conventions (set by `scripts/blender_scene.py`): Z up, metres, feet on Z=0, centred on X=0, facing -Y. The character's left is +X. All character objects are linked to the `Character` collection; `H` below is the character's height.

## Build from parameters

Load `scripts/blender_parts.py` (after `blender_scene.py`) and write the character once as `build.py` in the run folder: it clears the `Character` collection, reads `iterations/NN/params.json` (ring lists, limb paths, radii, centres, colours, all as fractions of `H`), builds every part with `ball`, `box`, `loft`, `limb`, paints them, saves and renders. An iteration is then a copy of the previous `params.json` with a few numbers changed, plus one run of `build.py` starting from `iterations/00/model.blend`. Add new part types to `build.py` only when a fix needs geometry the parameters cannot express. When the model outgrows parameters (sculpted face, projected textures), switch to step files that edit the saved `.blend`.

Notes from testing these builders:

- `loft(..., resample=N)` gives a smooth profile from a few measured rings. Avoid `smooth=` (Subdivision) on stacked or joined parts: it pulls each part's ends inwards, leaving gaps at the waist and pointed limb ends.
- `paint_bands` colours whole faces, so stripes need faces finer than the bands: resample the loft to at least 3 rings per stripe.
- `limb` takes a path of points, so it handles any arm or leg pose; give radii as `(across, front-to-back)` pairs where a limb is not round.
- Keep the head's top at exactly `H` and the soles at 0 after every change: the comparison scales by height, so a head that shrinks by 1% misaligns everything below it.

## Joined mesh, coarse to fine

The main route once the parts blockout is roughly right. Load `scripts/blender_fit.py` after `blender_scene.py` and set `FIT_SCRIPTS = "<skill_dir>/scripts"`. The idea: large polygons first, so big corrections move whole regions; then break them into smaller ones for finer corrections; rejoin into a clean even mesh when the sculpting has stretched it; break again.

```python
H = 1.7
body = join_remesh(0.02 * H, drop=("rim", "pupil", "brow"))      # parts -> one coarse mesh (about 3k polygons)
reg = fit_silhouettes(body, RUN, iterations=12, max_step=0.03, falloff=3, height=H)
body = subdivide(body)                                           # break: 4x the polygons
reg = fit_silhouettes(body, RUN, iterations=8, max_step=0.015, falloff=5, registration=reg, height=H)
body = join_remesh(0.008 * H)                                    # rejoin: even polygons, self-intersections gone
reg = fit_silhouettes(body, RUN, iterations=8, max_step=0.01, falloff=6, registration=reg, height=H)
body = subdivide(body)                                           # break again: enough vertices to carry colour
reg = fit_silhouettes(body, RUN, iterations=4, max_step=0.005, falloff=8, relax=0.1, registration=reg, height=H)
reg = project_colours(body, RUN, registration=reg, exclude={"side": [(0.27, 0.19, 0.60, 0.60)]})
```

What each call does:

- `join_remesh(voxel, drop=...)`: fuses everything in `Character` into one watertight mesh with polygons about `voxel` across. Drop small parts the drawings will paint instead (glasses rims, pupils, brows): at a coarse voxel they become blobs. A part thinner than about two voxels (a wrist, a finger) can vanish: thicken it in the blockout or use a smaller first voxel.
- `fit_silhouettes`: for each fitted view, finds the vertices on the mesh's outline, moves those outside the reference outline in towards it and pushes those inside it out along their normals, and lets neighbours follow over `falloff` edge-hops, then relaxes the surface slightly. `max_step` (fraction of height) and `falloff` shrink as polygons get smaller. Pass the returned `registration` to every later call: it pins where the reference sits, so the mesh moves to the drawing and not the other way round.
- `project_colours`: each vertex takes its colour from the one view it faces best, if that drawing covers it and nothing blocks the line of sight; uncovered vertices are filled from neighbours. The result is a vertex-colour attribute wired into the material; it renders in the comparison views and exports to glTF as `COLOR_0`.

Settings that matter:

- `views=("front", "side")`: fit only views whose pose agrees with the front view. A view drawn in another pose (the back view of a relaxed turnaround) is left out of fitting; it is still used for paint, and where it does not cover a vertex the opposite view is used.
- `side_slab` (default 0.11 of height): in the side view only vertices near the centre plane move, so arms held out sideways are not squashed onto the side outline.
- `exclude={view: [boxes]}`: areas of a drawing not to paint from, in fractions of that drawing's figure box. Use it where a view draws a limb over the body in a pose the model does not have. Expect that view's own pixel score to drop: the drawing has the limb there and the model, correctly, does not.

Limits seen in testing (say them in the report):

- Only outlines constrain the shape. Depth inside the outline (how far a nose or belly comes forward as seen from the front) comes from the other view and from the blockout; interior relief the outlines do not show is not recovered.
- A feature narrow in one view and long in the other becomes a spike or a fin (a nose seen from three-quarters). Fix it by hand or give the blockout a better-shaped part.
- From three-quarter angles the paint shows seams and doubling where the front and side drawings meet (a second face on the side of the head). Pure projection cannot avoid this; it needs hand painting or a UV texture blended across the seam.
- Colour detail is limited by vertex density (about 80k vertices in the schedule above) and by the drawing's resolution; drawn outlines and shading are baked in.
- Limbs that lie against the body in the drawing fuse to it.

The manual stages below remain for the blockout (stage 1) and for work the automatic route cannot do.

## Rules for every script

- Work through data (`obj.data.vertices`, `bmesh`, modifiers), not through `bpy.ops` with a 3D-view context: operators that need a viewport fail in headless mode. Where an operator is unavoidable, use `with bpy.context.temp_override(...)`.
- One object per part from the spec's parts list, named for the part (`body`, `head`, `hair`, `jacket`, `boot.L`). Fixes then address a part by name.
- Symmetric parts: model the +X half only and add a Mirror modifier with clipping and merge. Keep the modifier until the end; apply it only on export (the exporters apply modifiers).
- Keep shape parameters at the top of the step file as numbers expressed in fractions of `H`, so a fix is a changed number and a rerun.
- End every step with the checks: `stats()` shows `feet_z` near 0, `centre_x` near 0 for a symmetric character, and the object list equals the parts built so far.
- Put new objects in the collection explicitly: `bpy.data.collections["Character"].objects.link(obj)`.

## Stage 1: blockout from the profiles

The profiles give, per slice of height, the left and right edges (front view: X extent) and the same from the side view (Y extent). That is a stack of ellipses: enough for a first body.

1. From `spec.md`, list the landmarks (top of head, chin, shoulders, chest, waist, hips, crotch, knees, ankles, feet) with height `z`, half-width `rx` (front profile) and front and back extents (side profile).
2. In a T-pose the front profile rows at shoulder height include the arms. Take the torso width there from the rows just below the armpit, and the arm thickness from the arm's vertical extent in the front view and its depth in the top or side view.
3. Build each limb and the torso as a lofted tube of elliptical rings, the head as a scaled sphere, hands and feet as boxes. Legs and arms are separate tubes joined to the torso later.

```python
import bpy, bmesh, math

def loft(name, rings, segments=12, half=False):
    """rings: list of (centre xyz, radius across, radius front-to-back). Returns a tube mesh.
    half=True builds only the +X side, for use with a Mirror modifier."""
    bm = bmesh.new()
    loops = []
    count = segments // 2 + 1 if half else segments
    for (cx, cy, cz), ra, rb in rings:
        loop = []
        for i in range(count):
            t = (math.pi * i / (count - 1) - math.pi / 2) if half else 2 * math.pi * i / segments
            loop.append(bm.verts.new((cx + ra * math.cos(t), cy + rb * math.sin(t), cz)))
        loops.append(loop)
    for a, b in zip(loops, loops[1:]):
        n = len(a)
        for i in range(n - 1 if half else n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.data.collections["Character"].objects.link(obj)
    return obj

H = 1.8
torso = loft("body", [((0, 0.00, 0.47 * H), 0.090 * H, 0.060 * H),    # hips
                      ((0, 0.00, 0.58 * H), 0.075 * H, 0.050 * H),    # waist
                      ((0, 0.01, 0.72 * H), 0.100 * H, 0.062 * H),    # chest
                      ((0, 0.00, 0.81 * H), 0.095 * H, 0.045 * H)],   # shoulders
             half=True)
mirror = torso.modifiers.new("Mirror", "MIRROR")
mirror.use_clip = True
```

An arm in a T-pose is the same loft with rings along X instead of Z: build it along Z, then rotate the object 90 degrees about Y and apply the rotation, or write the ring positions directly.

For soft, blobby or very stylized characters, a Skin modifier on a vertex skeleton (one vertex per joint, `skin_vertices` radii from the profiles) gets to a joined, watertight blockout faster than lofts. For hard-edged low-poly characters, use boxes scaled to the profile extents and bevel later.

Gate: front and side `iou` at least 0.80. Do not smooth, join or detail before that.

## Stage 2: forms

In this order, verifying after each group:

1. **Silhouette curves**: add rings where the profile changes direction (calf, knee, elbow, neck), set each ring's radii from the profile rows nearest its height. Add a Subdivision Surface modifier (level 1 in viewport and render for `smooth`; none for `low-poly`).
2. **Join the body**: bridge limbs to the torso (`bmesh.ops.bridge_loops` between the open limb ring and a matching hole) or, for speed over topology, union with a Boolean modifier followed by a voxel Remesh and shrinkwrap back. State in the report which was used: bridged meshes rig well, remeshed ones do not.
3. **Head and face**: from the front and side views, set the skull shape, jaw, and the depth of nose, brow and chin on the side profile. Ears, nose and stylized eyes are separate small objects unless the style is smooth and realistic. Flat-drawn faces (anime, cartoon) are better left as a smooth surface and done as texture in stage 4.
4. **Hands and feet**: mitten hands (palm box, thumb, one finger block) unless the references show separate fingers clearly and quality is `high`. Shoes follow the side profile.
5. **Hair**: a separate mesh. Build a cap from the skull's upper faces (duplicate, scale out by 2 to 4% of head size, solidify), then add clumps or spikes as lofts where the silhouette shows them, front view for width and side view for volume.
6. **Clothes**: tight garments are a material region on the body, not geometry. Loose or layered garments (jacket, skirt, cape, belt) are a duplicate of the body faces they cover, pushed out along normals (`Solidify`, or `bmesh.ops.inset` then move), with the hem and cuffs shaped to the silhouette.
7. **Accessories and props**: separate objects from primitives; position from two views.

Reading the overlay while shaping: red at an edge means push that edge out, blue means pull it in, by the fraction of height the grid cell reports (`references/verification.md`, "From findings to fixes").

Gate: `shape_passed`.

## Stage 3: materials and colour

1. One material per colour region in the spec, named for it (`skin`, `hair`, `jacket_red`). Principled BSDF, Base Color from the sampled hex, Roughness 0.8 to 1.0, Specular (IOR level) low, so the flat-lit comparison render shows the base colour.
2. Convert hex to Blender's linear values: for each channel `c = v / 255`, `c / 12.92` if `c <= 0.04045` else `((c + 0.055) / 1.055) ** 2.4`. Skipping this makes every colour too light and is the usual cause of a uniformly high `delta_e`.
3. Assign per object, or per face group on the body (faces selected by height and side: "below the waist ring", "between elbow and wrist").
4. Also set the material's `diffuse_color` to the same value, so the `flat` render mode and the viewport agree.

```python
def srgb(hexcol):
    v = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in v] + [1.0]

def material(name, hexcol, rough=0.9):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = srgb(hexcol)
    bsdf.inputs["Roughness"].default_value = rough
    m.diffuse_color = srgb(hexcol)
    return m
```

Gate: `colour_passed`. If the hue is right and `delta_e` stays high everywhere, the difference is in rendering, not materials: see the table in `references/verification.md`.

## Stage 4: textures and detail

Only what the references show: face features, patterns, logos, seams, gradients, outlines.

1. **Unwrap**: mark seams where views meet (down the sides of the body and limbs, around the hairline) and unwrap, or use Smart UV Project for hard-surface parts. One UV map, one image per material group that needs texture (1024 or 2048 px), created with `bpy.data.images.new` and saved into the run folder, then packed.
2. **Project the references**: for each face, pick the reference view its normal faces most directly (front, back, side; top for the head and shoulders), map its vertices through that view's orthographic projection into the reference image, and copy pixels into the texture. In practice:
   - add a second UV map per view with a UV Project modifier (projector: that view's camera from `render_views`, which already frames the figure like the reference crop), or compute the UVs directly from vertex positions and the profile's `figure_bbox_px`;
   - bake from those per-view materials to the main UV map (Cycles, bake type Emit or Diffuse colour only), blending between views by the angle between the face normal and the view direction so seams fall where two views agree.
3. **Fill what no view shows** (inner arms, between the legs, soles) with the nearest region's base colour, and list those areas in the report as unverified.
4. **Clean the projection**: reference line art and drawn shading get baked in. Keep them for a stylized character (that is the look); for a smooth one, flatten shading by painting large regions with their base colour and keeping the projected detail only where the review asks for it (face, patterns).
5. **Small features that are geometry in the drawing's style** (buttons, buckles, a visor) are cheap as geometry and compare better than texture: add them as objects.
6. **Outline or toon look**, if the references have it and the user wants the model to carry it: a Solidify modifier with flipped normals and a black material for the outline. Disable it for the comparison renders if the references are measured without outlines, and say which.

Gate: `passed`, and the independent review has no major or moderate finding.

## Before export

- Apply scale and rotation on every object (`obj.data.transform(obj.matrix_world)` then reset the matrix), recalculate normals outward.
- Remove loose vertices and doubles, check there are no faces with zero area.
- Parent every part to one empty named for the character at the origin, so the export has a single root.
- Leave Mirror and Subdivision modifiers live in the `.blend`; the exporters apply them.
- Run `stats()` and record polygon count and materials in the report.
