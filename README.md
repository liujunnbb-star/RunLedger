# RunLedger

**Six weeks later: which commit, seed, dataset version, and config produced that number?**

RunLedger is an agent skill and offline Python auditor for experiment run records. It checks required provenance fields, commit hashes, seeds, ISO dates, metrics JSON, config snapshots, owner, dataset versions, and failed runs, then exports a ledger and reports.

## Try it locally

```sh
python skills/run-ledger/scripts/run_ledger.py scan demo/runs.json
python skills/run-ledger/scripts/run_ledger.py audit demo/runs.json --out demo/preview
```

The synthetic demo deliberately has a missing run_id, duplicate run_id, invalid metrics, dirty/invalid commits, bad date, missing config/seed, failed run, missing owner, and unversioned dataset. It reports **3 ERROR, 6 WARN, 2 INFO** and exits with code 2.

## Use with an agent

Copy `skills/run-ledger` into `$CODEX_HOME/skills`, `~/.codex/skills`, or `.claude/skills`. Then:

> Use $run-ledger to audit these experiment logs, list runs missing commits/seeds/configs/metrics, and build a traceable ledger.

## Scope and limitations

- Offline, Python standard library only; JSON/JSONL/CSV.
- No git/dataset verification; missing provenance is reported, never reconstructed.
- Keep private run logs local.

## License

MIT. The demo is synthetic and contains no private data.
