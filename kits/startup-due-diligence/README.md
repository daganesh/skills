# Startup due diligence

A `startup-due-diligence` skill for Claude Code: a scored company scorecard across six dimensions (financial, market, team, product, legal/risk, culture), tailored to the roles you choose, with a verdict per role.

## What it does

`/startup-due-diligence [company]` runs in two rounds:

1. **Round 1:** asks which roles and points of view the scorecard should serve (first use, then on request), researches the company, and returns a source inventory. You approve, remove or add sources before it scores anything.
2. **Round 2:** builds the scorecard only from approved sources, with a comparison table and verdict per role, a SWOT, and an AI-disruption outlook. The scorecard is saved as a Google Doc.

## What is here

| Path | Holds |
|---|---|
| `skill/SKILL.md` | The full skill instructions. |

## Install

```sh
mkdir -p ~/.claude/skills && cp -r kits/startup-due-diligence/skill ~/.claude/skills/startup-due-diligence
```

Then run `/startup-due-diligence [company]` in Claude Code. Saving to Google Drive needs the Google Drive connector.
