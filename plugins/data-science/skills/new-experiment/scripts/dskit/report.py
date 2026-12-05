"""Build `reports/index.html`: the results page template with the JSON payload injected."""
from __future__ import annotations

import json
from pathlib import Path

from dskit import VERSION, runlog
from dskit import metrics as M
from dskit.audit import jsonable
from dskit.config import DskitError, Experiment

TOKEN = "__DSKIT_DATA__"
TEMPLATE = Path(__file__).with_name("report_template.html")


def payload(exp: Experiment) -> dict:
    cfg = exp.cfg
    ev = cfg["evaluation"]
    primary = ev["primary_metric"]
    custom = ev.get("custom_metrics") or []
    info = M.metric_info(exp.task_type, custom)
    return jsonable({
        "generated_at": runlog.now_iso(),
        "toolkit_version": VERSION,
        "experiment": {
            "name": exp.name, "description": cfg.get("description") or cfg.get("goal") or "",
            "task_type": exp.task_type, "primary_metric": primary,
            "higher_is_better": info.get(primary, {}).get("higher_is_better", True),
            "split": cfg.get("split"), "source": cfg.get("source"), "budget": cfg.get("budget"),
        },
        "metric_info": info,
        "records": runlog.read(exp),
    })


def render(data: dict, template: str) -> str:
    if TOKEN not in template:
        raise DskitError(f"Report template has no {TOKEN} token")
    text = json.dumps(data, allow_nan=False, ensure_ascii=False).replace("</", "<\\/")
    return template.replace(TOKEN, text, 1)


def build(exp: Experiment, template_path: Path | None = None) -> Path:
    template_path = Path(template_path or TEMPLATE)
    if not template_path.exists():
        raise DskitError(f"Report template not found: {template_path}")
    html = render(payload(exp), template_path.read_text(encoding="utf-8"))
    out = exp.dir / "reports" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
