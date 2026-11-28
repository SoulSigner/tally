# Tally 架构设计书

> 副标题：收入对账与指标口径治理 Agent  
> 版本：v0.1  
> 状态：已实现（P1–P6，2026-11-26）  
> 日期：2026-11-25  
> 对应计划书：[Tally 项目计划书 v0.1](./01-plan.md)  
> 范围：MVP 架构 + 生产化演进边界  
> 技术栈：Python / FastAPI / PostgreSQL 16 / React / LangGraph  
> LLM：DeepSeek（OpenAI-compatible）

---

## 0. 文档目标

本文档回答：

- 系统由哪些容器、模块和边界组成；
- 数据如何建模、如何隔离、如何保证金额精度；
- LangGraph 如何编排，为什么不启用 checkpointer；
- SQL 治理如何做到“应用层 + 数据库层”双层防护；
- 独立 Verifier 如何保证结论可复算；
- API、前端、部署、观测和测试如何落地；
- 哪些能力属于 MVP，哪些留给后续演进。

本文档不展开：

- 逐文件目录和完整 DDL（放在开发文档）；
- 具体代码实现；
- 完整会计系统设计；
- 公网部署和云运维。

---

## 1. 架构目标与约束

### 1.1 质量属性优先级

| 优先级 | 质量属性 | 说明 |
|---|---|---|
| 1 | 正确性 | 差额必须被完整解释，bucket 可复算，残差归零 |
| 2 | 可审计 | 每个结论绑定 SQL、快照、结果哈希和规则版本 |
| 3 | 安全性 | 租户隔离、PII 不泄露、SQL 不可越权 |
| 4 | 可恢复 | Worker 崩溃后可从最后完成阶段继续 |
| 5 | 可演示 | 5 分钟内完成一次完整对账并展示失败分支 |
| 6 | 可演进 | 后续可加 checkpointer、SSE、多币种、真实数据源 |

### 1.2 约束

- 单人 / 小团队，5–6 周 MVP；
- 本地 Docker Compose，不做公网部署；
- 单月、人民币、单主租户演示；
- 5 类差异、20 道标准题、12 个对抗用例；
- 不使用 Redis、Kafka、Kubernetes；
- LLM 只做计划、查询规格和报告表达；
- 金额必须精确到分；
- 所有分析查询必须可审计；
- 后端口径以 PostgreSQL 16 为准。

### 1.3 关键架构原则

1. **LLM 不直接接触数据库，也不直接写 SQL。**
2. **Postgres 是业务状态的唯一事实来源。**
3. **LangGraph 只负责执行图，不拥有业务状态。**
4. **应用层 Guard 负责“查得对不对”，数据库层负责“即使 Guard 失效也越不了权”。**
5. **Verifier 不共享 Analyst 的叙述上下文。**
6. **报告中的每个数字必须能映射到已验证 claim。**

---

## 2. 系统上下文

```mermaid
flowchart LR
    Analyst[财务分析员] --> SPA[React 控制台]
    Admin[平台管理员] --> SPA
    SPA -->|HTTPS /api/v1| API[FastAPI]
    API -->|任务与审计| PG[(PostgreSQL 16)]
    Worker[Worker 进程] -->|SKIP LOCKED| PG
    Worker --> Graph[LangGraph StateGraph]
    Graph -->|结构化输出| LLM[DeepSeek API]
    Graph -->|只读 SQL| Reader[(reader_role / RLS)]
    Reader --> PG
    API --> Static[React 构建产物]
```

### 2.1 参与者

| 参与者 | 说明 |
|---|---|
| 财务分析员 `analyst` | 发起对账、查看报告、导出 |
| 平台管理员 `admin` | 查看本租户审计、策略和评测；不跨租户执行分析或读审计 |
| Worker | 后台执行分析任务，推进 LangGraph |
| DeepSeek | 提供 PlanSpec / Report Writer 的生成能力 |
| PostgreSQL | 业务数据、平台状态、审计和评测结果的唯一存储 |

### 2.2 系统边界

系统内：

- 合成数据、语义层、对账规则；
- 认证、任务、Agent 编排、SQL 治理、验证、报告；
- React 控制台；
- 评测工具。

系统外：

- 真实订单系统、财务系统、ERP、银行；
- 真实客户数据；
- 公网身份提供商；
- 外部监控/告警平台。

---

## 3. 容器与部署视图

```mermaid
flowchart TB
    Browser[浏览器]
    subgraph Compose[Docker Compose]
        API[api 容器<br/>FastAPI + React 静态文件]
        Worker[worker 容器<br/>任务消费 + LangGraph]
        DB[(db 容器<br/>PostgreSQL 16)]
    end
    DeepSeek[DeepSeek API]
    Browser -->|HTTP 127.0.0.1| API
    API -->|SQLAlchemy / psycopg| DB
    Worker -->|SKIP LOCKED / 阶段产物| DB
    Worker -->|LLM 调用| DeepSeek
```

### 3.1 服务划分

| 服务 | 职责 | 不负责 |
|---|---|---|
| `api` | 认证、分析任务 API、审计查询、评测摘要、静态前端 | 不执行长任务 |
| `worker` | 抢占任务、运行 LangGraph、写阶段产物 | 不暴露公网 API |
| `db` | 业务数据、平台状态、审计、评测 | 不直接对外 |
| `seed`（一次性） | 建表、迁移、合成数据、预置用户 | 不参与运行时 |

### 3.2 开发与生产形态

**开发：**

- `docker compose up db` 启动 Postgres；
- `uvicorn app.main:app --reload` 启动 API；
- `python -m app.worker` 启动 worker；
- `npm run dev` 启动 Vite，代理 `/api` 到 FastAPI。

**本地生产形态：**

- `api` 容器内执行 `alembic upgrade head`；
- `api` 用 FastAPI `StaticFiles` 托管 `frontend/dist`；
- React 与 API 同源，避免 CORS；
- `worker` 与 API 使用同一镜像、不同启动命令；
- Postgres 数据卷持久化。

> 不在 MVP 引入 Nginx。后续需要独立静态站点、TLS 和缓存时，再把前端拆到 Nginx。

---

## 4. 逻辑架构

### 4.1 分层

```text
Interface Layer
  FastAPI routers / Pydantic schemas / React SPA

Application Layer
  Auth / Run service / Queue worker / Orchestrator / Eval service

Domain Layer
  Reconciliation rules / QuerySpec / SQL compiler / Policy / Verifier / Claims

Infrastructure Layer
  PostgreSQL / reader connection / DeepSeek adapter / JSON logging / Docker
```

### 4.2 模块职责

| 模块 | 层 | 职责 |
|---|---|---|
| `api` | Interface | 路由、认证依赖、请求校验、错误映射 |
| `services/auth` | Application | 登录、JWT、密码哈希、角色/租户解析 |
| `services/runs` | Application | 创建任务、幂等、状态查询、澄清续跑 |
| `workers/analysis_worker` | Application | 抢占任务、心跳、恢复、调用图 |
| `graph` | Application | LangGraph 节点、条件边、状态路由 |
| `domain/catalog` | Domain | 指标、表、列、规则版本、PII 标记 |
| `domain/queryspec` | Domain | QuerySpec schema 与编译入口 |
| `domain/compiler` | Domain | 参数化 SQL 生成 |
| `domain/policy` | Domain | AST Guard、成本、超时、权限策略 |
| `domain/executor` | Domain | 只读事务、RLS 上下文、结果哈希 |
| `domain/analyst` | Domain | 差异桥、bucket 排序、claims |
| `domain/verifier` | Domain | 独立复算、容差、失败原因 |
| `services/llm` | Infrastructure | DeepSeek 适配、JSON 校验、重试、token 计量 |
| `repositories` | Infrastructure | SQLAlchemy / psycopg 数据访问 |
| `eval` | Application | 标准题、对抗集、指标计算 |

### 4.3 两个 LLM 节点 + 六个确定性组件

| 组件 | 类型 | 输出 |
|---|---|---|
| PlanSpec Agent | LLM（一次调用） | `AnalysisPlan` + `QuerySpec[]` |
| Catalog Resolver | 确定性 | `ResolvedPlan` |
| SQL Compiler | 确定性 | `CompiledQuery[]` |
| Policy Guard | 确定性 | `PolicyDecision` |
| Executor | 确定性 | `QueryEvidence[]` |
| Analyst | 确定性 | `Claim[]` + `DifferenceBridge` |
| Verifier | 确定性、独立上下文 | `VerificationReport` |
| Report Writer | LLM | `Report` |

> 2026-11-27（OPT-25）起 Planner 与 QuerySpec Agent 合并为 **PlanSpec Agent**：一次 LLM 调用同时产出计划与查询规格，减少一次往返。QuerySpec 的 schema 校验、key/维度归一化仍是确定性逻辑（`PlanSpecAgent.validate_specs`）。
> 面试时重点解释：只有“计划+查询规格、报告表达”需要生成式能力；执行和验证必须是确定性的。

---

## 5. 核心流程

### 5.1 端到端时序

```mermaid
sequenceDiagram
    participant U as 用户
    participant API as FastAPI
    participant DB as PostgreSQL
    participant W as Worker
    participant G as LangGraph
    participant L as DeepSeek
    participant R as Reader

    U->>API: POST /api/v1/analyses
    API->>DB: 幂等检查 + 写入 analysis_runs(QUEUED)
    API-->>U: 202 {run_id, status_url}

    W->>DB: SELECT ... FOR UPDATE SKIP LOCKED
    W->>DB: 更新 RUNNING + heartbeat
    W->>G: invoke(state)

    G->>L: PlanSpec Agent: 问题 -> AnalysisPlan + QuerySpec[]
    L-->>G: plan + specs (JSON)
    G->>DB: 保存 plan / specs + run_event

    G->>DB: Catalog Resolver 读取指标/规则
    G->>G: 校验/归一化 QuerySpec（不调用 LLM）

    G->>G: SQL Compiler 生成参数化 SQL
    G->>G: Policy Guard 检查 AST/成本/PII/租户
    G->>R: 执行控制总额/差异桥/下钻
    R-->>G: QueryEvidence[]
    G->>DB: 保存 evidence + result_hash

    G->>G: Analyst 生成差异桥与 claims
    G->>R: Verifier 独立复算
    R-->>G: 控制总额 + bucket 校验
    G->>G: 生成 VerificationReport

    G->>L: Report Writer: 已验证 claims -> 报告
    L-->>G: Report(markdown + claims)
    G->>DB: 保存报告/claims/COMPLETED

    U->>API: GET /api/v1/analyses/{id}
    API->>DB: 读运行、claims、报告
    API-->>U: 200 完整结果
```

### 5.2 状态机

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING: worker claim
    RUNNING --> PLANNING
    PLANNING --> GROUNDING
    GROUNDING --> QUERY_PLANNING
    QUERY_PLANNING --> COMPILING
    COMPILING --> GOVERNING
    GOVERNING --> EXECUTING: allowed
    GOVERNING --> BLOCKED: denied
    EXECUTING --> ANALYZING
    ANALYZING --> VERIFYING
    VERIFYING --> REPORTING: passed
    VERIFYING --> VERIFICATION_FAILED: failed
    REPORTING --> COMPLETED
    PLANNING --> NEEDS_CLARIFICATION: missing info
    RUNNING --> QUEUED: stale heartbeat
    RUNNING --> FAILED: max retries
    PLANNING --> FAILED: unrecoverable
```

### 5.3 阶段级恢复

MVP **不启用 LangGraph checkpointer**。恢复依赖 Postgres 中的业务检查点：

1. 每个阶段完成后，在同一事务中写产物、更新 `last_completed_stage`、追加 `run_events`；
2. Worker 崩溃后，另一个 worker 扫描 `status = RUNNING AND heartbeat_at < now() - 60s`；
3. 将任务重新置为 `QUEUED`，保留 `last_completed_stage`，`attempt += 1`；
4. 重建 `AnalysisState`，LangGraph 入口 `resume_router` 跳到下一个阶段；
5. 每个节点幂等：若 `(run_id, stage)` 产物存在，直接复用。

这保证的是**阶段级恢复**，不是节点内任意位置恢复。节点内部的 LLM 调用如果失败，按该阶段重跑一次；结果落库后不再重复调用。

### 5.4 澄清与续跑

MVP 不使用 `interrupt()`：

- PlanSpec Agent 发现缺少期间、币种或口径时，返回 `NEEDS_CLARIFICATION`；
- API 返回澄清问题和部分计划；
- 用户回答后，前端调用 `POST /analyses`，带上 `parent_run_id` 和 `clarification`；
- 创建新 run，继承必要的上下文，但从 `PLANNING` 重新开始。

这样每次 run 的状态简单、可审计，不需要挂起内存图。

### 5.5 并发与幂等

- `idempotency_keys` 唯一约束 `(tenant_id, key)`；
- 相同 key + 相同请求 hash 返回同一 run；
- 相同 key + 不同请求 hash 返回 `409 IDEMPOTENCY_CONFLICT`；
- `query_evidence` 唯一约束 `(run_id, query_key)`；
- `run_events` 唯一约束 `(run_id, seq)`。

---

## 6. 数据架构

### 6.1 Schema 划分

| Schema | 内容 | 访问角色 |
|---|---|---|
| `analytics` | 订单、支付、退款、结算、财务台账、维度、规则 | `reader_role` 只读；`app_role` 可读元数据 |
| `platform` | 用户、运行、事件、证据、claims、报告、审计、评测 | `app_role` 读写；`reader_role` 无权限 |

### 6.2 核心 ER

```mermaid
erDiagram
    TENANTS ||--o{ ORDERS : owns
    TENANTS ||--o{ CUSTOMERS : owns
    TENANTS ||--o{ ANALYSIS_RUNS : owns
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--o{ PAYMENTS : paid_by
    PAYMENTS ||--o{ REFUNDS : refunded_by
    PAYMENTS ||--o{ SETTLEMENTS : settled_by
    ORDERS ||--o{ FINANCE_LEDGER : recognized_as
    ANALYSIS_RUNS ||--o{ RUN_EVENTS : emits
    ANALYSIS_RUNS ||--o{ QUERY_EVIDENCE : contains
    ANALYSIS_RUNS ||--o{ CLAIMS : produces
    ANALYSIS_RUNS ||--o| REPORTS : produces
    RECONCILIATION_RULES ||--o{ CLAIMS : governs
```

### 6.3 核心表

#### `analytics.orders`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | bigserial | 主键 |
| `tenant_id` | text | 租户 |
| `order_no` | text | 订单号 |
| `customer_id` | bigint | 客户 |
| `region_id` | text | 区域 |
| `channel_id` | text | 渠道 |
| `order_ts` | timestamptz | 下单时间，UTC |
| `currency` | char(3) | CNY |
| `gross_amount_cents` | bigint | 订单全额，整数分 |
| `status` | text | paid / cancelled / refunded |
| `created_at` | timestamptz | 入库时间 |

#### `analytics.payments`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | bigserial | 主键 |
| `tenant_id` | text | 租户 |
| `order_id` | bigint | 订单 |
| `payment_no` | text | 支付流水号 |
| `paid_ts` | timestamptz | 支付时间 |
| `amount_cents` | bigint | 支付金额 |
| `method` | text | card / wallet / bank |
| `status` | text | succeeded / failed / refunded |

#### `analytics.refunds`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | bigserial | 主键 |
| `tenant_id` | text | 租户 |
| `payment_id` | bigint | 支付 |
| `refund_no` | text | 退款号 |
| `refund_ts` | timestamptz | 退款时间 |
| `amount_cents` | bigint | 退款金额 |
| `reason` | text | 原因 |
| `status` | text | succeeded / pending |

#### `analytics.settlements`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | bigserial | 主键 |
| `tenant_id` | text | 租户 |
| `payment_id` | bigint | 支付 |
| `batch_id` | text | 结算批次 |
| `settled_ts` | timestamptz | 结算时间 |
| `gross_cents` | bigint | 结算全额 |
| `fee_cents` | bigint | 手续费 |
| `net_cents` | bigint | 净额 |

#### `analytics.finance_ledger`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | bigserial | 主键 |
| `tenant_id` | text | 租户 |
| `order_id` | bigint | 订单 |
| `entry_type` | text | revenue / refund / fee / adjustment |
| `recognized_period` | char(7) | 2026-10 |
| `recognized_ts` | timestamptz | 入账时间 |
| `amount_cents` | bigint | 有符号金额 |
| `rule_version` | text | v1.3 |
| `source_batch_id` | text | 结算批次，可空 |

#### `analytics.reconciliation_rules`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | text | 规则 ID |
| `version` | text | 规则版本 |
| `bucket` | text | timing / refund / duplicate / fee / rounding |
| `priority` | int | 顺序桥优先级 |
| `definition` | text | 口径说明 |
| `sign_rule` | text | 符号规则 |
| `owner` | text | 责任方 |
| `active` | boolean | 是否启用 |

#### `platform` 核心表

| 表 | 关键字段 | 用途 |
|---|---|---|
| `users` | id, tenant_id, email, password_hash, role, active | 预置用户 |
| `analysis_runs` | id, tenant_id, user_id, question, status, current_stage, last_completed_stage, plan_json, attempt, version, heartbeat_at, error_code, parent_run_id, created_at, updated_at | 运行状态 |
| `run_events` | run_id, seq, stage, event_type, payload_json, created_at | 阶段事件 |
| `query_evidence` | id, run_id, query_key, purpose, sql_text, params_json, sql_hash, result_json, result_hash, snapshot_id, cost_estimate, latency_ms, row_count | 查询证据 |
| `claims` | id, run_id, claim_key, text, value_cents, unit, bucket, query_id, evidence_hash, verified | 报告结论 |
| `reports` | id, run_id, markdown, structured_json, created_at | 报告 |
| `audit_events` | id, tenant_id, actor_id, action, resource, decision, detail_json, created_at | 审计 |
| `idempotency_keys` | tenant_id, key, request_hash, run_id, created_at | 幂等 |
| `eval_runs` | id, suite, status, metrics_json, started_at, finished_at | 评测 |

### 6.4 金额与时间

- 金额全部用 `bigint` 分；禁止 `float` / `double`；
- 所有时间戳存 UTC；
- `recognized_period` 用 `YYYY-MM`；
- 业务 cutoff 为 `2026-10-31T23:59:59+08:00`；
- SQL 中时区转换显式写 `AT TIME ZONE 'Asia/Shanghai'`，不在应用层猜测；
- 展示层统一格式化为 `¥8,420,000.00`。

### 6.5 索引与约束

- `orders (tenant_id, order_ts)`；
- `payments (tenant_id, paid_ts)`；
- `refunds (tenant_id, refund_ts)`；
- `settlements (tenant_id, batch_id)`；
- `finance_ledger (tenant_id, recognized_period)`；
- 唯一：`settlements (tenant_id, batch_id, payment_id)`；`orders (tenant_id, order_no)`；
- 队列部分索引：`analysis_runs (status, available_at) WHERE status IN ('QUEUED','RUNNING')`；
- `run_events (run_id, seq)` 唯一；
- `query_evidence (run_id, query_key)` 唯一；
- `claims (run_id, claim_key)` 唯一。

### 6.6 数据快照与证据

一次运行开始时创建 `snapshot_id`：

```text
snapshot_id = sha256(data_version | as_of | rule_version | tenant_id)
```

- 所有分析查询在同一个 `REPEATABLE READ READ ONLY` 事务中执行；
- 事务开始时设置 `statement_timeout` 和 `app.tenant_id`；
- 每条 evidence 保存 SQL、参数、结果、`result_hash`、`snapshot_id`；
- `result_hash = sha256(canonical_json(rows))`；
- `evidence_hash = sha256(snapshot_id | sql_hash | result_hash)`；
- 报告中的 claim 引用 `query_id + evidence_hash`。

### 6.7 数据生命周期

- 种子数据通过 `seed` 一次性生成；
- 运行数据保留在本地卷；
- MVP 不做自动归档；
- 评测结果保留最近 N 次；
- 真实数据接入不属于 MVP。

---

## 7. API 架构

### 7.1 约定

- Base path：`/api/v1`；`/healthz`、`/readyz` 为根路径健康检查；
- JSON only；
- 认证：`Authorization: Bearer <JWT>`；
- 所有错误返回统一结构：

```json
{
  "error": {
    "code": "QUERY_BLOCKED",
    "message": "Query rejected by policy",
    "request_id": "req_...",
    "details": {}
  }
}
```

- 时间使用 ISO 8601 UTC；
- 金额在 API 中同时返回 `cents` 和格式化值，避免前端精度问题；
- `X-Request-ID` 贯穿日志、审计和 run events。

### 7.2 认证

- `POST /auth/login`：email + password + 可选 `role`（analyst/admin）→
  `access_token` + `expires_in` + `user` + `tenant`；角色与账号不匹配时返回统一 401；
- `POST /auth/register`：公开自助注册；默认写入 `acme-retail`、角色 `analyst`，返回同登录 shape；
- JWT claims：`sub`、`tenant_id`、`role`、`scope`、`exp`、`iat`、`jti`、`ver`；
- 密码哈希：Argon2id（或 bcrypt）；
- Token TTL：30 分钟；
- MVP 将 token 存在内存，不写 localStorage；刷新页面需重新登录；
- 服务端撤销：`users.token_version`；logout 递增版本并令旧 token 失效；每个请求回查
  active/role/tenant/token_version（60 s 进程内缓存，logout 立即清本地缓存）；
- 生产演进：httpOnly + Secure + SameSite Cookie + CSRF token；
- 登录失败做常量时间比较和限流。

### 7.3 端点

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/auth/login` | public | 登录 |
| POST | `/auth/register` | public | 自助注册（默认 acme-retail / analyst） |
| POST | `/auth/logout` | auth | 递增 token_version、写审计并令旧 token 失效 |
| GET | `/me` | auth | 当前用户、租户、角色 |
| POST | `/analyses` | analyst/admin | 创建分析任务，支持 `Idempotency-Key`；带 `parent_run_id` + `clarification` 时续跑 |
| GET | `/analyses/{id}` | owner/tenant admin | 运行状态、KPI、bridge、claims、verification、report |
| GET | `/analyses/{id}/events` | owner/tenant admin | 阶段事件，轮询 |
| GET | `/analyses/{id}/report` | owner/tenant admin | 报告 Markdown / JSON |
| GET | `/analyses/{id}/evidence/{query_id}` | owner/tenant admin | 证据抽屉 |
| GET | `/catalog/metrics` | auth | 语义层指标列表 |
| GET | `/audit` | admin | 审计查询，分页/筛选；只能读 JWT 所属租户，不能跨租户分析或读审计 |
| GET | `/eval/summary` | admin | 评测摘要 |
| GET | `/ops/metrics` | admin / `platform:ops` | 运维指标：队列、run 状态、阶段延迟、LLM token/fallback、worker/reaper 心跳、审计链；租户范围 |
| GET | `/healthz` | public | 存活 |
| GET | `/readyz` | public | 依赖就绪 |

### 7.4 创建分析请求

```json
{
  "question": "2026 年 10 月，财务确认收入比订单系统少 372,000，差异在哪里？",
  "period": "2026-10",
  "locale": "zh-CN",
  "parent_run_id": null,
  "clarification": null
}
```

`period` 可选；缺省时由 PlanSpec Agent 从问题解析，不能解析则返回澄清。MVP 只支持 `2026-10`；其他期间返回澄清/超出范围，不静默查询。租户**只能**来自 JWT。

响应：

```json
{
  "run_id": "run_01J...",
  "status": "QUEUED",
  "links": {
    "self": "/api/v1/analyses/run_01J...",
    "events": "/api/v1/analyses/run_01J.../events"
  }
}
```

### 7.5 运行详情响应

```json
{
  "run": {
    "id": "run_01J...",
    "status": "COMPLETED",
    "current_stage": "COMPLETED",
    "question": "...",
    "period": "2026-10",
    "rule_version": "v1.3",
    "snapshot_id": "8f3a...",
    "created_at": "...",
    "completed_at": "..."
  },
  "kpis": {
    "gross_bookings_cents": 879200000,
    "recognized_revenue_cents": 842000000,
    "difference_cents": -37200000,
    "residual_cents": 0
  },
  "bridge": [
    {"bucket": "timing", "amount_cents": -18000000, "count": 25, "owner": "财务运营"},
    {"bucket": "duplicate", "amount_cents": -6100000, "count": 20, "owner": "数据工程"},
    {"bucket": "refund", "amount_cents": -9200000, "count": 120, "owner": "支付运营"},
    {"bucket": "fee", "amount_cents": -3400000, "count": 4325, "owner": "财务运营"},
    {"bucket": "rounding", "amount_cents": -500000, "count": 204, "owner": "财务运营"}
  ],
  "claims": [
    {"key": "C1", "text": "时间性差异是最大差异，占 48.4%", "value_cents": -18000000,
     "query_id": "Q2", "evidence_hash": "..."}
  ],
  "verification": {
    "status": "PASSED",
    "checks": [
      {"name": "control_totals", "status": "PASSED"},
      {"name": "bucket_sum", "status": "PASSED"},
      {"name": "residual", "status": "PASSED"}
    ]
  },
  "report": {
    "markdown": "...",
    "url": "/api/v1/analyses/run_01J.../report"
  }
}
```

### 7.6 错误码

| 错误码 | HTTP | 场景 |
|---|---|---|
| `AUTH_REQUIRED` | 401 | 未登录/过期 |
| `FORBIDDEN` | 403 | 角色不足 |
| `TENANT_MISMATCH` | 403 | 跨租户访问 |
| `VALIDATION_ERROR` | 422 | 请求 schema 错误 |
| `IDEMPOTENCY_CONFLICT` | 409 | 同 key 不同请求 |
| `RUN_NOT_FOUND` | 404 | run 不存在或无权查看 |
| `QUERY_BLOCKED` | 200（run 内） | Guard 拒绝，run 进入 BLOCKED |
| `COST_BUDGET_EXCEEDED` | 200（run 内） | 查询预算不足 |
| `QUERY_TIMEOUT` | 200（run 内） | 查询超时 |
| `LLM_UNAVAILABLE` | 200（run 内） | 重试后仍失败 |
| `VERIFICATION_FAILED` | 200（run 内） | 复算不通过 |
| `RATE_LIMITED` | 429 | 登录/创建过频 |

> 运行中的失败通常不是 HTTP 错误，而是 run 的终态；这样前端可以展示完整失败现场和审计记录。

---

## 8. Agent 编排架构

### 8.1 LangGraph 边界

- LangGraph 用 `StateGraph` 实现节点和条件边；
- 图本身无状态，每次从 Postgres 重建 state；
- **MVP 不启用 checkpointer**；
- 后续需要 `interrupt()` / 人工审批 / 节点级恢复时，再启用 `langgraph-checkpoint-postgres`，`thread_id = run_id`；
- 即使启用，Postgres 仍是业务状态和审计的唯一来源。

### 8.2 状态对象

```text
AnalysisState
  run_id: str
  tenant_id: str
  user_id: str
  question: str
  period: str | None
  locale: str
  status: RunStatus
  current_stage: str
  last_completed_stage: str | None
  plan_id: str | None
  resolved_plan_id: str | None
  query_spec_ids: list[str]
  evidence_ids: list[str]
  claim_ids: list[str]
  verification_id: str | None
  report_id: str | None
  attempts: int
  error_code: str | None
  error_message: str | None
```

原则：

- state 只存 ID 和小型结构化结果；
- 原始 SQL 结果、PII、完整报告不入 state；
- state 可序列化、可重建；
- 所有节点返回 partial state + `RunEvent`。

### 8.3 节点契约

| 节点 | 输入 | 输出 | 失败处理 |
|---|---|---|---|
| `plan` | question, period, locale | `AnalysisPlan` + `QuerySpec[]` | 缺信息 → 澄清；LLM 失败 → 确定性 fallback（plan + specs） |
| `ground` | plan | `ResolvedPlan` | 指标/规则不存在 → 澄清或拒绝 |
| `query_plan` | plan 产出的 specs | 归一化 `QuerySpec[]` | schema 校验失败 → 确定性 fallback specs（不调用 LLM） |
| `compile` | QuerySpec[] | `CompiledQuery[]` | 编译失败 → 失败终态 |
| `govern` | CompiledQuery[] | `PolicyDecision` | 拒绝 → BLOCKED |
| `execute` | allowed queries | `QueryEvidence[]` | 超时/成本 → 失败终态 |
| `analyze` | evidence | claims + bridge | 数据不足 → VERIFICATION_FAILED |
| `verify` | claims + evidence + definitions | `VerificationReport` | 失败 → VERIFICATION_FAILED |
| `report` | verified claims | report | 数字越界 → 重试一次 / 回退确定性模板 |

### 8.4 LLM Provider 适配

- 统一接口：`generate_structured(prompt, schema, model, timeout)`；
- DeepSeek 使用 OpenAI-compatible `/chat/completions`；
- 默认模型：`deepseek-chat`（可配置）；
- 温度 0 或接近 0；
- JSON 输出 + Pydantic 校验；
- 单节点超时 20–30 秒；
- 失败重试 1 次，仍失败则终态；
- 记录 token、延迟、模型名、prompt 版本；
- 测试使用 `MockLLMProvider`，不依赖真实 API。

### 8.5 Prompt 注入防护

- 用户问题视为不可信输入；
- LLM 只能输出结构化 schema，不执行工具调用；
- 系统提示明确“不得改变指标、规则、租户、权限”；
- 不把原始 PII 放进 prompt；
- 输出经 schema 校验和 policy guard；
- 任何 LLM 产出的 SQL 文本均不执行（因为 QuerySpec 不是 SQL）。

---

## 9. SQL 治理架构

### 9.1 从 QuerySpec 到 SQL

```mermaid
flowchart LR
    A[QuerySpec] --> B[SQL Compiler]
    B --> C[参数化 SQL]
    C --> D[Policy Guard]
    D -->|allow| E[Reader Executor]
    D -->|deny| F[BLOCKED]
    E --> G[QueryEvidence]
```

- QuerySpec 由 LLM 生成，但字段受 schema 约束；
- Compiler 使用固定模板和参数绑定；
- 表名/列名只能来自语义层 allowlist；
- 禁止字符串拼接 SQL；
- `tenant_id` 由可信执行上下文注入 Compiler，不从 QuerySpec 或 LLM 读取；
- 每个查询有 `query_key`，用于幂等和 claim 引用。

### 9.2 QuerySpec 示例

```json
{
  "query_key": "bridge",
  "intent": "difference_bridge",
  "period": "2026-10",
  "group_by": ["bucket"],
  "filters": {"currency": "CNY"},
  "order_by": [{"field": "amount_cents", "direction": "asc"}],
  "limit": 100
}
```

注意：`tenant_id` 不在 QuerySpec 中；真实 tenant 由执行器从 JWT 注入，LLM 不能指定。

### 9.3 Policy Guard 检查项

| 类别 | 检查 |
|---|---|
| 语句 | 单条 `SELECT`；拒绝多语句、DDL、DML、`COPY`、`CALL`、`SET` |
| 表 | 仅 `analytics.*` allowlist |
| 列 | 仅语义层 allowlist；禁止 `SELECT *` |
| 函数 | 仅 `SUM`、`COUNT`、`COALESCE`、`ROUND`、`DATE_TRUNC` 等 |
| PII | 拒绝 `customer_name/email/phone`；reader 无列权限 |
| 租户 | Compiler 从可信上下文注入 tenant 参数；Guard 校验；RLS 兜底 |
| 时间 | fact 表必须有期间过滤 |
| 结果 | 必须有 limit 或聚合 |
| 成本 | 估算成本 ≤ 单查询预算 |
| 资源 | 语句超时 5s；单次 run 最多 10 个查询 |

### 9.4 成本与超时

- 编译器生成 SQL 后，先执行 `EXPLAIN (FORMAT JSON)`（可选）；
- 结合 AST 启发式（表行数、过滤、聚合、limit）估算 cost units；
- 超过预算直接拒绝，不进入执行；
- 执行时 `SET LOCAL statement_timeout = '5000ms'`；
- 应用层再有总预算和最大查询数；
- 记录估算成本、实际耗时、返回行数。

### 9.5 租户与权限

- API 从 JWT 取 `tenant_id`，不信任请求体；
- 分析查询通过 `reader_role` 连接；
- 每个事务执行：

```sql
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL app.tenant_id = :tenant_id;
SET LOCAL statement_timeout = '5000ms';
```

- RLS 策略：

```sql
USING (tenant_id = current_setting('app.tenant_id', true))
```

- `reader_role` 不拥有表、不带 `BYPASSRLS`；
- `app_role` 负责平台表，不参与分析查询；
- `admin_role` 只用于迁移和运维。

### 9.6 PII

- `dim_customer` 的 `name/email/phone` 不授予 `reader_role`；
- 提供 `dim_customer_masked` 视图给必要场景；
- Guard 拒绝 PII 列；
- Report Writer 的 prompt 不包含原始 PII；
- 输出扫描：`app/domain/pii.py` 用正则扫邮箱/手机号/身份证，报告或 claims 命中即
  `VERIFICATION_FAILED`（拒绝而不是脱敏），错误信息只写类型、不写原值（OPT-08）；
- 审计日志不记录原始 PII。

### 9.7 审计

每次查询尝试写 `audit_events`：

```text
actor_id, tenant_id, run_id, action, decision,
sql_hash, query_key, cost_estimate, latency_ms,
result_hash, error_code, request_id
```

`audit_events` 对 `app_role` 只允许 `INSERT`，不允许 `UPDATE/DELETE`。

哈希链（OPT-09 已实现）：

- 每行写 `prev_hash`（上一行 `entry_hash`，首行为 64 个 0）与 `entry_hash`
  = `sha256(prev_hash + "\n" + canonical_json(字段))`，字段含 `created_at`；
- 写入在事务内取 `pg_advisory_xact_lock(hashtext('platform.audit_events'))`，
  串行化并发追加，避免同一前驱分叉；
- `python -m app.scripts.verify_audit_chain` 按 id 重算，返回首个断链行；
- Guard 的 DENY 决策单独写 `action=query.denied`、`decision=DENY` 审计；
- 限制：整表被替换（含锚点）无法发现；尾部截断也检测不到，生产可用外部锚定（未做）。

---

## 10. 验证与血缘架构

### 10.1 结论对象

```text
Claim
  claim_key
  text
  value_cents
  unit
  bucket
  query_id
  evidence_hash
  verified
```

### 10.2 Verifier 独立性

Verifier 不接收 Analyst 的叙述或中间 DataFrame，只接收：

- claims；
- evidence 引用；
- 指标定义；
- 规则版本；
- 允许误差。

Verifier 使用**独立的验证 SQL**，不复用 Analyst 的编译 SQL：

1. 独立计算订单系统控制总额；
2. 独立计算财务确认收入；
3. 独立计算 5 个 bucket；
4. 检查 `bucket sum + residual = total difference`；
5. 抽取异常样本，确认属于对应 bucket；
6. 校验 claim 的 `evidence_hash` 存在且匹配；
7. 校验报告中的数字都在 claim 白名单。

### 10.3 容差

| 对象 | 容差 |
|---|---|
| 金额 | ±0.01 元 |
| bucket 合计 | ±0.01 元 |
| 残差 | 0.00 |
| 百分比 | ±0.1 个百分点 |
| 行数 | 精确匹配 |

### 10.4 数字白名单

Report Writer 输出后，后端提取所有数字 token，规范化后检查：

- 必须命中已验证 claim 的值；
- 允许的派生值（百分比、占比）必须由 claim 重算；
- 出现未知数字 → 拒绝报告，进入 `VERIFICATION_FAILED`；
- 这样即使 LLM 产生幻觉数字，也不会进入最终报告。

### 10.5 失败演示

保留一个测试开关：在 Analyst 输出中注入一条错误金额，Verifier 必须拒绝报告。这个演示比正常流程更能说明系统可信度。

---

## 11. 前端架构

### 11.1 路由

| 路由 | 页面 | 说明 |
|---|---|---|
| `/login` | 登录 | 预置账号，JWT |
| `/analysis` | 分析工作台 | 问题输入、运行时间线、KPI、差异桥、报告 |
| `/governance` | 治理中心 | 策略、对抗回放、审计、PII 演示 |
| `/evaluation` | 评测面板 | 20+12 指标、失败案例 |

> 三个业务页面；登录页不计入 3 页范围。

### 11.2 组件

- `AppShell`：顶部导航、租户、用户、登出；
- `QuestionComposer`：示例问题、提交；
- `RunTimeline`：阶段、耗时、状态；
- `KpiStrip`：控制总额、差额、残差；
- `BridgeTable`：5 类 bucket、累计、占比；
- `CompositionPanel`：bucket 排序、责任方；
- `EvidenceDrawer`：SQL、参数、快照、结果哈希；
- `VerificationBadge`：通过/失败/阻断；
- `ReportPanel`：Markdown 报告、引用；
- `PolicyTable`：策略与拦截原因；
- `AttackReplay`：12 个对抗用例；
- `EvalCards`：指标与失败样本。

### 11.3 数据流

- `TanStack Query` 管理 API 缓存；
- 运行中每 1 秒轮询 `/events`，终态停止；
- 401 → 清理内存 token，跳转登录；
- 403 → 显示租户/角色错误；
- `BLOCKED` / `VERIFICATION_FAILED` → 展示失败原因和审计入口；
- 不做本地伪造数据；所有展示来自 API。

### 11.4 视觉 Tokens（C 极简 SaaS）

| Token | 值 |
|---|---|
| 背景 | `#F5F7FB` |
| 卡片 | `#FFFFFF` |
| 主文字 | `#0F172A` |
| 次文字 | `#64748B` |
| 主色 | `#2563EB` |
| 负数 | `#DC2626` |
| 通过/残差 | `#059669` |
| 圆角 | 12px |
| 字体 | Inter / Segoe UI / Microsoft YaHei |
| 数字 | `font-variant-numeric: tabular-nums` |

约束：

- 红色只用于负数/错误；
- 绿色只用于已通过/残差为零；
- 不使用颜色作为唯一信息载体；
- 表格必须有语义化表头；
- 键盘焦点可见。

### 11.5 认证与安全

- JWT 存在内存；不写 localStorage；
- 请求头 `Authorization: Bearer`；
- API 同源，避免 CORS；
- 开发环境 Vite 代理 `/api`；
- CSP 已强制（`script-src 'self'`、`frame-ancestors 'none'`；`style-src` 仅放开 inline
  宽度样式）；`nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`；
- 请求体上限 1 MB（含 chunked）→ 413；本地 compose 的 5432 只绑 `127.0.0.1`；
- 前端不接触 DeepSeek Key。

---

## 12. 可观测性

### 12.1 运行事件

`run_events` 是主要观测数据：

```text
run_id, seq, stage, event_type, status,
duration_ms, payload_json, created_at
```

payload 只存摘要，不存原始 PII。

### 12.2 日志

- JSON 结构化日志；
- 字段：`request_id`、`run_id`、`tenant_id`、`actor_id`、`stage`、`latency_ms`、`error_code`；
- 禁止记录密码、JWT、原始 PII、完整 SQL 结果；
- SQL 只记录 hash 和 query_key。

### 12.3 指标

- 查询数、查询耗时、超时数；
- 每 run token 数、估算成本；
- 阶段耗时；
- 拦截数、失败数；
- claim 验证通过率；
- 评测通过率。

MVP 不做 Prometheus/Grafana；通过 `/eval/summary`、`/ops/metrics` 和 `run_events` 展示。

### 12.4 健康检查

- `/healthz`：进程存活；
- `/readyz`：DB 可连接、迁移已执行；
- API/worker/reaper 的 Docker healthcheck：API 用 `/healthz`，worker 用
  `python -m app.workers.healthcheck`，reaper 用 `python -m app.workers.reaper_healthcheck`；
- 每个 worker 写 `worker_last_poll:<worker_id>`，健康检查接受任意一个新鲜 marker
  （兼容旧 `worker_last_poll` 一个版本）；长阶段由 run 心跳兜底；
- reaper 每轮写 `reaper_last_poll`；超过 90s 未刷新则 unhealthy，Compose 重启；
- 水平扩展用 `docker compose up --scale worker=2`，不引入 Swarm `deploy.replicas`。

---

## 13. 安全与威胁模型

### 13.1 资产

- 租户订单/支付/财务数据；
- 合成 PII；
- 审计日志；
- LLM API Key；
- JWT 签名密钥；
- 评测与规则数据。

### 13.2 信任边界

```text
浏览器（不可信）
  → FastAPI（可信边界）
    → Postgres（可信，但按角色隔离）
    → Worker（可信）
      → DeepSeek（外部，不可信）
```

### 13.3 威胁与控制

| 威胁 | 控制 |
|---|---|
| 手写 SQL 注入 | QuerySpec + 参数化编译 + AST allowlist |
| LLM 生成危险 SQL | LLM 不生成 SQL；只生成 QuerySpec |
| 跨租户读取 | JWT tenant + API 校验 + RLS + reader 角色 |
| PII 泄露 | 列权限 + Guard + prompt 脱敏 + 输出扫描 |
| 点击劫持 | `X-Frame-Options: DENY` + CSP `frame-ancestors 'none'` |
| 超大请求体 / 内存耗尽 | 1 MB 请求体上限，超限 413；chunked 同样按累计字节拒绝 |
| 本地数据库端口暴露 | compose 只绑 `127.0.0.1:5432`（生产仍需网络隔离） |
| Prompt injection | 结构化输出 + 不执行模型工具 + 系统规则 |
| JWT 被盗 | 30 分钟 TTL + 内存存储 + CSP + token_version 撤销（其他进程最多 60 s 收敛）；生产换 httpOnly |
| 重放/重复提交 | `Idempotency-Key` + 请求 hash |
| 查询 DoS | 限流 + 单查询超时 + 单 run 查询数 + 成本预算 |
| 审计篡改 | append-only 授权；Should-have 加哈希链 |
| 密钥泄露 | 服务端 env；不写前端；不进日志 |
| 依赖漏洞 | 固定版本 + CI 扫描（可选） |

### 13.4 残余风险

- 本地 HTTP，无 TLS；
- 无完整 SSO/MFA；
- 无 WAF/速率网关；
- 无正式渗透测试；
- 无审计哈希链；
- LLM 供应商可能记录请求。

这些在 README 和架构文档中明确标注，不宣称“企业级安全”。

---

## 14. 部署与运维

### 14.1 Docker Compose

| 服务 | 镜像/构建 | 端口 | 说明 |
|---|---|---|---|
| `db` | `postgres:16` | 5432（仅本地） | 数据卷、healthcheck |
| `api` | 多阶段构建 | 8000 | FastAPI + React 静态文件 |
| `worker` | 同一镜像 | 无 | `python -m app.worker` |
| `seed` | 同一镜像 | 无 | 一次性迁移/种子 |

### 14.2 环境变量

| 变量 | 说明 |
|---|---|
| `DATABASE_URL` | app_role 连接 |
| `READER_DATABASE_URL` | reader_role 连接 |
| `JWT_SECRET` | JWT 签名；非 `development/local/test` 必须覆盖为 ≥32 字符，否则启动失败 |
| `DEEPSEEK_API_KEY` | 服务端 Key |
| `DEEPSEEK_BASE_URL` | OpenAI-compatible endpoint |
| `DEEPSEEK_MODEL` | 默认 `deepseek-chat` |
| `APP_ENV` | development / local |
| `LOG_LEVEL` | INFO / DEBUG |
| `QUERY_TIMEOUT_MS` | 默认 5000 |
| `MAX_QUERIES_PER_RUN` | 默认 10 |
| `MAX_COST_UNITS` | 默认预算 |

### 14.3 启动顺序

1. `db` healthy；
2. `api` 执行 `alembic upgrade head`；
3. `seed` 生成合成数据（幂等）；
4. `api` 启动；
5. `worker` 启动；
6. 浏览器打开 `http://127.0.0.1:8000`。

### 14.4 CI

- GitHub Actions；
- Postgres service container；
- `ruff` + `pytest`；
- 前端 `npm ci && npm run build`；
- 评测 smoke：3 道标准题 + 12 个对抗用例；
- 不在 CI 调用真实 DeepSeek（用 mock provider）。

### 14.5 备份与恢复

- 本地演示不做自动备份；
- 文档给出 `pg_dump` / `pg_restore` 命令；
- 不把数据卷提交到 Git。

---

## 15. 测试与评测架构

### 15.1 测试金字塔

| 层 | 内容 |
|---|---|
| Unit | Compiler、Guard、成本估算、对账规则、Verifier、数字白名单 |
| Integration | API、Postgres、RLS、队列、阶段恢复、幂等 |
| Security | 12 个对抗用例、合法查询误杀 |
| Eval | 20 道标准题、oracle 对比 |
| Frontend | 关键组件测试 + 手工验收；Playwright 为 Should-have |

### 15.2 测试原则

- 使用真实 Postgres，不用 SQLite 替代 RLS；
- 测试数据固定种子；
- 每个测试独立 schema/事务；
- 不 mock 数据库安全边界；
- LLM 用 mock provider，评测可重复；
- 攻击用例必须断言“被拦截”，而不是“报错即可”。

### 15.3 Oracle

- 独立 SQL 脚本，不调用 Agent 代码；
- 生成 `golden.json`；
- 运行时不读取；
- 每次数据生成后重新生成；
- CI 校验 golden 与种子数据一致。

### 15.4 评测执行

- 逐题创建 run；
- 等待终态；
- 提取 claims 与 oracle 对比；
- 记录成功/失败、耗时、成本；
- 生成 `eval/report.md` 和 JSON；
- 失败案例保留输入和错误码。

---

## 16. 架构决策记录（ADR）

### ADR-001：用 QuerySpec，而不是让 LLM 写 SQL

**决策：** LLM 只输出结构化 QuerySpec，SQL 由确定性编译器生成。

**理由：** 参数化、可审计、可治理、可评测；避免 SQL 注入和不可控查询。

**代价：** 查询类型受限于模板；复杂临时分析需要扩展 QuerySpec。

### ADR-002：2 个 LLM 节点 + 6 个确定性组件

**决策：** PlanSpec Agent（规划 + 查询规格）与 Report Writer 用 LLM；其余确定性。

**理由：** 只有计划+规格、表达需要生成式能力；执行与验证必须可复现。合并后每次 run 只需 2 次 LLM 调用（2026-11-27 OPT-25 前为 3 次）。

**代价：** 不如“全自主 Agent”看起来炫，但更容易解释和评测；合并后单次调用输出更大，schema 校验与 fallback 必须更严格。

### ADR-003：LangGraph 执行图 + 不启用 checkpointer

**决策：** MVP 用 `StateGraph`，Postgres 做阶段级恢复。

**理由：** 避免双状态同步；崩溃恢复、重试、澄清足够。

**代价：** 不支持节点内中断恢复；后续需要人工审批时再启用 checkpointer。

### ADR-004：Postgres 作为队列

**决策：** 用 `SELECT ... FOR UPDATE SKIP LOCKED`，不引入 Redis。

**理由：** 少一个基础设施；任务与业务状态同库，审计简单。

**代价：** 高吞吐场景不如专用队列；MVP 足够。

### ADR-005：RLS + reader_role，而不是只在应用层过滤

**决策：** 分析查询使用只读角色 + RLS；应用层 Guard 只做第一层。

**理由：** 即使 Guard 漏检，数据库仍然阻止跨租户。

**代价：** 连接上下文管理更复杂；必须用 `SET LOCAL` 和事务。

### ADR-006：金额用整数分

**决策：** 所有金额用 `bigint` 分存储。

**理由：** 避免浮点误差；对账必须精确到分。

**代价：** 展示层需要转换；SQL 聚合需要注意单位。

### ADR-007：React 三页，极简 SaaS 视觉

**决策：** 仅分析工作台、治理中心、评测面板；C 风格。

**理由：** 产品感与作品集展示；不把时间耗在复杂前端。

**代价：** 页面少，复杂交互延后。

### ADR-008：DeepSeek + Provider 适配层

**决策：** 默认 DeepSeek `deepseek-chat`，通过 OpenAI-compatible 适配。

**理由：** 已有 Key、中文好、成本低；保留替换能力。

**代价：** 结构化输出质量受模型影响；需要 schema 校验和重试。

### ADR-009：本地 Docker Compose，不做公网

**决策：** 只交付本地可运行版本。

**理由：** 避免云成本、TLS、域名、密钥和运维风险。

**代价：** 简历没有在线 Demo 链接；用截图和录屏补足。

### ADR-010：单月、单币种、5 类差异

**决策：** MVP 固定 2026-10、CNY、5 类差异。

**理由：** 范围可控，评测可解释。

**代价：** 多期间/多币种留在 Should-have。

---

## 17. 演进路径

| 阶段 | 能力 | 影响 |
|---|---|---|
| MVP | 单月、5 类差异、阶段恢复、3 页 UI | 当前范围 |
| +1 | SSE、人工审批、第二个月份 | 增强演示与运营感 |
| +2 | LangGraph checkpointer / `interrupt()` | 节点级恢复与人工中断 |
| +3 | 多币种、汇率差异、多实体 | 扩大财务场景 |
| +4 | 真实数据源适配、只读副本 | 从合成数据走向真实系统 |
| +5 | Nginx/TLS、托管 Postgres、Prometheus | 生产化部署 |
| +6 | 审计哈希链、WORM 存储 | 更强合规性 |

演进时保持不变的核心接口：

- `QuerySpec`；
- `PolicyGuard`；
- `Verifier`；
- claim/evidence 数据模型；
- Postgres 作为业务状态源。

---

## 18. 与计划书的可追溯性

| 计划书 Must 项 | 架构章节 |
|---|---|
| 单月、5 类差异、人民币 | 6、10 |
| 两租户、两角色、JWT | 7、13 |
| FastAPI + Postgres | 3、7 |
| LangGraph + 阶段恢复 | 8、5.3 |
| AST + 只读 + RLS + 超时 | 9 |
| 独立 Verifier | 10 |
| React 三页 | 11 |
| 20 + 12 评测 | 15 |
| Docker Compose | 14 |
| 文档与作品集 | 开发文档 / 作品集手册 |

---

## 19. 风险与待确认

### 19.1 架构风险

- **会计口径**：5 类差异的符号和优先级需要在开发文档中写成可执行规则；如果规则不清，bucket 会重叠。
- **LLM 输出**：DeepSeek 对 JSON schema 的遵循度需要实测；失败时走确定性 fallback。
- **阶段恢复**：节点幂等必须严格实现，否则重跑会产生重复 evidence。
- **RLS 连接池**：必须使用事务级 `SET LOCAL`，禁止 session 级 `SET`。
- **前端时间**：三页仍可能超时；优先完成分析工作台，再做治理/评测。
- **安全表述**：不宣称“绝对安全”或“企业级合规”。

### 19.2 待确认

以下不是阻塞项，开发文档中会给出默认值：

1. 项目名是否最终使用 Tally；
2. DeepSeek 具体模型名（默认 `deepseek-chat`）；
3. 重复结算 bucket 的符号规则（默认按“重复扣减”为负，规则版本可覆盖）；
4. 是否在 MVP 加入 SSE（默认不加，轮询优先）。

---

## 20. 评审清单

- [ ] 三层边界是否清楚：API / Worker / DB。
- [ ] LangGraph 是否只做编排，不拥有业务状态。
- [ ] 阶段级恢复是否能覆盖崩溃、重试、澄清。
- [ ] QuerySpec 是否真的不包含可执行 SQL。
- [ ] Guard 和 RLS 是否互为补充，而不是重复。
- [ ] Verifier 是否独立于 Analyst 上下文。
- [ ] 金额、时区、cutoff 是否统一。
- [ ] 5 类 bucket 是否互斥、可加和、可复算。
- [ ] 前端三页是否覆盖正常、阻断、验证失败三种状态。
- [ ] 是否明确不做公网、不做完整会计系统。

---

## 21. 下一步

本架构设计书确认后，进入《开发文档》，内容包括：

- 仓库目录结构；
- 数据库 DDL 与迁移顺序；
- API schema 与错误映射；
- LangGraph 节点与状态实现细节；
- SQL Compiler / Guard / Verifier 的模块接口；
- 前端路由、组件与 API client；
- 测试清单与逐周任务；
- 环境变量、Docker Compose 和启动命令。
