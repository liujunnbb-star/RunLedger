# RunLedger · 实验运行台账与追溯检查

六周后，论文里那个数字是哪次 commit、哪个 seed、哪个数据集版本、哪份配置跑出来的？

RunLedger 是一个智能体 Skill 加离线 Python 审计器：检查实验运行记录的必备追溯字段、commit 哈希、seed、ISO 日期、metrics JSON、配置快照、owner、数据集版本和失败运行，并导出台账和报告。

## 一分钟体验

```sh
python skills/run-ledger/scripts/run_ledger.py scan demo/runs.json
python skills/run-ledger/scripts/run_ledger.py audit demo/runs.json --out demo/preview
```

合成示例故意包含：缺失 run_id、重复 run_id、非法 metrics、dirty/非法 commit、错误日期、缺配置/种子、失败运行、缺 owner、未标版本的数据集。检查结果为 **3 个 ERROR、6 个 WARN、2 个 INFO**，退出码为 2。

## 让智能体使用

把 `skills/run-ledger` 复制到 `$CODEX_HOME/skills`、`~/.codex/skills` 或 `.claude/skills`。然后：

> 用 $run-ledger 审计这些实验日志，列出缺 commit/种子/配置/metrics 的运行，并生成可追溯台账。

## 范围与限制

- 离线、只用 Python 标准库；支持 JSON/JSONL/CSV。
- 不验证 git 或数据集本身；缺失的来源信息只报告、不还原。
- 私有运行日志请留在本地。

## 许可证

MIT。示例数据全部为合成数据，不包含任何私有信息。
