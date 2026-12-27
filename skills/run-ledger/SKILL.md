---
name: run-ledger
description: "Audit experiment run records for provenance: required run_id/date/git_commit/seed/dataset/metrics, valid ISO dates, clean commit hashes, usable seeds, metric JSON, config snapshots, owner, failed runs, and dataset versions. Use for 实验运行台账、实验追溯、commit/seed 记录检查、run ledger, experiment provenance or reproducibility log."
---

# RunLedger

Check whether every experiment run can be traced to a commit, seed, dataset version, config, and metrics.

1. Prepare run records in JSON, JSONL, or CSV (`run_id`, `date`, `git_commit`, `seed`, `dataset`, `metrics` required; `config`, `owner`, `status`, `notes` optional). See [the record format](references/record-format.md).
2. Inspect:

   ```sh
   python "<skill>/scripts/run_ledger.py" scan runs.json
   ```

3. Audit and export:

   ```sh
   python "<skill>/scripts/run_ledger.py" audit runs.json --out "<report-dir>"
   ```

   Outputs: `ledger.md`, `ledger.csv`, `report.json`, `report.html`.
   Exit codes: `0` no WARN/ERROR, `1` at least one WARN, `2` at least one ERROR or invalid input.
4. Fix ERROR first (`MISSING_FIELD`, `DUPLICATE_RUN_ID`, `INVALID_METRICS`). Review WARN (`UNVERIFIED_COMMIT`, `INVALID_DATE`, `NO_SEED`, `MISSING_CONFIG`, `FAILED_RUN`) and INFO (`NO_DATASET_VERSION`, `MISSING_OWNER`).
5. Do not invent commits, seeds, datasets, or metrics. Never reconstruct provenance; ask for the actual logs. Failed runs stay in the ledger but must be excluded from aggregates.
6. Report runs, unique commits/datasets, failed runs, issues with run ids, and output paths. Keep private run logs local.

See [the record format](references/record-format.md).
