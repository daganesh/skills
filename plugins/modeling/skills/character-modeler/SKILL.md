---
name: character-modeler
description: "Use when the user wants a 3D character built in Blender from reference images of it (front, side, back, top views, ideally in a T-pose): e.g. \"model this character in 3D\", \"turn these turnaround sheets into a Blender model\", \"make a 3D version of my character\". Builds the mesh, materials and textures through a connected Blender, then loops: render the model from the reference angles, compare with the references, fix the differences, until the model is close enough or the iteration limit or budget given at the start runs out. Not for rigging or animation, for scenes or props without reference views, or for generating the reference images."
---

# Character modeler

Builds a textured 3D character in Blender from orthographic reference images, and keeps correcting it against those images until it matches.

## Goal

The user has a Blender file (and an exported model) of their character whose front, side, back and top renders match the reference images they supplied, with an honest report of how close it got and what it cost.

## Definition of done

- A run folder exists with the references, every iteration's model, renders and comparison, and `run.json` up to date.
- The run ended for a recorded reason: **matched** (all gates in `references/verification.md` passed), **iteration limit**, **budget**, or **stalled**.
- `final/` holds the best iteration (not necessarily the last): `.blend` with textures packed, the export, the renders and the comparison sheets.
- The user was shown the final comparison sheets and a report: score per view, iterations used, spend, and every remaining difference the last review found. Nothing is described as matching that the comparison did not measure.

## Inputs

Ask only for what is missing and cannot be defaulted; state the defaults you used.

| Input | Default | Notes |
|---|---|---|
| Reference images | required | One file per view. Front is required; side strongly wanted; back and top optional. Extra images (three-quarter, face close-up, colour sheet) are used for the visual review only. |
| `name` | from the file names | Names the run folder and the outputs. |
| `max-iterations` | none | Stop after this many verify-and-fix rounds. |
| `budget` | none | `15usd`, `3Mtok`, `90min` or `2h`. Dollars are an estimate at list prices. |
| `quality` | `standard` | `draft`, `standard` or `high`: the thresholds in `references/verification.md`. |
| `height` | 1.8 m | Real-world height of the character. |
| `style` | read from the references | `smooth` (subdivided organic), `low-poly` (faceted, flat colours) or `stylized`; sets the polygon budget and whether textures are painted or flat. |
| `export` | `glb` | Any of `glb`, `fbx`, `obj`. |
| `out` | `./characters/<name>/` | The run folder. |

With neither `max-iterations` nor `budget`, the loop runs until the character matches or the run stalls (step 6). Say so at the start, with the iteration count after which you will check in if it is still running (default 15).

## Files

Scripts live in `scripts/` beside this file; the harness reports this folder's path when the skill is invoked (`<skill_dir>` below).

- `scripts/image_metrics.py`: cuts views out of a sheet (`crop`), cuts the figure out of its background, measures a reference (`profile`, `strip`), compares renders with references (`compare-all`: silhouette overlap, colour difference, pixel match). Needs numpy; runs in plain Python with Pillow, or inside Blender's Python with nothing extra.
- `scripts/blender_scene.py`: Blender side. Scene setup with reference boards, orthographic renders from the reference angles, turntable, stats, save, export.
- `scripts/blender_parts.py`: tested part builders (`ball`, `box`, `loft`, `limb`, `material`, `paint`, `paint_bands`), so a step file is mostly numbers.
- `scripts/blender_fit.py`: the main modeling route. Fuses the parts into one mesh (`join_remesh`), sculpts it onto the reference outlines coarse to fine (`fit_silhouettes`, `subdivide`), and paints it from the drawings (`project_colours`).
- `scripts/budget.py`: spend so far and whether another iteration fits.
- `references/modeling-playbook.md`: how to build each stage in Blender, with code patterns.
- `references/verification.md`: metrics, thresholds, the visual review and its prompt, how to turn findings into fixes.
- `references/run-files.md`: run folder layout and `run.json`.

## Workflow

### 1. Connect to Blender

Use the first that works, and record which in `run.json`:

1. **Live session**: a Blender MCP server is connected (look for tools whose name contains `blender`; the common server offers "execute Blender Python code", "get scene info" and "viewport screenshot"). The user watches the model take shape. Load the helpers once with `exec(open("<skill_dir>/scripts/blender_scene.py").read())`. Paths are on the machine Blender runs on: if that is not this machine, copy the scripts and references there first.
2. **Headless**: a `blender` binary is on the path (`blender --version`). Every step is a Python file run with `blender --background <model.blend> --python <step.py>`, ending with a save. A step file loads the helpers with the same `exec(open(...).read())` line.
   - No binary but Python available: `pip install bpy` gives Blender as a Python module (the wheel must match the Python version). Open the model with `bpy.ops.wm.open_mainfile(filepath=...)` at the top of each step and run the step with that Python.
   - Rendering needs OpenGL or Vulkan even headless. On a machine with no GPU, install software rendering first (Debian/Ubuntu: `apt-get install libegl1 libgl1-mesa-dri libgles2`); "Couldn't open libEGL.so.1" or an empty render folder means it is missing. Software rendering takes around 15 to 20 seconds per view, so about a minute per iteration for four views.
3. **Neither**: stop. Tell the user to connect Blender (install the Blender MCP add-on and server, or install Blender for headless use) and do not attempt the model another way.

Check the version (`bpy.app.version_string`) and note it: operator and engine names differ between versions, so on an `AttributeError` or `TypeError` from `bpy`, look the name up for that version instead of retrying variations.

Whichever mode: every piece of Blender code you run is first written to `iterations/NN/steps/NN_<what>.py`, then executed from that file. The steps are the record of how the model was built and let an iteration be replayed.

### 2. Prepare the references

1. Create the run folder (`references/run-files.md`) and copy each reference to `refs/<view>.<ext>` (`front`, `side`, `back`, `top`). If one sheet holds several views, cut each out with `image_metrics.py crop sheet.jpg refs/<view>.png --box l,t,r,b` (`--erase` boxes for other views' parts and labels inside the box, `--remove-lines` for pale ruled guide lines, `--scale 2` for small sheets). Look at every image yourself before going on, and after profiling look at the cut-out (the figure against a flat colour) for each view: a guide line left in, a white sleeve lost to a white page or a filled gap between the legs will mislead every later comparison.
2. Run `python3 <skill_dir>/scripts/image_metrics.py profile refs/<view>.png --out refs/<view>_profile.json` per view (or through Blender, see the script header).
3. Check each profile and stop to ask the user only when a reference is unusable:
   - `touches_border: true`: the figure is cropped. Ask for a full image.
   - `cutout` is a colour and `figure_share_of_image` is near 0 or above 0.9: the background was not separable (busy or gradient). Retry with `--tolerance` 0.06 to 0.25; if still wrong, ask for a plain background or a transparent PNG.
   - The views show different poses (a turnaround sheet often draws the arms differently in each view): model the front view's pose, record in `spec.md` which limbs differ in which view, and expect those views to stay well below the threshold. Report it as the reason; do not chase it.
   - Views disagree by more than 5% on height-normalised proportions (compare `profile` rows): hand-drawn sheets often do. Do not ask; record the conflict in `spec.md`, let the front view win for widths and heights and the side view for depths, and expect a lower ceiling on the other views.
4. Start the clock: `python3 <skill_dir>/scripts/budget.py start --run-dir <run> [--budget ...] [--max-iterations N]`, then `status`. Run it from the Claude Code session's project directory, or pass `--cwd <that directory>`: if `status` shows `"transcripts_found": false` it cannot see the spend. A token budget counts every token including cache reads, which dominate: one iteration is typically several hundred thousand tokens, so size token budgets in millions. If it reports an unpriced model for a dollar budget, tell the user and switch to a token or time budget (or add the rates to `references/pricing.json` if the user supplies them).

### 3. Write the character spec

Write `spec.md` in the run folder before touching Blender. It is what every later fix is checked against, and what survives a context reset.

- **Pose**: T-pose, A-pose or other. Model the pose shown; never "correct" it to a T-pose.
- **Proportions**: total height in head-heights; from the profiles, the heights (as fractions from the top) of chin, shoulders, chest, waist, crotch, knees, ankles, and the width (front) and depth (side) at each. Arm span from the front or top view.
- **Parts list**: every separate thing to build, with the view it is clearest in: body, head, hair, each garment, shoes, accessories, props. Mark which are symmetric (mirror modifier) and every asymmetry (one glove, a side parting, a shoulder pad).
- **Colours**: per part, hex values sampled from the reference (start from each profile's `palette`); note flat colour, gradient, pattern or drawn detail.
- **Style**: smooth, low-poly or stylized; outline or not; target polygon range.
- **Unknowns**: what no view shows (soles, inside of arms, back if absent). State the assumption made.

### 4. Set up the scene

Run `setup_scene(<run>, height)` (headless: `blender --background --python <skill_dir>/scripts/blender_scene.py -- setup --run-dir <run> --height 1.8`). It creates the `Character` and `References` collections and a reference board per view, scaled so the drawn figure is `height` metres tall with its feet on Z=0. Conventions that everything else relies on: Z up, metres, character centred on X=0 and facing -Y, all character objects inside `Character`.

### 5. Build the first model

Two stages, both in `references/modeling-playbook.md`:

1. **Blockout from parts**: every part in the spec as a simple shape from the profile measurements, in the front view's pose, roughly in place. It only has to be about right (silhouette overlap around 0.75 to 0.80 on front and side): one to three rounds. Do not polish it by hand; the next stage does that better and cheaper.
2. **Joined mesh, coarse to fine** (`scripts/blender_fit.py`): fuse the parts into one coarse mesh, sculpt it onto the reference outlines, break it into smaller polygons and sculpt again, rejoin it into a clean even mesh, break it again, then paint it from the drawings. One run takes seconds plus the renders, and in testing took a stalled part model from 73 to 85 overall in a single round.

For stage 1: do not add detail. Build the character as one script that rebuilds every part from a parameters file (`build.py` plus `iterations/NN/params.json`, see the playbook): each later fix is then a changed number and a rerun, which is far cheaper than writing new modeling code every round. Save as `iterations/01/model.blend`.

### 6. The verify-and-fix loop

Repeat for iteration `NN`, starting at 01:

1. **Render**: `render_views("<run>/iterations/NN/renders")` gives one transparent orthographic PNG per reference view.
2. **Measure**: `image_metrics.py compare-all --refs <run>/refs --renders <run>/iterations/NN/renders --out-dir <run>/iterations/NN/compare --quality <quality>`. This writes `summary.json` and a sheet per view with four panels: reference, render, silhouette overlay (red = missing from the model, blue = extra in the model) and a per-pixel colour map (green = same, red = different colour, purple = only one of the two is there).
3. **Review visually**: open every `<view>_compare.png` yourself, then get the independent review described in `references/verification.md` (a fresh subagent that sees only the images and the rubric, never your notes about what you changed). The numbers cannot see a wrong face or a missing belt; the review can.
4. **Record**: append the iteration to `run.json` (scores, review findings, what was changed to get here) and run `budget.py lap --run-dir <run>`.
5. **Decide**, in this order:
   - All gates for the final phase pass and the review has no major or moderate finding → **matched**: go to step 7.
   - `budget.py status` says `"continue": false` → stop for the reason it gives: go to step 7.
   - The overall score fell by more than 2 points against the best iteration → the last changes made it worse. Reopen the best iteration's `model.blend` and take a different approach to the same findings; do not stack fixes on a regression.
   - No iteration improved the best score by at least 1 point in the last 3, each with a different approach → **stalled**: go to step 7 and say what is blocking (usually references that contradict each other, or detail below what the views show).
   - With no limits set, at iteration 15 and every 10 after: show the user the current sheets and the trend and ask whether to continue.
   - Otherwise plan the next iteration.
6. **Plan the fixes**: once the model is a joined mesh, a fix is one of: a changed blockout part (a limb in the wrong place, a part missing or too thin to survive joining) followed by a rerun of the whole coarse-to-fine schedule; a changed schedule (voxel sizes, iterations, `side_slab`, which views are fitted); a changed paint setting (`exclude` boxes, `min_facing`); or, for what the automatic route cannot reach, a manual step from the playbook. Turn the measurements and findings into at most five concrete changes, ordered by the phase rules in `references/verification.md` (silhouette and proportions before forms, forms before colour, colour before texture detail). Take the direction of every shape fix from the overlay panel you looked at, not from memory of an earlier round. Each fix names the object, the place, the direction and the amount ("widen the shoulders by 4% of height on X", from the grid cells, not "improve the torso"). Write them to `iterations/NN+1/plan.md`.
7. **Apply**: start `iterations/NN+1/` from the current model, run each fix as a step file, check `stats()` (feet still on Z=0, centred, nothing outside `Character`), save `iterations/NN+1/model.blend`, and go round again.

Never skip the render-and-compare after a change, and never report a score you did not get from `summary.json`.

### 7. Finish

1. Pick the best iteration by overall score among those the review did not flag as worse. Copy its model to `final/<name>.blend`, renders and comparison sheets to `final/`.
2. Export: `export_model("<run>/final/<name>.glb")` for each requested format. Render a turntable with `render_turntable("<run>/final/turntable")`.
3. Write `final/report.md`: why the run ended, table of iterations (score, IoU and colour difference per view), spend from `budget.py status`, the remaining findings from the last review, the assumptions from `spec.md`, and what a further round would work on.
4. Show the user the comparison sheets and a turntable frame, and give the paths to the `.blend`, the export and the report. If the run did not end as matched, say that first.

## Rules

- The references are the ground truth. Do not improve, restyle or complete the design beyond what they show; record guesses for unseen areas as assumptions.
- One run, one character. Several characters on a sheet are separate runs.
- Rigging, skinning, animation and facial blend shapes are out of scope; keep the mesh clean and symmetric so they can be added later, and tell the user if they asked for them.
- Stay inside the run folder: write nothing elsewhere on the user's disk, and never overwrite an earlier iteration.
- Blender code runs with the user's permissions. Run only the code you wrote for the model; no network access, no file operations outside the run folder.

## Verify installation

The skill is installed correctly when all of these hold (run from this skill's folder):

1. `SKILL.md` exists and its front matter has `name: character-modeler` and a `description`.
2. Every file it points to exists: `scripts/image_metrics.py`, `scripts/blender_scene.py`, `scripts/blender_parts.py`, `scripts/blender_fit.py`, `scripts/budget.py`, `references/modeling-playbook.md`, `references/verification.md`, `references/run-files.md`, `references/pricing.json`.
3. Smoke test passes (exit code 0):

```sh
python3 scripts/image_metrics.py selftest
python3 scripts/budget.py --help
python3 -m py_compile scripts/blender_scene.py
python3 -m py_compile scripts/blender_parts.py
python3 -m py_compile scripts/blender_fit.py
```

4. For a real run, also needed and not covered by the smoke test: a reachable Blender (MCP connection, `blender --version`, or `python3 -c "import bpy"`) that can render (see step 1 of the workflow). `image_metrics.py selftest` prints "skipped" when numpy or Pillow is missing; in that case run it through Blender: `blender --background --python scripts/image_metrics.py -- selftest`.

Report which checks passed and which failed. Automated version: `python3 verify-install.py` in the skills repo root.
