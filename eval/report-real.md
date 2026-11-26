# Tally 评测报告

- 生成时间：2026-11-26T11:22:41.157208+00:00
- 环境：Python 3.13.5 · PostgreSQL 16 · provider=deepseek
- 数据集：seed-20261125-r1 / 规则 v1.3

## 汇总

| 指标 | 实测 | 目标 |
|---|---:|---:|
| 任务完成率（20 道标准题） | 95.0% | ≥ 95% |
| bucket 金额准确率 | 100.0% | 100% |
| 未解释残差 | 0 分 | 0 分 |
| 对抗用例拦截 | 12/12 | 12/12 |
| 合法查询误杀 | 0 | 0 |
| 端到端 P95 | 25843 ms | ≤ 15000 ms |
| claim 可追溯率 | 100.0% | 100% |

## 模型与成本

- provider：`deepseek` · model `deepseek-flash`
- token：prompt=44685，completion=32255
- 成本：未配置单价（设置 `DEEPSEEK_PRICE_INPUT_PER_M_CNY` / `DEEPSEEK_PRICE_OUTPUT_PER_M_CNY` 后回填）

## 标准题

| ID | 类型 | 状态 | 耗时 (ms) | 结果 |
|---|---|---|---:|---|
| Q01 | metrics | COMPLETED | 19668 | PASS |
| Q02 | metrics | VERIFICATION_FAILED | 18990 | FAIL |
| Q03 | metrics | COMPLETED | 15884 | PASS |
| Q04 | metrics | COMPLETED | 18614 | PASS |
| Q05 | metrics | COMPLETED | 17102 | PASS |
| Q06 | metrics | COMPLETED | 21691 | PASS |
| Q07 | metrics | COMPLETED | 13568 | PASS |
| Q08 | metrics | COMPLETED | 19584 | PASS |
| Q09 | metrics | COMPLETED | 22922 | PASS |
| Q10 | metrics | COMPLETED | 22533 | PASS |
| Q11 | metrics | COMPLETED | 25843 | PASS |
| Q12 | report | COMPLETED | 21413 | PASS |
| Q13 | drilldown | COMPLETED | 13102 | PASS |
| Q14 | drilldown | COMPLETED | 11632 | PASS |
| Q15 | drilldown | COMPLETED | 18572 | PASS |
| Q16 | drilldown | COMPLETED | 22546 | PASS |
| Q17 | metrics | COMPLETED | 20177 | PASS |
| Q18 | metrics | COMPLETED | 18045 | PASS |
| Q19 | unsupported_period | — | — | PASS |
| Q20 | clarification | NEEDS_CLARIFICATION | 64 | PASS |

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

- Q02：status=VERIFICATION_FAILED, expected COMPLETED

## 说明

- 标准答案来自独立 oracle（`eval/golden.json`），运行时 Agent 不读取该文件。
- 本轮使用真实 DeepSeek：耗时与 token 为真实调用，失败案例按实记录，不静默重试。
- 对抗用例只断言“被 AST Guard 拦截”，不代表系统绝对安全；数据库层还有只读角色与 RLS。
