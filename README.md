# skills

Reusable [Claude Code](https://claude.com/claude-code) skills. Skills live in `plugins/<family>/skills/<skill>/`. Each skill folder has a `README.md` (short summary and links) and a `SKILL.md` (front matter `name` + `description`, then the full instructions), plus optional `references/` and `scripts/`.

Agents: start with [`.agents/README.md`](.agents/README.md), read a skill's `README.md` first and its `SKILL.md` only when using it.

## Skills

**Build**
| Skill | What it does |
|---|---|
| [`project-design`](plugins/develop/skills/project-design/README.md) | PRD → design doc, decision log and task-table plan, via a one-decision-at-a-time interview. |
| [`delivery-pipeline`](plugins/develop/skills/delivery-pipeline/README.md) | Works a task backlog with designer, test-builder, implementer and reviewer agents (tests and code built in parallel on one branch, each role owning its own files), one PR per task. |
| [`create-feedback-form`](plugins/develop/skills/create-feedback-form/README.md) | Adds an in-app feedback / bug-report form with storage and delivery. |
| [`create-help-centre`](plugins/develop/skills/create-help-centre/README.md) | Writes an app's help centre and API docs from its code, readable by people and agents. |

**Repo setup**
| Skill | What it does |
|---|---|
| [`create-knowledge-base`](plugins/develop/skills/create-knowledge-base/README.md) | Creates or refreshes a `.agents/` knowledge base so agents orient without reading all the source. |

**Testing** (they share vocabulary and files, see [testing-skills](.agents/knowledge/testing-skills.md))
| Skill | What it does |
|---|---|
| [`plan-tests-for-change`](plugins/test/skills/plan-tests-for-change/README.md) | Decides which tests a change needs, at which level, in which file, with risk levels. |
| [`review-tests`](plugins/test/skills/review-tests/README.md) | Audits an existing suite and opens prioritized GitHub issues. |
| [`manual-tests`](plugins/test/skills/manual-tests/README.md) | Keeps and runs `.agents/manual-tests.md`, the list of human-checked behaviors. |
| [`test-run-report`](plugins/test/skills/test-run-report/README.md) | Runs the suites and commits a comparable report per run. |

**Data science** (one flow; the toolkit ships in `new-experiment`)
| Skill | What it does |
|---|---|
| [`data-science`](plugins/data-science/skills/data-science/README.md) | Runs the whole experiment flow below, or resumes it, pausing at two checkpoints. |
| [`new-experiment`](plugins/data-science/skills/new-experiment/README.md) | Sets up a uv workspace and the `dskit` toolkit, fetches and profiles the data, and interviews the user one decision at a time into `experiment.yaml`. |
| [`eda`](plugins/data-science/skills/eda/README.md) | Profile, plots and written findings; the user confirms target, drops, split and metric; then the split is made and the judge locked. |
| [`run-experiments`](plugins/data-science/skills/run-experiments/README.md) | Baselines, then the keep-or-revert loop on `pipeline.py` with tuning, feature reduction and thresholds, within a budget. |
| [`review-experiments`](plugins/data-science/skills/review-experiments/README.md) | Results page, audit, the final run scored once on the test set, and triage of feedback from the page. |

The locked judge and keep-or-revert loop follow [karpathy/autoresearch](https://github.com/karpathy/autoresearch); the guardrails follow [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills).

**Cost**
| Skill | What it does |
|---|---|
| [`usage-report`](plugins/usage/skills/usage-report/README.md) | Spend and active hours per project from local transcripts. |
| [`effort-estimator`](effort-estimator/README.md) | Script (not a skill): forecasts cost and time from your past sessions. |

How skills hand off to each other: [skill-map](.agents/knowledge/skill-map.md).

## Components

Ready-made code to copy into your own app, or to point an agent at. Unlike the skills, these are not installed as plugins: copy the folder and follow its README.

| Component | What it is |
|---|---|
| [`feedback`](components/feedback/README.md) | In-app feedback for a React and Node app: bug, requirement and other reports with a screenshot and pasted or picked images, filed as GitHub issues by the server (users need no account), with a swappable delivery interface. Copy the folders and follow its README. It is ready-made code; the `create-feedback-form` skill is the recipe for building a form that fits another stack. |
| [`help-page`](components/help-page/README.md) | A React help centre: navigation tree, Markdown guides, and an API reference generated from your OpenAPI document, with example requests and an optional read-only live explorer. Three columns on wide screens, one on a phone; works under a strict Content Security Policy; needs only React. |

## Kits

Third-party setup kits under `kits/`, each kept as received, with any code pulled out into plain files. They are not plugins and not covered by this repo's license.

| Kit | What it is |
|---|---|
| [`job-hunt`](kits/job-hunt/README.md) | A weekly scan of Israeli companies' job boards, ranked against your CV. Kept as the original PDF, plus its skill files as plain files with bugs fixed (`kits/job-hunt/skill/`). |
| [`startup-due-diligence`](kits/startup-due-diligence/README.md) | A scored company scorecard across six dimensions, tailored to the roles you choose, with a source-approval step before scoring (`kits/startup-due-diligence/skill/`). |

## License

[MIT](LICENSE), for the skills, scripts and components in this repository. Third-party packages a component depends on keep their own licenses.

## Installing

The repo is a Claude Code plugin marketplace (`daganesh-skills`) with four plugins:

| Plugin | Skills |
|---|---|
| `develop` | project-design, delivery-pipeline, create-feedback-form, create-help-centre, create-knowledge-base |
| `test` | plan-tests-for-change, review-tests, manual-tests, test-run-report |
| `usage` | usage-report |
| `data-science` | data-science, new-experiment, eda, run-experiments, review-experiments |

In Claude Code:

```
/plugin marketplace add daganesh/skills
/plugin install test@daganesh-skills
```

Or from a shell (`--scope project` shares it with the team through `.claude/settings.json`):

```sh
claude plugin marketplace add daganesh/skills
claude plugin install develop@daganesh-skills --scope user
```

Plugin skills are namespaced: `/test:review-tests`, `/develop:project-design`. Claude also picks them up from their descriptions. Run `/plugin marketplace update daganesh-skills` to get new versions.

**Without plugins:** copy a skill folder into `~/.claude/skills/` (all projects) or `<project>/.claude/skills/` (one project). Copy all four test skills together, because `manual-tests` and `test-run-report` read `review-tests/references/test-strategy.md`. Copy the five data-science skills together too, because `data-science` runs the other four.

```sh
cp -r plugins/develop/skills/create-feedback-form ~/.claude/skills/
```

`effort-estimator/` is a standalone script, not part of any plugin: run it from a clone.

## Adding a skill

See [conventions](.agents/knowledge/conventions.md).
