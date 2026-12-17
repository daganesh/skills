# Investigating an issue

`S` = `scripts/logview.py`. Always state which window and sources you looked at.

1. **Collect.** `S full --last <window>`; use `--from/--to` when the user knows the time and `--services` to focus. If a source is missing from the summary, read its `!` line (no files, container not found, timed out).
2. **Read `summary.txt` first.** Per-source counts, FIRST ERROR, the error list, largest gaps (a service going silent is a finding), warnings about untimestamped lines.
3. **First error.** Note its `#index`, timestamp and service. The first error is often not the root cause; check what the same or other services logged just before it.
4. **Narrow.** `S analyze --from "<t-2min>" --to "<t+2min>"` re-parses the same raw logs (no re-collect). If the raw logs do not reach back far enough, `S full --from ... --to ...`. Read `aligned.txt` or use the viewer (`S serve`, Errors tab).
5. **Flow.** `flow_ascii.txt` (or the Flow tab): which service called which just before the failure, and which call has no follow-up. Remember the `via` column: correlation is solid, mentions and rules are heuristics.
6. **Correlate with source.** Map the service to its code (repo folder or the setup notes), `grep -r "<fragment of the message>"`, read the function and the condition that logs it, check the state it expected.
7. **Report:**
   - Timeline (what happened in order, with timestamps)
   - Root cause (or the best hypothesis and what would confirm it)
   - Affected services
   - Code location (file:line)
   - Suggested fix, if deterministic
   - Caveats: window, missing sources, approximate ordering

Notes: docker and local-process logs may belong to different runs, so never chain them without checking timestamps. Clock skew between hosts shows up as callee entries before their caller. After a fix, `S full` again over the same scenario to confirm the error is gone.
