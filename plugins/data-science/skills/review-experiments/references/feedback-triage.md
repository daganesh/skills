# Feedback triage

## The file
The results page's feedback form keeps entries in the browser; "Download feedback" saves `feedback-<experiment>-<timestamp>.json`, which the user drops into `experiments/<name>/feedback/`. `uv run python -m dskit feedback --exp <name>` lists them; `--json` prints them whole.

```json
{"schema_version": 1, "experiment": "...", "toolkit_version": "0.1.0", "exported_at": "...",
 "items": [{"id": "...", "type": "bug|feature", "title": "...", "description": "...",
            "severity": "low|medium|high|critical|null", "created_at": "...",
            "context": {"page_state": {"...": "selected metrics, chart type, filters"}, "user_agent": "..."}}]}
```
The same item may appear in several files if the user downloaded more than once; de-duplicate by `id`.

## Triage
Read each item's title, description and `page_state`, and put it in one bucket:

| Bucket | Typical items | Action |
|---|---|---|
| **Workspace fix** | a model idea ("try X"), a setting outside the lock (budget, families, fast-mode caps, tolerance), a question about how to read the page, a data question | propose the change; do it after the user agrees, through the right skill (`run-experiments` for hypotheses, `eda` Step 7 for anything locked); answer questions directly |
| **Upstream issue** | the page shows something wrong (wrong sort, missing runs, broken chart, layout), a `dskit` command misbehaves or its message misleads, a skill instruction is wrong or missing, a feature the toolkit lacks | draft an issue for the plugin (below) |
| **Not actionable** | too vague to act on, or already done | say why; ask the user if they want to add detail |

Check before calling something an upstream bug: reproduce it (regenerate the page with `report`, re-run the command) and make sure it is not caused by an edited `dskit/` copy or an old toolkit version (`dskit/__init__.py` `VERSION` vs the installed plugin's).

## Upstream issue draft
Target: the plugin's repository, https://github.com/daganesh/skills/issues (prefix titles with `data-science:`).

```
Title: data-science: <one-line problem>

**Type:** bug | feature request    **Severity:** <from the item, or your estimate>
**Component:** dskit <command> | results page | skill <name>
**Toolkit version:** <toolkit_version>    **Task type:** <binary|multiclass|regression|forecasting>

**What happened / what is wanted**
<the user's description, rewritten without data values>

**Steps to reproduce**
1. ...

**Expected**
...

**Page state** (results page items only)
<metrics, chart type, filters from context.page_state>
```

Never include data values, column names the user considers sensitive, file paths, credentials, or personal details. Show every draft to the user; file only with their explicit OK. If they agree and `gh` is available: search first (`gh issue list --repo daganesh/skills --search "<keywords>" --state all`), skip duplicates (offer a comment instead), then `gh issue create --repo daganesh/skills --title "<title>" --body-file <draft file>`. Without `gh`, give the user the drafts to paste.
