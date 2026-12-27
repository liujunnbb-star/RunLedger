"""Tests for the RunLedger experiment provenance tool."""
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "run-ledger" / "scripts" / "run_ledger.py"
spec = importlib.util.spec_from_file_location("run_ledger", SCRIPT)
rl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rl)


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = rl.main(args)
    return code, out.getvalue(), err.getvalue()


def write(root, name, content):
    path = root / name
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return path


def good_run(**overrides):
    data = {
        "run_id": "R1", "date": "2026-12-20T10:00:00", "git_commit": "a1b2c3d",
        "seed": "1", "dataset": "NavHard@v2", "metrics": {"acc": 0.8},
        "config": {"lr": 0.1}, "owner": "alice", "status": "ok",
    }
    data.update(overrides)
    return data


class RunLedgerTests(unittest.TestCase):
    def test_load_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            json_path = write(root, "runs.json", [good_run()])
            self.assertEqual(len(rl.load_records(json_path)), 1)
            jsonl = write(root, "runs.jsonl", json.dumps(good_run()) + "\n")
            self.assertEqual(len(rl.load_records(jsonl)), 1)
            csv_path = write(root, "runs.csv",
                             'run_id,date,git_commit,seed,dataset,metrics,config,owner,status\n'
                             'R1,2026-12-20,a1b2c3d,1,NavHard@v2,"{""acc"": 0.8}","{""lr"": 0.1}",alice,ok\n')
            records = rl.load_records(csv_path)
            self.assertEqual(records[0]["metrics"], {"acc": 0.8})
            self.assertEqual(records[0]["config"], {"lr": 0.1})

    def test_load_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, content in (("e.json", "[]"), ("b.json", "{x"), ("e.jsonl", ""),
                                  ("b.jsonl", "{x}\n"), ("l.jsonl", "[1]\n"),
                                  ("e.csv", "a,b\n"), ("x.txt", "a\n")):
                path = write(root, name, content)
                with self.assertRaises(ValueError, msg=name):
                    rl.load_records(path)
            bad_csv = write(root, "bad.csv", 'run_id,metrics\nR1,not-json\n')
            with self.assertRaises(ValueError):
                rl.load_records(bad_csv)
            with self.assertRaises(ValueError):
                rl.load_records(root / "missing.json")

    def test_clean_audit(self):
        report = rl.audit([good_run()])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["summary"]["runs"], 1)
        self.assertEqual(report["summary"]["unique_commits"], 1)
        self.assertEqual(report["summary"]["unique_datasets"], 1)

    def test_missing_fields_and_duplicate_id(self):
        record = {"run_id": "R1", "date": "", "git_commit": "", "seed": "", "dataset": "",
                  "metrics": {}, "config": {}, "owner": "", "status": "ok"}
        report = rl.audit([record])
        codes = [i["code"] for i in report["issues"]]
        self.assertEqual(codes.count("MISSING_FIELD"), 4)
        self.assertIn("INVALID_METRICS", codes)

        report = rl.audit([good_run(), good_run()])
        self.assertIn("DUPLICATE_RUN_ID", [i["code"] for i in report["issues"]])

    def test_commit_date_seed_validation(self):
        for commit in ("dirty", "working tree", "xyz", "abc"):
            report = rl.audit([good_run(git_commit=commit)])
            self.assertIn("UNVERIFIED_COMMIT", [i["code"] for i in report["issues"]], commit)
        for commit in ("a1b2c3d", "0123456789abcdef0123456789abcdef01234567"):
            report = rl.audit([good_run(git_commit=commit)])
            self.assertNotIn("UNVERIFIED_COMMIT", [i["code"] for i in report["issues"]])

        report = rl.audit([good_run(date="not-a-date")])
        self.assertIn("INVALID_DATE", [i["code"] for i in report["issues"]])
        for seed in ("none", "n/a", "NA", "-"):
            report = rl.audit([good_run(seed=seed)])
            self.assertIn("NO_SEED", [i["code"] for i in report["issues"]], seed)

    def test_metrics_validation(self):
        for metrics in ({}, {"acc": "high"}, {"acc": True}, {"acc": float("nan")}, {"acc": float("inf")}, "str"):
            report = rl.audit([good_run(metrics=metrics)])
            self.assertIn("INVALID_METRICS", [i["code"] for i in report["issues"]], repr(metrics))

    def test_config_owner_status_dataset_info(self):
        report = rl.audit([good_run(config=None, owner="", status="failed", dataset="NavHard")])
        codes = [i["code"] for i in report["issues"]]
        self.assertIn("MISSING_CONFIG", codes)
        self.assertIn("MISSING_OWNER", codes)
        self.assertIn("FAILED_RUN", codes)
        self.assertIn("NO_DATASET_VERSION", codes)

    def test_ledger_markdown_and_csv(self):
        report = rl.audit([good_run(run_id="R|1", owner="a|b")])
        md = rl.render_markdown(report)
        self.assertIn("# Experiment ledger", md)
        self.assertIn("R\\|1", md)
        csv_text = rl.render_csv(report)
        self.assertIn("run_id,date,git_commit,seed,dataset,metrics,owner,status", csv_text)
        self.assertIn("R|1", csv_text)

    def test_html_escaping(self):
        report = rl.audit([good_run(owner="<script>alert(1)</script>", run_id="<id>")])
        html = rl.render_html(report)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("RUN LEDGER", html)

    def test_cli_exit_codes_and_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            clean = write(root, "clean.json", [good_run()])
            out = root / "out"
            code, stdout, _ = run(["audit", str(clean), "--out", str(out)])
            self.assertEqual(code, 0, stdout)
            for name in ("ledger.md", "ledger.csv", "report.json", "report.html"):
                self.assertTrue((out / name).exists(), name)
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(set(report["summary"]),
                             {"runs", "errors", "warnings", "infos", "unique_commits",
                              "unique_datasets", "failed_runs"})

            warn = write(root, "warn.json", [good_run(config=None)])
            code, stdout, _ = run(["audit", str(warn), "--out", str(root / "out2")])
            self.assertEqual(code, 1, stdout)

            bad = write(root, "bad.json", [good_run(metrics={"acc": "x"})])
            code, stdout, _ = run(["audit", str(bad), "--out", str(root / "out3")])
            self.assertEqual(code, 2, stdout)

    def test_scan_and_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runs = write(root, "runs.json", [good_run()])
            code, stdout, _ = run(["scan", str(runs)])
            self.assertEqual(code, 0)
            self.assertIn("Runs: 1", stdout)
            self.assertEqual(run(["scan", str(root / "missing.json")])[0], 2)
            self.assertEqual(run(["audit", str(root / "missing.json")])[0], 2)


if __name__ == "__main__":
    unittest.main()
