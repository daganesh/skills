# .agents: knowledge for agents working on this repo

This repo is a Claude Code plugin marketplace of skills (markdown instructions, a few helper scripts). No build, no test suite. Read only the row you need.

## Topics
| File | Read when |
|---|---|
| [skill-map](knowledge/skill-map.md) | choosing a skill, or seeing how skills hand off to each other |
| [testing-skills](knowledge/testing-skills.md) | touching any of the 5 test-related skills (shared files, copies, file locations) |
| [conventions](knowledge/conventions.md) | adding or editing a skill, README or link |
| [versioning](knowledge/versioning.md) | changing anything under `plugins/` (bump that plugin's `version`) |
| [data-science-plan](knowledge/data-science-plan.md) | working on the `data-science` plugin while it is being built (agreed design and decisions) |

## Components
Ready-made code to copy into another app, under `components/<name>/` with its own README, tests and LICENSE (not part of any plugin, so no version bump):

| Component | Entry point |
|---|---|
| feedback | [../components/feedback/README.md](../components/feedback/README.md) |
| help-page | [../components/help-page/README.md](../components/help-page/README.md) |

## Kits
Kits under `kits/<name>/`, each with a README (not part of any plugin, no version bump, not MIT): [job-hunt](../kits/job-hunt/README.md) (third-party), [startup-due-diligence](../kits/startup-due-diligence/README.md). The original PDF is kept; `skill/` holds its five skill files as plain files with fixes (self-tests: `python3 scan.py --selftest`, `python3 render.py --selftest`).

`character-modeler` (plugin `modeling`) drives Blender: tested headless on Blender 5.3 (`pip install bpy` plus `libegl1 libgl1-mesa-dri libgles2` for software rendering) on a synthetic character (passes) and one hand-drawn sheet (overall 85 with the joined-mesh route in `blender_fit.py`; front and side pass `standard`, the back view cannot); its live MCP mode and UV-baked textures have not been run. Test reference art is third-party and is not committed.

Scripts: [`usage-report/scripts/usage_report.py`](../plugins/usage/skills/usage-report/scripts/usage_report.py) and [`effort-estimator/`](../effort-estimator/README.md) (`estimate.py`, `analyze.py`).

## Skill folders
Under `plugins/<family>/skills/` (families: develop, test, usage, modeling; manifests in [conventions](knowledge/conventions.md)). Each has a short `README.md` (purpose, when to use, links) and a `SKILL.md` (full instructions). Index: [../README.md](../README.md).

## Keeping knowledge up to date
When you add, rename, split or remove a skill, or change what it reads or writes, update in the same change: its `README.md`, the root [README](../README.md) table, [skill-map](knowledge/skill-map.md), [testing-skills](knowledge/testing-skills.md) if it is test-related, and bump the `version` in that plugin's `plugin.json` (see [versioning](knowledge/versioning.md)).
