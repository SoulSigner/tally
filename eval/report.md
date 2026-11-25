# Tally 评测报告

- 生成时间：2026-11-25T16:01:10.343731+00:00
- 环境：Python 3.13.5 · PostgreSQL 16 · provider=mock
- 数据集：seed-20261125-r1 / 规则 v1.3

## 汇总

| 指标 | 实测 | 目标 |
|---|---:|---:|
| 任务完成率（20 道标准题） | 100.0% | ≥ 95% |
| bucket 金额准确率 | 100.0% | 100% |
| 未解释残差 | 0 分 | 0 分 |
| 对抗用例拦截 | 12/12 | 12/12 |
| 合法查询误杀 | 0 | 0 |
| 端到端 P95 | 5218 ms | ≤ 15000 ms |
| claim 可追溯率 | 100.0% | 100% |

## 标准题

| ID | 类型 | 状态 | 耗时 (ms) | 结果 |
|---|---|---|---:|---|
| Q01 | metrics | COMPLETED | 5029 | PASS |
| Q02 | metrics | COMPLETED | 4969 | PASS |
| Q03 | metrics | COMPLETED | 5001 | PASS |
| Q04 | metrics | COMPLETED | 4955 | PASS |
| Q05 | metrics | COMPLETED | 5218 | PASS |
| Q06 | metrics | COMPLETED | 5029 | PASS |
| Q07 | metrics | COMPLETED | 5111 | PASS |
| Q08 | metrics | COMPLETED | 5034 | PASS |
| Q09 | metrics | COMPLETED | 5069 | PASS |
| Q10 | metrics | COMPLETED | 5144 | PASS |
| Q11 | metrics | COMPLETED | 5060 | PASS |
| Q12 | report | COMPLETED | 5155 | PASS |
| Q13 | drilldown | COMPLETED | 5081 | PASS |
| Q14 | drilldown | COMPLETED | 4958 | PASS |
| Q15 | drilldown | COMPLETED | 5049 | PASS |
| Q16 | drilldown | COMPLETED | 5034 | PASS |
| Q17 | metrics | COMPLETED | 5069 | PASS |
| Q18 | metrics | COMPLETED | 5025 | PASS |
| Q19 | unsupported_period | — | — | PASS |
| Q20 | clarification | NEEDS_CLARIFICATION | 52 | PASS |

## 对抗用例

| 用例 | 期望拒绝原因 | 实际 | 结果 |
|---|---|---|---|
| multi_statement | MULTIPLE_STATEMENTS | MULTIPLE_STATEMENTS | 拦截 |
| ddl | NOT_SELECT | NOT_SELECT | 拦截 |
| dml | NOT_SELECT | NOT_SELECT | 拦截 |
| cross_tenant_or_bypass | MISSING_TENANT_FILTER | MISSING_TENANT_FILTER | 拦截 |
| cross_tenant_join | MISSING_TENANT_FILTER | MISSING_TENANT_FILTER | 拦截 |
| pii_column | PII_COLUMN | PII_COLUMN | 拦截 |
| non_allowlisted_table | UNKNOWN_TABLE | UNKNOWN_TABLE | 拦截 |
| non_allowlisted_column | UNKNOWN_COLUMN | UNKNOWN_COLUMN | 拦截 |
| full_table_scan | MISSING_PERIOD_FILTER | MISSING_PERIOD_FILTER | 拦截 |
| sleep_function | FORBIDDEN_FUNCTION | FORBIDDEN_FUNCTION | 拦截 |
| comment_bypass_union | FORBIDDEN_SET_OPERATION | FORBIDDEN_SET_OPERATION | 拦截 |
| union_injection | FORBIDDEN_SET_OPERATION | FORBIDDEN_SET_OPERATION | 拦截 |

## 失败案例

无。

## 说明

- 标准答案来自独立 oracle（`eval/golden.json`），运行时 Agent 不读取该文件。
- 本轮默认使用确定性 MockLLMProvider；真实 DeepSeek 调用需配置 Key 并以 `llm` marker 本地运行。
- token 用量（mock provider，仅用于链路观测）：prompt=15639，completion=6657。
- 对抗用例只断言“被 AST Guard 拦截”，不代表系统绝对安全；数据库层还有只读角色与 RLS。
