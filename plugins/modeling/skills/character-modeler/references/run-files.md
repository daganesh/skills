# Run folder and run.json

One folder per character, default `./characters/<name>/`. Nothing in it is overwritten: a new iteration gets a new folder.

```
characters/<name>/
  run.json                 parameters, connection, iteration history, end reason
  budget.json              written by scripts/budget.py (clock, limits, a lap per iteration)
  spec.md                  the character spec (SKILL.md step 3)
  build.py                 rebuilds the whole character from a params.json (playbook, "Build from parameters")
  refs/
    front.png side.png back.png top.png      one file per view, as supplied (cropped from a sheet if needed)
    <view>_profile.json                      from image_metrics.py profile
    extra/                                   three-quarter views, close-ups, colour sheets: visual review only
  iterations/
    00/model.blend                           the empty scene with reference boards
    01/
      plan.md                                the fixes this iteration applies (absent for 01)
      params.json                            this iteration's numbers for build.py
      steps/01_blockout_torso.py ...         every Blender script run, in order
      model.blend                            saved with textures packed
      renders/<view>.png                     transparent orthographic renders
      compare/summary.json                   scores and pass flags
      compare/<view>.json                    full grid for one view
      compare/<view>_compare.png             reference | render | overlay
      review.json                            the independent review's findings
    02/ ...
  final/
    <name>.blend  <name>.glb                 the best iteration, and its exports
    renders/  compare/  turntable/
    report.md
```

## run.json

```json
{
  "name": "hero",
  "created": "2026-12-25T10:00:00Z",
  "skill_version": "0.1.0",
  "params": {
    "quality": "standard", "height_m": 1.8, "style": "smooth",
    "max_iterations": null, "budget": "15usd", "export": ["glb"],
    "thresholds": { "min_iou": 0.88, "max_delta_e": 18.0 }
  },
  "blender": { "mode": "mcp", "version": "4.2.3" },
  "views": ["front", "side", "back"],
  "phase": "forms",
  "best_iteration": 3,
  "iterations": [
    {
      "n": 1, "phase": "blockout", "started_from": 0,
      "changes": ["blockout of torso, head, limbs from profile rows"],
      "overall_score": 61.4,
      "views": { "front": { "iou": 0.74, "delta_e": 41.0 }, "side": { "iou": 0.70, "delta_e": 44.2 } },
      "review": { "major": 4, "moderate": 3, "minor": 0 },
      "spent": { "usd": 1.10, "tokens": 410000, "minutes": 9.5 },
      "decision": "continue"
    }
  ],
  "end": { "reason": "matched | iteration-limit | budget | stalled | stopped-by-user", "at_iteration": 7 }
}
```

- `phase` is one of `blockout`, `forms`, `colour`, `detail` (gates in [verification](verification.md)).
- `started_from` is the iteration whose `model.blend` this one began from: the previous one, or the best one after a regression.
- `thresholds` starts from the quality preset; if they are changed mid-run (for example a lower ceiling because the references contradict each other), record the change and the reason in `changes`.
- `decision` is `continue`, `reverted` (the next iteration starts from `best_iteration`), or the end reason.

## Resuming

A run can be continued in a later session: read `run.json` and `spec.md`, open `iterations/<best_iteration>/model.blend`, run `budget.py start` again (it keeps the clock and laps, and takes a new limit if one is given), and carry on from the loop's decide step. The clock is not paused in between: a time budget includes the gap, and a token or dollar budget includes any other Claude Code work done in the same working directory since the original start. If that matters, give the resumed run a fresh limit sized for the remaining work and say in the report that the run was resumed.
