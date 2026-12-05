# Skill map

| Skill | Group | One line |
|---|---|---|
| [project-design](../../plugins/develop/skills/project-design/README.md) | build | PRD → design, decision log, task plan |
| [delivery-pipeline](../../plugins/develop/skills/delivery-pipeline/README.md) | build | designer / test-builder / implementer / reviewer agents work a task backlog (one branch per task, strict file ownership) |
| [create-feedback-form](../../plugins/develop/skills/create-feedback-form/README.md) | build | in-app feedback form recipe |
| [create-help-centre](../../plugins/develop/skills/create-help-centre/README.md) | build | help centre and agent-readable docs written from the code |
| [create-knowledge-base](../../plugins/develop/skills/create-knowledge-base/README.md) | repo setup | `.agents/` knowledge base for a repo |
| [plan-tests-for-change](../../plugins/test/skills/plan-tests-for-change/README.md) | testing | which tests a change needs |
| [review-tests](../../plugins/test/skills/review-tests/README.md) | testing | audit a suite, open issues |
| [manual-tests](../../plugins/test/skills/manual-tests/README.md) | testing | keep and run the manual test list |
| [test-run-report](../../plugins/test/skills/test-run-report/README.md) | testing | run suites, commit a report |
| [data-science](../../plugins/data-science/skills/data-science/README.md) | data science | runs or resumes the whole experiment flow, two checkpoints |
| [new-experiment](../../plugins/data-science/skills/new-experiment/README.md) | data science | uv workspace, `dskit` toolkit, data fetch, decision interview |
| [eda](../../plugins/data-science/skills/eda/README.md) | data science | profile, plots, findings; confirm, split, lock the judge |
| [run-experiments](../../plugins/data-science/skills/run-experiments/README.md) | data science | baselines, then keep-or-revert loop on `pipeline.py` |
| [review-experiments](../../plugins/data-science/skills/review-experiments/README.md) | data science | results page, audit, final test once, feedback triage |
| [usage-report](../../plugins/usage/skills/usage-report/README.md) | cost | spend and hours per project |
| [effort-estimator](../../effort-estimator/README.md) | cost | forecast cost/time (script, not a skill) |

## Typical chains
- New project: `project-design` → `delivery-pipeline` (per task: `plan-tests-for-change`).
- Onboard a repo: `create-knowledge-base` → creates `testing.md` that the testing skills read.
- Test lifecycle: `plan-tests-for-change` (new manual entries) → `manual-tests` ← `review-tests` (retire automated ones); `test-run-report` records runs and lists manual tests due.
- Data science: `new-experiment` → `eda` (checkpoint, lock) → `run-experiments` (checkpoint after baselines) → `review-experiments`; `data-science` runs them in order and resumes.
- Budget: `effort-estimator` before, `usage-report` after.
