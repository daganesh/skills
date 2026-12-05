"""Command line: `python -m dskit <command> --exp <name>` (run from the workspace root)."""
from __future__ import annotations

import argparse
import ast
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from dskit import VERSION, judge, runlog, splits
from dskit import metrics as M
from dskit import models as models_mod
from dskit.audit import features_hash, git_state, is_git_repo, sha256_file, sha256_json
from dskit.config import DskitError, Experiment, has_module, import_file, load_experiment, validate

EXPERIMENT_FILES = ("experiment.yaml", "data_loader.py", "evaluate.py", "pipeline.py", "custom_metrics.py", "README.md")


# ------------------------------------------------------------------ helpers

def _exp(args) -> Experiment:
    return load_experiment(args.exp)


def _require_lock(exp: Experiment) -> None:
    problems = judge.verify_lock(exp)
    if problems:
        raise DskitError(
            "The judge is not intact, so nothing will be scored:\n  - " + "\n  - ".join(problems) + "\n"
            "evaluate.py, custom_metrics.py, data_loader.py, the split files, the dskit/ toolkit code and the "
            "experiment.yaml sections task_type/data/split/evaluation/forecasting are frozen during the loop. Restore them (e.g. `git checkout -- <file>`). "
            "If the change is intended, agree it with the user, then re-split/re-lock: earlier runs are no longer "
            "comparable.")


def _evaluator(exp: Experiment):
    return import_file(exp.dir / "evaluate.py", "evaluate")


def _pipeline(exp: Experiment):
    mod = import_file(exp.dir / "pipeline.py", "pipeline")
    for attr in ("build_model", "MODEL_FAMILY", "MODEL_NAME"):
        if not hasattr(mod, attr):
            raise DskitError(f"pipeline.py must define {attr}")
    return mod


def _primary(exp: Experiment) -> tuple[str, bool]:
    ev = exp.cfg["evaluation"]
    name = ev["primary_metric"]
    return name, M.higher_is_better(name, exp.task_type, ev.get("custom_metrics"))


def _audit(exp: Experiment) -> dict:
    tracked = [exp.dir / f for f in EXPERIMENT_FILES]
    commit, dirty = git_state(exp.root, tracked)
    lock = judge.read_lock(exp) or {}
    split_hashes = {p.name: sha256_file(p) for p in splits.split_files(exp)}
    return {"git_commit": commit, "git_dirty": dirty,
            "data_sha256": judge.load_data(exp).sha256, "split_sha256": sha256_json(split_hashes),
            "judge_sha256": lock.get("judge_sha256"), "pipeline_sha256": sha256_file(exp.dir / "pipeline.py"),
            "config_sha256": sha256_file(exp.config_path), "toolkit_version": VERSION,
            "toolkit_sha256": judge.toolkit_sha256()}


@contextlib.contextmanager
def _time_limit(secs):
    """Best-effort wall-clock limit (SIGALRM; Unix only). Native code is interrupted when it next checks
    for signals, so a long C-level fit can overrun before it stops."""
    if not secs or not hasattr(signal, "SIGALRM"):
        yield
        return
    fired = []

    def handler(signum, frame):
        fired.append(True)
        raise TimeoutError(f"timed out after {secs}s")

    old = signal.signal(signal.SIGALRM, handler)
    signal.alarm(max(1, int(secs)))
    try:
        yield
    except KeyboardInterrupt:  # some native libraries turn any signal into KeyboardInterrupt
        if fired:
            raise TimeoutError(f"timed out after {secs}s") from None
        raise
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def _fmt(v, digits=4):
    return "n/a" if v is None else f"{v:.{digits}f}"


def _print_metrics(metrics: dict, primary: str) -> None:
    names = [primary] + [n for n in metrics if n != primary]
    for n in names:
        m = metrics.get(n)
        if m:
            star = " *" if n == primary else ""
            print(f"  {n:<18} {_fmt(m['mean'])} +/- {_fmt(m['std'])}{star}")


def _suggest(exp: Experiment, records: list, mean, std, primary: str, hib: bool) -> tuple:
    """(delta_vs_best, best_run_id, suggested_decision, min_delta)."""
    best = runlog.current_best(records, primary, hib)
    if best is None or mean is None:
        return None, None, "keep", None
    best_mean = runlog.primary_mean(best)
    delta = mean - best_mean
    md = exp.cfg["evaluation"].get("min_delta")
    min_delta = float(md) if md is not None else float(std or 0.0)
    return delta, best["run_id"], ("keep" if M.is_improvement(mean, best_mean, hib, min_delta) else "revert"), min_delta


def _save_artifacts(exp: Experiment, run_id: str, result: dict, copy_pipeline: bool) -> dict:
    d = exp.runs_dir / run_id
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exp.config_path, d / "experiment.yaml")
    if copy_pipeline and (exp.dir / "pipeline.py").exists():
        shutil.copy2(exp.dir / "pipeline.py", d / "pipeline.py")
    oof_path = d / ("test_predictions.csv.gz" if result.get("eval_split") == "test" else "oof.csv.gz")
    result["oof"].to_csv(oof_path, index=False)
    model_path = None
    if result.get("model") is not None:
        import joblib

        model_path = d / "model.joblib"
        joblib.dump(result["model"], model_path)
    rel = lambda p: str(p.relative_to(exp.dir)) if p else None  # noqa: E731
    return {"dir": rel(d), "model": rel(model_path), "oof": rel(oof_path)}


def _log_run(exp: Experiment, *, kind: str, family: str, name: str, hypothesis: str, parent, params: dict,
             result: dict, fast: bool, total_secs: float, tune_secs: float = 0.0, tuning=None,
             suggestion=None, notes: str = "", copy_pipeline: bool = True, run_id: str | None = None) -> dict:
    records = runlog.read(exp)
    run_id = run_id or runlog.next_run_id(records)
    primary, hib = _primary(exp)
    pm = result["metrics"].get(primary, {})
    if kind == "final_test":
        delta, best_id, suggested = None, None, None
    else:
        delta, best_id, suggested, _ = _suggest(exp, records, pm.get("mean"), pm.get("std"), primary, hib)
        if suggestion is not None:
            suggested = suggestion
    record = {
        "type": "run", "run_id": run_id, "experiment": exp.name, "timestamp": runlog.now_iso(), "kind": kind,
        "model_family": family, "model_name": name, "hypothesis": hypothesis, "parent_run_id": parent,
        "task_type": exp.task_type, "primary_metric": primary, "higher_is_better": hib,
        "metrics": result["metrics"], "eval_split": result["eval_split"],
        "delta_vs_best": delta, "best_run_id_at_time": best_id, "suggested_decision": suggested,
        "params": params or {}, "n_rows": result["n_rows"], "n_features": result["n_features"],
        "features_hash": result["features_hash"], "fast_mode": bool(fast), "seed": exp.seed,
        "timings": {**result["timings"], "tune_secs": round(tune_secs, 3), "total_secs": round(total_secs, 3)},
        "tuning": tuning, "threshold": None, "audit": _audit(exp),
        "artifacts": _save_artifacts(exp, run_id, result, copy_pipeline), "notes": notes,
    }
    return runlog.append(exp, record)


def _report_run(record: dict, min_delta=None) -> None:
    primary = record["primary_metric"]
    rows = f"refit on {record['n_rows']} dev rows" if record["kind"] == "final_test" else f"{record['n_rows']} rows"
    print(f"\n{record['run_id']}  {record['kind']}  {record['model_family']}/{record['model_name']}"
          f"  ({record['eval_split']}, {rows}, {record['n_features']} features"
          f"{', FAST MODE' if record['fast_mode'] else ''})")
    _print_metrics(record["metrics"], primary)
    if record["kind"] == "final_test":
        return
    if record["delta_vs_best"] is None:
        print(f"  no current best yet -> suggested: {record['suggested_decision']}")
    else:
        print(f"  delta vs best ({record['best_run_id_at_time']}): {record['delta_vs_best']:+.5f} "
              f"-> suggested: {record['suggested_decision']}")
    if record["fast_mode"]:
        print("  (fast-mode runs never become the current best)")
    print(f"  time {record['timings']['total_secs']:.1f}s")


def _replace_assignment(path: Path, name: str, value) -> bool:
    """Rewrite the module-level `NAME = ...` statement in pipeline.py. False if there is none."""
    text = path.read_text()
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            lines = text.splitlines(keepends=True)
            new = f"{name} = {value!r}\n"
            lines[node.lineno - 1: node.end_lineno] = [new]
            path.write_text("".join(lines))
            return True
    return False


def _model_factory(exp: Experiment, run: dict, force: bool = False):
    """Rebuild the model a run used: registry for baselines, pipeline.py otherwise (must be unchanged)."""
    cfg = exp.cfg
    params = {k: v for k, v in (run.get("params") or {}).items() if k != "keep_columns"}
    keep = (run.get("params") or {}).get("keep_columns") if run["kind"] == "feature_reduction" else None
    if _from_registry(run):
        return lambda: models_mod.keep_columns(
            models_mod.get_model(run["model_family"], run["model_name"], cfg, params), keep)
    current = sha256_file(exp.dir / "pipeline.py")
    if current != run["audit"]["pipeline_sha256"] and not force:
        raise DskitError(f"pipeline.py has changed since {run['run_id']} was scored. Restore that version "
                         f"(it is saved at runs/{run['run_id']}/pipeline.py; kept runs are also in git) or pass --force.")
    pipe = _pipeline(exp)
    return lambda: models_mod.keep_columns(pipe.build_model(cfg, params or None), keep)


def _from_registry(run: dict) -> bool:
    """Runs scored with a dskit.models registry model (baselines and what derives from them), not pipeline.py."""
    return (run.get("notes") or "").startswith("registry model")


# ------------------------------------------------------------------ commands

def cmd_init(args) -> int:
    root = Path.cwd()
    dest = root / "experiments" / args.name
    if dest.exists():
        raise DskitError(f"{dest} already exists")
    tdir = _templates_dir(args.templates)
    dest.mkdir(parents=True)
    for f in EXPERIMENT_FILES:
        text = (tdir / f).read_text().replace("{{name}}", args.name)
        (dest / f).write_text(text)
    for sub in ("data/raw", "data/splits", "runs", "eda", "reports", "feedback"):
        (dest / sub).mkdir(parents=True, exist_ok=True)
    (dest / "runs" / "results.jsonl").touch()
    gi_src, gi_dst = tdir / "gitignore", root / ".gitignore"
    wanted = gi_src.read_text().splitlines()
    have = gi_dst.read_text().splitlines() if gi_dst.exists() else []
    missing = [line for line in wanted if line not in have]
    if missing:
        with open(gi_dst, "a") as f:
            f.write(("\n" if have and have[-1] != "" else "") + "\n".join(missing) + "\n")
    print(f"Created {dest.relative_to(root)}/ ({', '.join(EXPERIMENT_FILES)})")
    print("Next: fill in experiment.yaml (source, data.target, task_type, ...), then `fetch` and `profile`.")
    return 0


def _templates_dir(arg) -> Path:
    here = Path(__file__).resolve().parent
    candidates = [Path(arg)] if arg else []
    if os.environ.get("DSKIT_TEMPLATES"):
        candidates.append(Path(os.environ["DSKIT_TEMPLATES"]))
    candidates += [here.parent / "templates", here / "templates"]
    for c in candidates:
        if (c / "experiment.yaml").exists():
            return c
    raise DskitError("Template folder not found. Pass --templates <plugin>/skills/new-experiment/scripts/templates")


def cmd_fetch(args) -> int:
    from dskit import sources
    from dskit.audit import dataframe_sha256

    exp = _exp(args)
    manifest = sources.fetch(exp)
    print(f"Fetched {len(manifest['files'])} file(s) into {exp.raw_dir.relative_to(exp.root)}/:")
    for name, h in manifest["files"].items():
        print(f"  {name}  sha256 {h[:16]}")
    if manifest.get("suggested_target"):
        print(f"Source suggests target column: {manifest['suggested_target']}")
    try:
        df = sources.load_raw(exp)
        manifest["loaded_shape"] = list(df.shape)
        manifest["data_sha256"] = dataframe_sha256(df)
        (exp.raw_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
        print(f"load_raw(): {df.shape[0]} rows x {df.shape[1]} columns, data sha256 {manifest['data_sha256'][:16]}")
    except DskitError as e:
        print(f"note: load_raw() could not read the data yet: {e}")
    return 0


def cmd_profile(args) -> int:
    from dskit import profile, sources

    exp = _exp(args)
    df = sources.load_raw(exp)
    d = exp.cfg["data"]
    p = profile.profile(df, target=d.get("target"), task_type=exp.cfg.get("task_type"),
                        time_column=d.get("time_column"), seed=exp.seed)
    exp.eda_dir.mkdir(parents=True, exist_ok=True)
    (exp.eda_dir / "profile.json").write_text(json.dumps(p, indent=2, default=str))
    profile.print_summary(p)
    print(f"\nWrote {(exp.eda_dir / 'profile.json').relative_to(exp.root)}")
    return 0


def cmd_eda(args) -> int:
    from dskit import eda, sources

    exp = _exp(args)
    df = sources.load_raw(exp)
    prof_path = exp.eda_dir / "profile.json"
    prof = json.loads(prof_path.read_text()) if prof_path.exists() else None
    d = exp.cfg["data"]
    path = eda.run_eda(df, exp.eda_dir, d.get("target"), exp.cfg.get("task_type"), d.get("time_column"), prof,
                       season_length=int(exp.cfg["forecasting"].get("season_length") or 12))
    pngs = sorted(p.name for p in exp.eda_dir.glob("*.png"))
    print(f"Wrote {path.relative_to(exp.root)} and {len(pngs)} plots: {', '.join(pngs)}")
    return 0


def cmd_split(args) -> int:
    from dskit import sources
    from dskit.audit import dataframe_sha256

    exp = _exp(args)
    validate(exp)
    if exp.lock_path.exists():
        raise DskitError("The judge is locked; re-splitting would change the test set and invalidate every run. "
                         "If the user agrees to start over, delete judge.lock deliberately, then split and lock again.")
    df = sources.load_raw(exp)
    split = splits.make_split(exp, df)
    checks = splits.check_split(exp, df, split)
    splits.save_split(exp, split, dataframe_sha256(df))
    m = split["meta"]
    print(f"Split '{m['strategy']}' (seed {m['seed']}): dev {m['n_dev']} rows, test {m['n_test']} rows, "
          f"{m['n_folds']} fold(s) -> evaluation on {m['eval_split']}")
    for i, (tr, va, gp) in enumerate(split["folds"][:10]):
        print(f"  fold {i}: train {len(tr)}, validation {len(va)}" + (f", gap {len(gp)}" if len(gp) else ""))
    for c in checks:
        print(f"  check ok: {c}")
    print(f"Saved row positions to {exp.splits_dir.relative_to(exp.root)}/. Next: `lock`.")
    return 0


def cmd_lock(args) -> int:
    from dskit import sources
    from dskit.audit import dataframe_sha256

    exp = _exp(args)
    validate(exp)
    _primary(exp)  # fails on an unknown primary metric
    if exp.lock_path.exists() and not args.force:
        raise DskitError("judge.lock already exists. `verify-lock` checks it; `lock --force` re-locks (only with the "
                         "user's agreement: earlier runs stop being comparable).")
    meta = splits.load_meta(exp)
    if dataframe_sha256(sources.load_raw(exp)) != meta.get("data_sha256"):
        raise DskitError("The data changed since `split`. Delete data/splits/ and split again before locking.")
    M.load_custom_metrics(exp.dir, exp.cfg["evaluation"].get("custom_metrics"))
    lock = judge.write_lock(exp)
    print(f"Locked the judge: {len(lock['files'])} files + sections {', '.join(lock['config_sections'])} + dskit code "
          f"(toolkit sha256 {lock['toolkit_sha256'][:16]}). "
          f"judge sha256 {lock['judge_sha256'][:16]}")
    if is_git_repo(exp.root):
        print("Commit the experiment now so `decide keep/revert` has a baseline, e.g. "
              f"git add experiments/{exp.name} && git commit -m 'lock judge for {exp.name}'")
    return 0


def cmd_verify_lock(args) -> int:
    exp = _exp(args)
    problems = judge.verify_lock(exp)
    if problems:
        print("Lock BROKEN:\n  - " + "\n  - ".join(problems))
        return 1
    print(f"Lock OK (judge sha256 {judge.judge_sha256(exp)[:16]})")
    return 0


def cmd_run(args) -> int:
    exp = _exp(args)
    validate(exp)
    _require_lock(exp)
    records = runlog.read(exp)
    runlog.check_budget(exp, records, args.ignore_budget)
    primary, hib = _primary(exp)
    ev = _evaluator(exp)
    pipe = _pipeline(exp)
    cfg = exp.cfg
    kind = args.kind or ("tune" if args.tune else "ratchet")
    t_start = time.perf_counter()
    tune_secs, tuning, notes = 0.0, None, args.notes or ""
    params = dict(getattr(pipe, "PARAMS", None) or {})

    if args.tune:
        from dskit import tuning as tuning_mod

        if not hasattr(pipe, "search_space"):
            raise DskitError("pipeline.py has no search_space(trial); add one to tune.")
        n_trials = min(args.tune, int(cfg["fast"]["max_trials"])) if args.fast else args.tune
        print(f"Tuning {pipe.MODEL_FAMILY}/{pipe.MODEL_NAME}: {n_trials} trials, pruning on per-fold {primary} ...")
        study, trials_df, tune_secs = tuning_mod.tune(
            ev.evaluate, lambda p: pipe.build_model(cfg, p), pipe.search_space, primary, hib, n_trials,
            exp.seed, fast=args.fast, timeout=args.timeout)
        import optuna

        params = pipe.search_space(optuna.trial.FixedTrial(study.best_trial.params))
        tuning = {**tuning_mod.counts(study), "best_trial": study.best_trial.number,
                  "best_value": study.best_value, "best_params": params}
        run_id = runlog.next_run_id(records)
        (exp.runs_dir / run_id).mkdir(parents=True, exist_ok=True)
        trials_df.to_csv(exp.runs_dir / run_id / "trials.csv", index=False)
        print(f"  {tuning['n_trials']} trials, {tuning['n_pruned']} pruned, {tuning['n_failed']} failed; "
              f"best {primary} {study.best_value:.5f}")
        if _replace_assignment(exp.dir / "pipeline.py", "PARAMS", params):
            print("  wrote the best params into pipeline.py PARAMS (decide revert restores the previous file)")
            pipe = _pipeline(exp)
            build = lambda: pipe.build_model(cfg)  # noqa: E731
        else:
            notes = (notes + " pipeline.py has no PARAMS assignment; params were not written back.").strip()
            build = lambda: pipe.build_model(cfg, params)  # noqa: E731
        result = ev.evaluate(build, fast=args.fast)
    else:
        build = lambda: pipe.build_model(cfg)  # noqa: E731
        with _time_limit(args.timeout):
            result = ev.evaluate(build, fast=args.fast)
    if args.save_model:  # refit on every dev row (never the test rows) and keep the model
        data = judge.load_data(exp)
        dev, _ = splits.load_dev(exp)
        result["model"] = build().fit(data.X.iloc[dev], data.y[dev])
    features = getattr(pipe, "FEATURES", None)
    if features:
        params = {**params, "keep_columns": list(features)}
        result.update(n_features=len(features), features_hash=features_hash(features))
    record = _log_run(exp, kind=kind, family=pipe.MODEL_FAMILY, name=pipe.MODEL_NAME, hypothesis=args.hypothesis,
                      parent=args.parent, params=params, result=result, fast=args.fast,
                      total_secs=time.perf_counter() - t_start, tune_secs=tune_secs, tuning=tuning, notes=notes)
    _report_run(record)
    print(f"Next: python -m dskit decide {record['run_id']} keep|revert --reason \"...\" --exp {exp.name}")
    return 0


def cmd_baselines(args) -> int:
    exp = _exp(args)
    validate(exp)
    _require_lock(exp)
    ev = _evaluator(exp)
    cfg, task = exp.cfg, exp.task_type
    families = args.families.split(",") if args.families else list(cfg["models"].get("families") or [])
    families = ["dummy"] + [f for f in families if f != "dummy"]
    done = []
    for family in families:
        if family not in models_mod.FAMILIES:
            print(f"skip unknown family {family!r} (known: {', '.join(models_mod.FAMILIES)})")
            continue
        names = models_mod.default_models(family, task)
        if not names:
            print(f"skip {family}: no default models for {task}")
        for name in names:
            mod = models_mod.MODEL_MODULE.get(name)
            if mod and not has_module(mod):
                pkg = {"pytabkit": "pytabkit"}.get(mod, mod)
                print(f"skip {family}/{name}: not installed (uv add {pkg})")
                continue
            runlog.check_budget(exp, runlog.read(exp), args.ignore_budget)
            t0 = time.perf_counter()
            try:
                with _time_limit(args.timeout):
                    result = ev.evaluate(lambda f=family, n=name: models_mod.get_model(f, n, cfg), fast=args.fast)
            except DskitError:
                raise
            except Exception as e:  # one failing model should not stop the round
                print(f"FAILED {family}/{name}: {type(e).__name__}: {e}")
                continue
            record = _log_run(exp, kind="baseline", family=family, name=name,
                              hypothesis=f"baseline: {family}/{name} with default settings", parent=None, params={},
                              result=result, fast=args.fast, total_secs=time.perf_counter() - t0,
                              notes="registry model (dskit.models)", copy_pipeline=False)
            done.append(record)
            m = record["metrics"][record["primary_metric"]]
            print(f"{record['run_id']}  {family + '/' + name:<24} {record['primary_metric']} {_fmt(m['mean'])} "
                  f"+/- {_fmt(m['std'])}  ({record['timings']['total_secs']:.1f}s)")
    if done:
        primary, hib = _primary(exp)
        ranked = sorted(done, key=lambda r: r["metrics"][primary]["mean"] if r["metrics"][primary]["mean"] is not None
                        else (-1e18 if hib else 1e18), reverse=hib)
        print(f"\nRanking by {primary} ({'higher' if hib else 'lower'} is better):")
        for r in ranked:
            m = r["metrics"][primary]
            print(f"  {r['run_id']}  {r['model_family'] + '/' + r['model_name']:<24} {_fmt(m['mean'])} +/- {_fmt(m['std'])}")
    return 0


def cmd_decide(args) -> int:
    exp = _exp(args)
    records = runlog.read(exp)
    run = runlog.get_run(records, args.run_id)
    if run["decision"] in ("keep", "revert"):
        print(f"note: {args.run_id} already has decision '{run['decision']}'; the new one supersedes it.")
    commit = None
    pipeline = exp.dir / "pipeline.py"
    rel = str(pipeline.relative_to(exp.root))
    if run["kind"] in ("baseline", "final_test"):
        print(f"{run['kind']} runs do not touch pipeline.py; recording the decision only.")
    elif not is_git_repo(exp.root):
        print("warning: not a git repository; skipping the git step (pipeline.py is not committed/restored).")
    else:
        git = lambda *a: subprocess.run(["git", *a], cwd=exp.root, capture_output=True, text=True)  # noqa: E731
        tracked = git("ls-files", "--error-unmatch", rel).returncode == 0
        if run["audit"].get("pipeline_sha256") != sha256_file(pipeline):
            print(f"warning: pipeline.py differs from the version {args.run_id} was scored with.")
        if args.decision == "keep":
            git("add", rel)
            if git("diff", "--cached", "--quiet", "--", rel).returncode != 0:
                pm = run["metrics"][run["primary_metric"]]["mean"]
                msg = f"dskit {exp.name} {args.run_id} keep: {run['hypothesis']} ({run['primary_metric']} {_fmt(pm)})"
                out = git("commit", "-m", msg, "--", rel)
                if out.returncode != 0:
                    raise DskitError(f"git commit failed: {out.stderr.strip() or out.stdout.strip()}")
                print(f"Committed pipeline.py: {msg}")
            else:
                print("pipeline.py has no changes to commit.")
        else:
            if not tracked:
                print("warning: pipeline.py is not tracked by git, so it cannot be restored. Commit it after `lock`.")
            else:
                out = git("checkout", "--", rel)
                if out.returncode != 0:
                    raise DskitError(f"git checkout failed: {out.stderr.strip()}")
                print("Restored pipeline.py to the last committed version.")
        commit = git("rev-parse", "HEAD").stdout.strip() or None
    runlog.append(exp, {"type": "decision", "run_id": args.run_id, "timestamp": runlog.now_iso(),
                        "decision": args.decision, "reason": args.reason, "git_commit": commit})
    if args.decision == "keep" and run.get("fast_mode"):
        print("note: fast-mode runs never become the current best; re-run without --fast to compare.")
    print(f"Recorded {args.decision} for {args.run_id}.")
    return 0


def cmd_reduce_features(args) -> int:
    from dskit import features as F

    exp = _exp(args)
    validate(exp)
    _require_lock(exp)
    if exp.task_type == "forecasting":
        raise DskitError("reduce-features is for tabular tasks; forecasting models use lag features.")
    records = runlog.read(exp)
    runlog.check_budget(exp, records, args.ignore_budget)
    base = runlog.get_run(records, args.run)
    if base["kind"] == "final_test":
        raise DskitError("Pick a dev run, not a final_test run.")
    factory = _model_factory(exp, base, force=args.force)
    primary, hib = _primary(exp)
    fr = exp.cfg["feature_reduction"]
    tolerance = args.tolerance if args.tolerance is not None else float(fr["tolerance"])
    t0 = time.perf_counter()

    data = judge.load_data(exp)
    _, folds = splits.load_dev(exp)
    tr, va, _ = folds[0]
    X = data.X
    if base.get("fast_mode"):  # same feature cap the fast run was scored with
        X = X[list(X.columns)[: int(exp.cfg["fast"]["max_features"])]]
    model = factory()
    model.fit(X.iloc[tr], data.y[tr])
    imp = F.shap_importance(model, X.iloc[va], seed=exp.seed)
    method = "shap"
    if imp is None:
        imp, method = F.permutation_importance(model, X.iloc[va], data.y[va], exp.task_type, seed=exp.seed), "permutation"
    imp = imp.sort_values(ascending=False)
    clusters = F.correlation_clusters(X.iloc[tr], float(fr["corr_threshold"]))
    selected, reasons = F.select(imp, clusters, float(fr["min_importance_share"]))
    print(f"Importance ({method}) on fold 0; {len(clusters)} correlated group(s) at |r| >= {fr['corr_threshold']}")
    if len(selected) == X.shape[1]:
        print("Nothing to remove: every feature carries weight and no correlated group has redundant members.")
        return 0
    print(f"Candidate: keep {len(selected)} of {X.shape[1]} features; removing {len(reasons)}:")
    for c, why in list(reasons.items())[:30]:
        print(f"  - {c}: {why}")
    ev = _evaluator(exp)
    result = ev.evaluate(lambda: models_mod.keep_columns(factory(), selected), fast=bool(base.get("fast_mode")))
    result.update(n_features=len(selected), features_hash=features_hash(selected))
    base_mean = runlog.primary_mean(base)
    new_mean = result["metrics"][primary]["mean"]
    drop = (base_mean - new_mean) if hib else (new_mean - base_mean)
    accepted = drop <= tolerance
    from_pipeline = not _from_registry(base)
    notes = ("" if from_pipeline else "registry model; ") + (
        f"{method} importance; removed {len(reasons)} of {X.shape[1]} features; {primary} change vs "
        f"{base['run_id']}: {new_mean - base_mean:+.5f} (allowed loss {tolerance}) -> {'accepted' if accepted else 'rejected'}")
    applied = False
    if accepted and args.apply and from_pipeline:
        # written before logging so the record's pipeline_sha256 is the file `decide keep` commits
        applied = _replace_assignment(exp.dir / "pipeline.py", "FEATURES", selected)
        if not applied:
            print("pipeline.py has no FEATURES assignment; add `FEATURES = [...]` yourself.")
    d = exp.runs_dir / runlog.next_run_id(records)
    d.mkdir(parents=True, exist_ok=True)
    (d / "features.json").write_text(json.dumps({"selected": selected, "removed": reasons, "method": method,
                                                  "importance": imp.round(6).to_dict(), "clusters": clusters}, indent=2))
    params = {**{k: v for k, v in (base.get("params") or {}).items() if k != "keep_columns"}, "keep_columns": selected}
    record = _log_run(exp, kind="feature_reduction", family=base["model_family"], name=base["model_name"],
                      hypothesis=args.hypothesis or f"drop {len(reasons)} weak/redundant features from {base['run_id']}",
                      parent=base["run_id"], params=params, result=result, fast=bool(base.get("fast_mode")),
                      total_secs=time.perf_counter() - t0, suggestion="keep" if accepted else "revert", notes=notes,
                      copy_pipeline=from_pipeline)
    _report_run(record)
    print(f"  {notes}")
    if applied:
        print(f"Wrote FEATURES into pipeline.py. `decide {record['run_id']} keep` commits it; `revert` restores the file.")
    elif accepted:
        print(f"To adopt: set FEATURES in pipeline.py to the list in {record['artifacts']['dir']}/features.json"
              + ("" if from_pipeline else " (and switch MODEL_FAMILY/MODEL_NAME to this baseline's model)")
              + (", or re-run with --apply." if from_pipeline else "."))
    return 0


def cmd_threshold(args) -> int:
    import pandas as pd

    from dskit import thresholds

    exp = _exp(args)
    if exp.task_type != "binary":
        raise DskitError("threshold is for binary tasks only")
    _require_lock(exp)
    records = runlog.read(exp)
    run = runlog.get_run(records, args.run)
    if run["kind"] == "final_test":
        raise DskitError("Thresholds are chosen on out-of-fold predictions of a dev run, never on the test set.")
    oof = pd.read_csv(exp.dir / run["artifacts"]["oof"])
    custom = M.load_custom_metrics(exp.dir, exp.cfg["evaluation"].get("custom_metrics"))
    rep = thresholds.threshold_report(oof, args.method, custom)
    runlog.append(exp, {"type": "threshold", "run_id": run["run_id"], "timestamp": runlog.now_iso(), **rep})
    print(f"{run['run_id']}: {args.method} threshold on {len(oof)} out-of-fold predictions = {rep['value']:.4f}")
    print(f"  {'metric':<18} {'at 0.5':>16} {'at optimal':>16}")
    for name in M.THRESHOLD_METRICS:
        a, b = rep["metrics_at_default"][name], rep["metrics_at_optimal"][name]
        print(f"  {name:<18} {_fmt(a['mean']):>8} +/- {_fmt(a['std'], 3)} {_fmt(b['mean']):>8} +/- {_fmt(b['std'], 3)}")
    return 0


def cmd_final_test(args) -> int:
    exp = _exp(args)
    validate(exp)
    _require_lock(exp)
    records = runlog.read(exp)
    run = runlog.get_run(records, args.run)
    if run["kind"] == "final_test":
        raise DskitError("That is already a final_test run; pass the dev run it was made from.")
    tests = [r for r in runlog.runs(records).values() if r["kind"] == "final_test"]
    if any(r.get("parent_run_id") == run["run_id"] for r in tests) and not args.force:
        raise DskitError(f"{run['run_id']} has already been scored on the test set. The test set is used once; "
                         "--force only with the user's explicit agreement.")
    if tests and not any(r.get("parent_run_id") == run["run_id"] for r in tests):
        print(f"warning: the test set was already used for {', '.join(r['parent_run_id'] for r in tests)}. Every extra "
              "look makes the test estimate more optimistic.")
    if run.get("fast_mode"):
        print("warning: this is a fast-mode run; final-test refits it on all dev rows with its settings.")
    factory = _model_factory(exp, run, force=args.force)
    thr = (run.get("threshold") or {}).get("value")
    ev = _evaluator(exp)
    t0 = time.perf_counter()
    result = ev.final_test(factory, threshold=thr)
    rec_threshold = None
    if thr is not None and "metrics_at_threshold" in result:
        rec_threshold = {"method": run["threshold"]["method"], "value": thr,
                         "metrics_at_default": result["metrics"], "metrics_at_optimal": result["metrics_at_threshold"]}
    record = _log_run(exp, kind="final_test", family=run["model_family"], name=run["model_name"],
                      hypothesis=f"final test of {run['run_id']}: {run['hypothesis']}", parent=run["run_id"],
                      params=run.get("params") or {}, result=result, fast=False,
                      total_secs=time.perf_counter() - t0, notes=f"refit on {result['n_rows']} dev rows, "
                      f"scored once on {result['n_test']} test rows"
                      + (" (registry model)" if _from_registry(run) else ""), copy_pipeline=not _from_registry(run))
    if rec_threshold:
        runlog.append(exp, {"type": "threshold", "run_id": record["run_id"], "timestamp": runlog.now_iso(),
                            **rec_threshold})
    primary = record["primary_metric"]
    _report_run(record)
    cv = run["metrics"][primary]
    print(f"  dev estimate for {run['run_id']}: {primary} {_fmt(cv['mean'])} +/- {_fmt(cv['std'])} ({run['eval_split']})")
    if rec_threshold:
        print(f"  at threshold {thr:.4f}: " + ", ".join(
            f"{n} {_fmt(result['metrics_at_threshold'][n]['mean'])}" for n in M.THRESHOLD_METRICS))
    print(f"  model saved to {record['artifacts']['model']}")
    return 0


def cmd_report(args) -> int:
    from dskit import report

    exp = _exp(args)
    path = report.build(exp, args.template)
    print(f"Wrote {path.relative_to(exp.root)} ({len(runlog.read(exp))} records). Open it in a browser.")
    return 0


def cmd_status(args) -> int:
    exp = _exp(args)
    records = runlog.read(exp)
    all_runs = runlog.runs(records)
    primary, hib = _primary(exp)
    print(f"Experiment {exp.name}: {exp.task_type}, primary metric {primary} ({'higher' if hib else 'lower'} is better)")
    problems = judge.verify_lock(exp)
    print("Lock: " + ("OK" if not problems else "BROKEN/absent -> " + "; ".join(problems)))
    kinds: dict = {}
    for r in all_runs.values():
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    n_fast = sum(1 for r in all_runs.values() if r.get("fast_mode"))
    print(f"Runs: {len(all_runs)} ({', '.join(f'{k} {v}' for k, v in sorted(kinds.items())) or 'none'}; fast {n_fast})")
    pending = [r["run_id"] for r in all_runs.values() if r["decision"] == "pending" and r["kind"] != "final_test"]
    if pending:
        print(f"Pending decisions: {', '.join(pending)}")
    best = runlog.current_best(records, primary, hib)
    if best:
        m = best["metrics"][primary]
        print(f"Current best: {best['run_id']} {best['model_family']}/{best['model_name']} {primary} "
              f"{_fmt(m['mean'])} +/- {_fmt(m['std'])}  [{best['kind']}, {best['decision']}] {best['hypothesis']}")
    else:
        print("Current best: none yet (needs a non-fast baseline or kept run)")
    used_runs, used_min = runlog.budget_used(records)
    runs_left, mins_left = runlog.budget_left(exp, records)
    b = exp.cfg["budget"]
    print(f"Budget: runs {used_runs}/{b.get('max_runs')} (left {runs_left}), minutes {used_min:.1f}/{b.get('max_minutes')}"
          f" (left {'n/a' if mins_left is None else round(mins_left, 1)})")
    for r in all_runs.values():
        if r["kind"] == "final_test":
            m = r["metrics"][primary]
            print(f"Final test: {r['run_id']} (of {r['parent_run_id']}) {primary} {_fmt(m['mean'])}")
    return 0


def cmd_feedback(args) -> int:
    exp = _exp(args)
    files = sorted((exp.dir / "feedback").glob("*.json"))
    if not files:
        print(f"No feedback files in {(exp.dir / 'feedback').relative_to(exp.root)}/. Use the form on the results "
              "page, download the file, and drop it there.")
        return 0
    for f in files:
        try:
            data = json.loads(f.read_text())
        except json.JSONDecodeError as e:
            print(f"{f.name}: not valid JSON ({e})")
            continue
        if args.json:
            print(json.dumps(data, indent=2))
            continue
        items = data.get("items", [])
        print(f"{f.name}: {len(items)} item(s), exported {data.get('exported_at')}")
        for it in items:
            sev = f" [{it['severity']}]" if it.get("severity") else ""
            print(f"  - {it.get('type', '?')}{sev}: {it.get('title', '')}")
            if it.get("description"):
                print(f"      {it['description'][:300]}")
    return 0


def cmd_deps(args) -> int:
    exp = _exp(args)
    pkgs = list(models_mod.CORE_PACKAGES)
    for fam in exp.cfg["models"].get("families") or []:
        pkgs += models_mod.FAMILY_PACKAGES.get(fam, [])
    if exp.task_type == "forecasting" and "statsmodels" not in pkgs:
        pkgs.append("statsmodels")
    src = (exp.cfg.get("source") or {}).get("type")
    pkgs += {"openml": ["openml"], "uci": ["ucimlrepo"], "huggingface": ["datasets"], "kaggle": ["kaggle"]}.get(src, [])
    print("uv add " + " ".join(dict.fromkeys(pkgs)))
    return 0


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--exp", help="experiment name (experiments/<name>); optional when there is only one")
    p = argparse.ArgumentParser(prog="python -m dskit", description=f"dskit {VERSION}: locked-judge ML experiments")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True, metavar="<command>")

    def add(name, fn, help_):
        sp = sub.add_parser(name, parents=[common], help=help_, description=help_)
        sp.set_defaults(fn=fn)
        return sp

    s = sub.add_parser("init", help="create experiments/<name>/ from templates", description="create experiments/<name>/ from templates")
    s.add_argument("name")
    s.add_argument("--templates", help="template folder (default: next to dskit, or $DSKIT_TEMPLATES)")
    s.set_defaults(fn=cmd_init)
    add("fetch", cmd_fetch, "download the data per experiment.yaml `source` into data/raw/ and record its hash")
    add("profile", cmd_profile, "profile the data -> eda/profile.json + printed summary")
    add("eda", cmd_eda, "plots + eda/eda_report.md")
    add("split", cmd_split, "make and save the split; verify zero row/group overlap; refuses when locked")
    s = add("lock", cmd_lock, "write judge.lock (evaluate.py, custom_metrics.py, data_loader.py, split files, "
            "config sections, dskit/*.py)")
    s.add_argument("--force", action="store_true", help="re-lock an existing lock (earlier runs stop being comparable)")
    add("verify-lock", cmd_verify_lock, "check judge.lock; exit 1 if anything changed")

    s = add("run", cmd_run, "score pipeline.py through the locked judge and append a run record")
    s.add_argument("--hypothesis", required=True, help="the one change this run tests")
    s.add_argument("--kind", choices=["baseline", "ratchet", "tune", "feature_reduction"])
    s.add_argument("--tune", type=int, metavar="N", help="Optuna trials over pipeline.search_space (pruned per fold)")
    s.add_argument("--fast", action="store_true", help="subsample rows/features/folds/trials (never becomes current best)")
    s.add_argument("--timeout", type=float, metavar="SECS", help="stop tuning after SECS / abort a plain run after SECS")
    s.add_argument("--parent", metavar="RUN_ID", help="run this one builds on")
    s.add_argument("--notes", default="")
    s.add_argument("--save-model", action="store_true", help="also refit on all dev rows and save model.joblib")
    s.add_argument("--ignore-budget", action="store_true", help="run even when the budget is exhausted (user consent)")

    s = add("decide", cmd_decide, "record keep/revert; keep commits pipeline.py, revert restores it from git")
    s.add_argument("run_id")
    s.add_argument("decision", choices=["keep", "revert"])
    s.add_argument("--reason", required=True)

    s = add("baselines", cmd_baselines, "dummy + default model of each family through the judge (kind baseline)")
    s.add_argument("--families", help="comma list (default: models.families in experiment.yaml)")
    s.add_argument("--fast", action="store_true")
    s.add_argument("--timeout", type=float, metavar="SECS", help="per-model time limit")
    s.add_argument("--ignore-budget", action="store_true")

    s = add("reduce-features", cmd_reduce_features, "importance + correlation clusters -> fewer features, re-judged")
    s.add_argument("--run", required=True, metavar="RUN_ID")
    s.add_argument("--tolerance", type=float, help="max allowed primary-metric loss (default feature_reduction.tolerance)")
    s.add_argument("--hypothesis")
    s.add_argument("--apply", action="store_true", help="if accepted, write FEATURES into pipeline.py")
    s.add_argument("--force", action="store_true", help="use the current pipeline.py even if it changed since the run")
    s.add_argument("--ignore-budget", action="store_true")

    s = add("threshold", cmd_threshold, "binary: optimal threshold from out-of-fold predictions of a run")
    s.add_argument("--run", required=True, metavar="RUN_ID")
    s.add_argument("--method", choices=["youden", "f1"], default="youden")

    s = add("final-test", cmd_final_test, "refit a run on all dev rows and score the test set once")
    s.add_argument("--run", required=True, metavar="RUN_ID")
    s.add_argument("--force", action="store_true", help="score again / with a changed pipeline.py (user consent)")

    s = add("report", cmd_report, "regenerate reports/index.html from runs/results.jsonl")
    s.add_argument("--template", help=argparse.SUPPRESS)
    add("status", cmd_status, "current best, runs, budget used/left, lock state")
    s = add("feedback", cmd_feedback, "list feedback files dropped into feedback/")
    s.add_argument("--json", action="store_true", help="print the files as JSON")
    add("deps", cmd_deps, "print the `uv add` command for this experiment's packages")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args) or 0
    except DskitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except TimeoutError as e:
        print(f"error: {e}; nothing was logged.", file=sys.stderr)
        return 3
