"""RunLedger | audit experiment run records for provenance and completeness.

Offline, Python 3.9+ standard library only. Reads JSON/JSONL/CSV run records,
checks required fields, commit/seed/date/metrics/config provenance, and writes
ledger.md / ledger.csv / report.json / report.html.
"""
import argparse
import csv
import io
import json
import math
import re
import sys
from datetime import datetime
from html import escape
from pathlib import Path

SEV_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}
REQUIRED = ("run_id", "date", "git_commit", "seed", "dataset", "metrics")
FAILED_STATUSES = {"failed", "timeout", "error", "crash", "crashed", "aborted"}
COMMIT_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
DIRTY_VALUES = {"dirty", "working tree", "wip", "uncommitted", "none", "n/a", ""}


def issue(severity, code, run_id=None, message="", hint=""):
    return {"severity": severity, "code": code, "run_id": run_id, "message": message, "hint": hint}


def load_records(path):
    path = Path(path)
    if not path.exists() or not path.is_file():
        raise ValueError(f"runs file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            raise ValueError(f"{path.name}: empty CSV")
        records = []
        for index, row in enumerate(rows, 2):
            item = {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
            if "metrics" in item and isinstance(item["metrics"], str):
                try:
                    item["metrics"] = json.loads(item["metrics"])
                except ValueError as error:
                    raise ValueError(f"{path.name}: row {index} metrics is not valid JSON: {error}") from error
            if "config" in item and isinstance(item["config"], str) and item["config"].strip():
                try:
                    item["config"] = json.loads(item["config"])
                except ValueError:
                    pass
            records.append(item)
        return records
    if suffix in (".jsonl", ".ndjson"):
        records = []
        for line_no, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw)
            except ValueError as error:
                raise ValueError(f"{path.name}: line {line_no} invalid JSON: {error}") from error
            if not isinstance(obj, dict):
                raise ValueError(f"{path.name}: line {line_no} must be an object")
            records.append(obj)
        if not records:
            raise ValueError(f"{path.name}: empty JSONL")
        return records
    if suffix == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            raise ValueError(f"{path.name}: invalid JSON: {error}") from error
        if isinstance(data, dict) and isinstance(data.get("runs"), list):
            data = data["runs"]
        if not isinstance(data, list) or not data:
            raise ValueError(f"{path.name}: JSON must be a nonempty list of run objects")
        if any(not isinstance(item, dict) for item in data):
            raise ValueError(f"{path.name}: every run must be an object")
        return data
    raise ValueError(f"{path.name}: unsupported file type (use .json, .jsonl, or .csv)")


def normalize_record(record, index):
    lower = {str(k).strip().lower(): v for k, v in record.items()}
    return {
        "run_id": str(lower.get("run_id", "")).strip(),
        "date": str(lower.get("date", "")).strip(),
        "git_commit": str(lower.get("git_commit", "")).strip(),
        "seed": str(lower.get("seed", "")).strip(),
        "dataset": str(lower.get("dataset", "")).strip(),
        "metrics": lower.get("metrics"),
        "config": lower.get("config"),
        "owner": str(lower.get("owner", "")).strip(),
        "status": str(lower.get("status", "ok")).strip().lower() or "ok",
        "notes": str(lower.get("notes", "")).strip(),
        "line": index,
    }


def validate_metrics(metrics):
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except ValueError:
            return None, "metrics must be a JSON object"
    if not isinstance(metrics, dict) or not metrics:
        return None, "metrics must be a nonempty object"
    clean = {}
    for name, value in metrics.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            return None, f"metric '{name}' is not a finite number"
        clean[str(name)] = float(value)
    return clean, ""


def audit(records, file_name="runs"):
    issues = []
    seen = {}
    ledger = []
    for index, raw in enumerate(records, 1):
        record = normalize_record(raw, index)
        rid = record["run_id"] or f"(row {index})"
        for field in REQUIRED:
            value = record[field]
            if field == "metrics":
                continue
            if not value:
                issues.append(issue("ERROR", "MISSING_FIELD", rid,
                                    f"run {rid} is missing required field '{field}'",
                                    "Fill the field so the run can be traced."))
        if record["run_id"]:
            if record["run_id"] in seen:
                issues.append(issue("ERROR", "DUPLICATE_RUN_ID", rid,
                                    f"run_id '{rid}' appears more than once (first at row {seen[rid]})",
                                    "Give every run a unique run_id."))
            else:
                seen[record["run_id"]] = index
        if record["date"]:
            try:
                datetime.fromisoformat(record["date"].replace("Z", "+00:00"))
            except ValueError:
                issues.append(issue("WARN", "INVALID_DATE", rid,
                                    f"run {rid} has an invalid ISO date: '{record['date']}'",
                                    "Use ISO format such as 2026-12-27 or 2026-12-27T10:00:00."))
        commit = record["git_commit"]
        if commit:
            if commit.lower() in DIRTY_VALUES or not COMMIT_RE.match(commit):
                issues.append(issue("WARN", "UNVERIFIED_COMMIT", rid,
                                    f"run {rid} has an unverified/dirty commit: '{commit}'",
                                    "Record the full or short git SHA; commit or stash changes before the run."))
        if record["seed"] and record["seed"].lower() in ("none", "n/a", "na", "-"):
            issues.append(issue("WARN", "NO_SEED", rid,
                                f"run {rid} has no usable random seed",
                                "Record the actual seed or mark the run as deterministic."))
        if record["dataset"] and "@" not in record["dataset"]:
            issues.append(issue("INFO", "NO_DATASET_VERSION", rid,
                                f"dataset '{record['dataset']}' has no '@version' suffix",
                                "Use name@version so dataset changes are traceable."))
        metrics, error = validate_metrics(record["metrics"])
        if error:
            issues.append(issue("ERROR", "INVALID_METRICS", rid,
                                f"run {rid}: {error}", "Use a JSON object of metric name → finite number."))
            metrics = {}
        if record["config"] is None or record["config"] == "" or record["config"] == {}:
            issues.append(issue("WARN", "MISSING_CONFIG", rid,
                                f"run {rid} has no config snapshot",
                                "Store the config/hyperparameters with the run."))
        if not record["owner"]:
            issues.append(issue("INFO", "MISSING_OWNER", rid,
                                f"run {rid} has no owner", "Record who ran or owns the experiment."))
        if record["status"] in FAILED_STATUSES:
            issues.append(issue("WARN", "FAILED_RUN", rid,
                                f"run {rid} has failed status '{record['status']}'",
                                "Keep it in the ledger but exclude it from aggregate results."))
        ledger.append({
            "run_id": rid, "date": record["date"], "git_commit": commit,
            "seed": record["seed"], "dataset": record["dataset"],
            "metrics": metrics, "owner": record["owner"], "status": record["status"],
            "config": record["config"], "notes": record["notes"], "line": index,
        })
    issues.sort(key=lambda item: (SEV_ORDER[item["severity"]], item.get("run_id") or "", item["code"]))
    counts = {sev: sum(1 for item in issues if item["severity"] == sev) for sev in SEV_ORDER}
    return {
        "summary": {
            "runs": len(ledger), "errors": counts["ERROR"], "warnings": counts["WARN"],
            "infos": counts["INFO"],
            "unique_commits": len({r["git_commit"] for r in ledger if r["git_commit"]}),
            "unique_datasets": len({r["dataset"] for r in ledger if r["dataset"]}),
            "failed_runs": sum(1 for r in ledger if r["status"] in FAILED_STATUSES),
        },
        "runs": ledger, "issues": issues, "file": file_name,
    }


def metrics_text(metrics):
    if not isinstance(metrics, dict) or not metrics:
        return ""
    return "; ".join(f"{k}={v:g}" for k, v in sorted(metrics.items()))


def render_csv(report):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["run_id", "date", "git_commit", "seed", "dataset", "metrics", "owner", "status"])
    for run in report["runs"]:
        writer.writerow([run["run_id"], run["date"], run["git_commit"], run["seed"], run["dataset"],
                         metrics_text(run["metrics"]), run["owner"], run["status"]])
    return buffer.getvalue()


def render_markdown(report):
    lines = ["# Experiment ledger", "",
             "| run_id | date | commit | seed | dataset | metrics | owner | status |",
             "|---|---|---|---|---|---|---|---|"]
    for run in report["runs"]:
        cells = [run["run_id"], run["date"], run["git_commit"][:12], run["seed"], run["dataset"],
                 metrics_text(run["metrics"]), run["owner"], run["status"]]
        lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |")
    return "\n".join(lines) + "\n"


def render_html(report):
    def h(value):
        return escape(str(value), quote=True)
    s = report["summary"]
    head = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>RunLedger · Report</title><style>
*{box-sizing:border-box}body{margin:0 auto;padding:5vw 4vw;max-width:1180px;font:15px/1.55 system-ui,sans-serif;color:#1e2a2d;background:#faf8f2}
header{font:bold 13px/1.2 ui-monospace,Consolas,monospace;letter-spacing:2.4px;color:#0b6158}
h1{font:normal clamp(30px,5vw,48px) Georgia,serif;margin:18px 0 6px}p,small{color:#58686b}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:22px 0}
.card{background:#fff;border:1px solid #e2ded2;border-radius:10px;padding:14px 16px}
.card b{display:block;font:700 28px/1.1 Georgia,serif;margin-bottom:4px}
.card span{font:600 11px/1.3 ui-monospace,Consolas,monospace;letter-spacing:1.2px;color:#6a787a}
.card.ERROR b{color:#b23a2a}.card.WARN b{color:#9a6a00}
section{margin:30px 0}h2{font:normal 24px/1.2 Georgia,serif;margin:0 0 12px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2ded2;font-size:13px}
th,td{padding:9px;border-bottom:1px solid #ece8dc;text-align:left;vertical-align:top}
th{background:#f1eee4;font:600 11px/1.3 ui-monospace,Consolas,monospace;letter-spacing:1px;text-transform:uppercase;color:#526265}
.badge{display:inline-block;padding:2px 7px;border-radius:999px;font:700 11px/1.4 ui-monospace,Consolas,monospace}
.badge.ERROR{background:#f7dfd9;color:#9c2f20}.badge.WARN{background:#f6ecd0;color:#7c5600}
.badge.INFO{background:#e1ebf5;color:#275278}code{font-family:ui-monospace,Consolas,monospace}
.note{background:#fff;border-left:3px solid #0b6158;padding:12px 16px;margin:18px 0;color:#4c5c5f}
.table-wrap{overflow-x:auto}@media(max-width:760px){th,td{padding:7px;font-size:12px}}</style>
<header>◩ &nbsp; RUN LEDGER &nbsp; / &nbsp; REPORT</header><h1>Can every run be traced?</h1>
<p><b>""" + str(s["runs"]) + """</b> run(s), <b>""" + str(s["unique_commits"]) + """</b> commit(s),
<b>""" + str(s["unique_datasets"]) + """</b> dataset(s).</p>"""
    cards = '<div class="cards">'
    cards += f'<div class="card"><b>{s["runs"]}</b><span>RUNS</span></div>'
    cards += f'<div class="card"><b>{s["unique_commits"]}</b><span>COMMITS</span></div>'
    cards += f'<div class="card"><b>{s["unique_datasets"]}</b><span>DATASETS</span></div>'
    cards += f'<div class="card ERROR"><b>{s["errors"]}</b><span>ERROR</span></div>'
    cards += f'<div class="card WARN"><b>{s["warnings"]}</b><span>WARN</span></div>'
    cards += "</div>"
    run_rows = []
    for run in report["runs"]:
        run_rows.append(
            f'<tr><td><code>{h(run["run_id"])}</code></td><td>{h(run["date"])}</td>'
            f'<td><code>{h(run["git_commit"][:12])}</code></td><td>{h(run["seed"])}</td>'
            f'<td>{h(run["dataset"])}</td><td>{h(metrics_text(run["metrics"]))}</td>'
            f'<td>{h(run["owner"])}</td><td>{h(run["status"])}</td></tr>'
        )
    runs_html = ('<section><h2>Ledger</h2><div class="table-wrap"><table><thead><tr>'
                 '<th>run_id</th><th>date</th><th>commit</th><th>seed</th><th>dataset</th>'
                 '<th>metrics</th><th>owner</th><th>status</th></tr></thead><tbody>'
                 + "".join(run_rows) + "</tbody></table></div></section>")
    issue_rows = "".join(
        f'<tr><td><span class="badge {h(i["severity"])}">{h(i["severity"])}</span></td>'
        f'<td><code>{h(i["code"])}</code></td><td>{h(i.get("run_id") or "—")}</td>'
        f'<td>{h(i["message"])}</td><td>{h(i["hint"])}</td></tr>' for i in report["issues"]
    )
    issues_html = ('<section><h2>Issues</h2><div class="table-wrap"><table><thead><tr>'
                   '<th>Severity</th><th>Code</th><th>run_id</th><th>Message</th><th>Hint</th>'
                   '</tr></thead><tbody>'
                   + (issue_rows or '<tr><td colspan="5">No issues found.</td></tr>')
                   + "</tbody></table></div></section>")
    tail = """<div class="note">Only the supplied run records were checked. Missing provenance is
reported, not reconstructed; verify commits/datasets against the actual logs before citing results.
<br><br>仅检查提供的运行记录；缺失的来源信息只报告、不还原；引用结果前请对照真实日志核对 commit 和数据集版本。</div></html>"""
    return head + cards + runs_html + issues_html + tail


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="print run summary and issues")
    scan.add_argument("runs", type=Path)
    audit_p = sub.add_parser("audit", help="write ledger.md/csv and report files")
    audit_p.add_argument("runs", type=Path)
    audit_p.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args(argv)
    try:
        records = load_records(args.runs)
        report = audit(records, args.runs.name)
        if args.command == "scan":
            s = report["summary"]
            print(f"Runs: {s['runs']}  Commits: {s['unique_commits']}  Datasets: {s['unique_datasets']}  "
                  f"ERROR: {s['errors']}  WARN: {s['warnings']}")
            for item in report["issues"]:
                if item["severity"] != "INFO":
                    print(f"  {item['severity']:<5} {item['code']} {item.get('run_id') or '-'} — {item['message']}")
            return 0
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "ledger.md").write_text(render_markdown(report), encoding="utf-8")
        (args.out / "ledger.csv").write_text(render_csv(report), encoding="utf-8")
        (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.out / "report.html").write_text(render_html(report), encoding="utf-8")
        s = report["summary"]
        print(f"RUNS {s['runs']}  COMMITS {s['unique_commits']}  DATASETS {s['unique_datasets']}  "
              f"ERROR {s['errors']}  WARN {s['warnings']}")
        for item in report["issues"]:
            print(f"  {item['severity']:<5} {item['code']} {item.get('run_id') or '-'} — {item['message']}")
        if s["errors"]:
            return 2
        if s["warnings"]:
            return 1
        return 0
    except (OSError, ValueError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
