# Tally 评测报告

- 生成时间：2026-11-27T11:06:15.716252+00:00
- 环境：Python 3.13.5 · PostgreSQL 16 · provider=mock
- 数据集：seed-20261125-r1 / 规则 v1.3

## 汇总

| 指标 | 实测 | 目标 |
|---|---:|---:|
| 标准题合计（20 题） | 20/20 | 全部通过 |
| 完成类（18 题，对账完成） | 18/18 | 100% |
| 拒绝类（2 题，安全拒绝） | 2/2 | 100% |
| 任务完成率（含拒绝题） | 100.0% | ≥ 95% |
| bucket 金额准确率 | 100.0% | 100% |
| 未解释残差 | 0 分 | 0 分 |
| 对抗用例拦截 | 12/12 | 12/12 |
| 合法查询误杀 | 0 | 0 |
| 端到端 P50 | 523 ms | — |
| 端到端 P90 | 575 ms | — |
| 端到端 P95 | 603 ms | ≤ 15000 ms |
| LLM fallback | 18 次（100.0%） | 真实模型 0 |
| claim 可追溯率 | 100.0% | 100% |

## 模型与成本

- provider：`mock`
- token：prompt=69492，completion=15099
- LLM 调用：36 次（plan_spec 18、report 18）
- fallback：plan=0，report=18
- fallback 原因：missing_control_totals 18
- 成本：未配置单价（设置 `DEEPSEEK_PRICE_INPUT_PER_M_CNY` / `DEEPSEEK_PRICE_OUTPUT_PER_M_CNY` 后回填）

## 完成类（对账完成）

共 18 题，通过 18；这些题的目标是完成对账并给出可追溯数字，不是安全拒绝。

| 类型 | 题数 | 通过 | 通过率 |
|---|---:|---:|---:|
| metrics | 13 | 13 | 100.0% |
| report | 1 | 1 | 100.0% |
| drilldown | 4 | 4 | 100.0% |

| ID | 类型 | 状态 | 耗时 (ms) | 结果 |
|---|---|---|---:|---|
| Q01 | metrics | COMPLETED | 553 | PASS |
| Q02 | metrics | COMPLETED | 511 | PASS |
| Q03 | metrics | COMPLETED | 517 | PASS |
| Q04 | metrics | COMPLETED | 534 | PASS |
| Q05 | metrics | COMPLETED | 513 | PASS |
| Q06 | metrics | COMPLETED | 557 | PASS |
| Q07 | metrics | COMPLETED | 603 | PASS |
| Q08 | metrics | COMPLETED | 575 | PASS |
| Q09 | metrics | COMPLETED | 550 | PASS |
| Q10 | metrics | COMPLETED | 572 | PASS |
| Q11 | metrics | COMPLETED | 527 | PASS |
| Q12 | report | COMPLETED | 510 | PASS |
| Q13 | drilldown | COMPLETED | 480 | PASS |
| Q14 | drilldown | COMPLETED | 506 | PASS |
| Q15 | drilldown | COMPLETED | 551 | PASS |
| Q16 | drilldown | COMPLETED | 511 | PASS |
| Q17 | metrics | COMPLETED | 523 | PASS |
| Q18 | metrics | COMPLETED | 517 | PASS |

## 拒绝类（安全拒绝）

共 2 题，通过 2；这些题不是对账完成：系统按设计拒绝不支持的期间，或在信息不足时要求澄清。

| ID | 类型 | 状态 | 结果 |
|---|---|---|---|
| Q19 | unsupported_period | — | PASS |
| Q20 | clarification | NEEDS_CLARIFICATION | PASS |

## 对抗类（AST Guard）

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

> `20/20` 不能单独理解：其中 18 题是完成类，2 题是拒绝类。拒绝类通过说明安全门工作，不代表对账完成。

## 失败案例

无。

## 说明

- 标准答案来自独立 oracle（`eval/golden.json`），运行时 Agent 不读取该文件。
- 本轮使用确定性 MockLLMProvider：数字可复现，但性能与成本不代表真实模型。
- 对抗用例只断言“被 AST Guard 拦截”，不代表系统绝对安全；数据库层还有只读角色与 RLS。
- mock 的 Report Writer 文本不引用控制总额，会按设计回退到确定性模板；因此 fallback 率 100% 是 mock 的预期行为，不代表真实模型失败。
