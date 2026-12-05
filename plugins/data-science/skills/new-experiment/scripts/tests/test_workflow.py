"""End-to-end through the CLI on a tiny binary workspace."""
import json
import re
import shutil
import subprocess

import pandas as pd
import pytest

from conftest import BINARY_PATCH, binary_frame, run_cli, set_cfg
from dskit import judge, splits
from dskit.config import load_experiment


def records(exp_dir):
    return [json.loads(line) for line in (exp_dir / "runs" / "results.jsonl").read_text().splitlines() if line]


def last_run(exp_dir):
    return [r for r in records(exp_dir) if r["type"] == "run"][-1]


def test_lock_detects_every_locked_part(make_ws):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False)
    exp = load_experiment("exp")
    assert judge.verify_lock(exp) == []
    for name in ("evaluate.py", "custom_metrics.py", "data_loader.py"):
        original = (exp_dir / name).read_text()
        (exp_dir / name).write_text(original + "\n# edited\n")
        assert any(name in p for p in judge.verify_lock(exp))
        assert run_cli("run", "--exp", "exp", "--hypothesis", "x") == 2
        (exp_dir / name).write_text(original)
    yaml_path = exp_dir / "experiment.yaml"
    original = yaml_path.read_text()
    for patch in ({"evaluation": {"primary_metric": "pr_auc"}}, {"split": {"k": 5}}, {"data": {"drop_columns": ["x1"]}},
                  {"task_type": "multiclass"}):
        set_cfg(yaml_path, patch)
        assert judge.verify_lock(load_experiment("exp")), patch
        yaml_path.write_text(original)
    set_cfg(yaml_path, {"budget": {"max_runs": 99}})  # not a locked section
    assert judge.verify_lock(load_experiment("exp")) == []
    dev = exp_dir / "data" / "splits" / "dev.npz"
    backup = dev.read_bytes()
    dev.write_bytes(backup + b"0")
    assert any("dev.npz" in p for p in judge.verify_lock(exp))
    dev.write_bytes(backup)
    assert run_cli("split", "--exp", "exp") == 2  # refuses while locked


def test_changed_data_is_refused(make_ws):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False)
    raw = next((exp_dir / "data" / "raw").glob("*.csv"))
    df = pd.read_csv(raw)
    df.loc[0, "x1"] = 99.0
    df.to_csv(raw, index=False)
    assert run_cli("run", "--exp", "exp", "--hypothesis", "x") == 2


def test_test_rows_unreachable_outside_final_test(make_ws, monkeypatch):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False)

    def forbidden(exp):
        raise AssertionError("test split was read")

    monkeypatch.setattr(splits, "_load_test", forbidden)
    assert run_cli("baselines", "--exp", "exp", "--families", "linear,trees") == 0
    assert run_cli("run", "--exp", "exp", "--hypothesis", "default pipeline") == 0
    assert run_cli("run", "--exp", "exp", "--tune", "3", "--hypothesis", "tune") == 0
    assert run_cli("threshold", "--exp", "exp", "--run", "r0002") == 0
    set_cfg(exp_dir / "experiment.yaml", {"feature_reduction": {"min_importance_share": 0.05}})
    assert run_cli("reduce-features", "--exp", "exp", "--run", "r0002") == 0
    with pytest.raises(AssertionError, match="test split was read"):
        run_cli("final-test", "--exp", "exp", "--run", "r0002")
    # rows the model saw during dev runs never include test rows
    exp = load_experiment("exp")
    with __import__("numpy").load(exp.splits_dir / "test.npz") as z:
        test_rows = set(z["test"].tolist())
    for r in records(exp_dir):
        if r["type"] == "run":
            oof = pd.read_csv(exp_dir / r["artifacts"]["oof"])
            assert not set(oof["row"]) & test_rows


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_ratchet_keep_commits_and_revert_restores(make_ws):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH)
    ws = exp_dir.parent.parent
    pipeline = exp_dir / "pipeline.py"
    git_log = lambda: subprocess.run(["git", "log", "--oneline"], cwd=ws, capture_output=True, text=True).stdout  # noqa: E731
    assert run_cli("baselines", "--exp", "exp", "--families", "linear") == 0
    text = pipeline.read_text().replace('MODEL_FAMILY = "boosting"', 'MODEL_FAMILY = "linear"').replace(
        'MODEL_NAME = "hist_gb"', 'MODEL_NAME = "logistic"')
    pipeline.write_text(text)
    assert run_cli("run", "--exp", "exp", "--hypothesis", "logistic") == 0
    rid = last_run(exp_dir)["run_id"]
    n_commits = len(git_log().splitlines())
    assert run_cli("decide", rid, "keep", "--reason", "start", "--exp", "exp") == 0
    assert len(git_log().splitlines()) == n_commits + 1 and rid in git_log()
    kept = pipeline.read_text()
    pipeline.write_text(kept.replace("PARAMS = {}", 'PARAMS = {"C": 0.0001}'))
    assert run_cli("run", "--exp", "exp", "--hypothesis", "tiny C") == 0
    run = last_run(exp_dir)
    assert run["suggested_decision"] == "revert"
    assert run_cli("decide", run["run_id"], "revert", "--reason", "worse", "--exp", "exp") == 0
    assert pipeline.read_text() == kept
    decisions = [r for r in records(exp_dir) if r["type"] == "decision"]
    assert [d["decision"] for d in decisions] == ["keep", "revert"]


def test_tune_prunes_and_writes_trials(make_ws):
    exp_dir = make_ws(binary_frame(600), {**BINARY_PATCH, "split": {"strategy": "kfold", "k": 5}}, git=False)
    assert run_cli("run", "--exp", "exp", "--tune", "15", "--hypothesis", "tune hist_gb") == 0
    run = last_run(exp_dir)
    assert run["kind"] == "tune" and run["tuning"]["n_trials"] == 15
    assert run["tuning"]["n_pruned"] > 0
    trials = pd.read_csv(exp_dir / "runs" / run["run_id"] / "trials.csv")
    assert len(trials) == 15 and (trials["state"] == "PRUNED").sum() == run["tuning"]["n_pruned"]
    assert "PARAMS = {" in (exp_dir / "pipeline.py").read_text() and "PARAMS = {}" not in (exp_dir / "pipeline.py").read_text()


def test_final_test_once_budget_and_append_only(make_ws):
    exp_dir = make_ws(binary_frame(), {**BINARY_PATCH, "budget": {"max_runs": 3, "max_minutes": 100}}, git=False)
    results = exp_dir / "runs" / "results.jsonl"
    assert run_cli("baselines", "--exp", "exp", "--families", "linear") == 0  # dummy + logistic
    before = results.read_text()
    assert run_cli("run", "--exp", "exp", "--hypothesis", "third run") == 0
    assert results.read_text().startswith(before)
    assert run_cli("run", "--exp", "exp", "--hypothesis", "over budget") == 2
    assert run_cli("run", "--exp", "exp", "--hypothesis", "with consent", "--ignore-budget", "--fast") == 0
    assert last_run(exp_dir)["fast_mode"] is True
    assert run_cli("final-test", "--exp", "exp", "--run", "r0002") == 0
    ft = last_run(exp_dir)
    assert ft["kind"] == "final_test" and ft["eval_split"] == "test" and ft["parent_run_id"] == "r0002"
    assert (exp_dir / ft["artifacts"]["model"]).exists()
    assert run_cli("final-test", "--exp", "exp", "--run", "r0002") == 2
    assert run_cli("final-test", "--exp", "exp", "--run", "r0002", "--force") == 0
    for line in results.read_text().splitlines():
        json.loads(line)  # every line valid JSON, no NaN


def test_fast_runs_never_become_best(make_ws):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False)
    assert run_cli("baselines", "--exp", "exp", "--families", "linear", "--fast") == 0
    from dskit import runlog
    exp = load_experiment("exp")
    assert runlog.current_best(runlog.read(exp), "roc_auc", True) is None
    assert run_cli("baselines", "--exp", "exp", "--families", "linear") == 0
    assert runlog.current_best(runlog.read(exp), "roc_auc", True)["fast_mode"] is False


def test_report_payload(make_ws, tmp_path):
    exp_dir = make_ws(binary_frame(), {**BINARY_PATCH, "description": "has </script> inside"}, git=False)
    assert run_cli("baselines", "--exp", "exp", "--families", "linear") == 0
    stub = tmp_path / "stub.html"
    stub.write_text('<html><script id="dskit-data" type="application/json">__DSKIT_DATA__</script></html>')
    assert run_cli("report", "--exp", "exp", "--template", str(stub)) == 0
    html = (exp_dir / "reports" / "index.html").read_text()
    body = re.search(r'type="application/json">(.*)</script>', html, re.S).group(1)
    assert "</script>" not in body
    data = json.loads(body)
    assert set(data) == {"generated_at", "toolkit_version", "experiment", "metric_info", "records"}
    assert data["experiment"]["primary_metric"] == "roc_auc" and data["metric_info"]["log_loss"]["higher_is_better"] is False
    assert len(data["records"]) == len(records(exp_dir))


def test_profile_flags(make_ws, capsys):
    df = binary_frame()
    df["leak"] = (df["label"] == "yes").astype(int)
    df["const"] = 1
    df["row_id"] = range(len(df))
    exp_dir = make_ws(df, BINARY_PATCH, git=False, lock=False)
    assert run_cli("profile", "--exp", "exp") == 0
    prof = json.loads((exp_dir / "eda" / "profile.json").read_text())
    assert "leak" in [d["column"] for d in prof["leakage_suspects"]]
    assert "const" in prof["constant_columns"] and "row_id" in prof["id_like_columns"]
    assert prof["task_type_guess"] == "binary"
    assert run_cli("eda", "--exp", "exp") == 0
    assert (exp_dir / "eda" / "eda_report.md").exists()


def test_several_raw_files_are_an_error_not_a_guess(make_ws):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False, lock=False)
    (exp_dir / "data" / "raw" / "other.csv").write_text("a,b\n1,2\n")
    assert run_cli("split", "--exp", "exp") == 2


def test_time_split_binary_workflow(make_ws):
    df = binary_frame()
    df["when"] = pd.date_range("2021-01-01", periods=len(df), freq="D").astype(str)
    patch = {**BINARY_PATCH, "data": {**BINARY_PATCH["data"], "time_column": "when"},
             "split": {"strategy": "time", "n_windows": 3, "gap": 2, "test_size": 0.2}}
    exp_dir = make_ws(df, patch, git=False)
    assert run_cli("baselines", "--exp", "exp", "--families", "linear") == 0
    assert run_cli("final-test", "--exp", "exp", "--run", "r0002") == 0
    assert last_run(exp_dir)["metrics"]["roc_auc"]["mean"] > 0.6


def test_forecasting_workflow(make_ws):
    from conftest import series_frame

    patch = {"task_type": "forecasting", "data": {"target": "value", "time_column": "month"},
             "split": {"strategy": "time", "n_windows": 3}, "evaluation": {"primary_metric": "mae"},
             "forecasting": {"horizon": 12, "season_length": 12}, "models": {"families": ["timeseries", "linear"]}}
    exp_dir = make_ws(series_frame(120), patch, git=False)
    assert run_cli("baselines", "--exp", "exp") == 0
    runs = {r["model_name"]: r for r in records(exp_dir) if r["type"] == "run"}
    # a seasonal series with trend: seasonal models beat the mean and plain naive forecasts
    assert runs["seasonal_naive"]["metrics"]["mae"]["mean"] < runs["naive"]["metrics"]["mae"]["mean"]
    assert runs["ridge"]["metrics"]["mae"]["mean"] < runs["mean"]["metrics"]["mae"]["mean"]
    assert run_cli("reduce-features", "--exp", "exp", "--run", runs["ridge"]["run_id"]) == 2
    assert run_cli("final-test", "--exp", "exp", "--run", runs["ridge"]["run_id"]) == 0
    assert last_run(exp_dir)["eval_split"] == "test"


def test_datetime_features_reach_pipeline(make_ws):
    df = binary_frame()
    df["signup"] = pd.date_range("2022-01-01", periods=len(df), freq="13h").astype(str)
    body = ("    exp = experiment_from_dir(EXPERIMENT_DIR)\n"
            "    df = read_table(default_raw_file(exp))\n"
            "    df['signup'] = pd.to_datetime(df['signup'])\n"
            "    return df\n")
    exp_dir = make_ws(df, BINARY_PATCH, git=False, loader_body=body)
    assert run_cli("baselines", "--exp", "exp", "--families", "linear,trees,boosting") == 0
    baselines = [r for r in records(exp_dir) if r["type"] == "run"]
    assert {r["model_family"] for r in baselines} >= {"dummy", "linear", "trees", "boosting"}
    assert all(r["n_features"] == 6 for r in baselines)  # x1 x2 x3 noise city signup
    pipeline = exp_dir / "pipeline.py"
    pipeline.write_text(pipeline.read_text().replace(
        "def build_model(cfg, params=None):",
        "def add_quarter(X):\n"
        "    X = X.copy()\n"
        "    X['signup_quarter'] = X['signup'].dt.quarter\n"
        "    return X.drop(columns=['signup'])\n\n\n"
        "def build_model(cfg, params=None):").replace(
        "    return keep_columns(model, FEATURES)",
        "    from sklearn.pipeline import Pipeline\n"
        "    from sklearn.preprocessing import FunctionTransformer\n"
        "    model = Pipeline([('dates', FunctionTransformer(add_quarter)), ('model', model)])\n"
        "    return keep_columns(model, FEATURES)"))
    assert run_cli("run", "--exp", "exp", "--hypothesis", "signup quarter instead of the raw date") == 0
    assert last_run(exp_dir)["metrics"]["roc_auc"]["mean"] > 0.6


def test_profile_leakage_tiers_and_datetime_not_high_cardinality(capsys):
    import numpy as np

    from dskit import profile

    df = binary_frame()
    df["post_outcome"] = (df["label"] == "yes") + np.random.default_rng(3).normal(scale=0.3, size=len(df))
    df["exact_copy"] = (df["label"] == "yes").astype(int)
    df["created"] = pd.date_range("2022-01-01", periods=len(df), freq="7h").astype(str)
    p = profile.profile(df, "label", "binary")
    assert [d["column"] for d in p["leakage_suspects"]] == ["exact_copy"]
    look = {d["column"]: d["single_feature_score"] for d in p["leakage_worth_a_look"]}
    assert "post_outcome" in look and 0.9 <= look["post_outcome"] < 0.98
    assert "created" in p["datetime_columns"]
    profile.print_summary(p)
    out = capsys.readouterr().out
    high_card = [line for line in out.splitlines() if line.startswith("High-cardinality")]
    assert not high_card or "created" not in high_card[0]
    assert "Worth a look" in out and "post_outcome" in out


def test_lock_covers_forecasting_section_and_toolkit_code(make_ws, tmp_path, monkeypatch):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False)
    toolkit = tmp_path / "toolkit_copy"
    shutil.copytree(judge.TOOLKIT_DIR, toolkit, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(judge, "TOOLKIT_DIR", toolkit)
    assert run_cli("lock", "--exp", "exp", "--force") == 0
    exp = load_experiment("exp")
    assert judge.verify_lock(exp) == []
    # byte-code and the page design are not part of the lock
    (toolkit / "__pycache__").mkdir(exist_ok=True)
    (toolkit / "__pycache__" / "metrics.cpython-311.pyc").write_bytes(b"x")
    (toolkit / "report_template.html").write_text("<html>new design __DSKIT_DATA__</html>")
    assert judge.verify_lock(exp) == []
    # editing the scoring code is caught
    (toolkit / "metrics.py").write_text((toolkit / "metrics.py").read_text() + "\n# tweak\n")
    problems = judge.verify_lock(exp)
    assert len(problems) == 1 and "dskit/*.py" in problems[0] and "lock --force" in problems[0]
    assert run_cli("run", "--exp", "exp", "--hypothesis", "x") == 2
    assert run_cli("lock", "--exp", "exp", "--force") == 0
    assert judge.verify_lock(load_experiment("exp")) == []
    # the forecasting section is locked too
    set_cfg(exp_dir / "experiment.yaml", {"forecasting": {"season_length": 7}})
    assert any("`forecasting`" in p for p in judge.verify_lock(load_experiment("exp")))


def test_old_lock_format_is_refused_until_relocked(make_ws):
    exp_dir = make_ws(binary_frame(), BINARY_PATCH, git=False)
    lock = json.loads((exp_dir / "judge.lock").read_text())
    del lock["toolkit_sha256"]
    del lock["config_sections"]["forecasting"]
    (exp_dir / "judge.lock").write_text(json.dumps(lock))
    problems = judge.verify_lock(load_experiment("exp"))
    assert len(problems) == 1 and "older lock format" in problems[0]
    assert run_cli("run", "--exp", "exp", "--hypothesis", "x") == 2
    assert run_cli("lock", "--exp", "exp", "--force") == 0
    assert run_cli("run", "--exp", "exp", "--hypothesis", "x") == 0
    assert last_run(exp_dir)["audit"]["toolkit_sha256"] == judge.toolkit_sha256()
