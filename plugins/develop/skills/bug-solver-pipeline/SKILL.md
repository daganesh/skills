---
name: bug-solver-pipeline
description: "Use when the user wants open bugs fixed by a multi-agent pipeline, e.g. \"run the bug pipeline\", \"solve the open bugs\", \"fix bugs #12 #15 with agents\", \"bug-solver-pipeline\". Five kinds of background agent work each bug: root-cause analysis (findings written into the issue), designer (a generic fix design on a new branch; stops for human review when the change is high-stakes), tester (tests that fail before the fix, written from the issue only) and implementer (code from the design only, draft PR) in parallel, and a reviewer that proves fail-before / pass-after, gates the code and merges. Issue labels track each bug's stage. With no other instructions it takes every open issue labelled `bug` in the current repo. Not for building new features from a task list: use delivery-pipeline for that."
---

# Bug-solver pipeline: root cause → design → tests + code → review

Drives a repo's open bugs to merged fixes with five kinds of independent background agents, instead
of one session doing everything serially. This is the coordinator's playbook: **you** (the invoking
session) stay in the loop the whole time. You pick the bugs, launch agents, relay between them,
resume them when they stop, keep each issue's label right and report to the user. You never do the
analysis, design, test, implementation or review work yourself; the agents do.

It is `delivery-pipeline` adapted to bugs, and reuses its shared vocabulary: the **test levels**
table and the **coding best-practices checklist** in `../delivery-pipeline/SKILL.md`. Read both
before filling in any agent prompt. The prompt templates are in `references/agent-prompts.md`.

Required sibling skills: `delivery-pipeline`

## Goal

Every selected bug ends merged through its own reviewed PR, or stopped at a labelled stage
(`needs-info` or `design-review`) with the reason written on the issue, with the user kept informed.

## Definition of done

- Every selected bug carries exactly one stage label, and it is `completed`, `needs-info` or
  `design-review`. None is left at `design`, `in-progress` or `code-review`.
- Every `completed` bug has a merged PR that closed the issue, a root-cause section in the issue
  body and a design file on `main`.
- Every `needs-info` or `design-review` bug has a comment saying what is missing or what needs
  approval.
- No pipeline agent is still running.
- `main` passes the repo's tests after the last merge.
- The user received a summary table: issue, stage, PR link, and the queue waiting for them.

## The five agent types

| Agent | Reads | Writes | Never |
|---|---|---|---|
| **Root cause** | the issue, the code, logs, a reproduction | a root-cause section appended to the **issue body**; the stage label | code, tests, branches |
| **Designer** | the issue (with root cause), decisions, knowledge base, code | `<branch>` and the design file on it; the stage label | production code, tests |
| **Tester** | **only the issue body** (report + root cause) and existing tests | **test files only**, on `<branch>` | the design file, production code, issue comments |
| **Implementer** | the issue and the design file | **non-test files only**, on `<branch>`; the draft PR | any test file, even to read it |
| **Reviewer** | everything: issue, design, branch, PR, CI | PR comments, the ready/merge actions, the stage label | production code, tests |

**Stage labels.** A bug carries one of these at a time, alongside `bug`. Create any that are missing
(`gh label create <name> --color <hex> --description <text>`) before the first launch:

| Label | Meaning | Set by |
|---|---|---|
| `needs-info` | no root cause found; the issue says what is needed | root cause |
| `design` | root cause found and written into the issue; designer working | root cause |
| `design-review` | design is high-stakes, or the bug bounced too often; waiting for an `approved` comment | designer, reviewer or coordinator |
| `in-progress` | tester and implementer working | designer |
| `code-review` | reviewer working | reviewer |
| `completed` | PR merged | reviewer |

The agent that finishes a stage sets the next label (`gh issue edit <n> --remove-label <old>
--add-label <new>`). You check it on every notification and fix it if it is wrong.

**One branch per bug**, `<branch>`, opened by the designer (the repo's branch convention, else
`fix/<issue>-<slug>`). The tester and the implementer both push to it, each from its own worktree on
a local branch, kept apart by **file ownership**: every path is either a *test file* (the inventory
below fixes the rule) or a *non-test file*. The tester touches test files only; the implementer and
the designer touch non-test files only.

**Isolation is what makes the fix trustworthy.** The tester writes from the bug, not from the fix,
so a test that fails before and passes after proves the bug is gone. The design file is on the
same branch, so the tester is *instructed* not to open it; nothing technical stops it, which is why
the reviewer re-checks that the tests target the reported behaviour rather than the design.

```
              ┌─ needs-info (stop)
root cause ───┤
              └─ design ─► designer ─┬─ high-stakes ─► design-review (stop until "approved")
                                     │
                                     └─ in-progress ─┬─► tester (test files, issue only) ─────┐
                                                     └─► implementer (code, design only) ─────┤
                                                          opens draft PR                      │
                                                     code-review ◄────────────────────────────┘
                                                          reviewer: fail before / pass after,
                                                          gates, ready, merge ─► completed
```

## Caps and models (defaults)

| Agent | Max instances at once | Model |
|---|---|---|
| Root cause | 2 | `opus` |
| Designer | 2 | `fable` |
| Tester | 2 | `sonnet` |
| Implementer | 2 | `sonnet` |
| Reviewer | 2 | `opus` |

Different instances always work on **different bugs**: never two of the same role on one bug or one
PR. The user can change caps or models at launch.

Launch every agent with the `Agent` tool, `subagent_type: "general-purpose"`, the role's `model`,
and `isolation: "worktree"` (the root-cause agent too, since it may run code to reproduce). Do not
use `subagent_type: "fork"`: a fork ignores the `model` setting, and it would inherit this
conversation, which breaks the tester's and implementer's isolation. The templates are therefore
self-contained: fill in every `<...>` placeholder.

## Before launching anything

1. **Select the bugs.**
   - The user named bugs or gave other instructions (issue numbers, a label, a priority, a repo):
     follow them.
   - Otherwise: every open issue labelled `bug` in the current repo
     (`gh issue list --state open --label bug --limit 500`).
   - Leave out issues labelled `needs-info` or `completed`, and those with an open PR that this
     pipeline did not open. Leave out issues labelled `design-review`, unless a repo collaborator
     commented `approved` after the label was set (`gh api repos/<o>/<r>/issues/<n>/timeline`
     shows when it was added). For those, the comment may carry requested changes, which go to the
     designer first.
   - **Resume** issues already mid-pipeline from their label: `design` → designer (reuse its
     branch if pushed), `in-progress` → whichever of tester and implementer has not handed off,
     `code-review` → reviewer.
2. **Check for other automation** working the same issues (bots, label-triggered actions, other
   sessions with open branches for them). If any, tell the user and ask before racing it.
3. **Inventory the repo** and fill it into every template:
   - test levels with real tooling, where each kind of test lives, the exact commands CI runs, and
     any known-flaky check;
   - the **test-file path rule**, checkable from a commit's file list (e.g. everything under
     `<pkg>/tests/`, `e2e/`, fixtures and helpers);
   - the requirements, locked-decision and architecture docs, the knowledge base (`.agents/`,
     `CLAUDE.md`), the branch, commit and PR title conventions, and where design files go (the
     repo's design folder, else `docs/design/`);
   - the repo's **audit-trail and logging** conventions (what is audited, through which helper);
   - whether the `log-viewer` and `test-triage` skills are installed, so the root-cause agent can
     use them.
4. **Confirm with the user**, briefly: the bugs and the order (highest priority label first), the
   caps and models, and that the reviewer **merges** a fix once it is verified and CI is green.
5. **Make sure `git` and `gh` are authenticated**. If pushes have been flaky, set
   `git config http.version HTTP/1.1` and a larger `http.postBuffer`.

## High-stakes changes (the design-review stop)

The designer classifies its design. Any one of these makes it high-stakes: commit the design,
label `design-review`, comment on the issue, and stop that bug.

- a larger architecture change: a new module or layer, a moved boundary, a changed port or interface;
- an API change: a public route, request or response shape, error contract, CLI or wire format;
- a dependency change: added, removed or upgraded packages, or versions that must move together;
- authentication, authorization, permissions or session handling;
- security: input trust boundaries, crypto, secrets, data exposure;
- a database schema or migration, or a change to stored or audited data;
- a change against a locked decision or requirement in the repo's decision docs;
- anything else whose mistake is expensive to undo: data loss, a regulatory record, money.

The reviewer applies the same list to the final diff. A high-stakes change that the design did not
declare, or that was not approved, blocks the merge and goes back to `design-review`.

## Orchestration loop

1. **Root cause.** Launch root-cause agents for the selected bugs, up to the cap. Each one ends with
   `design` (root cause in the issue body) or `needs-info` (comment on what is missing). Skip a
   `needs-info` bug and go on with the others.
2. **Design.** For each `design` bug, launch a designer. It opens `<branch>` from `origin/main`,
   commits the design file and pushes. Then either `design-review` (it stops; tell the user, and
   go on with the others) or `in-progress`.
3. **Build in parallel.** For each `in-progress` bug, launch a tester and an implementer **at the
   same time**. They never read each other's work. Requests travel **through you**:
   - **Tester needs a product change** for its tests (a seam, a hook, a test id): it reports this
     and does not make it. Send it to the designer, who amends the design file. Then tell the
     implementer to pull the revised design.
   - **Implementer cannot follow the design**, or the design does not fix the issue: it stops and
     reports. Send it to the designer, who revises the design or, if the revision is high-stakes,
     sets `design-review`.
   The implementer opens the **draft PR** (`Fixes #<n>`) when its work is pushed, unless one exists.
4. **Review.** When **both** have handed off, launch a reviewer, which sets `code-review`. Route
   its findings to their owners: code to the implementer, a test bug to the tester, a design flaw
   to the designer. The reviewer also writes every required change as a PR comment, so the owner
   can resolve it there.
5. **Merge.** When everything is verified and green, the reviewer marks the PR ready, merges it and
   sets `completed`. The PR's `Fixes #<n>` closes the issue.
6. **Bounces.** Count every trip back from review or build to an earlier role, per bug. After
   **2 bounces**, stop that bug: label `design-review`, comment on the issue (and PR) with the loop
   and the open question, and tell the user.
7. **Relay as agents stop.** Each agent is one long turn; a task-notification fires when it stops.
   - It stopped normally: check the label, tell downstream agents what changed, and start whatever
     is now unblocked (respecting caps).
   - It died (rate limit, expired login, out of memory) and `SendMessage` still reaches it: resume
     it, telling it to check its worktree state first.
   - It died and cannot be resumed: inspect its worktree (`git status` and `git diff` in
     `<repo>/.claude/worktrees/agent-<id>/`), then launch a fresh agent of the same role, told to
     look there first and either finish or discard that work. Never lose or silently resubmit
     unreviewed work.
8. **Re-sync with `main`** before an agent starts a bug, and immediately before the merge.
9. **Stop** when every selected bug is `completed`, `needs-info` or `design-review`. Report the
   summary table plainly rather than relaunching agents with nothing to do.

## Known pitfalls

- **Check before you fix.** After any gap, re-check `origin/main` and the issue: someone may have
  fixed or closed it. An agent that finds its fix already merged stops and says so.
- **A test that passes before the fix proves nothing.** That is the reason for the reviewer's
  before/after run. A failure "before" for the wrong reason (an import error, a missing fixture)
  proves nothing either: it must fail the way the root cause predicts.
- **The easy way out of a red test is editing the test.** Only the tester edits tests, only for a
  bug in the test, naming the requirement. The reviewer checks every test change made after the
  first test commit.
- **A narrow patch is a finding.** The root cause names the family of similar cases. A fix (or a
  test set) that covers only the reported instance goes back to its owner.
- **History belongs in the knowledge base, not the code.** Comments that tell the story of the bug
  or of a decision are removed. The lasting part goes into the design file or the knowledge base.
- **No detached polling.** An agent that starts a background sleep loop and ends its turn is
  reported done at once. Waiting must be foreground waits inside one turn.
- **Stash safety.** Worktrees share one stash stack: never use a bare `git stash` or
  `git stash pop`; use `git status`, `git diff` or a tagged `git stash push -u -m "<tag>"`.
- **Know which CI checks are flaky** before telling the reviewer what "green" means.

## Verify installation

The skill is installed correctly when all of these hold (run from this skill's folder):

1. `SKILL.md` exists and its front matter has `name: bug-solver-pipeline` and a `description`.
2. Every file it points to exists: `references/agent-prompts.md`, and `../delivery-pipeline/SKILL.md`
   for the shared vocabulary (the `delivery-pipeline` skill, same plugin).

Report which checks passed and which failed. Automated version: `python3 verify-install.py` in the skills repo root.
