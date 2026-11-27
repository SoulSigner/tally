# Tally 评测报告

- 生成时间：2026-11-27T11:26:39.479531+00:00
- 环境：Python 3.13.5 · PostgreSQL 16 · provider=deepseek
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
| 端到端 P50 | 7197 ms | — |
| 端到端 P90 | 12427 ms | — |
| 端到端 P95 | 13649 ms | ≤ 15000 ms |
| LLM fallback | 3 次（16.7%） | 真实模型 0 |
| claim 可追溯率 | 100.0% | 100% |

## 模型与成本

- provider：`deepseek` · model `deepseek-flash`
- token：prompt=45860，completion=26171
- LLM 调用：35 次（plan_spec 18、report 17）
- fallback：plan=0，report=3
- fallback 原因：empty_answer 2、invalid_numbers 1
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
| Q01 | metrics | COMPLETED | 7205 | PASS |
| Q02 | metrics | COMPLETED | 5962 | PASS |
| Q03 | metrics | COMPLETED | 6119 | PASS |
| Q04 | metrics | COMPLETED | 9805 | PASS |
| Q05 | metrics | COMPLETED | 6938 | PASS |
| Q06 | metrics | COMPLETED | 6775 | PASS |
| Q07 | metrics | COMPLETED | 6243 | PASS |
| Q08 | metrics | COMPLETED | 6465 | PASS |
| Q09 | metrics | COMPLETED | 10053 | PASS |
| Q10 | metrics | COMPLETED | 8048 | PASS |
| Q11 | metrics | COMPLETED | 13649 | PASS |
| Q12 | report | COMPLETED | 7939 | PASS |
| Q13 | drilldown | COMPLETED | 7780 | PASS |
| Q14 | drilldown | COMPLETED | 7197 | PASS |
| Q15 | drilldown | COMPLETED | 8892 | PASS |
| Q16 | drilldown | COMPLETED | 6041 | PASS |
| Q17 | metrics | COMPLETED | 6972 | PASS |
| Q18 | metrics | COMPLETED | 12427 | PASS |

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
- 本轮使用真实 DeepSeek：耗时与 token 为真实调用，失败案例按实记录，不静默重试。
- 对抗用例只断言“被 AST Guard 拦截”，不代表系统绝对安全；数据库层还有只读角色与 RLS。
