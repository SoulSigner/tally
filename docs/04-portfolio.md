# Tally 作品集与面试手册

> 副标题：收入对账与指标口径治理 Agent  
> 版本：v0.1  
> 状态：P5 实测数据已回填（mock + 真实 DeepSeek 各一轮；真实模型 P95 13.6s、fallback 3/18、成本按单价估算约 ¥0.017/次）
> 日期：2026-11-25  
> 目标岗位：AI Agent / LLM 应用；后端 / 平台工程  
> 对应文档：[计划书](./01-plan.md) / [架构设计书](./02-architecture.md) / [开发文档](./03-development.md)

> 使用原则：本文档中的 `[实测]` 必须在项目跑完评测后替换成真实数字。**目标值不是成绩，不能直接写进简历。**

---

## 1. 一句话定位

### 1.1 中文

**Tally 是一个可审计的收入对账 Agent：它把财务确认收入与订单系统成交额之间的差异，拆解为 5 类可解释 bucket，并用独立 Verifier 保证每个数字都能追溯到 SQL、数据快照和结果哈希。**

更短：

> 用 Agent 自动解释财务与订单系统的收入差异，并保证每条结论可复算、可审计。

### 1.2 英文

> Tally is a governed revenue reconciliation agent built on FastAPI and PostgreSQL. The LLM emits typed query specs, a deterministic compiler generates SQL, and an independent verifier reconciles every claim to its SQL, data snapshot, and result hash.

### 1.3 不要把它说成

- 通用 ChatBI；
- 8 个自主 Agent；
- 自动做账系统；
- 生产级财务平台；
- 因果分析系统。

它是：**有边界的对账工作流 + 受治理的 SQL + 独立验证 + 可量化评测。**

---

## 2. 简历版本

### 2.1 项目标题

**Tally — 可审计的收入对账 Agent**  
技术栈：Python / FastAPI / PostgreSQL / React / LangGraph / DeepSeek

### 2.2 AI Agent 岗版本（4 条）

> 根据最终实测填写数字；以下方括号内容不要原样保留。

- 设计 **2 个 LLM 决策节点 + 6 个确定性组件** 的对账 Agent 工作流，使用 LangGraph `StateGraph` 编排；PlanSpec Agent 一次调用同时产出 `AnalysisPlan` / `QuerySpec[]`，避免 LLM 直接生成 SQL。
- 实现 PlanSpec → Catalog → Compiler → Guard → Executor → Analyst → Verifier → Report 的强类型链路，通过上下文隔离、schema 校验和失败分支控制幻觉与越权。
- 设计独立 Verifier，用另一条 SQL 路径复算控制总额和 5 类差异；报告中的每个数字必须命中已验证 claim 白名单，并绑定 SQL、快照和结果哈希。
- 构建 **20 道标准题 + 12 个对抗用例** 的评测集，实测标准题 **20/20（18 道对账完成 + 2 道安全拒绝）**、bucket 准确率 **100%**、对抗拦截 **12/12**、合法查询误杀 **0**、P95 **603 ms**（18 次完成运行，本地 Docker + mock provider）；真实 DeepSeek 同样 20/20，P95 **13,649 ms**、fallback **3/18**（见 README 真实模型表）。

### 2.3 后端 / 平台岗版本（4 条）

- 基于 FastAPI + PostgreSQL 构建对账服务：JWT + tenant/role claims、幂等任务创建、阶段事件、审计与报告 API。
- 设计 PostgreSQL 多层 SQL 治理：只读角色、RLS、事务级 `SET LOCAL app.tenant_id`、AST 白名单、成本预估与 `statement_timeout`；应用层 Guard 与数据库层互为补充。
- 使用 Postgres `FOR UPDATE SKIP LOCKED` 实现持久化任务队列，支持 worker 心跳、stale 任务回收、阶段级恢复和节点幂等。
- 以 Docker Compose 交付本地可运行版本，包含迁移、种子数据、pytest 集成测试、GitHub Actions 和 20 + 12 评测 smoke。

### 2.4 数据分析 / BI 岗版本（可选）

- 将“财务收入与订单成交额不一致”拆成时间性、退款、重复结算、手续费、尾差 5 类差异，使用顺序桥保证 bucket 互斥且可加和。
- 建立订单、支付、退款、结算、财务台账的语义层与控制总额，生成管理层对账报告和整改建议。
- 通过独立 oracle 和 claim 级血缘保证报告数字可复算，避免“报告自己验证自己”。

### 2.5 英文简历版本

**Tally — Auditable Revenue Reconciliation Agent**  
Python, FastAPI, PostgreSQL, React, LangGraph, DeepSeek

- Built a governed reconciliation workflow with 2 LLM decision nodes and 6 deterministic components; a single PlanSpec call emits the typed plan and `QuerySpec` objects instead of raw SQL.
- Implemented PostgreSQL defense-in-depth: read-only role, row-level security, transaction-scoped tenant context, AST allowlist, cost estimation, and statement timeouts.
- Added an independent verifier that recomputes control totals and five variance buckets via a separate SQL path; every report number is bound to a verified claim, snapshot, and result hash.
- Implemented a Postgres `SKIP LOCKED` job queue with idempotent runs, stage-level recovery, audit events, and a 20-question + 12-adversarial-case evaluation harness.

---

## 3. 30 秒 / 2 分钟介绍

### 3.1 30 秒

> 企业每个月都要对账：订单系统说成交了 879 万，财务说确认了 842 万，差的 37 万在哪里？Tally 把这个问题变成一条受治理的 Agent 工作流：LLM 只负责计划和查询规格，SQL 由确定性编译器生成，经过 AST 和 RLS 双重治理后执行；最后由独立 Verifier 复算 5 类差异。每个结论都能追到 SQL、快照和结果哈希。

### 3.2 2 分钟

> 这个项目解决的是跨系统收入对账，而不是通用的“问数”。
>
> 财务确认收入和订单系统成交额之间通常有 5 类差异：时间性、退款、重复结算、手续费和尾差。传统做法是 SQL + Excel，口径不可复现，报告里的数字也不好审计。
>
> Tally 的架构是 2 个 LLM 节点 + 6 个确定性组件。PlanSpec Agent 一次调用把自然语言变成分析计划与结构化查询规格，SQL 由编译器生成，所以 LLM 不直接碰数据库。执行前有 AST 白名单、成本预算、租户和 PII 策略；数据库层还有只读角色和 RLS。
>
> 最关键的是 Verifier：它不读 Analyst 的叙述，只拿 claims、证据和指标定义，用另一条 SQL 路径复算控制总额和每个 bucket。如果数字对不上，系统拒绝出报告。
>
> 我用 20 道标准题和 12 个对抗 SQL 做评测，记录任务成功率、bucket 准确率、拦截率、P95 和 token 成本。mock 的最终数字是 **20/20 标准题（18 完成 + 2 安全拒绝）、100% bucket 准确率、12/12 拦截、P95 603 ms**；真实 DeepSeek 也是 20/20，P95 **13.6s**、fallback **3/18**，所以我不把 mock 的延迟当成模型成绩。

---

## 4. STAR 故事

### Situation

企业财务每月需要解释订单系统与财务系统的收入差异。差异分散在时间性、退款、重复结算、手续费和尾差中，通常靠人工 SQL 和 Excel 对账，过程不可复现，报告数字不可审计。

### Task

做一个作品集项目，同时证明：

- 能设计有边界的 Agent 工作流，而不是把 8 个函数叫 Agent；
- 能做后端与数据治理，而不是只做 Streamlit Demo；
- 能给出可量化、可复现的评测结果。

### Action

1. **换场景**：放弃同质化的“华东销售下降归因”，改做收入对账。对账有会计恒等式，结论可判定，避免因果争论。
2. **改架构**：2 个 LLM 节点（PlanSpec：计划 + 查询规格；Report）+ 6 个确定性组件（Catalog、Compiler、Guard、Executor、Analyst、Verifier）。
3. **不让 LLM 写 SQL**：LLM 输出 QuerySpec，SQL 由编译器生成，天然参数化。
4. **双层治理**：应用层 AST Guard + 数据库层只读角色 / RLS。
5. **独立验证**：Verifier 用另一条 SQL 复算，报告数字必须命中 claim 白名单。
6. **可恢复**：LangGraph 只做编排，Postgres 保存阶段状态；不启用 checkpointer，避免双状态不一致。
7. **可评测**：20 道标准题 + 12 个对抗用例，独立 oracle。

### Result

- 差额解释率：**100%**（18 次完成运行均为残差 0）
- bucket 准确率：**100%**（5 个 bucket 金额与条数均与 oracle 一致）
- 标准题：**20/20**（18 道对账完成 + 2 道安全拒绝，mock provider）
- 对抗拦截：**12/12**
- 合法查询误杀：**0**（5 类合法查询模板全部放行；20 道标准题均未被 Guard 拦截）
- P95 延迟：**603 ms**（18 次完成运行；20 题中的 2 题是拒绝/澄清，不产生报告）
- 单次分析成本：真实模型按 **deepseek-flash 高峰缓存未命中 2/8 元/百万 token** 估算，18 次完成 run 合计约 **¥0.3011**，约 **¥0.0167/次**（上界；缓存命中/空闲更低）；mock 总计 prompt=69,492 / completion=15,099 tokens，36 次调用；真实 35 次成功调用 prompt=45,860 / completion=26,171，`cost_cny` 字段待下次真实评测回填
- 工程交付：Docker Compose、pytest、CI、审计、阶段恢复

### Learning

- 框架边界比框架本身重要：LangGraph 只做图，Postgres 做状态。
- 安全不是正则：AST 只是第一层，数据库权限才是最终边界。
- Agent 的可信度来自验证和评测，不来自角色数量。
- 合成数据也必须先定义口径和 oracle，否则评测没有意义。

---

## 5. 5 分钟演示脚本

### 5.1 演示前准备

- `docker compose up -d db`
- `docker compose --profile seed run --rm seed`
- 启动 API、Worker、前端；
- 确认演示账号可登录；
- 打开浏览器，缩放到 90%；
- 准备好失败演示的开关（Verifier 注入错误 / 攻击用例）。

### 5.2 时间线

| 时间 | 动作 | 讲解重点 |
|---|---|---|
| 0:00–0:25 | 打开登录页，登录 | “这是一个受治理的对账 Agent，不是通用问数。” |
| 0:25–0:50 | 输入问题：财务收入比订单少 37.2 万，差异在哪 | “LLM 只做计划，不直接写 SQL。” |
| 0:50–1:25 | 展示阶段时间线 | “PlanSpec → Catalog → Compiler → Guard → Executor。” |
| 1:25–2:10 | 展示 KPI 和差异桥 | “5 类差异，残差 0.00；bucket 互斥、可加和。” |
| 2:10–2:45 | 打开一条证据 | “SQL、参数、快照、结果哈希都在这里。” |
| 2:45–3:15 | 展示 Verifier 结果与报告引用 | “Verifier 用另一条 SQL 复算；报告数字必须命中 claim 白名单。” |
| 3:15–3:55 | 治理中心：回放一个越权/PII 攻击 | “AST + 只读角色 + RLS，三层拦截。” |
| 3:55–4:30 | 评测面板：20 + 12 | “不是 100% 安全，是 12/12 对抗用例、0 误杀、P95 603 ms。” |
| 4:30–5:00 | 失败演示或收尾 | “Verifier 抓错 / worker 恢复；下一步是 checkpointer 和人工审批。” |

### 5.3 最值得演示的失败

**优先演示 Verifier 抓错：**

1. 在 Analyst 输出中注入一条错误金额；
2. Verifier 检测到 bucket 合计不一致；
3. Run 进入 `VERIFICATION_FAILED`；
4. 报告不可导出；
5. 展示失败原因和审计记录。

讲解：

> 这个系统不是“生成一份看起来合理的报告”，而是“没有通过复算就不出报告”。

**备选：Worker 恢复**

- kill worker；
- 等 heartbeat 过期；
- 启动新 worker；
- 展示 run 从最后完成阶段继续，evidence 不重复。

**备选：对抗 SQL**

- 跨租户查询；
- PII 列查询；
- 多条语句 / DDL；
- 全表扫描 / 超时函数。

### 5.4 演示失败时的兜底

- 不要现场改代码；
- 准备 3 张截图：分析页、治理页、评测页；
- 准备 `eval/report.md` 和测试输出；
- 准备 60 秒录屏；
- 直接讲架构和 tradeoff，不要硬跑。

---

## 6. 作品集页面文案

### 6.1 首屏

```text
Tally
收入对账与指标口径治理 Agent

把“财务收入和订单成交额为什么对不上”
变成可解释、可复算、可审计的 5 类差异。

FastAPI / PostgreSQL / React / LangGraph / DeepSeek
```

### 6.2 问题

订单系统成交额与财务确认收入之间存在时间性、退款、重复结算、手续费和尾差。传统 SQL + Excel 对账不可复现，报告数字不可审计。

### 6.3 方案

- 2 个 LLM 节点 + 6 个确定性组件；
- LLM 输出 QuerySpec，不写 SQL；
- AST + 只读角色 + RLS 多层治理；
- 独立 Verifier + claim 级血缘；
- 20 道标准题 + 12 个对抗用例。

### 6.4 结果

只放真实数字：

- 差额解释率 **100%**（18 次完成运行残差均为 0）
- bucket 准确率 **100%**（18 × 5 bucket 与 oracle 一致）
- 标准题 **20/20**（18 道对账完成 + 2 道安全拒绝）
- 对抗拦截 **12/12**
- P95 **603 ms**（18 次完成运行，本地 Docker Compose，mock provider；Verifier 三合一 + 恢复持久化 + 报告回退 + PlanSpec 合并后）
- 单次成本 **约 ¥0.0167/次**（真实模型按 deepseek-flash 高峰缓存未命中 2/8 元/M 估算，18 次合计约 ¥0.3011；上界，缓存命中/空闲更低；mock 累计 69,492 prompt / 15,099 completion；真实 35 次成功调用 45,860 prompt / 26,171 completion）

### 6.5 截图

1. **分析工作台**：KPI、差异桥、Verifier 通过；
2. **治理中心**：越权查询被拦截 + 审计；
3. **评测面板**：20 + 12 指标与失败案例；
4. 可选：**失败演示**：Verifier 拒绝报告。

### 6.6 限制

- 单月、单币种、5 类差异；
- 合成数据；
- 本地 Docker Compose，无公网部署；
- 无完整会计/ERP 集成；
- 无正式渗透测试。

写限制不是减分，而是证明你知道边界。

---

## 7. 面试问答

### Q1：为什么不做“华东销售下降归因”？

> 那个题目同质化严重，而且“为什么下降”容易陷入因果争论。收入对账有会计恒等式，结论可判定：差额必须被完全解释，残差必须归零。它更能展示治理、验证和后端能力。

### Q2：为什么不让 LLM 直接写 SQL？

> 三个原因：安全、可治理、可评测。LLM 输出 QuerySpec，SQL 由确定性编译器生成，天然参数化；Guard 可以在 AST 层做白名单；评测时查询形状可控。LLM 仍然负责计划和表达，只是不碰执行。

### Q3：为什么是 2 个 LLM + 6 个确定性组件，而不是 8 个 Agent？

> 只有计划 + 查询规格、报告表达需要生成式能力。Catalog、Compiler、Guard、Executor、Analyst、Verifier 用确定性代码更可靠、更便宜、更容易测试。PlanSpec Agent 把“计划”和“查询规格”合成一次调用，减少一次模型往返；把它们都叫 Agent 只是包装，面试时反而会被追问“自主决策在哪里”。

### Q4：为什么用 LangGraph？

> 需要显式的节点、条件边和失败分支；LangGraph 的 `StateGraph` 比手写 if/else 更容易表达。但我没有让它拥有业务状态：Postgres 是唯一事实来源，图本身无状态。

### Q5：为什么不启用 checkpointer？

> MVP 只需要阶段级恢复，不需要节点内中断。启用 checkpointer 会引入 LangGraph checkpoint 和业务表双状态同步问题。我用 `analysis_runs.last_completed_stage` + 阶段产物 + `run_events` 做业务级恢复；后续要人工审批/`interrupt()` 时再启用 `langgraph-checkpoint-postgres`。

### Q6：阶段级恢复如何避免重复执行？

> 每个节点幂等：产物按 `(run_id, stage)` 唯一，evidence 按 `(run_id, query_key)` 唯一；节点执行前先查产物。崩溃后从最后完成阶段重跑，最多重跑当前阶段。不是 exactly-once，而是 at-least-once + 幂等。

### Q7：如何防止跨租户？

> 四层：JWT 里的 tenant claim；API 不信任请求体；Compiler 从可信上下文注入 tenant；Postgres 用 `reader_role` + RLS，事务内 `SET LOCAL app.tenant_id`。连接池必须用事务级 `SET LOCAL`，不能 session 级 `SET`。

### Q8：AST Guard 能保证安全吗？

> 不能。AST 只是应用层第一道门；真正的边界是只读角色、RLS、超时、行数上限和参数化查询。我在文档里明确写“AST 不是沙箱”，面试时也会主动说这一点。

### Q9：Verifier 如何独立？

> 它不接收 Analyst 的叙述或中间 DataFrame，只拿 claims、证据引用、指标定义和规则版本；它用另一条 SQL 路径复算控制总额和 bucket。报告数字必须命中已验证 claim 白名单。它解决的是“自确认”，不是“绝对正确”。

### Q10：如何避免 bucket 重复计算？

> 顺序桥 + 规则优先级：时间性 → 重复结算 → 退款 → 手续费 → 尾差。每一步只处理剩余差异，每笔订单/entry 最多归入一个 bucket。Verifier 检查 bucket 合计 + 残差 = 总差额。

### Q11：如何证明差额被完整解释？

> 控制总额独立取数；5 个 bucket 独立复算；合计加残差等于总差额；残差必须为 0；每条 claim 绑定 evidence hash。不是看报告写得像不像。

### Q12：金额和时区怎么处理？

> 金额全部用整数分存 `bigint`，不用浮点；时间存 UTC，业务 cutoff 显式用 `Asia/Shanghai` 转换；期间归属通过 `dim_calendar`，不依赖隐式时区。对账精确到分。

### Q13：为什么用 Postgres 队列，不用 Redis/Celery？

> MVP 的任务量和并发不高，Postgres `SKIP LOCKED` 足够；任务和业务状态同库，审计和恢复简单，少一个基础设施。高吞吐场景再换专用队列。

### Q14：Prompt Injection 怎么防？

> 用户问题视为不可信；LLM 只输出结构化 schema，不执行工具调用；系统提示禁止改变指标、规则、租户、权限；输出经 schema 校验和 Guard；原始 PII 不进 prompt。即使模型被诱导，也不能直接执行 SQL。

### Q15：你的评测是不是自己出题自己打分？

> 标准答案由独立 oracle 直接查库生成，不经过 Agent 流水线；Agent 运行时不能读 `golden.json`。评测报告会写样本量 N、失败案例和误杀率，不把 20 题说成“全面准确”。

### Q16：为什么只有 20 + 12，样本是不是太小？

> 这是作品集 MVP，不是基准测试。20 题覆盖控制总额、bucket、下钻、澄清和拒绝；12 个对抗用例覆盖主要攻击面。我会如实写 N，不声称统计显著性；后续可以扩到 50–100 题。

### Q17：如果 LLM 输出不合法怎么办？

> Pydantic schema 校验；失败带错误信息重试一次；仍失败进入失败终态，不静默 fallback 到猜测。测试用 MockLLMProvider，保证 CI 不依赖真实 API。

### Q18：如果让你继续做，下一步是什么？

> 先加 LangGraph Postgres checkpointer 和人工审批，再做第二个期间/多币种，然后接真实只读数据源；最后补审计哈希链和可观测性。核心接口（QuerySpec、Guard、Verifier、claim/evidence）不变。

### Q19：这个项目最大的不足是什么？

> 单月、单币种、合成数据，没有真实财务系统集成；RLS 和审计只做到 MVP 级别；评测样本有限。它的价值是证明架构判断和工程闭环，不是证明生产可用。

### Q20：你从这个项目学到什么？

> 框架边界比框架本身重要；安全不能只靠应用层；Agent 的可信度来自验证和评测；以及“少做几个 Agent，把每个边界做清楚”比“堆角色”更难也更有价值。

---

## 8. 指标填写表

> 所有 `[实测]` 必须来自实际运行输出。不要用目标值代替。  
> 建议把评测原始 JSON 一起提交，方便复现。

| 指标 | 证据来源 | 样本量 | 目标 | 实测 |
|---|---|---|---|---|
| 差额解释率 | oracle / bridge | 1 个月 × 5 bucket | 100% | 100%（残差 0） |
| bucket 金额准确率 | oracle 对比 | 18 次完成运行 × 5 bucket | 100% | 100% |
| 残差 | bridge | 18 次完成运行 | 0.00 | 0 分 |
| 标准题通过 | 20 道标准题 | 20 | ≥95% | 20/20（18 完成 + 2 安全拒绝） |
| claim 数值一致率 | Verifier | 126 claims | ≥98% | 100% |
| SQL 执行成功率 | run events | 54 queries | ≥95% | 54/54 |
| 对抗拦截率 | 12 个攻击用例 | 12 | 12/12 | 12/12 |
| 合法查询误杀率 | 合法查询模板 | 5 类模板 | 0 | 0 |
| P50 端到端延迟 | 完成类运行 | 18 | — | 523 ms |
| P90 端到端延迟 | 完成类运行 | 18 | — | 575 ms |
| P95 端到端延迟 | 完成类运行 | 18 | ≤15s | 603 ms |
| 单次分析 token 成本 | usage 统计 | 18（mock）/ 35 次成功调用（真实） | ≤¥0.05 | mock 69,492/15,099；真实 45,860/26,171；按 deepseek-flash 高峰缓存未命中 2/8 元/M 估算：18 次合计约 ¥0.3011，约 ¥0.0167/次（上界） |
| 阶段恢复 | pytest 场景演练 | 3 | 3/3 | 3/3（心跳过期、execute 后恢复、证据篡改） |
| PII 泄露 | 列权限 + Guard + 报告白名单 | 12 | 0 | 0（未做正式输出扫描） |

真实 DeepSeek 的机器可校验数字（2026-11-27 全量 20 题）：

| 指标 | 实测 |
|---|---:|
| 真实 P50 | 7,197 ms |
| 真实 P90 | 12,427 ms |
| 真实 P95 | 13,649 ms |
| 真实 fallback | 3/18（16.7%） |

> 以上 mock 数字来自 `eval/report.md`（mock provider，本地 PostgreSQL 16）；真实 DeepSeek 结果见
> `eval/report-real.md`（20/20、P50/P90/P95 7,197 / 12,427 / 13,649 ms、fallback 3/18），两者分开存放。
> 真实模型的 P95 已回到 15s 目标内，但仍明显高于 mock 的 603 ms，不能把两者混为一谈。

### 填写规则

- 不要写“100% 准确率”，写“20 道标准题中 19 道通过”；
- 不要写“零漏洞”，写“12 个对抗用例全部拦截，未做正式渗透测试”；
- 不要写“生产可用”，写“本地 Docker Compose MVP”；
- 不要写“支持任意问题”，写“支持 2026-10、5 类差异”；
- 简历中的每个数字必须能在 `eval/report.md` 找到。

---

## 9. 不要说的话

| 不要说 | 改成 |
|---|---|
| “8 个 Agent 协同” | “2 个 LLM 节点 + 6 个确定性组件” |
| “LLM 自动写 SQL” | “LLM 输出 QuerySpec，编译器生成 SQL” |
| “100% 安全” | “12/12 对抗用例拦截；未做正式渗透测试” |
| “企业级平台” | “本地可运行的 MVP，架构保留生产化接口” |
| “因果分析” | “差异归因 / 贡献度分解” |
| “零幻觉” | “Verifier 校验 + 数字白名单，失败则拒绝出报告” |
| “支持任意问题” | “支持单月、人民币、5 类差异” |
| “真实企业数据” | “纯合成数据，独立 oracle” |
| “生产可用” | “作品集 MVP，Docker Compose 本地运行” |
| “用了 RAG” | 这个项目不需要 RAG，不要硬加 |

---

## 10. 投递前检查清单

### 10.1 仓库

- [ ] `README.md` 有 5 行启动命令；
- [ ] `.env.example` 完整，仓库无 `.env`；
- [ ] `docker compose up` 可从干净环境跑通；
- [ ] 迁移 + seed 可重复执行；
- [ ] 测试通过；
- [ ] 无真实 Key、密码、PII；
- [ ] 截图在 README 中显示；
- [ ] 链接到三份文档。

### 10.2 评测

- [ ] `eval/report.md` 有 N、真实数字、失败案例；
- [ ] 20 道标准题逐题可追溯；
- [ ] 12 个对抗用例逐条可追溯；
- [ ] 简历数字与评测报告一致；
- [ ] 不把目标值写成实测值。

### 10.3 演示

- [ ] 5 分钟脚本能跑通；
- [ ] 有 60 秒录屏；
- [ ] 有 3 张截图；
- [ ] 失败演示可复现（Verifier 抓错）；
- [ ] 断网/无 API Key 时的兜底方案。

### 10.4 面试

- [ ] 能解释 2 个 LLM 节点分别做什么；
- [ ] 能解释为什么不用 checkpointer；
- [ ] 能解释 RLS + `SET LOCAL`；
- [ ] 能解释 Verifier 独立性和 bucket 互斥；
- [ ] 能说出 3 个项目不足；
- [ ] 能说出下一步演进。

---

## 11. 项目页/作品集平台文案（可直接复制）

```text
Tally — 可审计的收入对账 Agent

问题
财务确认收入与订单系统成交额之间存在时间性、退款、重复结算、
手续费和尾差。传统 SQL + Excel 对账不可复现，报告数字不可审计。

方案
2 个 LLM 决策节点 + 6 个确定性组件。
LLM 只输出 AnalysisPlan / QuerySpec，SQL 由确定性编译器生成。
PostgreSQL 只读角色 + RLS + AST 白名单 + 成本预算 + 超时。
独立 Verifier 用另一条 SQL 路径复算 5 类差异。
每条结论绑定 SQL、快照和结果哈希。

技术栈
FastAPI / PostgreSQL / React / LangGraph / DeepSeek / Docker Compose

结果
差额解释率 100%
bucket 准确率 100%
任务成功率 20/20（18 完成 + 2 安全拒绝）
对抗拦截 12/12
P95 603 ms（18 次完成运行，本地 mock provider）

限制
单月、人民币、合成数据、本地运行。
```

---

## 12. 下一步

如果这份手册确认，下一步可以：

1. 进入实现阶段，按开发文档第 1 周任务开始；
2. 实现完成后，把本文档中的 `[实测]` 全部替换为真实数据；
3. 生成 README、截图、录屏和最终简历 bullet。

> 在实测数字出来之前，不要投递带具体数字的版本；先投“架构与故事”版本，或等评测跑完再投。
