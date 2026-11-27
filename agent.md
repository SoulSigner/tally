# Tally Agent 开发规则

> 本文件适用于所有参与 Tally 项目的编码 Agent 和人类开发者。  
> 如果工具要求大写文件名，可将本文件重命名为 `AGENTS.md`；内容不变。  
> 项目文档入口：[计划书](docs/01-plan.md) / [架构设计书](docs/02-architecture.md) / [开发文档](docs/03-development.md) / [作品集手册](docs/04-portfolio.md)

---

## 规则 1：测试先行（最高优先级，不可协商）

**必须先写测试，再写生产代码。禁止先实现、后补测试，再把补的测试称为 TDD。**

### 1.1 强制流程

每个行为变更都按以下顺序执行：

1. **定义行为**：用一句话写清楚“输入是什么、期望输出是什么、失败时是什么状态”。
2. **先写失败测试**：只写一个最小测试，覆盖一个行为。
3. **运行测试，确认 RED**：必须亲眼看到它失败，并确认失败原因是“功能尚未实现”，而不是语法错误、导入错误、拼写错误或测试环境错误。
4. **写最小实现**：只写让当前测试通过所需的代码，不顺便扩展功能。
5. **运行测试，确认 GREEN**：看到该测试通过，并确认原有测试没有回归。
6. **重构**：只有在 GREEN 状态下才允许重构；重构后再次运行测试。
7. **重复**：下一个行为，回到第 1 步。

### 1.2 硬性约束

- **没有失败测试，不写生产代码。**
- **测试通过得太容易，要先怀疑测试没有测到新行为。**
- **测试失败若是异常/导入错误，先修测试或环境，不算有效 RED。**
- **禁止为了让实现通过而弱化断言**；如果测试本身错了，必须先说明原因并得到确认。
- **禁止先写实现再补测试**；如果已经这样做了，删除实现，从失败测试重新开始。
- **Bug 修复必须先写复现测试**，看到它因该 Bug 失败，再修代码。
- **重构前必须已有测试覆盖**；没有覆盖时，先补特征测试。
- **纯文档、注释、格式化、依赖升级**不属于行为代码；至少运行相关验证（构建、lint、链接检查），并在回复中说明验证命令与结果。

### 1.3 每次任务必须提交 TDD 证据

在最终回复中必须包含：

```text
TDD Evidence
- Behavior:
- Test file:
- RED command:
- RED output / expected failure:
- GREEN command:
- GREEN output:
- Regression command:
- Regression result:
```

没有这段证据，视为任务未完成。

### 1.4 测试质量要求

- 一个测试只验证一个行为；测试名描述行为，不使用 `test1`、`test_works`。
- 优先测试真实行为，不测试 mock 的调用次数。
- 单元测试不访问网络、不依赖真实 LLM；LLM 使用 `MockLLMProvider`。
- 集成测试使用真实 PostgreSQL，不用 SQLite 替代 RLS、事务或 `SKIP LOCKED`。
- 测试必须可重复：固定随机种子，不依赖当前时间；需要时间时注入 clock 或冻结时间。
- 测试必须隔离：每个测试独立数据/事务；不依赖执行顺序。
- 安全测试必须断言“被拦截”，不能只断言“报错”。

---

## 2. 开工前必须阅读

按顺序阅读：

1. `docs/01-plan.md`：范围、对账口径、里程碑、验收标准；
2. `docs/02-architecture.md`：边界、数据模型、SQL 治理、Verifier、API、安全；
3. `docs/03-development.md`：目录、DDL、模块接口、任务清单；
4. `docs/04-portfolio.md`：哪些内容可以对外讲，哪些不能夸大。

如果任务与文档冲突：

1. 先指出冲突；
2. 以用户最新明确指令为准；
3. 更新文档后再改代码，避免实现与设计漂移。

---

## 3. 项目不变量

以下约束不得在实现中悄悄改变。需要改变时，先更新架构文档并取得确认。

### 3.1 Agent 边界

- LLM 只输出 `AnalysisPlan` / `QuerySpec` / 报告文本。
- **LLM 不直接生成可执行 SQL。**
- SQL 由确定性 Compiler 生成，参数化执行。
- 2 个 LLM 节点：PlanSpec Agent（一次调用同时产出 `AnalysisPlan` + `QuerySpec[]`）、Report Writer。
  （2026-11-27 OPT-25 起由原 Planner + QuerySpec Agent 合并，用户确认；实现见 docs/03 §25.26）
- 6 个确定性组件：Catalog Resolver、SQL Compiler、Policy Guard、Executor、Analyst、Verifier。
- 不要把组件包装成“8 个自主 Agent”。

### 3.2 状态与恢复

- PostgreSQL 是业务状态唯一事实来源。
- LangGraph 只做执行图，不拥有业务状态。
- MVP 不启用 LangGraph checkpointer。
- 恢复粒度为阶段级：`last_completed_stage` + 阶段产物 + `run_events`。
- 节点必须幂等；evidence 按 `(run_id, query_key)` 唯一。
- 不引入 Redis/Celery，除非用户明确批准。

### 3.3 数据与对账

- 金额用整数分 `bigint`，禁止浮点。
- 时间戳存 UTC；业务 cutoff 用 `Asia/Shanghai`。
- 5 类差异：时间性、退款、重复结算、手续费、尾差。
- 顺序桥 + 规则优先级，保证 bucket 互斥、可加和。
- 目标月只支持 `2026-10`；其他期间必须澄清或拒绝。
- 标准答案由独立 oracle 生成；Agent 运行时不得读取 `eval/golden.json`。
- 不得为了让示例数字好看而篡改数据或 oracle。

### 3.4 安全边界

- 租户只能来自 JWT，不能信任请求体。
- 分析查询使用 `tally_reader` + RLS；禁止用 `tally_admin` 执行分析查询。
- `SET LOCAL app.tenant_id` 必须在事务内；禁止 session 级 `SET`。
- 应用层 Guard 不是唯一防线；数据库层 RLS 必须存在。
- AST 检查使用 `sqlglot`，禁止用正则替代 SQL 结构检查。
- 原始 PII 不进入 LLM prompt、日志、报告、错误信息。
- 非 `development/local/test` 环境必须覆盖 `JWT_SECRET`（≥32 字符）；默认开发密钥不得用于非本地环境。
- 审计查询只能读 JWT 所属租户；跨租户审计需要独立的平台角色/scope，当前不提供。
- 登录失败与登录限流必须写 DENY 审计；审计不得记录密码或原始邮箱。
- 前端不接触 DeepSeek Key、数据库 URL、JWT secret。
- 报告 Markdown 禁止 raw HTML / `dangerouslySetInnerHTML`。

### 3.5 验证与报告

- 每个 claim 必须绑定 `query_id`、`evidence_hash`、`snapshot_id`。
- Verifier 使用独立上下文和独立 SQL；不读 Analyst 的叙述。
- 报告中的数字必须命中已验证 claim 白名单；未知数字直接拒绝。
- 数字不一致时进入 `VERIFICATION_FAILED`，不得输出“看起来合理”的报告。
- 不能把“目标值”写成“实测值”。

---

## 4. 测试分层

### 4.1 Unit

适用：

- QuerySpec schema；
- SQL Compiler；
- Policy Guard；
- 成本估算；
- 对账规则与顺序桥；
- Verifier 的数值检查；
- 数字白名单；
- canonical JSON / hash；
- 日期、时区、金额转换。

命令示例：

```powershell
pytest backend/tests/unit/test_policy_guard.py -q
pytest backend/tests/unit -q
```

### 4.2 Integration（真实 PostgreSQL）

适用：

- 登录 / JWT；
- RLS 与跨租户；
- `SKIP LOCKED` 队列；
- 阶段恢复；
- 幂等；
- API 请求/响应；
- 报告不可在未验证时导出。

命令示例：

```powershell
docker compose up -d db
$env:PYTHONPATH="backend"
alembic upgrade head
python -m app.scripts.seed --reset
pytest backend/tests/integration -q
```

### 4.3 Security

必须覆盖：

- 多语句；
- DDL / DML；
- 越权租户；
- 跨租户 JOIN；
- PII 查询；
- 非白名单表/列；
- 全表扫描；
- 超时函数；
- 成本超预算；
- 注释绕过；
- UNION 注入。

命令示例：

```powershell
pytest backend/tests/security -q
```

### 4.4 Frontend

至少覆盖：

- 登录表单校验；
- BridgeTable 渲染 5 个 bucket；
- VerificationBadge 三种状态；
- polling 在终态停止；
- 错误/阻断/验证失败三种页面状态。

命令示例：

```powershell
cd frontend
npm run test --if-present
npm run build
```

### 4.5 Evaluation

- 20 道标准题；
- 12 个对抗用例；
- 独立 oracle；
- 结果写入 `eval/report.md` 和 JSON；
- CI 不调用真实 DeepSeek；真实 API 测试标记为 `llm`，只在本地手动运行。

```powershell
python -m app.scripts.run_eval
pytest -m "not llm" -q
```

---

## 5. 禁止事项

- 禁止先写实现、后补测试。
- 禁止测试通过后删除测试或弱化断言。
- 禁止 mock 数据库安全边界（RLS、租户、SQL 权限）。
- 禁止用 SQLite 跑 RLS/队列集成测试。
- 禁止让 LLM 直接执行 SQL 或调用数据库工具。
- 禁止在没有 Guard 的情况下执行任何查询。
- 禁止把 PII、JWT、密码、API Key 写入日志或测试快照。
- 禁止在前端硬编码示例金额；金额必须来自 API。
- 禁止把 demo 数字当作评测结果。
- 禁止无确认新增 Redis、Celery、Kafka、RAG、Tailwind、Next.js、微服务、K8s。
- 禁止无确认扩大范围：第二个月、多币种、公网部署、完整会计系统。
- 禁止在未运行验证命令时声称“已完成”“测试通过”“没有问题”。

---

## 6. 代码规范

### 6.1 Python

- Python 3.13；如依赖不兼容，先说明再退 3.12。
- 类型标注覆盖公共接口和领域对象。
- Pydantic v2；SQLAlchemy 2.x；psycopg 3。
- 同步实现优先；不要为了“看起来高级”引入无必要的 async。
- 领域层不依赖 FastAPI；API 层不写 SQL。
- 错误使用明确异常类型和错误码，不返回裸 `Exception`。
- SQL 参数化；禁止 f-string 拼接 SQL。
- 结构化日志；不记录敏感信息。

### 6.2 React

- React + TypeScript + Vite。
- 路由、查询状态、认证状态分离。
- API 类型与后端 schema 保持一致。
- CSS variables + CSS Modules；不引入大型 UI 框架。
- 只做三页：分析工作台、治理中心、评测面板。
- Markdown 使用 `react-markdown`，禁用 raw HTML。
- 不伪造数据；所有展示来自 API。

### 6.3 数据库

- 迁移用 Alembic，不手改生产库。
- 迁移必须可从空库执行。
- 角色、RLS、grant、索引与业务表一起纳入版本管理。
- `audit_events` 对 app 角色 append-only。
- 关键唯一约束必须存在：`(run_id, query_key)`、`(run_id, seq)`、`(tenant_id, key)`。

---

## 7. 任务执行协议

### 7.1 开始前

1. 复述任务行为与验收标准；
2. 找到对应测试层级；
3. 确认测试命令；
4. 如果需求模糊或会改变架构，先问，不猜。

### 7.2 开发中

1. 一次只处理一个行为；
2. 每次 RED → GREEN 后再进入下一个；
3. 不顺手重构无关代码；
4. 不扩大范围；
5. 遇到阻塞，报告具体命令、错误和已尝试方案。

### 7.3 完成前

必须运行：

```powershell
ruff check backend
pytest -q
cd frontend
npm run build
```

涉及数据库时，额外运行：

```powershell
docker compose up -d db
alembic upgrade head
python -m app.scripts.seed --reset
pytest backend/tests/integration -q
```

涉及安全时，额外运行：

```powershell
pytest backend/tests/security -q
```

### 7.4 最终回复格式

```text
## 完成内容
...

## TDD Evidence
- Behavior:
- Test file:
- RED command:
- RED output / expected failure:
- GREEN command:
- GREEN output:
- Regression command:
- Regression result:

## 变更文件
...

## 验证
- ruff:
- pytest:
- frontend build:

## 未完成 / 风险
...
```

---

## 8. Definition of Done

一个任务只有同时满足以下条件才算完成：

- [ ] 先写了失败测试，并看到它因功能缺失而失败；
- [ ] 写了最小实现让测试通过；
- [ ] 相关回归测试通过；
- [ ] `ruff check` 通过；
- [ ] 前端构建通过（涉及前端时）；
- [ ] PostgreSQL 集成测试通过（涉及数据库/权限时）；
- [ ] 安全测试通过（涉及 SQL/权限时）；
- [ ] 无 PII、JWT、密钥进入日志/测试快照；
- [ ] 文档与实现一致；
- [ ] 最终回复包含 TDD 证据和真实验证输出。

---

## 9. 冲突处理

如果本文件与用户最新明确指令冲突：

1. 用户指令优先；
2. 但必须在回复中指出冲突点；
3. 如果会影响测试先行、租户隔离、Verifier、金额精度或 PII，必须先确认，不得静默跳过。

如果测试要求与现有架构冲突：

1. 先写一个能表达期望行为的测试；
2. 如果测试无法写，说明是接口设计问题，先改接口或架构；
3. 不得以“不好测”为由跳过测试。

---

## 10. 一句话总结

> **没有失败的测试，就没有生产代码；没有新的验证输出，就没有“完成”。**
