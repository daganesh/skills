# Verification: measuring, reviewing, deciding what to fix

Each iteration is judged twice: by numbers (`scripts/image_metrics.py`) and by an independent visual review. The numbers are objective but blind to meaning; the review sees meaning but drifts. A run ends as **matched** only when both agree.

## What the numbers mean

`compare-all` runs three kinds of comparison on the same aligned pair of 2D images, all in a script so no model time is spent looking at pixels:

1. **Silhouette** (`iou`): do the two outlines cover the same area.
2. **Colour** (`delta_e`): where both figures are, how far apart are the colours on average.
3. **Pixels** (`pixel_match`): the share of all figure pixels where both figures are present and the colour agrees. It falls for outline errors and for colour errors alike, so it is the strictest single number.

Alignment: each figure is cut out and cropped to its own bounding box. Front, side and back views are scaled to the same height (256 px) and the render is slid sideways to the position of best overlap, so one arm drawn in a different pose does not shift the whole body. The top view is scaled by its larger side and centred. Reported per view:

| Field | Meaning | Reading it |
|---|---|---|
| `iou` | Silhouette overlap: shared area / combined area, 0 to 1 | Proportions and outline. 0.75 is a rough blockout, 0.90 a close match, above 0.95 is rare for hand-drawn references. |
| `delta_e` | Mean colour difference (CIE76, lightly blurred) where both figures overlap | Under 10 looks the same at a glance, 20 is visibly off, 40+ is a different colour or an unpainted surface. |
| `pixel_match` | Share of the pixels of either figure that are covered by both with a colour difference under 20 | 0.9 on clean flat-colour art; hand-drawn shading and line work keep it lower even for a good model. |
| `score` | `100 * (0.65 * iou + 0.35 * max(0, 1 - delta_e / 50))` | For trend and for choosing the best iteration only. Gates use `iou` and `delta_e` directly. |
| `orientation_used` | Which flip or rotation of the render matched best (side: either facing; top: any of 8) | If the side reads `mirrored`, the reference shows the other side: fine for a symmetric character; for an asymmetric one, build the asymmetry on the side the reference shows. |
| `worst_shape_cells` | The 5 cells of an 8 x 4 grid (row 1 = top, column 1 = left) with the lowest overlap, each with `missing` and `extra` | `missing` high: the model is too small or lacks a part there. `extra` high: too big, or a part that should not be there. Both high: right size, wrong place. |
| `worst_colour_cells` | The 5 cells with the highest colour difference, with the mean reference and render colour | Gives the colour to move towards. |

`overall_score` weights the views front 0.35, side 0.30, back 0.20, top 0.15 (renormalised over the views present).

Because each image is scaled to its own height, the numbers ignore absolute size and framing but are sensitive to anything that changes the height: a stray vertex above the head, a missing hat, feet that do not reach the ground. When one view's `iou` is far below the others, look at the overlay for a height-changing difference first, then for a limb in a different pose.

## Thresholds

| Quality | Minimum `iou` per view | Maximum `delta_e` per view | Minimum `pixel_match` per view |
|---|---|---|---|
| `draft` | 0.80 | 25 | 0.55 |
| `standard` | 0.88 | 18 | 0.70 |
| `high` | 0.93 | 12 | 0.82 |

The top view is held to an `iou` 0.08 lower. These are starting values that have not been tuned on real runs: if references contradict each other (recorded in `spec.md`), lower the affected view's bar to what the contradiction allows, write the new value and the reason into `run.json`, and tell the user in the report. Do not lower a threshold just because the run is slow.

## Phases and gates

Work in this order; a phase's work starts only when the previous gate passes, and the phase is recorded in `run.json`. Fixing colour on a wrong shape is wasted: it is redone when the shape moves.

| Phase | Work | Gate to leave it |
|---|---|---|
| `blockout` | Proportions, pose, placement of every part | `iou` at least 0.80 on front and side; the review has no "part missing" or "pose wrong" finding |
| `forms` | Real geometry: silhouette curves, face, hands, hair, garments, accessories | `shape_passed` in `summary.json`; no major shape finding |
| `colour` | Materials and base colours per part | `colour_passed`; no major colour finding |
| `detail` | Painted or projected textures, patterns, small features, shading style | `passed` (shape, colour and `pixel_passed`), and the review has no major or moderate finding |

A later iteration may drop back a phase (a shape fix found during `colour`): do the shape fix first, alone, and re-verify.

## The independent review

The agent that made the changes expects to see them, so the visual judgement is done by a fresh subagent that gets only images and the rubric. Give it, per view, the `<view>_compare.png` sheet, plus the original reference and the raw render at full size, and any files in `refs/extra/`. Do not give it `plan.md`, the step files, the scores, or a description of what changed.

Prompt (fill the paths):

> You are checking a 3D model against the drawings it was built from. For each view you get a sheet with three panels: the reference drawing (left), a render of the 3D model from the same angle (middle), and an overlay (right: red = in the drawing but missing from the model, blue = in the model but not in the drawing). You also get the full-size drawing and render. Views: <list with paths>.
>
> Compare them part by part: overall proportions and pose, head and face, hair, torso, arms and hands, legs and feet, each garment, each accessory, colours, surface patterns and drawn details. Report only differences you can point to in the images. Ignore lighting, line art versus shading, image resolution and background.
>
> Return JSON only: `{"findings": [{"view": "front", "part": "left sleeve", "where": "upper third, left side", "kind": "missing | extra | shape | proportion | position | colour | detail", "severity": "major | moderate | minor", "difference": "what the drawing shows versus what the model shows", "fix": "the change to the model that would remove it"}], "matches_well": ["parts that already match"], "verdict": "same character | recognisable but off | not the same character"}`.
>
> Severity: **major** = a viewer would say it is a different or broken character (part missing, wrong proportions, wrong main colour). **moderate** = noticeable when comparing side by side (shape of a part, a shade, a missing pattern). **minor** = visible only on close inspection.

Save the answer as `iterations/NN/review.json`. If no subagent tool is available, do the review yourself in a separate pass: look at the images first and write the findings before rereading your plan.

Check the review against the numbers before acting on it: a finding of `major` shape difference in a view whose `iou` is 0.95 is probably about interior detail, not outline; a clean review with an `iou` of 0.70 means the reviewer was lenient, and the numbers win.

## From findings to fixes

1. Merge the grid cells and the review findings into one list; a difference seen in two views (front and side both show the head too large) is one fix.
2. Drop everything that belongs to a later phase than the current one.
3. Order by severity, then by size of the affected area. Take at most five.
4. Make each fix measurable. Convert grid cells to the model: the canvas is the figure's bounding box, so row `r` of 8 covers the height range from `1 - r/8` to `1 - (r-1)/8` of the character's height above the feet (front, side and back views); column `c` of 4 covers a quarter of the width, left to right as seen in that view (front: the character's right side is on the left of the picture). A cell with `missing` 0.30 across a part about 0.2 of the height wide needs that edge moved out by roughly 0.06 of the height: start with that, then let the next comparison correct it.
5. Prefer a parameter change over a rebuild (scale, move, a modifier value, a colour), and a rebuild of one part over touching several.

Typical readings:

| Sign | Likely cause | Fix |
|---|---|---|
| `extra` down both sides of the torso rows, front view only | Torso too wide on X | Scale the torso loops on X; depth is untouched |
| `missing` in the top row, `extra` in the bottom row, every view | Head too small, so the whole figure is scaled up in the box | Enlarge the head; do not touch the legs |
| Side `iou` much lower than front | Depth was guessed | Re-read the side profile rows and set each loop's Y size from them |
| High `delta_e` everywhere, right hues | Lighting or view transform, not the materials | Render with `mode="flat"`; check `view_transform` is `Standard` |
| High `delta_e` in a few cells | Wrong or missing material on that part | Set the base colour to the cell's `ref_colour`, then resample from the reference |
| Review: "face is wrong", `iou` fine | Interior features, invisible to silhouettes | `detail` phase: project or paint the face from the front reference |
| Score oscillates between two iterations | Front and side references contradict each other | Record in `spec.md`, pick the front view, lower the side bar with a reason |

## A pass on the numbers is not a match

In the skill's own test run, a simple character passed every `standard` threshold (silhouette 0.91 to 0.96, colour difference 6 to 9) while the front view still showed a hairline that left the forehead bare and the shirt poking through the trousers. Both are interior differences that silhouettes and averaged colour barely register. This is why the `detail` gate needs the review, and why "matched" is never declared from `summary.json` alone.

## What a hand-drawn sheet did in testing

A real turnaround sheet (front, side, back; arms posed differently in each view; white shirt on a white page; ruled guide lines) reached front 0.81, side 0.82, back 0.65 silhouette overlap and 0.50 to 0.62 pixel match after six rounds of part-level modeling: a recognisable blockout, below every `draft` gate. Four more rounds added a face, glasses and joined limbs, which a viewer notices at once, but moved the overall score only from 72.9 to 73.3 before it stalled: the front crept up to 0.83 while the side swung between 0.78 and 0.82. Lessons that are now rules above, and limits still open:

- The back view could not pass: its arms are drawn in another pose than the front's, and its cut-out filled the gap between the legs. Record such views in `spec.md` and report their ceiling instead of chasing it.
- One round went backwards because fix directions were taken from an older overlay. Reread the current overlay for every shape fix.
- The side view oscillated because the comparison slides the render to the best overlap: when the head is too far forward relative to the body, the overlay can equally read as the body being too far back, and correcting the wrong one undoes the previous round. Before a depth fix, decide which part is the anchor (the feet on the ground are the safest) and move the others relative to it.
- Small features (face, glasses, bow tie) barely change `iou`, `delta_e` or `pixel_match`. Past a blockout, the numbers stop separating a better model from a worse one, and nudging parameters stalls: at that point the gain has to come from the modeling method (one joined mesh, sculpted forms, projected textures), not more rounds.
- Sampling the reference (`image_metrics.py strip`) found that the vest ended 0.065 of the height higher than assumed, which no silhouette number showed. Sample garment boundaries and stripes before building them.

## What the joined-mesh route did on the same sheet

Starting from that stalled part model, one run of the coarse-to-fine route (`blender_fit.py`: join, fit, subdivide, fit, rejoin, fit, subdivide, paint; about 15 seconds before rendering) gave:

| View | `iou` before / after | `delta_e` before / after | `pixel_match` before / after |
|---|---|---|---|
| front | 0.83 / 0.94 | 15.7 / 8.7 | 0.63 / 0.89 |
| side | 0.80 / 0.95 | 22.8 / 17.0 | 0.49 / 0.71 |
| back | 0.67 / 0.68 | 16.6 / 8.1 | 0.50 / 0.65 |

Front and side pass the `standard` thresholds; the back does not and cannot while its arms are drawn in another pose. Painting the side drawing's hanging arm onto the body scored higher on the side view (pixel match 0.80) and was wrong in 3D, so it was excluded: when a view contradicts the model's pose, its numbers stop being a target. The turntable showed what the three views do not: a spiked nose, a doubled face at three-quarter angles and soft patches where paint was filled in. Always render and look at the turntable before calling a model matched.

## What the verification cannot tell

Say these in the report rather than implying coverage: surfaces no reference shows (soles, under the arms, the back if no back view) are unverified; depth between the views is interpolated; topology quality, UV layout and suitability for rigging are not measured; colour is compared under flat lighting, not in a lit scene.
