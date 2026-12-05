# Conventions

## Layout
```
.claude-plugin/marketplace.json   marketplace "daganesh-skills": lists the plugins
plugins/<family>/                 develop, test, usage, data-science
  .claude-plugin/plugin.json      name, version, description
  skills/<skill>/                 one folder per skill (below)
effort-estimator/                 standalone script, in no plugin
components/<name>/                ready-made code to copy, in no plugin
kits/<name>/                      third-party kits: original kept, code extracted to plain files, README
```
Skills are auto-discovered from `skills/`; installed, they are invoked as `/<family>:<skill>`.

## Versions
Each `plugin.json` has its own `version`; bump it with every change to that plugin. When and how: [versioning](versioning.md).

## A skill folder
```
<skill>/
  SKILL.md      front matter (name, description) + instructions; description says when to trigger
  README.md     ≤ 20 lines: purpose, use-when, related skills (relative links), entry point
  references/   optional, loaded on demand by SKILL.md
  scripts/      optional helpers
```
`effort-estimator/` is the exception: scripts and a README, no `SKILL.md`.

## Adding a skill
1. Pick a family and create `plugins/<family>/skills/<skill>/` with `SKILL.md` and `README.md`. Bump that plugin's version ([versioning](versioning.md)).
2. Add a row to the root [README](../../README.md) and to [skill-map](skill-map.md).
3. Link it from the READMEs of skills it hands off to or reads from, and link back.

## Links
A skill's `SKILL.md` may only reference files in its own plugin (an installed plugin is copied on its own), so `../<other-skill>/` is fine within a family and never across families. READMEs may link across families (`../../../<family>/skills/<skill>/README.md`).

Relative links only, README to README for skill-to-skill, to a specific `references/` file when that file is the point. Keep READMEs short: detail belongs in `SKILL.md`.
