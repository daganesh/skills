# character-modeler

Builds a textured 3D character in Blender from reference images (front, side, back, top, ideally a T-pose), then loops: render from the same angles, compare with the references, fix, until it is close enough or the iteration limit or budget runs out.

**Goal:** The user has a Blender file and an exported model of their character whose renders match the reference images, with an honest report of how close it got and what it cost. **Done when:** see [Definition of done](SKILL.md#definition-of-done); **check the install:** [Verify installation](SKILL.md#verify-installation).

- **Use when:** "model this character in 3D from these views", "turn my turnaround sheet into a Blender model".
- **Needs:** a connected Blender (Blender MCP server for a live session, or a `blender` binary for headless runs).
- **Options per run:** `max-iterations`, `budget` (`15usd`, `3Mtok`, `90min`), `quality` (`draft`, `standard`, `high`), `height`, `style`, `export`. With no limit it runs until matched or stalled.
- **Writes:** `characters/<name>/` with references, a model, renders and comparison per iteration, and `final/` (`.blend`, export, turntable, report).
- **Not for:** rigging, animation, or making the reference images.
- **Key files:** [`SKILL.md`](SKILL.md) · [`references/modeling-playbook.md`](references/modeling-playbook.md) · [`references/verification.md`](references/verification.md) · [`references/run-files.md`](references/run-files.md) · [`scripts/`](scripts) (`image_metrics.py`, `blender_scene.py`, `blender_parts.py`, `blender_fit.py`, `budget.py`)
- **Status:** tested headless on Blender 5.3. A simple flat-colour test character reached a pass in three rounds. On a real hand-drawn turnaround sheet, hand-tuned parts stalled at a blockout (overall 73), and the joined-mesh, coarse-to-fine route with projected colours then reached overall 85 (silhouette 0.94 front, 0.95 side; the back view, drawn in another pose, stays at 0.68). Visible flaws remain from three-quarter angles. Not yet run: the live MCP mode, UV-baked textures.

Up: [skills index](../../../../README.md)
