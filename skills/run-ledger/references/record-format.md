# RunLedger record format and checks

Input: JSON list, `{"runs":[...]}`, JSONL, or CSV (keys matched case-insensitively).

Required: `run_id`, `date`, `git_commit`, `seed`, `dataset`, `metrics`
Optional: `config`, `owner`, `status` (default `ok`), `notes`

`metrics` must be an object of metric name → finite number. `config` is any JSON value/snapshot.
CSV `metrics`/`config` columns are parsed as JSON when possible.

| Code | Severity | Trigger |
|---|---|---|
| `MISSING_FIELD` | ERROR | required field missing/empty (metrics checked separately) |
| `DUPLICATE_RUN_ID` | ERROR | repeated run_id |
| `INVALID_METRICS` | ERROR | metrics not a nonempty object of finite numbers |
| `UNVERIFIED_COMMIT` | WARN | commit is `dirty`/`wip`/empty marker or not a 7-40 hex SHA |
| `INVALID_DATE` | WARN | date is not valid ISO |
| `NO_SEED` | WARN | seed is `none`/`n/a`/`na`/`-` |
| `MISSING_CONFIG` | WARN | config is missing/null/empty |
| `FAILED_RUN` | WARN | status in failed/timeout/error/crash/crashed/aborted |
| `NO_DATASET_VERSION` | INFO | dataset has no `name@version` suffix |
| `MISSING_OWNER` | INFO | no owner |

Outputs: `ledger.md`, `ledger.csv`, `report.json` (`summary`, `runs`, `issues`), `report.html`.
Summary: runs, errors, warnings, infos, unique_commits, unique_datasets, failed_runs.

Exit codes: `0` no WARN/ERROR, `1` WARN, `2` ERROR or invalid input.

Limitations: only supplied records are checked; no git/dataset verification; no semantic
metric checks; CSV JSON parsing is best effort. Keep private run logs local.
