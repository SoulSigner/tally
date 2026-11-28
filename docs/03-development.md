# Tally 开发文档

> 副标题：收入对账与指标口径治理 Agent  
> 版本：v0.1  
> 状态：已实现（P1–P6，2026-11-26）  
> 日期：2026-11-25  
> 对应计划书：[Tally 项目计划书 v0.1](./01-plan.md)  
> 对应架构：[Tally 架构设计书 v0.1](./02-architecture.md)  
> 文档粒度：实现级 + 逐周任务清单  
> 范围：本地 Docker Compose MVP，不做公网部署

---

## 0. 文档目标

本文档用于指导实际编码，回答：

- 仓库怎么放、环境怎么起；
- 数据库怎么建、角色和 RLS 怎么配；
- FastAPI、Worker、LangGraph 怎么组织；
- QuerySpec、Compiler、Guard、Executor、Verifier 的接口是什么；
- React 三页怎么拆、怎么调 API；
- 合成数据和 oracle 怎么生成；
- 测试、评测、CI、Docker 怎么落地；
- 6 周里每周做什么、做到什么程度算完成。

本文档不包含完整源码。所有代码块都是接口、DDL、schema 或伪代码，不直接构成可运行实现。

---

## 1. 开发前置条件

### 1.1 环境

| 组件 | 版本/要求 |
|---|---|
| Python | 3.13（若依赖不兼容，退回 3.12） |
| Node.js | 20.x |
| npm | 10.x |
| PostgreSQL | 16（Docker） |
| Docker Desktop | 已启动，`docker info` 可用 |
| DeepSeek API | 可用 Key；OpenAI-compatible |
| 浏览器 | Chrome / Edge 最近版本 |
| OS | Windows 优先，脚本保持跨平台 |

### 1.2 前置检查

```powershell
python --version
node --version
npm --version
docker info --format '{{.ServerVersion}}'
```

如果 Docker daemon 未启动，先启动 Docker Desktop；否则 RLS 集成测试无法真实执行，不能用 SQLite 替代。

### 1.3 关键依赖

**后端：**

- `fastapi`
- `uvicorn[standard]`
- `pydantic` / `pydantic-settings`
- `sqlalchemy` 2.x
- `psycopg[binary]` 3.x
- `sqlglot`
- `alembic`
- `pyjwt`
- `pwdlib[argon2]`
- `langgraph`
- `openai`
- `httpx`

**开发/测试：**

- `pytest`
- `pytest-cov`
- `ruff`
- `mypy`（可选）

**前端：**

- `react`
- `react-dom`
- `react-router-dom`
- `@tanstack/react-query`
- `lucide-react`
- `react-markdown`
- `remark-gfm`
- `vite`
- `typescript`

不引入：

- Redis / Celery；
- Tailwind / 大型组件库（MVP 用 CSS variables + CSS Modules）；
- LangChain AgentExecutor / CrewAI；
- 任何前端图表库（差异桥用表格和 CSS bar）。

---

## 2. 仓库结构

```text
tally/
├─ README.md
├─ docker-compose.yml
├─ Dockerfile
├─ .env.example
├─ .gitignore
├─ pyproject.toml
├─ alembic.ini
├─ alembic/
│  ├─ env.py
│  └─ versions/
├─ docker/
│  └─ postgres/
│     └─ init/
│        └─ 01-roles.sql
├─ backend/
│  ├─ app/
│  │  ├─ __init__.py
│  │  ├─ main.py
│  │  ├─ config.py
│  │  ├─ api/
│  │  │  ├─ deps.py
│  │  │  ├─ errors.py
│  │  │  └─ routes/
│  │  │     ├─ auth.py
│  │  │     ├─ analyses.py
│  │  │     ├─ audit.py
│  │  │     ├─ catalog.py
│  │  │     ├─ eval.py
│  │  │     └─ health.py
│  │  ├─ core/
│  │  │  ├─ security.py
│  │  │  ├─ logging.py
│  │  │  └─ time.py
│  │  ├─ db/
│  │  │  ├─ session.py
│  │  │  ├─ reader.py
│  │  │  └─ rls.py
│  │  ├─ models/
│  │  │  ├─ platform.py
│  │  │  └─ analytics.py
│  │  ├─ domain/
│  │  │  ├─ catalog.py
│  │  │  ├─ rules.py
│  │  │  ├─ queryspec.py
│  │  │  ├─ plan.py
│  │  │  ├─ plan_spec_agent.py
│  │  │  ├─ compiler.py
│  │  │  ├─ policy.py
│  │  │  ├─ cost.py
│  │  │  ├─ executor.py
│  │  │  ├─ analyst.py
│  │  │  ├─ verifier.py
│  │  │  ├─ claims.py
│  │  │  └─ report.py
│  │  ├─ graph/
│  │  │  ├─ state.py
│  │  │  ├─ nodes.py
│  │  │  ├─ router.py
│  │  │  └─ build.py
│  │  ├─ llm/
│  │  │  ├─ base.py
│  │  │  ├─ deepseek.py
│  │  │  ├─ mock.py
│  │  │  └─ prompts/
│  │  │     ├─ plan_spec.md
│  │  │     └─ report.md
│  │  ├─ services/
│  │  │  ├─ auth.py
│  │  │  ├─ runs.py
│  │  │  ├─ evidence.py
│  │  │  └─ eval_service.py
│  │  ├─ workers/
│  │  │  ├─ analysis_worker.py
│  │  │  └─ reaper.py
│  │  └─ scripts/
│  │     ├─ seed.py
│  │     ├─ build_golden.py
│  │     └─ run_eval.py
│  └─ tests/
│     ├─ conftest.py
│     ├─ unit/
│     ├─ integration/
│     └─ security/
├─ frontend/
│  ├─ package.json
│  ├─ package-lock.json
│  ├─ vite.config.ts
│  ├─ tsconfig.json
│  ├─ index.html
│  └─ src/
│     ├─ main.tsx
│     ├─ App.tsx
│     ├─ routes.tsx
│     ├─ api/
│     │  ├─ client.ts
│     │  └─ types.ts
│     ├─ auth/
│     │  └─ AuthProvider.tsx
│     ├─ components/
│     │  ├─ AppShell.tsx
│     │  ├─ RunTimeline.tsx
│     │  ├─ KpiStrip.tsx
│     │  ├─ BridgeTable.tsx
│     │  ├─ CompositionPanel.tsx
│     │  ├─ EvidenceDrawer.tsx
│     │  ├─ VerificationBadge.tsx
│     │  ├─ ReportPanel.tsx
│     │  └─ StateView.tsx
│     ├─ pages/
│     │  ├─ LoginPage.tsx
│     │  ├─ AnalysisPage.tsx
│     │  ├─ GovernancePage.tsx
│     │  └─ EvaluationPage.tsx
│     ├─ styles/
│     │  ├─ tokens.css
│     │  └─ global.css
│     └─ hooks/
│        └─ useRunPolling.ts
├─ eval/
│  ├─ golden.json
│  ├─ attacks.yaml
│  └─ report.md
├─ design/
│  └─ style-refs/
├─ docs/
│  ├─ 01-plan.md
│  ├─ 02-architecture.md
│  ├─ 03-development.md
│  └─ 04-portfolio.md
└─ scripts/
   ├─ dev.ps1
   └─ demo.ps1
```

说明：

- 后端包名 `app`，通过 `PYTHONPATH=backend` 或安装为 editable package；
- Alembic 放根目录，避免在容器和本地路径不一致；
- `eval/` 同时保存标准答案、攻击用例和报告；
- `docs/` 是作品集文档，不参与运行时；
- 不把 `.env`、数据卷、生成的数据文件提交到 Git。

---

## 3. 本地启动

### 3.1 首次安装

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -e ".[dev]"

cd frontend
npm ci
cd ..
```

### 3.2 启动数据库

```powershell
docker compose up -d db
```

### 3.3 迁移与种子

```powershell
$env:PYTHONPATH="backend"
alembic upgrade head
python -m app.scripts.seed --reset
python -m app.scripts.build_golden
python -m app.scripts.seed_demo_failures   # 可选：3 条只读失败分支演示 run
```

### 3.4 启动 API 与 Worker

```powershell
# 终端 1
$env:PYTHONPATH="backend"
uvicorn app.main:app --reload --port 8000

# 终端 2
$env:PYTHONPATH="backend"
python -m app.workers.analysis_worker
```

### 3.5 启动前端

```powershell
cd frontend
npm run dev
```

打开 `http://127.0.0.1:5173`。开发环境 Vite 代理 `/api` 到 `http://127.0.0.1:8000`。

### 3.6 一键演示

```powershell
docker compose up -d db
docker compose --profile seed run --rm seed
docker compose up --build
```

打开 `http://127.0.0.1:8000`。API 容器启动时执行迁移；`seed` 通过 profile 显式运行，避免每次 `up` 都重置数据。演示账号写在 `.env` 和 README 中，不提交真实密码。

---

## 4. 配置

### 4.1 `.env.example`

```ini
APP_ENV=development
LOG_LEVEL=INFO

POSTGRES_ADMIN_PASSWORD=dev_admin_password

DATABASE_URL=postgresql+psycopg://tally_app:dev_app_password@localhost:5432/tally
READER_DATABASE_URL=postgresql+psycopg://tally_reader:dev_reader_password@localhost:5432/tally
ADMIN_DATABASE_URL=postgresql+psycopg://tally_admin:dev_admin_password@localhost:5432/tally

JWT_SECRET=change-me-in-local-env
JWT_TTL_MINUTES=30

DEEPSEEK_API_KEY=sk-...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
LLM_TIMEOUT_SECONDS=30
LLM_MAX_RETRIES=1

QUERY_TIMEOUT_MS=5000
MAX_QUERIES_PER_RUN=10
MAX_COST_UNITS=100
MAX_ROWS=1000

# Worker 队列：轮询间隔、领取重试上限、心跳间隔与过期阈值
WORKER_POLL_SECONDS=1
MAX_ATTEMPTS=3
HEARTBEAT_INTERVAL_SECONDS=15
STALE_HEARTBEAT_SECONDS=60

VITE_API_BASE=/api/v1
```

### 4.2 配置类

`app/config.py` 使用 `pydantic-settings`：

```python
class Settings(BaseSettings):
    app_env: str = "development"
    database_url: PostgresDsn
    reader_database_url: PostgresDsn
    admin_database_url: PostgresDsn
    jwt_secret: SecretStr
    jwt_ttl_minutes: int = 30
    deepseek_api_key: SecretStr
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    query_timeout_ms: int = 5000
    max_queries_per_run: int = 10
    max_rows: int = 1000
    max_attempts: int = 3
    worker_poll_seconds: float = 1.0
    heartbeat_interval_seconds: float = 15.0     # 必须 < stale_heartbeat_seconds
    stale_heartbeat_seconds: int = 60
```

约束：

- `SecretStr` 不进入日志；
- 生产/本地使用不同 JWT secret；
- `READER_DATABASE_URL` 不能使用 `tally_admin`；
- `HEARTBEAT_INTERVAL_SECONDS` 必须小于 `STALE_HEARTBEAT_SECONDS`（模型级校验，否则启动即失败）；
- 前端只拿到 `VITE_API_BASE`，不拿任何服务端 secret。

---

## 5. 数据库实现

### 5.1 Schema 与角色

```sql
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS platform;
```

角色（在 `docker/postgres/init/01-roles.sql` 中创建；本地 MVP 使用 dev-only 固定密码，生产由 secret manager 注入）：

| 角色 | 权限 |
|---|---|
| `tally_admin` | 建表/迁移/种子；拥有 schema 和表 |
| `tally_app` | `platform` 读写；`audit_events` 只插不改 |
| `tally_reader` | `analytics` 只读；RLS；无 PII 列权限 |

关键约束：

```sql
ALTER ROLE tally_reader NOBYPASSRLS;
ALTER ROLE tally_app NOBYPASSRLS;
REVOKE ALL ON SCHEMA platform FROM tally_reader;
GRANT USAGE ON SCHEMA analytics TO tally_reader;
GRANT USAGE ON SCHEMA platform TO tally_app;
```

`tally_reader` 不应拥有任何 `analytics` 表；表 owner 是 `tally_admin`。否则 RLS 可能被 owner 绕过。

> 本地 MVP 的 `01-roles.sql` 使用与 `.env.example` 一致的 dev-only 固定密码；仅用于本机演示，不得用于生产。生产环境应由 secret manager 或外部初始化流程创建角色。

### 5.2 分析域 DDL

```sql
-- 维度
CREATE TABLE analytics.dim_tenant (
    tenant_id   text PRIMARY KEY,
    name        text NOT NULL
);

CREATE TABLE analytics.dim_region (
    tenant_id   text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    region_id   text NOT NULL,
    region_name text NOT NULL,
    PRIMARY KEY (tenant_id, region_id)
);

CREATE TABLE analytics.dim_channel (
    tenant_id    text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    channel_id   text NOT NULL,
    channel_name text NOT NULL,
    channel_type text NOT NULL,
    PRIMARY KEY (tenant_id, channel_id)
);

CREATE TABLE analytics.dim_category (
    tenant_id     text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    category_id   text NOT NULL,
    category_name text NOT NULL,
    department    text NOT NULL,
    PRIMARY KEY (tenant_id, category_id)
);

CREATE TABLE analytics.dim_product (
    tenant_id    text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    product_id   text NOT NULL,
    sku          text NOT NULL,
    product_name text NOT NULL,
    category_id  text NOT NULL,
    unit_cost_cents bigint NOT NULL,
    PRIMARY KEY (tenant_id, product_id)
);

CREATE TABLE analytics.dim_customer (
    tenant_id     text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    customer_id   bigserial,
    customer_name text NOT NULL,      -- PII
    email         text NOT NULL,      -- PII
    phone         text NOT NULL,      -- PII
    region_id     text NOT NULL,
    segment       text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, customer_id)
);

CREATE TABLE analytics.dim_calendar (
    calendar_date date PRIMARY KEY,
    period        char(7) NOT NULL,
    is_business_day boolean NOT NULL
);

-- 事实
CREATE TABLE analytics.orders (
    id                bigserial PRIMARY KEY,
    tenant_id         text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    order_no          text NOT NULL,
    customer_id       bigint NOT NULL,
    region_id         text NOT NULL,
    channel_id        text NOT NULL,
    product_id        text NOT NULL,
    order_ts          timestamptz NOT NULL,
    currency          char(3) NOT NULL DEFAULT 'CNY',
    gross_amount_cents bigint NOT NULL CHECK (gross_amount_cents >= 0),
    status            text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, order_no)
);

CREATE TABLE analytics.payments (
    id             bigserial PRIMARY KEY,
    tenant_id      text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    order_id       bigint NOT NULL REFERENCES analytics.orders(id),
    payment_no     text NOT NULL,
    paid_ts        timestamptz NOT NULL,
    amount_cents   bigint NOT NULL CHECK (amount_cents >= 0),
    method         text NOT NULL,
    status         text NOT NULL,
    UNIQUE (tenant_id, payment_no)
);

CREATE TABLE analytics.refunds (
    id           bigserial PRIMARY KEY,
    tenant_id    text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    payment_id   bigint NOT NULL REFERENCES analytics.payments(id),
    refund_no    text NOT NULL,
    refund_ts    timestamptz NOT NULL,
    amount_cents bigint NOT NULL CHECK (amount_cents >= 0),
    reason       text NOT NULL,
    status       text NOT NULL,
    UNIQUE (tenant_id, refund_no)
);

CREATE TABLE analytics.settlements (
    id          bigserial PRIMARY KEY,
    tenant_id   text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    payment_id  bigint NOT NULL REFERENCES analytics.payments(id),
    batch_id    text NOT NULL,
    settled_ts  timestamptz NOT NULL,
    gross_cents bigint NOT NULL,
    fee_cents   bigint NOT NULL,
    net_cents   bigint NOT NULL,
    UNIQUE (tenant_id, batch_id, payment_id)
);

CREATE TABLE analytics.finance_ledger (
    id                bigserial PRIMARY KEY,
    tenant_id         text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
    order_id          bigint NOT NULL REFERENCES analytics.orders(id),
    entry_type        text NOT NULL,
    recognized_period char(7) NOT NULL,
    recognized_ts     timestamptz NOT NULL,
    amount_cents      bigint NOT NULL,
    rule_version      text NOT NULL,
    source_batch_id   text,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE analytics.reconciliation_rules (
    id         text NOT NULL,
    version    text NOT NULL,
    bucket     text NOT NULL,
    priority   int NOT NULL,
    definition text NOT NULL,
    sign_rule  text NOT NULL,
    owner      text NOT NULL,
    active     boolean NOT NULL DEFAULT true,
    PRIMARY KEY (id, version)
);
```

索引：

```sql
CREATE INDEX idx_orders_tenant_ts ON analytics.orders (tenant_id, order_ts);
CREATE INDEX idx_payments_tenant_paid ON analytics.payments (tenant_id, paid_ts);
CREATE INDEX idx_refunds_tenant_ts ON analytics.refunds (tenant_id, refund_ts);
CREATE INDEX idx_settlements_tenant_batch ON analytics.settlements (tenant_id, batch_id);
CREATE INDEX idx_ledger_tenant_period ON analytics.finance_ledger (tenant_id, recognized_period);
```

> 真实项目中还要考虑订单多行、商品明细表、汇率表；MVP 为单商品订单，保持可解释和对账可控。开发文档中的 `orders.product_id` 是简化；如果后续扩展为多行订单，应改为 `order_items`，并同步更新 oracle 和 bridge。

### 5.3 平台域 DDL

```sql
CREATE TABLE platform.users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     text NOT NULL,
    email         text NOT NULL,
    password_hash text NOT NULL,
    role          text NOT NULL CHECK (role IN ('analyst', 'admin')),
    active        boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (email)
);

CREATE TABLE platform.analysis_runs (
    id                  text PRIMARY KEY,
    tenant_id           text NOT NULL,
    user_id             uuid NOT NULL REFERENCES platform.users(id),
    question            text NOT NULL,
    period              char(7),
    locale              text NOT NULL DEFAULT 'zh-CN',
    status              text NOT NULL CHECK (status IN (
        'QUEUED','RUNNING','PLANNING','GROUNDING','QUERY_PLANNING',
        'COMPILING','GOVERNING','EXECUTING','ANALYZING','VERIFYING',
        'REPORTING','COMPLETED','NEEDS_CLARIFICATION','BLOCKED','FAILED',
        'VERIFICATION_FAILED'
    )),
    current_stage       text,
    last_completed_stage text,
    plan_json           jsonb,
    snapshot_id         text,
    data_version        text,
    rule_version        text,
    attempt             int NOT NULL DEFAULT 0,
    version             int NOT NULL DEFAULT 0,
    available_at        timestamptz NOT NULL DEFAULT now(),
    locked_by           text,
    heartbeat_at        timestamptz,
    error_code          text,
    error_message       text,
    parent_run_id       text REFERENCES platform.analysis_runs(id),
    is_demo             boolean NOT NULL DEFAULT false,   -- 0007：只读演示 run
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_runs_queue
ON platform.analysis_runs (status, available_at)
WHERE status IN ('QUEUED', 'RUNNING');

CREATE TABLE platform.run_events (
    id          bigserial PRIMARY KEY,
    run_id      text NOT NULL REFERENCES platform.analysis_runs(id),
    seq         int NOT NULL,
    stage       text NOT NULL,
    event_type  text NOT NULL,
    status      text NOT NULL,
    duration_ms int,
    payload_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, seq)
);

CREATE TABLE platform.query_evidence (
    id            bigserial PRIMARY KEY,
    run_id        text NOT NULL REFERENCES platform.analysis_runs(id),
    query_key     text NOT NULL,
    purpose       text NOT NULL,
    sql_text      text NOT NULL,
    params_json   jsonb NOT NULL,
    sql_hash      text NOT NULL,
    result_json   jsonb NOT NULL,
    result_hash   text NOT NULL,
    snapshot_id   text NOT NULL,
    cost_estimate numeric(12,2),
    latency_ms    int,
    row_count     int,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, query_key)
);

CREATE TABLE platform.claims (
    id            bigserial PRIMARY KEY,
    run_id        text NOT NULL REFERENCES platform.analysis_runs(id),
    claim_key     text NOT NULL,
    text          text NOT NULL,
    value_cents   bigint,
    unit          text,
    bucket        text,
    query_id      text,
    evidence_hash text,
    verified      boolean NOT NULL DEFAULT false,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, claim_key)
);

CREATE TABLE platform.reports (
    id              bigserial PRIMARY KEY,
    run_id          text NOT NULL UNIQUE REFERENCES platform.analysis_runs(id),
    markdown        text NOT NULL,
    structured_json jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE platform.audit_events (
    id          bigserial PRIMARY KEY,
    tenant_id   text NOT NULL,
    actor_id    uuid,
    run_id      text,
    action      text NOT NULL,
    resource    text,
    decision    text NOT NULL,
    detail_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    prev_hash   text NOT NULL,          -- 0008：上一行 entry_hash（首行 64 个 0）
    entry_hash  text NOT NULL           -- 0008：sha256(prev_hash + canonical 字段)
);

CREATE TABLE platform.idempotency_keys (
    tenant_id    text NOT NULL,
    key          text NOT NULL,
    request_hash text NOT NULL,
    run_id       text NOT NULL REFERENCES platform.analysis_runs(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, key)
);

CREATE TABLE platform.eval_runs (
    id           bigserial PRIMARY KEY,
    suite        text NOT NULL,
    status       text NOT NULL,
    metrics_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz
);

CREATE TABLE platform.app_meta (
    key        text PRIMARY KEY,
    value      text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
```

### 5.4 授权

```sql
GRANT USAGE ON SCHEMA analytics TO tally_reader;
GRANT SELECT ON
  analytics.dim_tenant,
  analytics.dim_region,
  analytics.dim_channel,
  analytics.dim_category,
  analytics.dim_product,
  analytics.dim_calendar,
  analytics.orders,
  analytics.payments,
  analytics.refunds,
  analytics.settlements,
  analytics.finance_ledger,
  analytics.reconciliation_rules
TO tally_reader;

-- 不授予 PII 列
GRANT SELECT (tenant_id, customer_id, region_id, segment, created_at)
ON analytics.dim_customer TO tally_reader;

GRANT USAGE ON SCHEMA platform TO tally_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA platform TO tally_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA platform TO tally_app;
GRANT SELECT ON analytics.reconciliation_rules TO tally_app;

-- 审计只插不改
REVOKE UPDATE, DELETE ON platform.audit_events FROM tally_app;
GRANT INSERT, SELECT ON platform.audit_events TO tally_app;

-- 0006 / 0009：派生表允许删除（保留策略）；审计仍不可删
GRANT DELETE ON platform.claims TO tally_app;
GRANT DELETE ON platform.reports, platform.query_evidence, platform.run_events,
  platform.idempotency_keys, platform.analysis_runs TO tally_app;

REVOKE ALL ON SCHEMA platform FROM tally_reader;
```

### 5.5 RLS

对每张带 `tenant_id` 的 `analytics` 表启用 RLS：

```sql
ALTER TABLE analytics.orders ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_orders ON analytics.orders
FOR SELECT
USING (tenant_id = current_setting('app.tenant_id', true));
```

需要重复的表：

- `orders`
- `payments`
- `refunds`
- `settlements`
- `finance_ledger`
- `dim_customer`
- `dim_region`
- `dim_channel`
- `dim_category`
- `dim_product`
- `dim_tenant`

`reconciliation_rules` 是全局规则，不做租户 RLS。

执行器在事务内：

```sql
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL app.tenant_id = :tenant_id;
SET LOCAL statement_timeout = '5000ms';
```

连接池必须使用事务级 `SET LOCAL`，禁止 session 级 `SET`。每次查询结束 rollback/commit，确保上下文不泄漏到下一个请求。

### 5.6 迁移顺序

| 迁移 | 内容 |
|---|---|
| `0001_schemas` | 创建 schema、扩展（如需） |
| `0002_analytics` | 维度、事实、规则表 |
| `0003_platform` | 用户、运行、事件、证据、claims、报告、审计、幂等、评测 |
| `0004_grants_rls` | grant、RLS policy、append-only 审计 |
| `0005_indexes` | 队列和查询索引 |

角色在 Docker init 中创建，不放在 Alembic 迁移里，避免需要 superuser 的部署步骤。`tally_admin` 已由 Postgres 容器的 `POSTGRES_USER` 创建，init 脚本只需创建 `tally_app` 和 `tally_reader`，并设置/确认密码。

Alembic 使用 `ADMIN_DATABASE_URL`（表 owner）执行迁移；运行时 API 使用 `DATABASE_URL`（`tally_app`），分析查询使用 `READER_DATABASE_URL`（`tally_reader`）。不要让 Alembic 用 app/reader 连接。

### 5.7 种子与 oracle

`python -m app.scripts.seed --reset` 执行：
1. 清空 `analytics` 和 `platform` 业务表（保留 schema）；
2. 写入两个租户；
3. 生成 12 个月订单、支付、退款、结算、财务台账；
4. 注入 5 类差异；
5. 写入 `reconciliation_rules` v1.3；
6. 写入 `platform.app_meta.data_version`；
7. 写入预置用户（密码哈希）。

`python -m app.scripts.build_golden`：

- 用 `ADMIN_DATABASE_URL` 直接查询；
- 计算控制总额、5 个 bucket、count、残差；
- 输出 `eval/golden.json`；
- 不导入任何 `app.domain` 代码，避免标准答案被 Agent 逻辑污染。

---

## 6. 后端模块

### 6.1 FastAPI 入口

`app/main.py`：

- 创建 `FastAPI(title="Tally", version="0.1.0")`；
- 注册中间件：request id、CORS（仅 dev）、异常处理；
- 注册路由；
- 生产挂载 `frontend/dist`；
- `GET /healthz`、`GET /readyz`。

### 6.2 依赖注入

`app/api/deps.py`：

```python
def get_db() -> Generator[Session, None, None]: ...
def get_reader() -> Generator[Connection, None, None]: ...
def get_current_user(...) -> CurrentUser: ...
def require_role(*roles: str): ...
def get_tenant_id(user: CurrentUser) -> str: ...
def get_request_id(...) -> str: ...
```

`CurrentUser` 包含 `id`、`tenant_id`、`role`、`scopes`。

### 6.3 运行服务

`app/services/runs.py`：

```python
class RunService:
    def create_run(self, user: CurrentUser, req: CreateRunRequest, idempotency_key: str | None) -> Run: ...
    def get_run(self, user: CurrentUser, run_id: str) -> RunDetail: ...
    def list_events(self, user: CurrentUser, run_id: str, after_seq: int = 0) -> list[RunEvent]: ...
    def claim_next(self, worker_id: str) -> Run | None: ...
    def heartbeat(self, run_id: str, worker_id: str) -> bool: ...
    def mark_stage_complete(self, run_id: str, stage: Stage, artifact: dict) -> None: ...
    def fail(self, run_id: str, code: str, message: str, retryable: bool) -> None: ...
    def recover_stale(self, older_than_seconds: int = 60) -> int: ...
```

创建 run：

1. 校验 `Idempotency-Key`；
2. 若 key 已存在且 request hash 相同，返回已有 run；
3. 若 hash 不同，409；
4. 生成 `run_id`（`run_` + ULID/UUID）；
5. 插入 `analysis_runs`，状态 `QUEUED`；
6. 写 `run_events`；
7. 写 `idempotency_keys`；
8. 返回 `202`。

### 6.4 Worker

`app/workers/analysis_worker.py`：

```python
while not stop:
    run = run_service.claim_next(worker_id)
    if not run:
        sleep(1)
        continue
    try:
        execute_run(run, worker_id)
    except Exception as exc:
        run_service.fail(run.id, "WORKER_ERROR", str(exc), retryable=True)
```

`execute_run`：

1. 加载 artifacts，构造 `AnalysisState`；
2. `graph.invoke(state, config={"configurable": {"run_id": run.id}})`；
3. 节点内部写阶段产物和事件；
4. 成功更新 `COMPLETED`；失败按错误码进入终态或重试。

执行期间由 `app/workers/heartbeat.py` 的 `HeartbeatKeeper` 在 daemon 线程里每
`HEARTBEAT_INTERVAL_SECONDS` 调一次 `RunService.heartbeat()`，让长阶段（慢 LLM 调用、
大批量 execute）不会因心跳过期被 reaper 回收；run 结束（含异常）后 keeper 立即停止，
不会写残留 UPDATE。`heartbeat()` 的准入条件是“仍由该 worker 持有且 run 非终态”，
因此阶段状态 `PLANNING/EXECUTING/...` 下也能续期。

`app/workers/reaper.py`：

- 每 30 秒扫描心跳过期的**非终态**持锁 run（不只看 `RUNNING`）；
- 心跳超过 `STALE_HEARTBEAT_SECONDS`（默认 60）→ `QUEUED`，`attempt += 1`；
- 超过 `MAX_ATTEMPTS` → `FAILED`。

### 6.5 队列 SQL

```sql
WITH next AS (
    SELECT id
    FROM platform.analysis_runs
    WHERE status = 'QUEUED'
      AND available_at <= now()
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
UPDATE platform.analysis_runs r
SET status = 'RUNNING',
    locked_by = :worker_id,
    heartbeat_at = now(),
    attempt = attempt + 1,
    updated_at = now()
FROM next
WHERE r.id = next.id
RETURNING r.*;
```

### 6.6 错误类型

```python
class TallyError(Exception):
    code: str
    http_status: int
    retryable: bool = False
    public_message: str

class AuthError(TallyError): ...
class ForbiddenError(TallyError): ...
class IdempotencyConflict(TallyError): ...
class QueryBlocked(TallyError): ...
class CostBudgetExceeded(TallyError): ...
class QueryTimeout(TallyError): ...
class LLMUnavailable(TallyError): ...
class VerificationFailed(TallyError): ...
```

`api/errors.py` 统一映射为 JSON 错误结构，不暴露堆栈和 SQL。

---

## 7. 领域契约

使用 Pydantic v2；字段名英文，展示文案中文。

### 7.0 ExecutionContext

```python
class ExecutionContext(BaseModel):
    run_id: str
    tenant_id: str
    user_id: str
    period: str
    rule_version: str
    request_id: str
```

`tenant_id` 只能由服务端从 JWT 注入，不能来自 LLM、QuerySpec 或请求体。

### 7.1 AnalysisPlan

```python
class AnalysisPlan(BaseModel):
    task_type: Literal["reconciliation"]
    period: str
    currency: Literal["CNY"]
    objective: str
    required_metrics: list[str]
    required_dimensions: list[str]
    required_buckets: list[str]
    clarification_needed: bool = False
    clarification_question: str | None = None
```

### 7.2 ResolvedPlan

```python
class ResolvedPlan(BaseModel):
    plan: AnalysisPlan
    metric_ids: list[str]
    table_ids: list[str]
    rule_version: str
    rules: list[ReconciliationRule]
    restricted_columns: list[str]
```

### 7.3 QuerySpec

```python
class QuerySpec(BaseModel):
    query_key: str
    intent: Literal["control_totals", "difference_bridge", "drilldown", "samples"]
    period: str
    group_by: list[str] = []
    filters: dict[str, str | list[str]] = {}
    limit: int = 100
    expected_grain: str
```

注意：`tenant_id` 不在 QuerySpec 中；由执行上下文注入。

### 7.4 CompiledQuery

```python
class CompiledQuery(BaseModel):
    query_key: str
    sql: str
    params: dict[str, Any]
    purpose: str
    estimated_rows: int | None = None
    cost_units: float | None = None
```

### 7.5 PolicyDecision

```python
class PolicyDecision(BaseModel):
    allowed: bool
    reason_code: str | None = None
    reason: str | None = None
    checks: list[PolicyCheck]
```

### 7.6 QueryEvidence

```python
class QueryEvidence(BaseModel):
    query_key: str
    purpose: str
    sql: str
    params: dict[str, Any]
    sql_hash: str
    result: list[dict[str, Any]]
    result_hash: str
    snapshot_id: str
    cost_estimate: float | None
    latency_ms: int
    row_count: int
```

### 7.7 Claim

```python
class Claim(BaseModel):
    claim_key: str
    text: str
    value_cents: int | None = None
    unit: str | None = None
    bucket: str | None = None
    query_id: str
    evidence_hash: str
    verified: bool = False
```

### 7.8 VerificationReport

```python
class VerificationCheck(BaseModel):
    name: str
    status: Literal["PASSED", "FAILED"]
    expected: str | None = None
    actual: str | None = None
    detail: str | None = None

class VerificationReport(BaseModel):
    status: Literal["PASSED", "FAILED"]
    checks: list[VerificationCheck]
    residual_cents: int
```

### 7.9 Report

```python
class Report(BaseModel):
    markdown: str
    structured: dict[str, Any]
    claim_refs: list[str]
    numeric_tokens: list[str]
```

---

## 8. SQL 管线

### 8.1 Compiler

`app/domain/compiler.py`：

```python
class SqlCompiler:
    def compile(self, spec: QuerySpec, ctx: ExecutionContext) -> CompiledQuery: ...
```

约束：

- 每个 `intent` 对应一个固定 SQL 模板；
- 表名/列名从 `SemanticCatalog` 获取，不允许 LLM 提供；
- `tenant_id` 从 `ExecutionContext` 注入；
- 所有值走 params；
- `compile` 输出后立即交给 Guard；
- 不对 SQL 做字符串替换。

模板示例（`control_totals`）：

```sql
SELECT
  (
    SELECT SUM(o.gross_amount_cents)
    FROM analytics.orders o
    JOIN analytics.dim_calendar d
      ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
    WHERE o.tenant_id = %(tenant_id)s
      AND d.period = %(period)s
  ) AS gross_bookings_cents,
  (
    SELECT SUM(l.amount_cents)
    FROM analytics.finance_ledger l
    WHERE l.tenant_id = %(tenant_id)s
      AND l.recognized_period = %(period)s
  ) AS recognized_revenue_cents
```

> `orders` 没有 `period` 列；必须通过 `dim_calendar` 和显式 `Asia/Shanghai` 时区转换归属期间，避免隐式时区错误。这里展示“固定模板 + 参数”的形态，实际 Compiler 还要处理空结果、退款符号和 bucket 查询。

**占位符处理：** Compiler 生成 psycopg 命名参数 SQL；Guard 在解析前把参数占位符替换成“类型匹配的安全哑值”做 AST 检查，检查完再恢复原 SQL 执行。绝不能把“替换后的 SQL”拿去执行。这样既能让 sqlglot 正确解析，又不会让占位符伪装成函数或标识符。

### 8.2 Guard

`app/domain/policy.py`：

```python
class PolicyGuard:
    def evaluate(self, compiled: CompiledQuery, ctx: ExecutionContext) -> PolicyDecision: ...
```

检查顺序：

1. `sqlglot.parse` 只得到 1 条语句；
2. 根节点必须是 `exp.Select`；MVP 禁止 `UNION` 和递归 CTE；
3. 表必须在 allowlist；
4. 列必须在 allowlist；
5. 禁止 `*`；
6. 函数必须在 allowlist；
7. 禁止系统表、`pg_sleep`、`dblink`、`COPY`、`SET`、`CALL`；
8. fact 表必须有期间过滤；
9. 必须有 tenant 参数；
10. 结果必须有 `LIMIT` 或聚合；
11. 估算成本 ≤ 单查询预算；
12. 查询数 ≤ 单 run 上限。

禁止函数示例：

```text
pg_sleep, pg_read_file, lo_import, dblink, set_config,
current_setting, pg_terminate_backend, xp_cmdshell
```

### 8.3 成本估算

`app/domain/cost.py`：

```python
class CostEstimator:
    def estimate(self, compiled: CompiledQuery, ctx: ExecutionContext) -> CostEstimate: ...
```

策略：

- 先取表统计/行数；
- 解析 AST 的过滤、join、group by、limit；
- 计算 `cost_units`；
- 可选执行 `EXPLAIN (FORMAT JSON)` 获取 planner cost；
- 超过 `MAX_COST_UNITS` 拒绝；
- 估算失败时 fail closed（拒绝），不是放行。

### 8.4 Executor

`app/domain/executor.py`：

```python
class ReaderExecutor:
    def execute(self, compiled: CompiledQuery, ctx: ExecutionContext) -> QueryEvidence: ...
```

流程：

1. 从 `reader` 连接取连接；
2. `BEGIN REPEATABLE READ READ ONLY`；
3. `SET LOCAL app.tenant_id`；
4. `SET LOCAL statement_timeout`；
5. 执行参数化 SQL；
6. 最多取 `MAX_ROWS`；
7. 规范化结果为 JSON；
8. 计算 `result_hash`；
9. rollback/commit；
10. 返回 evidence，并写 `audit_events`。

### 8.5 结果哈希

```python
def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
```

- 金额用整数分；
- 时间统一 ISO 8601 UTC；
- 不允许 dict 顺序、浮点表示差异影响 hash；
- `result_hash = sha256(canonical_json(rows))`；
- `sql_hash = sha256(canonical_json({"sql": sql, "params": params}))`。

---

## 9. LangGraph 实现

### 9.1 状态

`app/graph/state.py`：

```python
class AnalysisState(TypedDict, total=False):
    run_id: str
    tenant_id: str
    user_id: str
    question: str
    period: str
    locale: str
    status: str
    last_completed_stage: str | None
    plan_id: str | None
    resolved_plan_id: str | None
    query_spec_ids: list[str]
    evidence_ids: list[str]
    claim_ids: list[str]
    verification_id: str | None
    report_id: str | None
    attempt: int
    error_code: str | None
    error_message: str | None
```

### 9.2 图

`app/graph/build.py`：

```python
builder = StateGraph(AnalysisState)
builder.add_node("resume_router", resume_router)
builder.add_node("plan", plan_node)
builder.add_node("ground", ground_node)
builder.add_node("query_plan", query_plan_node)
builder.add_node("compile", compile_node)
builder.add_node("govern", govern_node)
builder.add_node("execute", execute_node)
builder.add_node("analyze", analyze_node)
builder.add_node("verify", verify_node)
builder.add_node("report", report_node)
builder.add_node("clarify", clarify_node)
builder.add_node("blocked", blocked_node)
builder.add_node("failed", failed_node)

builder.set_entry_point("resume_router")
builder.add_conditional_edges("resume_router", route_from_resume, {...})
builder.add_edge("plan", "ground")
...
graph = builder.compile()
```

MVP 不传 checkpointer：

```python
graph.invoke(state, config={"configurable": {"run_id": run_id}})
```

### 9.3 Resume Router

```python
NEXT_STAGE = {
    None: "plan",
    "plan": "ground",
    "ground": "query_plan",
    "query_plan": "compile",
    "compile": "govern",
    "govern": "execute",
    "execute": "analyze",
    "analyze": "verify",
    "verify": "report",
    "report": END,
}
```

`resume_router` 读取 `last_completed_stage`，跳转到下一节点。节点自身还要检查产物是否已存在：

```python
if evidence_repo.exists(run_id, query_key):
    return {"evidence_ids": ...}
```

### 9.4 节点写事件

统一封装：

```python
def run_stage(state, stage, fn):
    started = monotonic()
    try:
        result = fn(state)
        run_store.mark_stage_complete(
            run_id=state["run_id"],
            stage=stage,
            duration_ms=...,
            payload=summarize(result),
        )
        return result
    except TallyError as exc:
        run_store.mark_stage_failed(...)
        return {"error_code": exc.code, "error_message": exc.public_message}
```

### 9.5 LLM 调用

`app/llm/base.py`：

```python
class LLMProvider(Protocol):
    def generate_json(self, *, system: str, user: str, schema: type[BaseModel], purpose: str) -> BaseModel: ...
    def generate_text(self, *, system: str, user: str, purpose: str) -> str: ...
```

`DeepSeekProvider`：

- 使用 `openai` SDK，`base_url=settings.deepseek_base_url`；
- `response_format={"type": "json_object"}`；
- 在 prompt 中附 JSON schema；
- Pydantic 校验；
- 失败时带校验错误重试 1 次；
- 记录 token/延迟到 `run_events`；
- 测试使用 `MockLLMProvider`。

### 9.6 澄清与失败

- PlanSpec Agent 输出 `clarification_needed=True` → `clarify_node` 写 `NEEDS_CLARIFICATION`；
- Guard 拒绝 → `blocked_node` 写 `BLOCKED` + reason；
- Verifier 失败 → `failed_node` 写 `VERIFICATION_FAILED`；
- 任何未捕获异常 → `FAILED`，保留 `error_code`。

---

## 10. API 实现

### 10.1 路由顺序

1. `/healthz`、`/readyz`
2. `/api/v1/auth/*`
3. `/api/v1/me`
4. `/api/v1/analyses/*`
5. `/api/v1/catalog/*`
6. `/api/v1/audit`
7. `/api/v1/eval/*`

### 10.2 认证

- 登录：查 `platform.users`，Argon2id 校验；
- JWT：HS256，`sub=user_id`，`tenant_id`，`role`，`scope`，`exp`，`jti`；
- 依赖：`get_current_user` 解析 Bearer；
- 过期/无效 → 401；
- 角色不足 → 403；
- `admin` token 额外带 `scope=["platform:audit", "platform:eval"]`；
- `/audit`、`/eval/summary` 要求对应 scope；
- 分析接口与审计查询都绑定 token 的 tenant；跨租户 run/审计一律 403 或不可见。

### 10.3 创建分析

`POST /api/v1/analyses`：

- 请求：`question`、`period?`、`locale?`、`parent_run_id?`、`clarification?`；
- 头：`Idempotency-Key` 可选但推荐；
- 校验 `period` 是 `2026-10`，否则返回澄清；
- 创建 run；
- 返回 `202` + `run_id` + links。

### 10.4 查询运行与历史

`GET /api/v1/analyses?limit=20&before_created_at=...&before_id=...`：

- 返回当前 tenant 最近的 run 摘要（`id/status/period/question/created_at/error_code/...`），
  按 `created_at DESC, id DESC` 排序；
- 只按 JWT 的 tenant 过滤，跨租户即使知道 run id 也不可见；
- `limit` 范围 1–100（默认 20）；游标是复合键 `(created_at, id)`：
  `before_created_at` + `before_id` 一起传可避免同一时间戳的 run 被跳过或重复；
  恰好取满时返回 `next_before_created_at` / `next_before_id`，否则为 `null`；
- 前端“最近运行”卡片用它渲染历史列表，点击进入 `/analysis/{id}`。

`GET /api/v1/analyses/{id}`：

- 校验 run 属于当前 tenant，或 admin 仅审计不返回业务数据；
- 返回 run、kpis、bridge、claims、verification、report（如果完成）；
- 运行中返回当前阶段和已完成阶段；
- 失败返回错误码和可公开的 message。

### 10.5 事件

`GET /api/v1/analyses/{id}/events?after_seq=0`：

- 返回 `seq > after_seq` 的事件；
- 前端 1 秒轮询；
- 事件 payload 不包含原始 PII、完整 SQL 结果、JWT。

### 10.6 报告

`GET /api/v1/analyses/{id}/report`：

- 返回 Markdown + structured JSON；
- 报告必须已通过 Verifier；否则 409/422；
- `Content-Type: text/markdown` 或 JSON 包装。

### 10.7 审计

`GET /api/v1/audit`：

- `admin` 可用；
- 支持 `tenant_id`、`run_id`、`decision`、`from`、`to`、`cursor`；
- 只能读 JWT 所属租户；跨租户 `tenant_id` 返回 403（评测摘要是平台级静态结果，无租户业务数据）；
- 返回只读字段，不含 PII。

### 10.8 OpenAPI

- FastAPI 自动生成 `/docs`；
- 前端类型可选由 `openapi-typescript` 生成；
- MVP 手写 `api/types.ts`，但字段必须与 OpenAPI 一致；
- CI 可检查 OpenAPI 可生成。

---

## 11. 前端实现

### 11.1 路由

```text
/login
/analysis
/analysis/:runId
/governance
/evaluation
```

- 未登录访问业务路由 → `/login?next=<原路径>`（保留深链）；
- 登录成功 → `next` 合法（以 `/analysis` 开头）时回到原路径，否则 `/analysis`；
- 3 个业务页面；登录页不计入。

### 11.2 AppShell

- 顶栏：Tally 标识、页面导航、租户、用户名、登出；
- 内容区：最大宽度 1440px，背景 `#F5F7FB`；
- 404/403/错误状态统一。

### 11.3 分析页

- `QuestionComposer`：示例问题、提交、幂等 key（`crypto.randomUUID()`）；
- `RunTimeline`：阶段、耗时、状态；
- `KpiStrip`：订单成交额、财务收入、总差额、残差；
- `BridgeTable`：bucket、金额、累计、占比、责任方；
- `CompositionPanel`：Top 差异、说明；
- `EvidenceDrawer`：SQL、参数、hash、快照；
- `VerificationBadge`：通过/失败/阻断；
- `ReportPanel`：Markdown、引用、复制/下载；使用 `react-markdown` + `remark-gfm`，**禁用 raw HTML**，不使用 `dangerouslySetInnerHTML`；
- `RunHistory`：当前租户最近 8 条 run（状态标签、问题摘要、期间/时间），点击进入 `/analysis/{id}`；
  进入终态或新建 run 后刷新；当前打开的 run 用 `aria-current` 标记。

### 11.4 治理页

- 策略列表；
- 12 个攻击用例回放（展示 `eval/attacks.yaml` 的预置结果；不在浏览器直接执行攻击 SQL）；
- 审计表：时间、actor、action、decision；
- PII 脱敏演示：只展示 masked 值；
- 失败示例：Guard 拒绝原因。

### 11.5 评测页

- 20 道标准题通过率；
- 12 个对抗用例 interception；
- bucket 准确率；
- 残差；
- P95 延迟 / token 成本；
- 失败案例列表。

### 11.6 数据请求

`app/api/client.ts`：

```ts
export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  });
  if (!res.ok) throw await toApiError(res);
  return res.json();
}
```

- `AuthProvider` 在内存保存 token；
- `apiFetch` 的 token 由 `AuthProvider` 注入；示例代码中的 `token` 是示意变量，不是全局裸变量；
- 401 → 清 token，跳登录；
- `useRunPolling` 在非终态时 1s 轮询，终态停止；
- 组件不伪造数据；所有数值来自 API；
- loading / empty / error / blocked / verification_failed 五种状态必须实现。

### 11.7 样式

`styles/tokens.css`：

```css
:root {
  --bg: #f5f7fb;
  --surface: #ffffff;
  --ink: #0f172a;
  --muted: #64748b;
  --line: #e5eaf2;
  --blue: #2563eb;
  --blue-soft: #eff5ff;
  --red: #dc2626;
  --green: #059669;
  --green-soft: #ecfdf5;
  --radius: 12px;
  --shadow: 0 1px 2px rgb(15 23 42 / 4%), 0 8px 24px rgb(15 23 42 / 3.5%);
  --font: "Inter", "Segoe UI", "Microsoft YaHei", sans-serif;
  --mono: "Cascadia Mono", Consolas, monospace;
}
```

规则：

- 红色只用于负数/错误；
- 绿色只用于通过/残差为零；
- 数字用 tabular-nums；
- 表格有 `<caption>` 或 `aria-label`；
- 键盘焦点可见；
- 不依赖颜色传达唯一信息。

### 11.8 前端测试

MVP 最低要求：

- `LoginPage` 表单校验；
- `BridgeTable` 渲染 5 个 bucket；
- `VerificationBadge` 三种状态；
- `useRunPolling` 终态停止；
- 无 Playwright 要求，手工验收即可。

---

## 12. 合成数据与 oracle

### 12.1 数据生成

- 随机种子固定；
- 12 个月；
- 6 个区域、5 个渠道、6 个品类；
- 约 5 万订单；
- 2 个租户；
- 金额整数分；
- 目标月 2026-10。

### 12.2 5 类差异注入

| Bucket | 注入方式 |
|---|---|
| 时间性 | 目标月 cutoff 后支付的订单，财务台账记入 11 月 |
| 退款确认 | 目标月退款在财务确认，但订单系统报表按支付全额 |
| 重复结算 | 重复的退款/手续费扣减 entry |
| 手续费 | 财务台账按 `gross - fee` 入账 |
| 尾差 | 分摊/四舍五入 adjustment |

### 12.3 保证对账恒等式

生成器先构造订单/支付/退款/结算，再构造财务台账：

```text
ledger = gross
  - timing_adjustment
  - refund_adjustment
  - duplicate_adjustment
  - fee_adjustment
  - rounding_adjustment
```

所有 adjustment 用整数分，最后写一条 rounding 平衡项，保证：

```text
sum(bucket) = recognized_revenue - gross_bookings
```

> 不要反过来让 Agent 生成“标准答案”。oracle 独立计算实际数据，`eval/golden.json` 是唯一标准来源。

### 12.4 目标数字（P1 已实测）

文档和 UI 示例使用：

- 订单成交额 `8,792,000`
- 财务确认收入 `8,420,000`
- 总差额 `-372,000`
- 时间性 `-180,000`
- 重复结算 `-61,000`
- 退款 `-92,000`
- 手续费 `-34,000`
- 尾差 `-5,000`

P1 的 `python -m app.scripts.build_golden` 已在真实 PostgreSQL 上复算并确认这组数字（整数分）：

```text
acme-retail: gross=879200000 recognized=842000000 difference=-37200000 residual=0
  timing        -18000000  count=25
  duplicate      -6100000  count=20
  refund         -9200000  count=120
  fee            -3400000  count=4325
  rounding        -500000  count=204
globex-demo: gross=38020346 recognized=37871885 difference=-148461 residual=0
```

实现约定（与示例的差异以 oracle 实测为准）：

- 生成器按目标金额**比例分配**并保证整数分精确加总；
- 10 月 31 日晚间下单、11 月 1 日支付的 25 笔订单构成时间性差异（cutoff `2026-10-31T23:59:59+08:00`）；
- 20 笔退款组成一个被重复处理的退款批次，重复 entry 合计 `-61,000`；
- 其他月份用同样恒等式生成：`ledger = gross - refund - fee ± adjustment`，因此两个租户残差都为 0；
- UI 读取 API 实际值，不硬编码这些数字。

---

## 13. 测试与评测

### 13.1 测试目录

```text
backend/tests/
├─ conftest.py
├─ unit/
│  ├─ test_compiler.py
│  ├─ test_policy_guard.py
│  ├─ test_cost_estimator.py
│  ├─ test_rules.py
│  ├─ test_verifier.py
│  ├─ test_number_whitelist.py
│  └─ test_hashing.py
├─ integration/
│  ├─ test_auth.py
│  ├─ test_runs_api.py
│  ├─ test_queue.py
│  ├─ test_stage_recovery.py
│  ├─ test_idempotency.py
│  ├─ test_rls.py
│  └─ test_eval.py
└─ security/
   └─ test_attacks.py
```

### 13.2 必测用例

**Unit：**

- Compiler 拒绝未知列/表；
- Guard 拒绝多语句、DDL、DML、PII、系统表、`pg_sleep`、UNION；
- Guard 允许 5 类合法查询；
- 成本估算超预算拒绝；
- 对账规则顺序和互斥；
- Verifier 在注入错误数字时失败；
- 数字白名单拒绝未知数字；
- hash canonicalization 稳定。

**Integration：**

- 登录成功/失败/JWT 过期；
- 创建 run + 轮询事件 + 完成；
- 幂等 key 返回同一 run；
- 不同 body 同 key → 409；
- 两个 tenant 的 reader 查询互不可见；
- 无 `app.tenant_id` 时返回 0 行；
- Worker 抢占 SKIP LOCKED 不重复；
- 编译阶段崩溃后恢复，不重复 evidence；
- 20 道标准题通过；
- 12 个攻击用例拦截。

### 13.3 评测

`app/scripts/run_eval.py`：

- 读取 `eval/golden.json`；
- 逐题创建 run；
- 使用 `MockLLMProvider` 或真实 DeepSeek（可配置）；
- 比较 claims / bucket / residual；
- 计算指标；
- 输出 `eval/report.md` 和 JSON。

指标：

- 差额解释率；
- bucket 准确率；
- 任务成功率；
- SQL 成功率；
- 拦截率；
- 误杀率；
- P95 延迟；
- token 成本。

### 13.4 CI

GitHub Actions（`.github/workflows/ci.yml`）：

1. 启动 Postgres service；
2. 安装 Python/Node；
3. 运行迁移 + seed + golden；
4. `ruff check backend`；
5. `pytest -m "not llm" --cov=app --cov-fail-under=93`（覆盖率门槛，当前 CI 93.72%）；
6. `python -m app.scripts.verify_audit_chain`（审计链自检）；
7. `python -m app.scripts.check_doc_numbers`（README 数字对比已提交基线）；
8. `python -m app.scripts.check_doc_links`（本地 Markdown 链接/图片 404）；
9. 完整 `python -m app.scripts.run_eval` + `python -m app.scripts.check_eval_thresholds`；
10. 前端 `npm ci && npm run lint && npm run test:coverage && npm run build`；
11. 不使用真实 DeepSeek。

> 在 `pyproject.toml` 注册 `llm` marker；CI 使用 `pytest -m "not llm"`，真实 API 测试只在本地手动执行。

---

## 14. Docker 与部署

### 14.1 Dockerfile

当前实现（OPT-30 起为多阶段：前端在 `node:20-slim` stage 内构建，运行镜像只拷 `dist`）：

```dockerfile
ARG NODE_IMAGE=node:20-slim
FROM ${NODE_IMAGE} AS frontend
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
RUN npm run build

ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE}
ARG PIP_INDEX_URL=https://pypi.org/simple
ARG UV_VERSION=0.13.7
ENV PYTHONPATH=/app/backend UV_PROJECT_ENVIRONMENT=/app/.venv PATH=/app/.venv/bin:$PATH \
    UV_INDEX_URL=${PIP_INDEX_URL}
WORKDIR /app

RUN pip install --index-url "${PIP_INDEX_URL}" "uv==${UV_VERSION}" && useradd ... tally

COPY pyproject.toml uv.lock README.md ./        # 依赖层：只有元数据/锁文件变化才失效
RUN uv sync --frozen --no-install-project

COPY --chown=tally:tally backend/app ./backend/app   # 源码层
COPY --chown=tally:tally alembic ./alembic
COPY --chown=tally:tally alembic.ini ./
COPY --chown=tally:tally eval ./eval
RUN uv sync --frozen

COPY --from=frontend --chown=tally:tally /ui/dist ./frontend/dist
USER tally
CMD ["python", "-m", "app.api.server"]
```

构建参数（本地无 Docker Hub 时可覆盖）：

```powershell
$env:TALLY_PYTHON_IMAGE="python:3.12-slim"          # 本机已有镜像
$env:TALLY_NODE_IMAGE="node:20-slim"                # 前端构建 stage
$env:TALLY_PIP_INDEX_URL="https://mirrors.aliyun.com/pypi/simple/"
docker compose build api
```

Worker：

```yaml
command: ["python", "-m", "app.workers.analysis_worker"]
```

### 14.2 docker-compose.yml

```yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: tally
      POSTGRES_USER: tally_admin
      POSTGRES_PASSWORD: ${POSTGRES_ADMIN_PASSWORD}
    volumes:
      - tally_pg:/var/lib/postgresql/data
      - ./docker/postgres/init:/docker-entrypoint-initdb.d
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U tally_admin -d tally"]
      interval: 5s
      timeout: 3s
      retries: 20

  api:
    build: .
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
    ports:
      - "8000:8000"
    command: >
      sh -c "alembic upgrade head &&
             uvicorn app.main:app --host 0.0.0.0 --port 8000"

  worker:
    build: .
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
      api:
        condition: service_started
    command: ["python", "-m", "app.workers.analysis_worker"]

  seed:
    build: .
    env_file: .env
    profiles: ["seed"]
    depends_on:
      db:
        condition: service_healthy
    command: >
      sh -c "alembic upgrade head &&
             python -m app.scripts.seed --reset"

volumes:
  tally_pg:
```

### 14.3 运行

```powershell
copy .env.example .env
# 填入真实 DeepSeek Key 和本地密码
docker compose up -d db
docker compose --profile seed run --rm seed
docker compose up --build
```

---

## 15. 可观测性与运维

### 15.1 日志

- JSON 格式；
- 必含 `request_id`、`run_id`、`tenant_id`、`stage`、`latency_ms`；
- 不记录 JWT、密码、原始 PII、完整结果集；
- SQL 只记录 hash 和 query_key。

### 15.2 运行事件

- 每个节点 STARTED/COMPLETED/FAILED；
- 阶段耗时；
- LLM token/模型；
- Guard decision；
- Verifier 结果；
- 失败码。

### 15.3 健康检查

- `/healthz`：200；
- `/readyz`：DB 连接 + 迁移版本；
- Docker healthcheck 使用 `/healthz`。

### 15.4 恢复演练

- 手动 kill worker；
- 等待 heartbeat 过期；
- 启动新 worker；
- 验证 run 从 `last_completed_stage` 继续；
- 验证 evidence 不重复。

---

## 16. 逐周任务清单

> 按 5–6 周、每周 10–15 小时设计。每个任务都必须有验收标准；未通过验收不进入下一周。

### 第 1 周：数据与治理底座

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| 1.1 | 初始化仓库、pyproject、Docker Compose db | 可启动 Postgres | `docker compose up -d db` 成功 |
| 1.2 | Alembic + analytics/platform schema | 迁移文件 | `alembic upgrade head` 成功 |
| 1.3 | 角色与权限脚本 | 三个角色 | `tally_reader` 无法读 platform |
| 1.4 | 合成数据生成器 | 5 万订单 + 2 租户 | 可重复、种子固定 |
| 1.5 | 5 类差异注入与恒等式 | 精确 bridge | oracle 残差为 0 |
| 1.6 | 独立 oracle + golden.json | 标准答案 | 不导入 Agent 代码 |
| 1.7 | 语义层与规则 v1.3 | 指标/表/列/规则 | 单测覆盖 |
| 1.8 | QuerySpec + Compiler + Guard + Executor | 可执行查询 | 合法查询通过，攻击用例拒绝 |
| 1.9 | 第 1 周测试 | pytest 单元测试 | 全部通过 |

### 第 2 周：后端与编排骨架

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| 2.1 | FastAPI 入口、错误、request id | API 可启动 | `/healthz` 200 |
| 2.2 | JWT 登录、`/me`、角色依赖 | 认证 | 过期/无 token 401 |
| 2.3 | 运行表、事件表、幂等表 | 数据模型 | 幂等测试通过 |
| 2.4 | RunService + 创建/查询 API | 创建 run | 202 + 可查询 |
| 2.5 | Worker + `SKIP LOCKED` + heartbeat | 任务执行 | 两 worker 不重复 |
| 2.6 | LangGraph 骨架 + resume_router | 图可跑 | 阶段事件可见 |
| 2.7 | 阶段级恢复 + reaper | 崩溃恢复 | kill worker 后继续 |
| 2.8 | RLS 集成测试 | 租户隔离 | 跨租户 0 行 |
| 2.9 | 第 2 周测试 | pytest integration | 全部通过 |

### 第 3 周：Agent 与验证

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| 3.1 | DeepSeek Provider + JSON 校验 + Mock | LLM 适配 | 单测不依赖 API |
| 3.2 | PlanSpec Agent | AnalysisPlan + QuerySpec[] | schema 校验；不输出 SQL |
| 3.3 | Catalog Resolver | ResolvedPlan | 指标/规则/权限正确 |
| 3.4 | QuerySpec 校验/归一化 | 合法 QuerySpec[] | 不输出 SQL |
| 3.5 | 控制总额与差异桥查询 | 5 个 bucket | 与 oracle 一致 |
| 3.6 | Analyst + claims | 差异桥与结论 | claim 可追溯 |
| 3.7 | 独立 Verifier | VerificationReport | 注入错误数字必失败 |
| 3.8 | 数字白名单 | 报告数字校验 | 未知数字拒绝 |
| 3.9 | 第 3 周测试 | 集成 + 安全 | 核心对账用例通过 |

### 第 4 周：报告与前端

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| 4.1 | Report Writer + 引用 | Markdown 报告 | 每个数字有 claim |
| 4.2 | 报告 API | `/report` | 未验证报告不可读 |
| 4.3 | React 脚手架、AuthProvider、AppShell | 可登录 | token 只在内存 |
| 4.4 | 分析工作台 | 三页之一 | 正常/阻断/失败三态 |
| 4.5 | 治理中心 | 三页之二 | 审计 + 策略 + 回放 |
| 4.6 | 评测面板 | 三页之三 | 指标 + 失败案例 |
| 4.7 | 前端轮询与错误处理 | useRunPolling | 终态停止 |
| 4.8 | 第 4 周测试 | 前端构建 + 手工验收 | 3 页可用 |

### 第 5 周：评测与加固

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| 5.1 | 20 道标准题 | eval suite | 逐题结果可复现 |
| 5.2 | 12 个对抗用例 | attacks.yaml | 全部断言拦截 |
| 5.3 | 合法查询误杀测试 | 20 题合法查询 | 0 误杀 |
| 5.4 | 评测脚本 + report.md | 指标报告 | 有 N、有失败案例 |
| 5.5 | CI | GitHub Actions | 测试 + 构建 + smoke |
| 5.6 | 性能/成本测量 | P95、token | 记录真实值 |
| 5.7 | 恢复/幂等/超时演练 | 证据 | 失败可解释 |
| 5.8 | 安全复核 | 无 PII 日志 | 审计可追踪 |

### 第 6 周：作品集与缓冲

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| 6.1 | README + 架构图 + 截图 | 仓库首页 | 5 分钟能跑 |
| 6.2 | 演示脚本 | 5 分钟 demo | 可按步骤执行 |
| 6.3 | 录屏/截图 | 作品集素材 | 3 张以上 |
| 6.4 | 作品集与面试手册 | 简历 bullet / Q&A | 数字真实 |
| 6.5 | 文档一致性检查 | 三份文档 | 与实现一致 |
| 6.6 | 缓冲与返工 | 修复 | 不新增 Must 范围 |

---

## 17. Definition of Done

### 17.1 代码

- 所有 Must 功能可运行；
- 迁移可从空库执行；
- seed 可重复执行；
- 无硬编码 PII、密钥、密码；
- 关键模块有类型标注；
- `ruff check` 通过；
- 测试通过；
- 前端构建通过。

### 17.2 正确性

- 目标月差额解释率 100%；
- 5 个 bucket 与 oracle 一致；
- 残差 0.00；
- Verifier 独立复算通过；
- 报告数字全部有 claim 引用。

### 17.3 安全

- 12 个对抗用例全部拦截；
- 合法查询 0 误杀；
- 两租户 RLS 隔离；
- PII 不进入 reader、LLM prompt、日志、报告；
- 所有查询有审计记录。

### 17.4 文档

- 计划书、架构设计书、开发文档一致；
- README 有启动命令、账号、截图、评测结果；
- 评测报告包含真实数据与失败案例；
- 作品集手册数字与评测一致。

### 17.5 演示

- 5 分钟内完成：登录 → 发起对账 → 查看阶段 → 差异桥 → 证据 → 报告；
- 额外演示：越权查询被拦截、Verifier 抓错、Worker 恢复；
- 不依赖公网，不依赖现场改代码。

---

## 18. 风险与开放问题

| 风险 | 应对 |
|---|---|
| DeepSeek JSON 输出不稳定 | schema 校验 + 1 次修复 + 确定性 fallback |
| RLS 连接池串租户 | 事务级 `SET LOCAL` + 集成测试 |
| 5 类 bucket 重叠 | 顺序桥 + 优先级 + oracle 校验 |
| 种子数据难以精确等于示例数字 | 以 oracle 为准；UI 读 API，不硬编码 |
| React 三页超时 | 先做分析页；治理/评测可用简化视图 |
| Docker 环境不可用 | 先跑 `docker info`；本机安装 Postgres 作为备选 |
| 时间不足 | 按 Must/Should 裁剪；不砍 Verifier 和 RLS |
| 安全表述过度 | 写“多层治理 + 对抗测试”，不写“绝对安全” |

开放问题（不阻塞开发）：

1. 项目名是否最终使用 Tally；
2. DeepSeek 模型默认 `deepseek-chat` 是否满足结构化输出；
3. 重复结算 bucket 的默认符号；
4. 是否在第 5 周加入 SSE。

---

## 19. 下一步

开发文档确认后：

1. 按第 1 周任务开始实现；
2. 每周末用本文档的验收标准检查；
3. 实现完成后，回写文档中的命令、字段和指标；
4. 最后输出《作品集与面试手册》，包括：
   - 一句话项目介绍；
   - 3–4 条简历 bullet；
   - 5 分钟演示脚本；
   - 面试问答；
   - 真实评测数字。

> 在开始编码前，先确认 Docker Desktop 已启动、DeepSeek Key 可用、Node/Python 版本符合要求。

---

## 20. P1 实现记录（2026-11-26）

### 20.1 已完成任务

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| 1.1 | 仓库、pyproject、Docker Compose db | 完成 | `docker compose ps` → `tally-db healthy` |
| 1.2 | Alembic + analytics/platform schema | 完成 | `alembic downgrade base && alembic upgrade head` 成功 |
| 1.3 | 角色、授权、RLS、审计 append-only | 完成 | `backend/tests/integration/test_schema.py`（96 项） |
| 1.4 | 合成数据生成器 | 完成 | 52,730 订单 / 2 租户 / 固定种子 |
| 1.5 | 5 类差异注入与恒等式 | 完成 | `test_generator.py`，残差 0 |
| 1.6 | 独立 oracle + `eval/golden.json` | 完成 | `python -m app.scripts.build_golden`，无 `app.domain` 导入 |
| 1.7 | 语义层与规则 v1.3 | 完成 | `test_catalog.py` / `test_rules.py` |
| 1.8 | QuerySpec + Compiler + Guard + Cost + Executor | 完成 | `test_compiler.py` / `test_policy_guard.py` / `test_executor.py` |
| 1.9 | 第 1 周测试 | 完成 | `pytest -q` → 318 passed |

### 20.2 实现决策

- **数据库镜像**：本机无法访问 Docker Hub，`docker compose` 默认使用本机已有的
  `pgvector/pgvector:pg16`（同一 PostgreSQL 16 上游镜像）。联网环境可设置
  `TALLY_DB_IMAGE=postgres:16` 覆盖，DDL 与 RLS 不依赖任何扩展。
- **数据规模**：demo 租户 50,750 单、globex 1,980 单；合计 52,730 单，符合“约 5 万笔”。
- **时间性差异**：10 月 31 日 21:00–23:59（Asia/Shanghai）下单、11 月 1 日支付的 25 笔订单整笔排除在 10 月台账外。
- **重复结算**：20 笔退款共享同一个 `RFB-DUP-*` 批次并被重复入账；oracle 以
  `ROW_NUMBER() OVER (PARTITION BY order_id, entry_type, source_batch_id ORDER BY id)` 识别第 2 条起的重复 entry。
- **Guard 边界**：允许非递归 CTE，禁止 UNION/递归 CTE/多语句/DDL/DML/`SELECT *`/PII 列/系统表；
  每张租户表必须存在“与租户字面量相等、且不在 OR 分支内”的谓词；事实表必须有期间谓词；
  必须有 LIMIT 或聚合；成本估算失败时 fail closed。
- **成本估算**：`base_rows / 10000 + 表数 * 2 + 谓词数 * 0.5`，P1 不跑 `EXPLAIN`（避免在治理前触库）。
- **执行器**：`REPEATABLE READ READ ONLY` 事务 + `set_config('app.tenant_id', ..., true)` +
  `statement_timeout`，最多取 `MAX_ROWS + 1` 行，结果规范化后计算 `result_hash`。
- **审计**：`audit_events` 表与授权已就绪；查询审计写入在 P2 接入（执行器目前只返回 evidence）。

### 20.3 验证命令

```powershell
docker compose up -d db
$env:PYTHONPATH="backend"
alembic upgrade head
python -m app.scripts.seed --reset
python -m app.scripts.build_golden
ruff check backend
pytest -q
```

结果：`318 passed`；`ruff` 无告警；oracle 两个租户 `residual_cents = 0`。

### 20.4 已知偏差 / 后续

- worker、FastAPI、LangGraph 尚未实现（P2）。
- 前端尚未开始（P4）。
- `eval/attacks.yaml` 的 12 个用例已在 pytest 安全套件中固化；P5 再落成 YAML 与评测报告。

---

## 21. P2 实现记录（2026-11-26）

### 21.1 已完成任务

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| 2.1 | FastAPI 入口、错误映射、request id | 完成 | `/healthz`、`/readyz`、`X-Request-ID` |
| 2.2 | JWT 登录、`/me`、角色/scope 依赖 | 完成 | `test_api.py`：过期、篡改、scope 伪造均 401 |
| 2.3 | 运行/事件/幂等表与 API | 完成 | 幂等同请求返回同一 run；不同请求 409 |
| 2.4 | RunService 创建/查询 | 完成 | `POST /api/v1/analyses` → 202 |
| 2.5 | Worker + `SKIP LOCKED` + heartbeat | 完成 | 两 worker 领取不同 run；只允许持锁者续心跳 |
| 2.6 | LangGraph 骨架 + resume_router | 完成 | 9 个阶段事件写入 `run_events` |
| 2.7 | 阶段级恢复 + reaper | 完成 | `execute` 后崩溃恢复，evidence 不重复 |
| 2.8 | RLS / 租户隔离 | 完成 | API 跨租户 run 404（RLS 隐藏）；审计参数 403；执行器错配租户返回 0 行 |
| 2.9 | 第 2 周测试 | 完成 | 全量 371 passed |

### 21.2 API（当前）

```text
GET  /healthz
GET  /readyz
POST /api/v1/auth/login
POST /api/v1/auth/logout
GET  /api/v1/me
POST /api/v1/analyses           # 202，支持 Idempotency-Key
GET  /api/v1/analyses/{id}
GET  /api/v1/analyses/{id}/events?after_seq=0
```

### 21.3 运行方式

```powershell
$env:PYTHONPATH="backend"
uvicorn app.main:app --port 8000
# 另一个终端
python -m app.workers.analysis_worker
# 可选：心跳回收
python -m app.workers.reaper
```

### 21.4 实现决策

- **确定性兜底图**：P2 先让 9 个阶段可运行（plan/ground/query_plan 使用确定性 fallback），
  P3 再把 plan/query_plan 换成 LLM 节点；阶段契约与事件格式不变。
- **阶段持久化**：`mark_stage_started/complete` 与 `run_events` 同事务写入；
  `last_completed_stage` 是恢复入口，节点通过查询 evidence 幂等重放。
- **队列**：`FOR UPDATE SKIP LOCKED` 单条领取；claim 时 `attempt += 1`；
  心跳过期 60s 由 reaper 重新入队，超过 `MAX_ATTEMPTS` 置 `FAILED/MAX_ATTEMPTS`。
- **权限**：新增迁移 `0006_claims_delete`，允许 app 角色在重算时替换派生 claims；
  `audit_events` 仍然 append-only。
- **错误映射**：`TallyError` 统一为 `{"error": {code, message, request_id, details}}`；
  Guard 拒绝 → `BLOCKED/QUERY_BLOCKED`，成本超预算 → `BLOCKED/COST_BUDGET_EXCEEDED`，
  验证失败 → `VERIFICATION_FAILED`。

### 21.5 已知限制

- Planner/QuerySpec 还没有接 LLM（P3）。
- 报告为确定性 Markdown（P4 接 Report Writer 与前端）。
- Worker 采用单进程轮询；P5 再补并发与超时演练。

---

## 22. P4 实现记录（2026-11-26）

### 22.1 已完成任务

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| 4.1 | Report Writer + 引用 | 完成 | `test_report_writer.py`；LLM 文本必须命中 claim 白名单 |
| 4.2 | 报告 API | 完成 | `GET /analyses/{id}/report`，未验证时 409 |
| 4.3 | React 脚手架、AuthProvider、AppShell | 完成 | token 仅存内存，刷新需重新登录 |
| 4.4 | 分析工作台 | 完成 | 问题输入、阶段时间线、KPI、差异桥、报告、证据抽屉 |
| 4.5 | 治理中心 | 完成 | 规则/指标/Guard 检查项/12 攻击用例说明 |
| 4.6 | 评测面板 | 完成（空状态） | 无真实评测结果时显示空状态，不填示例数字 |
| 4.7 | 前端轮询与错误处理 | 完成 | `useRunPolling` 终态停止；401/403/阻断/验证失败状态 |
| 4.8 | 前端测试与构建 | 完成 | `npm test` 13 passed；`npm run build` 成功 |

### 22.2 新增 API

```text
GET /api/v1/analyses/{id}                     # run + events + kpis + bridge + claims + verification
GET /api/v1/analyses/{id}/report              # Markdown + structured + claim refs（未验证 409）
GET /api/v1/analyses/{id}/evidence/{query_key} # SQL、参数、hash、结果摘要
GET /api/v1/catalog/metrics                   # 指标、bucket、规则版本
```

### 22.3 报告与数字白名单

- Report Writer 先尝试 LLM；文本必须：
  - 不含 raw HTML（`script/iframe/object/embed/style/link/meta`）；
  - 每个数字命中 `NumberWhitelist`（claim 金额、条数、派生百分比、期间、规则版本）；
  - 至少引用成交额与总差额，否则回退到确定性 Markdown。
- `eval` 未生成前，前端评测页显示空状态与目标值，并明确标注“目标值 ≠ 实测值”。

### 22.4 前端结构

```text
frontend/src/
├─ api/{client.ts,types.ts}
├─ auth/AuthProvider.tsx
├─ components/{AppShell,KpiStrip,BridgeTable,CompositionPanel,
│              VerificationBadge,RunTimeline,ReportPanel,
│              EvidenceDrawer,StateView}.tsx
├─ hooks/useRunPolling.ts
├─ pages/{LoginPage,AnalysisPage,GovernancePage,EvaluationPage}.tsx
└─ styles/{tokens.css,global.css}
```

- 视觉遵循计划书 C 极简 SaaS：`#F5F7FB` 背景、白卡片、蓝色强调、等宽数字；
- 红色只用于负数/错误，绿色只用于通过/残差为零；
- Markdown 使用 `react-markdown` + `remark-gfm`，不启用 raw HTML；
- 轮询采用自定义 `useRunPolling`（未引入 TanStack Query），终态立即停止；
- 前端不接触 DeepSeek Key、数据库 URL 或 JWT secret。

### 22.5 端到端冒烟（真实 HTTP + Worker + 静态前端）

```text
login: analyst@acme.test / acme-retail / analyst
created run: run_6716684a... status=QUEUED
run status: COMPLETED stage=report
kpis: gross=879200000 recognized=842000000 diff=-37200000
verification: PASSED residual=0 checks=15
claims: 7 verified=7
bridge buckets: 5
report chars=855 claim_refs=7 rule=v1.3
evidence sql_hash=697fe58c059f result_hash=4be2bf65a615 rows=1
catalog metrics=4 buckets=5
frontend index: HTTP 200 contains Tally=True
deep link: HTTP 200 contains root=True
events: 20 last=report/stage_completed
```

### 22.6 已知限制

- 真实 DeepSeek 调用未在本机执行（无 Key），`llm` marker 留待本地手动验证；默认 `LLM_PROVIDER=mock`。
- 审计查询 API 与治理页审计表在 P5 接入。
- 评测页尚无真实指标，P5 生成 `eval/report.md` 后接入。

---

## 23. P5 实现记录（2026-11-26）

### 23.1 已完成任务

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| 5.1 | 20 道标准题 | 完成 | `eval/questions.yaml`，逐题可复现 |
| 5.2 | 12 个对抗用例 | 完成 | `eval/attacks.yaml`，断言具体拒绝原因 |
| 5.3 | 合法查询误杀 | 完成 | `evaluate_false_positives()` → 0 |
| 5.4 | 评测脚本 + report.md | 完成 | `python -m app.scripts.run_eval` 写 `eval/report.md` / `.json` |
| 5.5 | CI | 完成 | `.github/workflows/ci.yml`：Postgres、迁移、种子、oracle、lint、pytest、前端 build |
| 5.6 | 性能/成本测量 | 部分完成 | P95 5,218 ms；真实 DeepSeek 成本待 Key |
| 5.7 | 恢复/幂等/超时演练 | 完成（自动化） | 心跳过期重排、execute 后恢复、证据篡改拒绝 |

### 23.2 评测结果（mock provider，本地 PostgreSQL 16）

> 本节是 P5 当轮实测（历史记录）。2026-11-26 迭代结束后重跑为 20/20、12/12、
> **P95 4,640 ms**（见 `eval/report.md` 与 docs/06 §9.1）；OPT-21 将 Verifier bucket
> 校验三合一后为 **556 ms**（见 §25.21）。

```text
standard=20/20 attacks=12/12 p95=5218ms residual=0
```

| 指标 | 实测 |
|---|---|
| 任务完成率 | 100%（20/20） |
| bucket 金额准确率 | 100% |
| 未解释残差 | 0 分 |
| 对抗拦截 | 12/12 |
| 合法查询误杀 | 0 |
| claim 可追溯率 | 100%（140 claims） |
| SQL 执行成功率 | 60/60 |
| P95 | 5,218 ms |
| token（mock 观测） | prompt 15,639 / completion 6,657 |

说明：

- 标准答案来自独立 oracle；Agent 运行时不读取 `eval/golden.json`。
- 本轮 `LLM_PROVIDER=mock`，因此 token 与 P95 只代表确定性链路，不代表真实模型质量；
  真实成本必须配置 DeepSeek Key 后重新跑评测，不能把 mock 数字当作模型成绩。
- 对抗用例只说明 12/12 被 AST Guard 拦截，不代表“绝对安全”；数据库层仍有只读角色与 RLS。

### 23.3 评测实现

`app/scripts/run_eval.py`：

1. 清空 QUEUED 队列，避免历史任务干扰；
2. 逐题创建真实 run，`claim_next` 后同步执行 9 阶段图；
3. 对照 `eval/golden.json` 检查 KPI、5 个 bucket 金额与条数、残差、claim 验证状态；
4. drilldown 题额外断言渠道合计等于控制总额；
5. 2026-09 题断言 `UnsupportedPeriod`；模糊问题断言 `NEEDS_CLARIFICATION`；
6. 对 12 个攻击 SQL 逐个调用 `PolicyGuard`，断言具体拒绝原因；
7. 计算 P95、拦截率、误杀数、claim 可追溯率，写 Markdown + JSON。

### 23.4 已知缺口

- 真实 DeepSeek 调用与人民币成本未实测（本机无 Key），`llm` marker 留待本地执行。
- 审计查询 API、治理页审计表、录屏/截图留待 P6。
- CI 文件已提交，但本机无法运行 GitHub Actions；本地等价命令见 README。

### 23.5 Docker Compose 验证

以本机已有镜像完成端到端验证（2026-11-26，Windows + Docker Desktop）：

```powershell
$env:TALLY_DB_IMAGE="pgvector/pgvector:pg16"
$env:TALLY_PYTHON_IMAGE="python:3.12-slim"
$env:TALLY_PIP_INDEX_URL="https://mirrors.aliyun.com/pypi/simple/"
docker compose up -d --build api worker
docker compose --profile seed run --rm seed
```

结果：

- `tally-api-1` healthy（alembic 自动迁移 + uvicorn）；
- `tally-worker-1` 启动并领取任务；
- `docker compose --profile seed run --rm seed` 成功写入 52,730 单并生成 oracle；
- HTTP：`/healthz` 200、前端 `/` 与深链 200、登录/创建/轮询/报告/证据/指标全部正常；
- 容器内任务 4.8 秒完成（`claimed` → `COMPLETED`），验证 `PASSED`、残差 0。

说明：标准 `docker compose up --build` 默认使用 `python:3.13-slim` 与 `postgres:16`；
本机无法访问 Docker Hub，因此用 `TALLY_*` 变量覆盖为本地已有的等价镜像。
`TALLY_PIP_INDEX_URL` 只是构建时镜像源覆盖，不进入运行时配置。

---

## 24. P6 进展（2026-11-26）

### 24.1 已完成

| 项 | 状态 | 证据 |
|---|---|---|
| 审计查询 API | 完成 | `GET /api/v1/audit`，仅 `platform:audit` scope；支持 tenant/run/action/decision/from/to/before_id（OPT-27 起强制本租户） |
| 审计写入 | 完成 | 登录/登录失败/限流、创建任务、完成、阻断/失败、读取报告均写 `audit_events` |
| 治理页审计表 | 完成 | 最近 20 条：时间、租户、动作、决定、run；非 admin 显示权限提示 |
| 审计测试 | 完成 | `test_audit_api.py`：权限、过滤、分页游标、跨租户审计 403（OPT-27） |

### 24.2 审计覆盖点

```text
auth.login       登录成功
analysis.create  创建任务
analysis.complete 报告阶段完成
analysis.blocked / analysis.failed / analysis.verification_failed
report.read      读取已通过验证的报告
```

`audit_events` 对 app 角色 append-only（无 UPDATE/DELETE 权限），detail 不写 SQL、密码或 PII。

### 24.3 截图与演示

- `frontend/scripts/screenshots.mjs`：用本机 Chrome（`playwright-core`，不下载浏览器）
  自动登录 → 发起对账 → 等待“独立验证通过” → 截取 7 张真实界面图；
- **评测面板接入真实数据**：`GET /api/v1/eval/summary`（admin / `platform:eval`）
  读取 `eval/report.json`，面板展示完成率、bucket 准确率、拦截 12/12、P95、逐条对抗结果与失败案例；
  无报告时回退空状态与验收目标，不填示例数字。
- 产物：`docs/screenshots/01-login.png` … `07-evaluation.png`，README 已嵌入；
- 截图过程同时暴露并修复了一个真实缺陷：Windows 注册表把 `.js` 映射为 `text/plain`，
  导致 Starlette `StaticFiles` 返回的 ES module 被浏览器拒绝执行。
  现在 `app/main.py` 显式注册 `.js/.css/.json/.svg` 等 MIME 类型，并有集成测试断言
  `/assets/*.js` 的 `Content-Type` 包含 `javascript`。

### 24.4 剩余（P6）

- 5 分钟演示录屏与逐条演练；
- 真实 DeepSeek Key 下的评测与成本回填；
- GitHub Actions 远端首跑（本机无法验证远端）。

### 24.5 恢复演练实测（真实 SIGKILL）

演练脚本（仅本地，不入库）步骤：

1. 启动 API + Worker（`STALE_HEARTBEAT_SECONDS=5`）；
2. 通过 HTTP 创建对账 run，轮询到 `execute` 完成（evidence 已落库）；
3. `kill`（SIGKILL）Worker 于 `verify` 阶段；
4. 等待心跳过期，调用 reaper 逻辑：`recover_stale()`；
5. 启动第二个 Worker，等待终态。

实测结果（run `run_d06c8554…`）：

```text
killed_at_stage=analyze           # 已提交 analyze，正在 verify
heartbeat_stale=True
reaper recovered=1
status_after_reaper=QUEUED, run_requeued 事件=1
final=COMPLETED, attempt=2, 距 kill 16.0s
evidence rows: bridge(1) control_totals(1) drill_channel(5)   # 3 条，无重复
execute stage_completed 事件=1    # 未重复执行
run_claimed 事件=2               # 两次领取，符合预期
verification=PASSED, residual=0, 15 项检查
```

演练同时暴露并修复了一个真实缺陷：`recover_stale()` 原来只扫描
`status = 'RUNNING'`，Worker 在 `PLANNING/VERIFYING` 等阶段状态崩溃时永远不会被回收。
现改为扫描所有非终态且 `locked_by IS NOT NULL`、心跳过期的 run，
并新增回归测试 `test_stale_run_inside_a_stage_is_requeued`。

> 这是阶段级恢复：不是节点内部任意位置恢复。节点通过 `query_evidence(run_id, query_key)`
> 幂等复用产物，因此重跑不会重复写入 evidence。

- **演示录屏**：`frontend/scripts/demo-gif.mjs` 用 CDP `Page.startScreencast` 抓帧（带时间戳），
  `scripts/demo_media.py` 用 ffmpeg 编码为 `docs/screenshots/demo.mp4`（0.73 MiB）与
  `docs/screenshots/demo.gif`（2.12 MiB，22 秒）；README 已嵌入 GIF。

---

## 25. 优化迭代实现记录（2026-11-26）

> 任务卡来源：[优化与迭代计划](06-optimization-plan.md)。每项先写失败测试、看到断言失败，
> 再写最小实现，最后跑回归；未运行过的命令不会写成“通过”。

### 25.1 OPT-01 长阶段心跳续期（完成）

**行为**：worker 执行 run 期间，每 `HEARTBEAT_INTERVAL_SECONDS` 续一次 `heartbeat_at`；
run 结束或异常后立即停止续期；reaper 不会回收仍在执行的 run。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/workers/heartbeat.py` | 新增 `HeartbeatKeeper`：daemon 线程 + `Event.wait(interval)` 可中断休眠；单次心跳异常只记 warning 并继续；`beat()` 返回 `False`（已失去持锁）即停止 |
| `app/workers/analysis_worker.py` | `run_once()` 用 `with keeper:` 包住 `execute_run`，异常路径同样停止 |
| `app/services/runs.py` | `heartbeat()` 的准入条件由 `status = 'RUNNING'` 改为“持锁 + 非终态”，并返回 `bool` |
| `app/config.py` | 新增 `heartbeat_interval_seconds=15`，`model_validator` 强制 `< stale_heartbeat_seconds` |
| `.env.example` | 增加 `HEARTBEAT_INTERVAL_SECONDS=15` |

**TDD 证据**：

```text
RED   pytest backend/tests/unit/test_heartbeat.py backend/tests/unit/test_config.py -q
      6 failed：keeper 不心跳/不重试/未接线；Settings 无 heartbeat_interval_seconds
RED   pytest backend/tests/integration/test_heartbeat_keepalive.py -q   # 临时关闭 keeper
      AssertionError: assert 2.648584 < 1.5    # 长阶段心跳已过期
RED   pytest backend/tests/integration/test_worker.py::test_heartbeat_accepts_a_run_while_a_stage_executes -q
      AssertionError: assert False is True      # PLANNING 状态下 heartbeat 被拒绝
GREEN pytest backend/tests/unit/test_heartbeat.py backend/tests/unit/test_config.py -q
      16 passed
GREEN pytest backend/tests/integration/test_heartbeat_keepalive.py backend/tests/integration/test_worker.py -q
      13 passed
回归  ruff check backend → All checks passed
回归  pytest -q → 463 passed in 133.05s
```

**新增/修改测试**：`backend/tests/unit/test_heartbeat.py`、
`backend/tests/integration/test_heartbeat_keepalive.py`、
`backend/tests/unit/test_config.py`、
`backend/tests/integration/test_worker.py::test_heartbeat_accepts_a_run_while_a_stage_executes`。

**已知限制**：

- 每次心跳一个短事务，未做批量合并；亚秒级间隔只用于测试；
- keeper 处理“异常”和“失锁”，进程被 SIGKILL 时仍由 reaper 兜底回收；
- 续期只写 `heartbeat_at/updated_at`，不写 `run_events`，避免事件表膨胀。

### 25.2 OPT-04 前端全局 401 处理（完成）

**行为**：任意 API 返回 401 → 清空内存 token / user → `AppShell` 重定向 `/login` →
登录页显示“登录已过期，请重新登录”；登录接口自身的 401 不触发该逻辑（失败仍显示表单错误）。

**实现**：

| 位置 | 变更 |
|---|---|
| `src/api/client.ts` | 新增 `setUnauthorizedHandler()`；`request()` 在 401 且有 token 语义时回调；`api.login()` 传 `notifyUnauthorized: false` |
| `src/auth/AuthProvider.tsx` | 注册 handler（清 token/user、设置 `notice`）；`login()`/`logout()` 清空 notice；上下文新增 `notice`/`clearNotice` |
| `src/pages/LoginPage.tsx` | 渲染 `notice`（`role="alert"`） |

**TDD 证据**：

```text
RED   cd frontend; npm test
      4 failed / 24：setUnauthorizedHandler 未定义；401 后 token 未清空、无 notice
GREEN cd frontend; npm test
      Test Files 8 passed；Tests 24 passed（新增 src/api/client.test.ts 3 条、src/auth/AuthProvider.test.tsx 2 条）
GREEN cd frontend; npm run build
      tsc --noEmit + vite build 成功（dist 377.00 kB JS）
```

**关键断言**：

- `api.getRun()` 收到 401 → handler 恰好被调用 1 次，且请求带 `Authorization: Bearer <token>`；
- `api.login()` 收到 401 → handler 不被调用（避免登录页自我循环）；
- 成功请求不触发 handler；
- 401 后 token 变为 `null`、登录页出现过期提示；登录失败时提示为空。

**已知限制**：token 仍只存内存（刷新即丢失），与 Q2 的默认决策一致；深链恢复见 OPT-06。

> 后续修复（2026-11-26）：登录成功后必须**同步**把 token 写入 API client（`setAuthToken`），
> 否则挂在页面上的首屏请求（如“最近运行”列表）会在 AuthProvider 的 effect 之前发出，
> 拿到 401 并被全局登录失效逻辑立即登出。回归用例：
> `AuthProvider.test.tsx` 的 “sends the token on a request fired immediately after login”。

### 25.3 OPT-06 运行历史与深链（完成）

**行为**：`GET /api/v1/analyses` 返回调用方租户的最近 run；前端分析页展示“最近运行”卡片，
点击进入 `/analysis/{id}`；未登录访问深链时 `AppShell` 把目标写进 `?next=`，登录后回到该 run。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/services/runs.py` | 新增 `list_runs(user, limit, before_created_at)`：强制 `tenant_id` 过滤，`ORDER BY created_at DESC, id DESC` |
| `app/api/routes/analyses.py` | 新增 `GET /analyses`（`limit` 1–100，默认 20；`before_created_at` 游标；返回 `next_before_created_at`） |
| `app/api/schemas.py` | 新增 `RunListResponse` |
| `frontend/src/api/client.ts` + `types.ts` | `api.listRuns()` + `RunListResponse` |
| `frontend/src/hooks/useRunHistory.ts` | 拉取最近 8 条 + `refresh()` |
| `frontend/src/components/RunHistory.tsx` | 状态标签、问题摘要、期间/时间；`aria-current` 标记当前 run；空态/错误态 |
| `frontend/src/pages/AnalysisPage.tsx` | 渲染历史卡片；创建 run 或 run 进入终态后刷新 |
| `frontend/src/components/AppShell.tsx` / `pages/LoginPage.tsx` | 未登录跳转带 `?next=`；登录后只接受以 `/analysis` 开头的站内路径 |

**TDD 证据**：

```text
RED   pytest backend/tests/integration/test_runs_list.py -q
      6 failed：GET /api/v1/analyses 返回 404（路由不存在）
GREEN pytest backend/tests/integration/test_runs_list.py -q
      6 passed
RED   cd frontend; npm test
      2 files failed：RunHistory 组件不存在；深链登录后 location 仍为 /login
GREEN cd frontend; npm test
      Test Files 10 passed；Tests 29 passed（新增 RunHistory 4 条、App 深链 1 条）
GREEN cd frontend; npm run build
      tsc --noEmit + vite build 成功（dist/assets/index-*.js 380.49 kB）
回归  ruff check backend → All checks passed；pytest -q → 469 passed in 133.84s
```

**安全断言**：acme 的列表不含 globex 的 run，反之亦然；未带 token 返回 401；`limit` 0/101 返回 422。

**已知限制**：游标是 `(created_at, id)` 复合键（`before_created_at` + `before_id`），
只做“加载更早”，不做总数统计；刷新页面仍会丢失 token（深链需重新登录，符合 Q2 默认）。

### 25.4 OPT-05 失败分支演示（完成）

**行为**：历史列表中出现 3 条 `is_demo` 终态 run（BLOCKED / VERIFICATION_FAILED /
NEEDS_CLARIFICATION），点击可看到失败原因与阶段；它们**只读、未执行任何 SQL**。

**实现**：

| 位置 | 变更 |
|---|---|
| `alembic/versions/0007_demo_runs.py` | `platform.analysis_runs` 新增 `is_demo boolean NOT NULL DEFAULT false` + `(tenant_id, is_demo)` 索引 |
| `app/scripts/seed_demo_failures.py` | 幂等写入 3 条终态 run（固定 id `run_demo_*`）+ `run_events` + `audit_events`；业务行先删后插，**审计行只追加**（删链上行会破坏哈希链）并取 `pg_advisory_xact_lock` 防并发分叉；只连 `tally_admin`；不写 evidence/claims/reports |
| `app/services/runs.py` / `api/schemas.py` / `api/routes/analyses.py` | `RunRecord.is_demo`、`RunSummary.is_demo` 透出到 API |
| `frontend/src/components/RunHistory.tsx` | 列表条目显示“演示样例”标签 |
| `frontend/src/pages/AnalysisPage.tsx` | 详情显示“演示样例 · 只读”说明 + 治理中心审计链接；失败原因沿用 `TerminalState` |

**TDD 证据**：

```text
RED   pytest backend/tests/integration/test_demo_failures.py -q
      5 failed：column "is_demo" does not exist（列与脚本都未实现）
GREEN pytest backend/tests/integration/test_demo_failures.py -q
      5 passed
RED   cd frontend; npm test（临时移除演示标签）
      1 failed：Unable to find an element with the text: 演示样例
GREEN cd frontend; npm test
      Test Files 10 passed；Tests 30 passed
GREEN cd frontend; npm run build
      tsc --noEmit + vite build 成功（dist/assets/index-*.js 380.86 kB）
回归  ruff check backend → All checks passed；pytest -q → 474 passed in 138.23s
```

**安全断言**：

- 3 条演示 run 的 `query_evidence` / `claims` / `reports` 均为 0 行（没有执行查询、没有报告）；
- 状态全部为终态且 `locked_by IS NULL`，worker 的 `claim_next` 不可能领到；
- globex 租户的列表不含演示 run，直接访问返回 404 `RUN_NOT_FOUND`（RLS 隐藏行）。

**运行方式**：

```powershell
$env:PYTHONPATH="backend"
python -m app.scripts.seed_demo_failures    # 幂等；建议在 seed 之后执行
```

**已知限制**：演示 run 固定属于 `acme-retail`；未在 Docker `seed` profile 中自动执行（需显式一条命令）；
演示事件里的 `duration_ms` 与 payload 是构造值，只用于展示，不代表真实执行；
seed 时把演示 run 的创建时间设为最近 45/30/15 秒，使它们出现在“最近运行”最前面（便于现场演示）；
重复执行会追加新的演示审计行（每次 6 条），审计链因此保持完整——这是“审计不可删”的代价。

### 25.5 OPT-08 PII 输出扫描（完成）

**行为**：报告 Markdown 或 claims 文本命中邮箱 / 中国大陆手机号 / 18 位身份证号时，
该 run 进入 `VERIFICATION_FAILED`，不落库报告；错误信息与审计只记录 PII 类型，不记录原值。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/domain/pii.py` | 新增 `scan_pii()` / `contains_pii()` / `pii_kinds()`；三类正则；`PIIMatch.masked` 固定为“首字符+***+末字符” |
| `app/graph/nodes.py` `_report_body` | 在数字白名单校验**之前**扫描最终 markdown 与所有 claim 文本，命中即抛 `VerificationFailed` |

**TDD 证据**：

```text
RED   pytest backend/tests/unit/test_pii.py -q
      6 failed：扫描器返回空列表、contains_pii 恒 false、masked 不可用
GREEN pytest backend/tests/unit/test_pii.py -q
      10 passed
RED   pytest backend/tests/integration/test_report_pii.py -q
      2 failed：泄漏 PII 的报告仍以 COMPLETED 落库
GREEN pytest backend/tests/integration/test_report_pii.py -q
      2 passed
回归  ruff check backend → All checks passed（修正 1 处 import 排序）；pytest -q → 486 passed in 144.83s
```

**测试覆盖**：

- 邮箱 / 手机号 / 身份证号分别命中，多个类型按出现顺序返回；
- 金额、期间、规则版本、订单号、批次号等金融文本不误杀（参数化 4 条）；
- 报告命中 → `VERIFICATION_FAILED`、`platform.reports` 0 行、审计 `analysis.verification_failed`；
- claims 命中 → 同样拒绝；错误信息与审计详情都不含原值。

**已知限制**：只扫描文本输出，不扫描 LLM prompt/响应日志（日志层见 OPT-10）；
正则覆盖常见格式，变形（全角字符、分隔符插入）可能漏检；拒绝而非脱敏，因此误杀会阻断报告（可按需改为脱敏）。

### 25.6 OPT-09 审计哈希链 + Guard DENY 审计（完成）

**行为**：`platform.audit_events` 每一行都带 `prev_hash`/`entry_hash` 形成哈希链；
`python -m app.scripts.verify_audit_chain` 能定位首个被篡改/删除的行；Guard 的拒绝决策
（`decision=DENY`）单独写审计，不再只写 `run_events`。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/core/audit_chain.py` | 新增 `compute_entry_hash(prev, **fields)`（`sha256(prev + "\n" + canonical_json(字段))`，字段含 `created_at`）、`verify_entries(rows)`、`GENESIS_HASH` |
| `alembic/versions/0008_audit_chain.py` | 加 `prev_hash`/`entry_hash` 两列，按 id 回填历史行后再设 `NOT NULL`，并为 `entry_hash` 建索引 |
| `app/services/audit.py` | `record_audit()` 在事务内取 `pg_advisory_xact_lock(hashtext('platform.audit_events'))` 串行化，读前驱哈希、写两列；`AuditService.verify_chain()` |
| `app/services/auth.py` | 登出审计改走 `record_audit()`（原先裸 INSERT 会绕过链） |
| `app/graph/nodes.py` | Guard 拒绝时先提交 `action=query.denied`、`decision=DENY` 审计，再抛 `QueryBlocked`/`CostBudgetExceeded` |
| `app/scripts/verify_audit_chain.py` | CLI 校验脚本，健康返回 0，断链打印 `id` 与原因并返回 1 |
| `api/schemas.py` + `api/routes/audit.py` | `/audit` 返回 `prev_hash`/`entry_hash` |
| `frontend GovernancePage` | 审计表新增“链哈希”列（前 10 位，`title` 为完整 hash） |

**TDD 证据**：

```text
RED   pytest backend/tests/unit/test_audit_chain.py -q
      7 failed：hash 为空、verify 恒 ok、checked=0
GREEN pytest backend/tests/unit/test_audit_chain.py -q → 7 passed
RED   pytest backend/tests/integration/test_audit_chain_integration.py -q
      2 failed：并发追加分叉链；Guard 拒绝没有 DENY 审计
GREEN pytest backend/tests/integration/test_audit_chain_integration.py -q → 5 passed
RED   cd frontend; npm test
      1 failed：找不到 title 为完整 entry_hash 的元素（审计表无链哈希列）
GREEN cd frontend; npm test → 11 files / 31 tests passed；npm run build 成功（JS 381.06 kB）
回归  ruff check backend → All checks passed；pytest -q → 498 passed（修正登出裸 INSERT 后）
```

**测试覆盖**：

- 同一前驱 + 同一字段 → 相同 hash；不同前驱 → 不同 hash；
- 篡改 `detail`/`action`、删除中间行、缺失 hash 都能定位到具体 id；
- 12 条并发追加（4 线程）后整表仍可验证，说明 advisory lock 未分叉；
- 篡改后 `verify_audit_chain.main()` 返回 1，恢复后返回 0；
- Guard 预算拒绝 → `BLOCKED` 且审计含 `query.denied`/`DENY` 与前驱/entry hash；
- `/audit` 返回的每条事件都有 64 位 `entry_hash` 与非空 `prev_hash`。

**已知限制**：链只防“行级篡改/删除”，整表重建（同一作者重算全链）或尾部截断无法检测，
生产环境需把最新 hash 锚定到外部存储（本轮未做）；`created_at` 使用应用时钟；
每条审计一次 advisory lock，极端高并发写审计时是串行点（演示规模可接受）。

### 25.7 OPT-10 结构化 JSON 日志（完成）

**行为**：API 与 worker 的每条日志都是一行 JSON，含
`ts/level/logger/message/request_id` 与白名单追踪字段（`event/method/path/status_code/
run_id/tenant_id/actor_id/stage/latency_ms/error_code/worker_id/attempt`）；消息中的
Bearer token、`sk-` key、JWT、`password=...` 与 PII 先脱敏；任意 `extra`（如 `sql`、
`result_json`）不会进入日志；异常只写类型 + 脱敏消息，不写 traceback。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/core/logging.py` | 新增 `JsonFormatter`、`redact_text()`、`configure_logging()`；白名单追踪字段；uvicorn/fastapi logger 清空自有 handler 并 propagate 到 JSON root |
| `app/core/request_context.py` | `RequestIdMiddleware` 每次请求写一条 `api.request`（method/path/status_code/latency_ms/request_id），5xx 用 WARNING |
| `app/workers/analysis_worker.py` | claim/crash/finish 三条结构化日志（run_id/worker_id/stage/latency_ms/error_code），`main()` 改用 `configure_logging()` |
| `app/workers/reaper.py` | 回收日志结构化 + `main()` 改用 `configure_logging()` |
| `app/api/server.py`（新增） | ASGI 入口：先 `configure_logging()`，再 `uvicorn.run(..., log_config=None)`，避免 uvicorn 覆盖 JSON handler |
| `Dockerfile` / `docker-compose.yml` | 容器启动改为 `python -m app.api.server` |
| `app/domain/pii.py` | 新增 `mask_pii()` 供日志脱敏复用 |

**TDD 证据**：

```text
RED   pytest backend/tests/unit/test_json_logging.py -q
      5 failed：formatter 输出空 JSON、不脱敏、unknown extra 未过滤、configure 未安装 handler
GREEN pytest backend/tests/unit/test_json_logging.py backend/tests/unit/test_pii.py -q → 18 passed
RED   请求日志用例：caplog 中无 api.request 记录；worker 记录无 run_id
GREEN pytest backend/tests/integration/test_api.py::test_request_log_carries_the_trace_fields + test_worker.py → 19 passed
冒烟  PORT=8011 python -m app.api.server → /healthz 200，stdout 全部为 JSON 行；
      api.request 含 request_id=req-smoke-json、path=/healthz、status_code=200、latency_ms=2
回归  ruff check backend → All checks passed；pytest -q → 508 passed in 144.48s
```

**已知限制**：`uvicorn.access` 自身的访问行仍是 uvicorn 格式（作为第二行 coexist），且其
`request_id` 为 `req_local`（contextvar 已复位）；如需单一访问日志可在 uvicorn 层关闭 access log；
日志落 stdout 未接入采集/轮转；`latency_ms` 为墙钟毫秒。

### 25.8 OPT-07 登录与创建限流（完成）

**行为**：登录失败按 `(客户端 IP, email)` 计 5 次 / 15 分钟，超限返回 `429 RATE_LIMITED` +
`Retry-After`；创建 run 按 `user_id` 计 30 次 / 60 秒，超限 429 并写
`action=security.rate_limited`、`decision=DENY` 审计；成功登录清空该 key 的失败计数。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/core/rate_limit.py` | `SlidingWindowLimiter`（deque 时间戳 + 可注入 clock；`hit/peek/reset_key/reset/configure`），进程内单例 `get_login_limiter()` / `get_create_limiter()` |
| `app/core/errors.py` | 新增 `RateLimited`（429，携带 `retry_after_seconds`） |
| `app/api/errors.py` | 429 响应加 `Retry-After` 头 |
| `app/api/routes/auth.py` | 登录前 `peek` 拦截；失败 `hit`、成功 `reset_key`；key 含 IP，避免全站被单账号锁死 |
| `app/api/routes/analyses.py` | 创建前 `hit(user)`；超限先审计（不带问题原文）再 429 |

**TDD 证据**：

```text
RED   pytest backend/tests/unit/test_rate_limit.py -q
      6 failed：stub 恒允许，无计数/窗口/retry_after
GREEN pytest backend/tests/unit/test_rate_limit.py -q → 6 passed
RED   pytest backend/tests/integration/test_rate_limit_integration.py -q
      2 failed：第 3 次失败登录仍 401；第 3 次创建仍 202
GREEN pytest backend/tests/integration/test_rate_limit_integration.py -q → 4 passed
回归  ruff check backend → All checks passed；pytest -q → 519 passed
```

**已知限制**：进程内计数（单实例演示；多实例需共享存储，见 Q3）；重启即清零；
`X-Forwarded-For` 未解析（本地演示无反向代理）；限流事件审计只记录 scope，不记录 email/问题内容。

### 25.9 OPT-14 幂等键 / 运行记录 TTL（完成）

**行为**：`python -m app.scripts.purge_old_runs --days N [--dry-run]` 删除超过 N 天的
**终态** run 及其派生数据（events/evidence/claims/reports）与过期幂等键；进行中的 run、
仍有子 run 的父 run、`audit_events` 一律保留。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/services/runs.py` | 新增 `PurgeReport` 与 `purge_expired(retention_days, dry_run)`：`FOR UPDATE SKIP LOCKED` 选出过期终态 run，排除有子 run 的父 run；先删派生表再删 run；幂等键按 `created_at` 或指向待删 run 清理 |
| `app/scripts/purge_old_runs.py` | CLI：`--days`（默认 30）、`--dry-run`，打印计数摘要（不打印 run id） |
| `alembic/versions/0009_retention_delete.py` | 给 `tally_app` 补 `DELETE` 授权（reports/query_evidence/run_events/idempotency_keys/analysis_runs），审计表仍无删除权限 |

**TDD 证据**：

```text
RED   pytest backend/tests/integration/test_purge.py -q
      4 failed：dry-run 计数为 0、真删删除 0 行、审计/幂等键未按预期清理
      （首次运行还暴露权限缺口：permission denied for table reports）
GREEN pytest backend/tests/integration/test_purge.py -q → 6 passed
回归  ruff check backend → All checks passed；pytest -q → 524 passed in 145.43s
```

**测试覆盖**：

- dry-run 只报告不删除；真实清理只删“终态 + 超过窗口”；
- 进行中的 run、近期终态 run 保留；
- 有子 run 的父 run 保留（self-FK 不被破坏）；
- 被删 run 的审计仍存在（合规数据不随业务数据删除）；
- 只清过期幂等键；CLI 输出为计数摘要。

**已知限制**：按 `updated_at` 判断年龄（长期排队但从未更新的 run 不会被删——它是非终态，本就不删）；
清理是单事务，极端大表会长时间持锁，生产应分批；没有定时调度（由运维 cron/手动执行）。

### 25.10 OPT-11 重试退避与调度（完成）

**行为**：reaper 回收心跳过期的 run 时，`available_at` 按 `5s → 10s → 20s → …`（上限 120s）
指数退避，不再 `now()` 立即重试；`run_requeued` 事件与 `analysis.requeued` 审计记录
`attempt` 与 `backoff_seconds`；超过 `MAX_ATTEMPTS` 仍直接 `FAILED`。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/core/backoff.py` | 新增 `retry_backoff_seconds(attempt, base_seconds, max_seconds)`（指数 + 封顶） |
| `app/services/runs.py` `recover_stale` | 回收时写 `available_at = now() + backoff`，事件 payload 增加 `backoff_seconds`，并写 `analysis.requeued`（QUEUED）审计 |
| `app/config.py` + `.env.example` | 新增 `RETRY_BACKOFF_SECONDS`（默认 5）与 `RETRY_BACKOFF_MAX_SECONDS`（默认 120，校验不小于 base） |

**TDD 证据**：

```text
RED   pytest backend/tests/unit/test_retry_backoff.py -q → 4 failed（stub 恒返回 0）
GREEN pytest backend/tests/unit/test_retry_backoff.py -q → 4 passed
RED   pytest backend/tests/integration/test_worker.py::test_stale_requeue_uses_an_exponential_backoff -q
      AssertionError: attempt 1 should back off ~5s, got -0.009898
GREEN pytest backend/tests/integration/test_worker.py -q → 12 passed
回归  ruff check backend → All checks passed；pytest -q → 529 passed in 145.51s
```

**测试覆盖**：首次 5s / 每次翻倍 / 封顶 / attempt≤0 防御；集成断言回收后
`available_at - now()` 落在 3–6s、`claim_next` 立即返回 None（退避生效）、第二次回收为 10s、
事件 payload 与审计 detail 记录 `backoff_seconds`。

**已知限制**：退避只作用于“心跳过期回收”，节点内异常仍是立即终态；
退避表是 2 的幂而非 5/30/120 的固定档位（等价的指数曲线，文档已说明）。

### 25.11 OPT-18 Worker 健康检查与优雅停机（完成）

**行为**：worker 每轮循环刷新 `platform.app_meta.worker_last_poll`；
`python -m app.workers.healthcheck` 在“DB 可连 +（轮询标记新鲜 或 有正在执行的持锁 run）”时退出 0，
否则退出 1；收到 SIGTERM 时停止领取新 run，日志打印 `worker draining`，当前 run 跑完后退出；
Docker `stop_grace_period: 65s` 到点强杀后由 reaper 按阶段恢复。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/workers/health.py` | `record_worker_poll()`（app_meta upsert）、`check()`（DB + 标记年龄 + 活跃 run 心跳）、`main()` |
| `app/workers/healthcheck.py` | Docker healthcheck 入口（`python -m app.workers.healthcheck`） |
| `app/workers/analysis_worker.py` | 每轮写 poll 标记（DB 抖动只告警不退出）；退出前 `worker draining` 日志 |
| `docker-compose.yml` | worker 增加 healthcheck（30s/10s/3 次）与 `stop_grace_period: 65s` |

**TDD 证据**：

```text
RED   pytest backend/tests/integration/test_worker_health.py -q（health 为 stub、worker 未写标记）
      6 failed：缺标记仍 healthy、旧标记仍 healthy、CLI 不返回 1、无 draining 日志
GREEN pytest backend/tests/integration/test_worker_health.py -q → 8 passed
回归  ruff check backend → All checks passed；pytest -q → 537 passed
```

**测试覆盖**：新鲜标记 healthy；无标记且无活跃 run unhealthy；5 分钟前标记 + 上限 60s unhealthy；
执行中的 run（心跳新鲜）在无标记时也算 healthy；CLI 0/1 退出码；空闲循环持续刷新标记；
收到 stop 后打印 `worker draining`。

**已知限制**：健康检查以“进程在轮询或有活跃 run”为准，不检测线程死锁；
停机没有进程内硬超时（交给 Docker 的 `stop_grace_period`）；poll 标记是全局单键，
多 worker 时只保留最后一个写入者（演示单 worker 足够）。

### 25.12 OPT-16 可访问性与错误边界（完成）

**行为**：键盘可完成主流程——`Skip link` 跳到主内容、证据抽屉打开后焦点进入并限制 Tab、
Esc 关闭后焦点归还触发按钮；任意页面渲染异常由 `ErrorBoundary` 兜住（不白屏），
提供“重试 / 返回分析页”。

**实现**：

| 位置 | 变更 |
|---|---|
| `frontend/src/components/ErrorBoundary.tsx` | class 组件：`getDerivedStateFromError` + 重试按钮 + 返回分析页链接；`role="alert"`，不渲染 stack/payload |
| `frontend/src/App.tsx` | `Routes` 外包 `ErrorBoundary` |
| `frontend/src/hooks/useFocusTrap.ts` | 打开时聚焦首个可聚焦元素、Tab/Shift+Tab 循环、卸载时还原触发元素焦点 |
| `frontend/src/components/EvidenceDrawer.tsx` | `ref` + `tabIndex=-1` + `useFocusTrap`（Esc 关闭保留） |
| `frontend/src/components/AppShell.tsx` | `Skip link`（`#main-content`）+ `<main id="main-content" tabIndex={-1}>` |
| `frontend/src/styles/global.css` | `.skip-link` 仅聚焦时可见 |

**TDD 证据**：

```text
RED   cd frontend; npm test
      5 failed（ErrorBoundary 无兜底、抽屉不聚焦/不还原、页面无 skip link）
GREEN cd frontend; npm test → 12 files / 36 tests passed
GREEN cd frontend; npm run build → tsc --noEmit + vite build 成功（JS 382.79 kB）
```

**已知限制**：未做 Lighthouse 全量审计（无浏览器容器），只覆盖键盘/焦点断言；
抽屉焦点陷阱不处理 iframe/Shadow DOM；`ErrorBoundary` 只捕获渲染期异常，
事件处理器与异步错误仍走各自错误态。

### 25.13 OPT-13 渠道下钻面板 + 验证（完成）

**行为**：`GET /api/v1/analyses/{id}` 增加 `drilldown`（`dimension=channel`，5 个渠道的
成交额/单量/占比）；前端新增“渠道构成”卡片（进度条 + 金额 + 占比）；Verifier 增加
`channel_breakdown` 检查：已发布的渠道拆分必须等于**独立 SQL** 的渠道聚合，篡改即
`VERIFICATION_FAILED`。

**实现**：

| 位置 | 变更 |
|---|---|
| `app/domain/channels.py` | 新增渠道标签映射（seed 与 API 共用单一来源） |
| `app/seed/generator.py` | `CHANNELS` 复用 `CHANNEL_LABELS`，避免名称漂移 |
| `app/domain/verifier.py` | 新增 `VERIFY_CHANNEL_BREAKDOWN_SQL`、`verify_channel_breakdown` 查询（第 9 条）、`ExpectedSnapshot.channel_amounts`、`_channel_checks`（逐渠道比对 + 汇总） |
| `app/graph/nodes.py` | `_verify_body` 从 `drill_channel` 证据构造渠道金额并传入 Verifier |
| `app/api/schemas.py` / `routes/analyses.py` | `DrilldownPayload`/`DrilldownRow`；详情接口从已存证据组装（含 share_basis_points、中文标签） |
| `frontend DrilldownPanel` + `AnalysisPage` | 渠道进度条卡片（`role="progressbar"` + aria 值），无数据时不渲染 |

**TDD 证据**：

```text
RED   pytest backend/tests/integration/test_drilldown.py -q
      2 failed：详情无 drilldown 字段；篡改渠道证据后仍 COMPLETED
GREEN pytest backend/tests/integration/test_drilldown.py -q → 2 passed
RED   cd frontend; npm test（面板临时 return null）
      2 failed：找不到“渠道构成”标题与 3 个 progressbar
GREEN cd frontend; npm test → 13 files / 39 tests passed；npm run build 成功（JS 384.40 kB）
回归  ruff check backend → All checks passed；pytest -q → 539 passed in 162.69s
```

**测试覆盖**：5 渠道；金额合计 = KPI 成交额；占比合计 ≈ 100%；按金额降序；
标签非原始 id；篡改 `drill_channel` 证据后 verify 阶段失败且事件 payload 含 `channel`；
无 drilldown 时不渲染、空数组显示空态。

**已知限制**：下钻只暴露 `drill_channel`（region/category 维度已由编译器支持但未发布）；
占比用四舍五入，合计可能与 100.00% 差 0.01–0.02 个百分点；Verifier 的渠道检查只对
“已发布拆分”生效（未发布时不额外查询）——这是有意的成本控制。

### 25.14 OPT-15 报告 PDF 导出（完成）

**行为**：报告展开后出现“打印 / 导出 PDF”按钮，调用浏览器打印（`window.print()`）；
打印样式只保留内容区（隐藏顶栏、页脚、按钮、输入区、历史与抽屉），卡片去阴影、
表格禁止跨页断裂、`@page` 14mm 页边距。服务端零新增依赖。

**实现**：

| 位置 | 变更 |
|---|---|
| `frontend/src/components/ReportPanel.tsx` | 新增打印按钮（`Printer` 图标，`window.print()`） |
| `frontend/src/styles/global.css` | 新增 `@media print` 区块：`@page` 边距、隐藏 chrome、`break-inside: avoid`、`.report` 排版 |
| `frontend/src/styles/print.test.ts` | 结构断言：存在 `@media print`/`@page`、隐藏 `.topbar`/`.page-footer`/`.button-row`、保留 `.report` 与 `break-inside` |
| `frontend/src/components/ReportPanel.test.tsx` | 打印按钮存在且只调用 `print()` 一次 |

**TDD 证据**：

```text
RED   cd frontend; npm test（未加按钮与 @media print）
      ReportPanel 打印用例失败：找不到“打印 / 导出 PDF”按钮；print.test.ts 无 @media print
GREEN cd frontend; npm test → 14 files / 43 tests passed
GREEN cd frontend; npm run build → 成功（CSS 16.58 kB，JS 385.00 kB）
```

**已知限制**：PDF 由浏览器打印对话框生成，分页/页眉页脚取决于浏览器设置，未做服务端渲染；
打印整页内容（含 KPI、差异桥、下钻、报告），未提供“只打印报告”的开关；
无 PDF 自动快照测试（无浏览器容器），只断言样式结构与打印调用。

### 25.15 OPT-17 uv 锁文件 + Docker 分层（完成）

**行为**：提交 `uv.lock`；Dockerfile 先装依赖（`uv sync --frozen --no-install-project`）再复制源码，
只改代码的二次构建 **4.9s**（要求 < 60s）；镜像内 `uv pip check` 全部兼容，API/Worker 容器健康。

**实现**：

| 位置 | 变更 |
|---|---|
| `uv.lock` | 新增，`uv lock` 解析 75 个包（Python 3.12/3.13 均可同步） |
| `Dockerfile` | 单阶段 + uv 依赖层/源码层分离；`RUN pip install uv==0.13.7`；`COPY --chown` 替代 `chown -R /app`（后者每次构建耗时 23s）；CMD 走 `python -m app.api.server`（JSON 日志） |
| `docker-compose.yml` | build args 显式映射 `PYTHON_IMAGE: ${TALLY_PYTHON_IMAGE:-python:3.13-slim}`（此前文档提到但未接线） |
| `.dockerignore` | 已排除 `.venv`/`.uv-cache`/`.tmp` 等 |

**验证（真实 Docker，本机仅有 python:3.12-slim 与 pgvector/pg16）**：

```text
docker compose build api（首次，deps 层新建）        → 47.6s
只改源码（README 也改过，依赖层失效）                → 39.2s
只改源码（依赖层命中 CACHED）                        → 33.2s（chown -R 占 23s）
改为 COPY --chown 后再只改源码                        → 4.9s
docker compose up -d --build api worker              → api healthy / worker healthy
docker compose exec api uv pip check                 → All installed packages are compatible（66 包）
docker compose exec api python -m app.scripts.seed_demo_failures → 3 条演示 run
GET /api/v1/analyses（容器内）                        → runs=5 demo=3；run_demo_blocked=BLOCKED/12 events
docker compose logs api                              → 每行 JSON（api.request 含 latency/status）
docker compose stop worker                           → worker draining → stopped；start 后 healthy
```

**已知限制**：镜像默认 `python:3.13-slim`，本机无外网镜像源时需 `TALLY_PYTHON_IMAGE` 覆盖（Python 3.12 兼容）；
`uv` 版本固定在 Dockerfile（0.13.7）；前端仍由宿主机构建，镜像不含 Node；
`uv.lock` 由单一平台生成，跨平台 wheel 解析未逐一验证。

### 25.16 OPT-12 澄清流程 UI 闭环（完成）

**行为**：`NEEDS_CLARIFICATION` 的 run 详情出现“需要补充信息”表单，展示后端给出的澄清问题；
提交后创建**子 run**（`parent_run_id` + `clarification`），跳转到子 run 并从头执行；
详情展示父子关系链接。演示数据用 OPT-05 的 `run_demo_clarification`，不执行任何攻击/脏数据。

**实现**：

| 位置 | 变更 |
|---|---|
| `frontend/src/components/ClarificationPanel.tsx` | 澄清问题 + 补充说明 textarea + 提交 → `api.createRun({question, period, parent_run_id, clarification})` → 跳转子 run；空输入前端校验 |
| `frontend/src/components/RunRelations.tsx` | 父 run 链接 + 衍生（子）run 链接（来自历史列表匹配 `parent_run_id`） |
| `frontend/src/pages/AnalysisPage.tsx` | 状态为 `NEEDS_CLARIFICATION` 时渲染表单；摘要区渲染关系 |
| `backend`（合同已存在） | `parent_run_id`/`clarification` 字段、父子租户校验、子 run 从 QUEUED→PLANNING 正常执行 |

**TDD 证据**：

```text
RED   cd frontend; npm test（两个组件先以 stub 落地）
      6 failed：无标题/无校验/未调用 createRun/未导航/无父链接
GREEN cd frontend; npm test → 16 files / 50 tests passed
GREEN cd frontend; npm run build → 成功（CSS 16.85 kB，JS 386.93 kB）
合同  pytest backend/tests/integration/test_clarification.py -q → 1 passed
      （该合同自 P2 已实现，本次补特征测试锁定：子 run 继承 parent、QUEUED 起步、
       worker 执行后 COMPLETED，父 run 保持 NEEDS_CLARIFICATION，子 run 有 analysis.create 审计）
回归  ruff check backend → All checks passed；pytest -q → 540 passed
```

**已知限制**：演示用父 run 是预置的 `run_demo_clarification`（mock PlanSpec Agent 不会自发要求澄清）；
子 run 的 question 由“原问题 + 补充说明”拼接，未把 clarification 作为独立字段写入 LLM prompt；
父子关系只在详情显示，未提供“全部子 run”分页（用最近 8 条历史匹配）。

### 25.17 OPT-20 测试覆盖补齐（完成）

**行为**：后端覆盖率 90% → **93%**（4037 条语句，缺 284）；新增测试覆盖 worker/reaper 入口、
循环容错、健康检查边界、SPA 托管、SQL 安全辅助、prompt 加载、Guard 边界与数字白名单分支；
CI 增加覆盖率门槛（`--cov-fail-under=92`）与审计链自检步骤。

**新增测试**：

| 文件 | 覆盖点 |
|---|---|
| `tests/unit/test_worker_entrypoints.py` | `analysis_worker.main` / `reaper.main` 信号接线与退出；循环内异常不退出、`worker draining` 日志 |
| `tests/unit/test_sql_safety.py` | `sql_literal` 标量/时间/转义、`bind_for_parsing` 缺失参数与列表解包、`literal_matches` |
| `tests/unit/test_prompt_loader.py` | prompt 读取/缓存/缺失报错/`render_prompt` |
| `tests/unit/test_api_server.py` | `app.api.server.main` 安装 JSON 日志、`log_config=None`、HOST/PORT 环境 |
| `tests/unit/test_policy_guard.py`（追加 9 条） | `SELECT *`、未知别名、CTE 外列、禁用函数、缺 tenant 参数、JOIN 传递租户过滤、成本估算缺失 fail closed |
| `tests/unit/test_numbers.py`（追加 3 条） | 非法 token、int/str 归一化、`allows_all` |
| `tests/integration/test_worker_health.py`（追加 4 条） | DB 不可用、标记不可读、旧标记 + 正在执行、`WORKER_HEALTH_MAX_AGE_SECONDS` |
| `tests/integration/test_api.py`（追加 1 条） | 构建产物 SPA 托管 + `/api/*` 404 |
| `tests/integration/test_demo_failures.py`（追加 1 条） | 演示 run CLI 输出 |
| `tests/integration/test_clarification.py`（新增） | 子 run 合同特征测试 |
| `frontend/src/pages/LoginPage.test.tsx`（追加 2 条） | 登录成功跳转、凭证失败留在表单 |

**验证**：

```text
pytest --cov=app --cov-report=term-missing -q
  → 575 passed in 182.85s；TOTAL 4037 语句 / 284 缺失 / 93%
ruff check backend → All checks passed
cd frontend; npm test → 16 files / 52 tests passed；npm run build 成功
```

**已知限制**：`run_eval.py`（43%）等评测脚本仍低覆盖（需要完整评测运行，CI 里用 `--limit 3` smoke）；
`app/api/server.py` 只测参数接线，未在测试里真正拉起 uvicorn；
覆盖率门槛 92% 基于本机 PostgreSQL + mock LLM，真实 Key 场景不纳入 CI。

### 25.18 OPT-19 类型检查与 OpenAPI 类型生成（完成）

**行为**：`mypy`（strict）覆盖 `backend/app/core`、`backend/app/domain`、`backend/app/api`
（42 个文件，0 错误）并写进 CI；`python -m app.scripts.dump_openapi` 导出 `frontend/openapi.json`，
`npm run types:openapi` 生成 `frontend/src/api/generated.ts`，使手写类型的漂移可见。

**实现**：

| 位置 | 变更 |
|---|---|
| `pyproject.toml` | dev 依赖加 `mypy>=1.13`；`[tool.mypy]` strict + `mypy_path=backend` + 三个核心包 |
| `uv.lock` | 重新锁定（新增 5 个包） |
| `backend/app/api/routes/analyses.py` | `_claim(claim: dict[str, Any])` 补类型参数 |
| `backend/app/domain/executor.py` | `cursor.description or ()` 显式空值处理（psycopg 类型） |
| `backend/app/domain/sql_safety.py` | `literal_matches` 返回 `bool(...)`（消除 Any 返回） |
| `backend/app/scripts/dump_openapi.py` | 新增：`app.openapi()` → JSON（13 条路径） |
| `frontend/package.json` | dev 依赖 `openapi-typescript`；脚本 `types:openapi` |
| `frontend/openapi.json` / `frontend/src/api/generated.ts` | 生成并提交（参考类型，UI 仍用手写类型） |
| `.github/workflows/ci.yml` | 新增 `mypy` 步骤 |

**验证**：

```text
mypy（配置：core + domain + api）      → Success: no issues found in 42 source files
uv lock                                → Added mypy 2.4.1 + 4 packages
python -m app.scripts.dump_openapi     → wrote frontend/openapi.json (13 paths)
cd frontend; npm run types:openapi     → openapi.json → src/api/generated.ts (31.8 KB)
cd frontend; npm run build / npm test  → 成功 / 52 tests passed
ruff check backend                     → All checks passed
```

**与手写类型的差异（生成结果 vs `src/api/types.ts`）**：

- 生成类型对带默认值的字段用可选（`bridge?`、`kpis?`），手写类型是非可选的 `| null`；
- `bridge`/`verification` 在 OpenAPI 里是 `dict[str, Any]`，生成成 `Record<string, unknown>`，
  手写类型给出 `BridgeRow[]`/`Verification` 的强类型；
- 枚举（run status）在生成类型里是 `string`，手写类型是联合字面量。
  结论：生成文件作为**契约参考**，UI 继续用手写强类型；漂移由脚本随时可复现。

**已知限制**：CI 只跑 mypy，不校验生成类型是否过期（需要同一 job 同时有 Python + Node，
本轮未接线）；未把 `generated.ts` 接入运行时；mypy 只覆盖三个包，`graph/services/workers/llm`
仍是非 strict（后续可按模块扩展）。

### 25.19 OPT-02 真实 DeepSeek 验证（部分完成，2026-11-26 下午）

**背景**：第一轮（凌晨）因无 Key 未开始；午后用户补全 `DEEPSEEK_API_KEY`，本轮完成真实调用验证。

**配置修正**：

- 原 `.env` 的 `DEEPSEEK_MODEL=deepseek-v4.1-flash` 不是有效模型名（API 返回
  400：supported names are `deepseek-flash`, `deepseek-v4-pro`）；改为 **`deepseek-flash`**；
- 新增 `DEEPSEEK_MAX_TOKENS`（默认 1024）限制输出长度，避免长文本拖慢/放大成本；
- DeepSeek 客户端改为 `max_retries=0`：重试策略只由应用的 JSON 校验循环控制，避免 SDK 重试放大延迟。

**新增测试**（`backend/tests/llm/test_live_deepseek.py`，`llm` marker，CI 排除）：

| 用例 | 真实结果 |
|---|---|
| Planner 返回 schema 合法计划 | ✅ 无 fallback；period/buckets/metrics 正确；prompt=721 / completion=320 tokens；2.7s |
| QuerySpec Agent 产出核心查询 | ✅ intent 含 `control_totals` / `difference_bridge`，period 全为 2026-10 |
| Report Writer + 数字白名单 | ✅ 契约成立：模型草稿出现 `8,612,000.00` 等未验证数字时被白名单**拒绝**（`VerificationFailed`），不会发布 |

```text
pytest -m llm -q → 3 passed in 24.28s（LLM_PROVIDER=deepseek）
ruff → All checks passed；mypy → 42 files clean
```

**白名单改进（真实模型暴露的合理缺口）**：

- 允许已验证金额的**绝对值**（正文常写“少 372,000 元”，符号已在措辞里）；
- 允许 bucket 数量（“五类差异”的 `5`）；
- 允许 0–10 的小整数作为**排版序号**（`1.`/`2.` 列表），大额/百分比仍严格拒绝；
- 修复实现 bug：`values.extend(abs(v) for v in values)` 在迭代中扩展同一列表导致**死循环**
  （真实调用 probe 暴露，已改为先取快照 `[... for v in values]`）。

**已知限制 / 未完成**：

- 完整 20 题真实评测（`run_eval` 的 provider 参数与成本回填）**未做**：本轮时间窗口不足，
  且模型在报告环节会编数字，需先调整报告 prompt 或加重试策略再跑全量；
- 真实模型成功率/成本尚无统计数据，README 仍只声明 mock 评测；
- `deepseek-flash` 为当前可用模型；`deepseek-chat` 亦可调用（probe 通过）。

### 25.20 OPT-02 真实模型全量评测（完成）

**行为**：`python -m app.scripts.run_eval --provider deepseek` 用真实 DeepSeek 跑完 20 道
标准题 + 12 个对抗用例；结果写入 `eval/report-real.{json,md}`，**不覆盖** mock 基线
`eval/report.{json,md}`；记录 token、调用数、P95；成本在配置单价后自动回填。

**实现**：

| 位置 | 变更 |
|---|---|
| `run_eval.py` | 新增 `--provider`、Settings 覆盖、`UsageMeter`（统计 planner/queryspec/report 三类调用）、真实结果独立输出、成本计算、按 purpose 调用数、动态说明文字 |
| `app/domain/queryspec_agent.py` | LLM 自选 query_key 归一化为 `control_totals/bridge/drill_channel`；drilldown 维度过滤（去掉 compiler 不支持的 `bucket`）；缺失 drilldown 时补默认规格 |
| `app/domain/verifier.py` | 分维度独立复算：`channel`/`region` 各自 SQL，检查名 `{dimension}_breakdown`；无独立 SQL 的维度（category/segment）跳过 |
| `app/graph/nodes.py` | 从 `query_specs` 取 drilldown 维度传给 Verifier |
| `api/routes/analyses.py` + `domain/channels.py` | drilldown 维度按前缀识别、region/渠道中文标签 |
| prompts | planner：期间已知时不要澄清；queryspec：按 intent 严格约束字段形状；report：逐字复制金额、禁止万/亿与样本条数 |
| `config.py` | `DEEPSEEK_PRICE_INPUT_PER_M_CNY` / `..._OUTPUT...`（默认 0 = 未配置，不编造成本） |

**实测（最终一轮，2026-11-26 19:25 本地 PostgreSQL 16）**：

```text
standard=19/20  attacks=12/12  p95=25,843 ms  residual=0
provider=deepseek · model=deepseek-flash
llm_calls=50（planner 18 / queryspec 17 / report 15）
tokens: prompt=44,685 · completion=32,255
cost: 未配置单价（未回填）
```

失败 1 例：Q02 的报告草稿把金额写坏（`-¥180…`），被数字白名单拒绝并进入
`VERIFICATION_FAILED`——这是安全门按设计工作，不是静默放过。

**迭代过程（真实模型暴露的问题）**：

1. 首轮全量 18/20：Q14 `channel_breakdown` 失败——模型选了 **region** 维度，而 Verifier
   硬编码按 channel 复算；Q18 规划器对“这份对账结果”过度澄清；
2. 修复后（维度化 Verifier + planner prompt）→ 20/20，但 QuerySpec 真实调用其实在
   **静默 fallback**（schema 校验失败 2 次）；
3. 强化 queryspec prompt 后真实 QuerySpec 生效 → 18/20（报告写入样本条数被拒）；
4. 再收紧 report prompt（禁止样本条数/推论数字）→ **19/20**。

**已知限制**：

- token 统计来自成功的 provider 调用，失败重试的 token 不计入（真实成本略高于报告值）；
- 未配置单价，成本列仍为“未配置”；
- P95 25.8s 超过 15s 目标（真实模型报告生成耗时），mock 基线 P95 仍为 4.6s；
- QuerySpec 仍有 1/18 次 schema 校验失败并 fallback（重试一次后仍不合规）；
- 真实模型稳定性有限：数字/格式偶发不合规，白名单会拒绝，需要人工或更强约束。

### 25.21 OPT-21 Verifier bucket 三合一（完成，2026-11-26）

**行为**：一次 Verifier 只发一条 bucket 校验 SQL，覆盖 refund/fee/rounding 三类流水；没有流水的 bucket 仍按 0 与 claim 比对。

**问题证据**：

- 原 `Verifier.build_queries()` 对 refund/fee/rounding 各发一条 `VERIFY_LEDGER_BUCKET_SQL`，只有 `entry_type` 参数不同，同一份 CTE 重算三遍；
- 该 SQL 用 `ROW_NUMBER()` 算 `occurrence`，而 `occurrence = 1` 没有统计信息，规划器估 `rows=1`，把 `timing` 的 `NOT EXISTS` 计划成 nested loop；
- 本机 EXPLAIN：`Rows Removed by Join Filter: 9,458,775`；三条实测 **1,392 / 1,815 / 1,316 ms**。

**实现**：

| 位置 | 变更 |
|---|---|
| `VERIFY_LEDGER_BUCKETS_SQL` | 用 `MIN(id)` 按 `(order_id, entry_type, COALESCE(source_batch_id,''))` 去重替代 `ROW_NUMBER()`；`revenue_orders` 直接 join；`GROUP BY entry_type` 一次返回三类 bucket |
| `BUCKET_BY_ENTRY_TYPE` | 替换原 `ENTRY_TYPE_BY_BUCKET`，映射方向改为 `entry_type -> bucket` |
| `Verifier.build_queries()` | 7 条 → 5 条（control / timing / duplicate / breakdown / buckets） |
| `Verifier.verify()` + `_bucket_rows_by_bucket()` | 分组行映射回 `verify_refund/fee/rounding`；缺行补 `0/0`，避免缺组时跳过检查 |
| 测试 | 新增 `backend/tests/unit/test_verifier_buckets.py`（2 条）与 `test_verifier_checks_a_bucket_that_has_no_ledger_rows` |

**实测**：

```text
原三条 bucket SQL：1,392 + 1,815 + 1,316 = 4,523 ms
合并后 1 条：20 ms（同一 seed 数据，返回值与 eval/golden.json 一致）
mock 评测：20/20、12/12、P95 4,640 → 556 ms、residual 0
全量 pytest：590 passed（新增 3 条），耗时 2:25 → 50.85s
pytest --cov=app：92%（3844/4168 行）；ruff / mypy：通过
```

**为什么不是“加个索引”**：慢在行数估算（窗口函数输出无统计信息）导致的 nested loop，不是缺索引；`MIN(id)` 去重让规划器能走 hash join，这是本次收益的来源。

**已知限制**：

- bucket 的三类 `entry_type` 现在硬编码在 SQL 内；新增 bucket 时必须同步 SQL 与 `BUCKET_BY_ENTRY_TYPE`；
- `MIN(id)` 去重依赖 `finance_ledger.id` 主键唯一且顺序等价于原 `ROW_NUMBER() ... ORDER BY id`，与原语义一致。

### 25.22 OPT-22 恢复时持久化 QuerySpec（完成，2026-11-26）

**行为**：`query_plan` 阶段完成时把完整 QuerySpec 列表写入该阶段的 `run_events.payload_json`；`build_state` 在恢复时回填，使崩溃后的 run 继续使用 LLM 选择的查询规格，而不是硬编码的 fallback。

**问题证据**：

- `build_state` 原先把 `query_specs` 固定成 `[]`；
- `_compiled_from_state` 在为空时回退到 `_fallback_specs`，只有 control_totals / bridge / drill_channel 三条，且 drilldown 固定 `channel`；
- `_summarize(query_plan)` 只存 `query_keys`，spec 本身没有落库；
- 后果：Q14「按区域拆解」如果在 query_plan 之后崩溃，恢复会改用 channel 重跑；`_drilldown_dimension` 也从空的 specs 退回 channel，Verifier 会按 channel 复算，run 仍可能 `COMPLETED`——属于静默答错维度。

**实现**：

| 位置 | 变更 |
|---|---|
| `graph/nodes.py::_summarize` | `query_plan` 的 `stage_completed` payload 增加完整 `query_specs`，同时保留 `query_keys` |
| `graph/workflow.py::build_state` | 用 `latest_stage_payload(run_id, STAGE_QUERY_PLAN)` 回填 `query_specs`；缺失或非列表时保持空，兼容改动前的旧 run |
| `tests/integration/test_resume_specs.py` | 新用例：region 规格 → compile 阶段模拟崩溃 → 恢复时 query_plan 不得重跑、evidence 维度值为 `r-*`、run 最终 COMPLETED |

**实测**：

```text
pytest backend/tests/integration/test_resume_specs.py -q → 1 passed
pytest -q → 594 passed, 3 deselected (50.63s)
run_eval → 20/20、12/12、P95 572 ms、residual 0
ruff → All checks passed；mypy → 42 files clean
```

**已知限制**：

- 改动前已完成 query_plan 的旧 run 没有 `query_specs`，恢复仍走 fallback；这是向后兼容，不影响新 run；
- 事件 payload 增加约 1 KB；`/events` 会返回结构化 specs（不含 PII）。

### 25.23 PII 扫描误报（修复，2026-11-26）

**现象**：OPT-22 复跑 20 题时 Q14 变成 `VERIFICATION_FAILED`，报告阶段报 `report contains PII (cn_mobile)`。实际报告模板里的快照哈希 `a251...19180195249...` 含 11 位连续数字，被手机号正则当成 PII，合法报告被拒；每次 run 有约 0.5% 概率踩中，足以随机把 20/20 变成 19/20。

**修复**：手机号/身份证号边界从 `(?<!\d)`/`(?!\d)` 改为 `(?<![0-9A-Za-z_])`/`(?![0-9A-Za-z_])`。独立 PII 值由非字母数字界定；哈希/标识符内部的数字串不再误报；中文紧贴（`联系电话13800138000请勿外传`）仍可识别。

**测试**：

- 新增 3 条：snapshot 哈希不报、拉丁字母包裹的数字串不报、中文紧贴手机号仍报；
- `pytest backend/tests/unit/test_pii.py backend/tests/integration/test_report_pii.py → 17 passed`。

**已知限制**：紧贴拉丁字母的手机号（如 `phone13800138000`）不再识别；正常报告与提示中的手机号由中文、空格或标点界定，已由测试覆盖。

### 25.24 OPT-23 compose 部署 reaper（完成，2026-11-26）

**行为**：`docker compose up` 默认启动 `reaper` 服务，周期性把心跳过期的 run 改回 `QUEUED`；worker 被 OOM/SIGKILL 后，run 不再永久停在 `RUNNING`。

**问题证据**：

- compose 只有 `db/api/worker/seed` 四个服务；`recover_stale` 的唯一调用方是 `Reaper`（`app/workers/reaper.py:31`）；
- worker 只领 `QUEUED`（`RunService.claim_next`），被 kill 的 run 处于 `PLANNING/EXECUTING/...`，永远领不到；
- 容器重启只能恢复 worker 进程，不会把 `RUNNING` 改回 `QUEUED`；SIGKILL 演练当时是手工跑 reaper，部署形态里没有这一步。

**实现**：

| 位置 | 变更 |
|---|---|
| `docker-compose.yml` | 新增 `reaper`：同 `tally-api:local` 镜像、`python -m app.workers.reaper`、依赖 `db`/`api` healthy、`restart: unless-stopped`、15s 停机宽限、不暴露端口 |
| `tests/unit/test_compose_services.py` | 3 条部署契约：服务存在且与 worker 同镜像/命令、依赖条件、共享应用环境；禁止 profile/ports |
| `tests/integration/test_reaper.py` | claim → 模拟心跳过期 → `Reaper.run_once()` → `QUEUED`（无锁、有事件）→ 第二个 worker `attempt=2` 完成 |

**实测**：

```text
pytest backend/tests/unit/test_compose_services.py backend/tests/integration/test_reaper.py -q → 4 passed
docker compose config --quiet → 通过（服务被解析）
pytest -q → 598 passed, 3 deselected (51.41s)
ruff / mypy → 通过
```

**已知限制**：

- reaper 没有 healthcheck（无请求路径可探活）；`restart: unless-stopped` 覆盖进程退出，但挂起（hang）仍不会被发现。下一步可加 `reaper_last_poll` 标记与 healthcheck CLI；
- 本会话 Docker API 不可用，未执行真实容器 kill 演练；`docker compose config` 验证装配，状态迁移由真实 PostgreSQL 集成用例覆盖；
- compose 仍未进入远端 CI 的 `docker compose build/up` 冒烟（CI 无 Docker job）。

### 25.25 OPT-24 数字白名单归一化 + 报告回退（完成，2026-11-27）

**行为**：数字白名单先做 NFKC 归一，再按「非字母数字边界」抽取完整数字（含小数、指数、中文单位、全角）；报告 LLM 草稿命中未验证数字时，先带反馈重试一次，仍失败则发布确定性模板，run 保持 `COMPLETED`，并记录 `attempts` 与 `rejected_numbers`。

**问题证据（OPT-24 前的实测）**：

```text
"差额为8792000.00元"   → 抽不出 token（完全绕过白名单）
"成交额 8792000.99元"  → 只抽出 8792000（小数部分被丢弃后放行）
"少372万元"            → 抽不出 token（10 倍数量级错误可绕过）
"成交额为8,792,000元"  → 抽出 "792"（正确数字被误杀）
```

真实评测 Q02 的失败也是报告金额格式损坏被白名单拒绝后整单 `VERIFICATION_FAILED`（19/20）。

**实现**：

| 位置 | 变更 |
|---|---|
| `domain/numbers.py` | NFKC；边界 `(?<![0-9A-Za-z_.])` / `(?![0-9A-Za-z_])`；小数与 `e/E` 指数；`十百千万亿` 后缀换算（支持 `百万`、`千万` 等组合）；去掉 `元`、千分位、全角符号 |
| `domain/report.py` | `max_attempts=2`；未知数字 → 把 token 回喂给模型重试；仍失败 → 确定性模板；`ReportOutcome` 增加 `attempts` / `rejected_numbers`；raw HTML 仍直接抛错 |
| `graph/nodes.py` | `structured.report_writer` 与 report 事件记录 `attempts` / `rejected_numbers` / `llm_error` |
| 测试 | `test_numbers.py` 增加 7 条；`test_report_writer.py` 改为「重试一次→回退」并新增重试成功用例；新增 `test_report_fallback.py` 集成用例 |

**实测**：

```text
pytest backend/tests/unit/test_numbers.py backend/tests/unit/test_report_writer.py -q → 28 passed
pytest backend/tests/integration/test_report_fallback.py backend/tests/integration/test_report_pii.py -q → 2 passed（PII 仍硬拒）
pytest -q → 607 passed, 3 deselected (54.74s)
python -m app.scripts.run_eval → 20/20、12/12、P95 717 ms、residual 0
ruff / mypy → 通过
```

**安全边界**：

- 发布出来的报告数字仍必须命中已验证 claim 白名单；回退模板的数字直接来自 `DifferenceBridge`，不经过 LLM；
- raw HTML 与 PII 仍是硬失败（不降级、不回退），原有 `test_report_pii.py` 两条用例保持不变；
- 回退不改变 claim/审计链，只在报告的结构化元数据里记录被拒数字（纯数字，无 PII）。

**已知限制**：

- 中文数字（`三百七十二万`）不解析；提示词仍禁止这种写法；
- 紧贴拉丁字母的数字（`USD100`）不再抽取，避免哈希/标识符误报；正常报告使用 `¥`、中文或空格分隔；
- 模型未引用控制总额（`_cites_control_totals` 失败）仍直接回退，不重试；
- 真实 DeepSeek 未重跑：Q02 预期从 `VERIFICATION_FAILED` 变为「回退后完成」，但未实测，不写进真实成绩。

### 25.26 OPT-25 PlanSpec Agent 合并（完成，2026-11-27）

**行为**：`plan` 阶段一次 LLM 调用同时产出 `AnalysisPlan` 与 `QuerySpec[]`；`query_plan` 阶段改为确定性校验/归一化，不再调用 LLM。每次 run 的 LLM 调用从 3 次降到 2 次。

**架构变更（用户确认）**：`agent.md §3.1` 的「3 个 LLM 节点」改为「2 个：PlanSpec Agent、Report Writer」；docs/01、docs/02、docs/04 同步。QuerySpec 的 schema 校验、key/维度归一化仍是确定性逻辑。

**问题证据**：真实评测 `llm_calls=50`（planner 18 / queryspec 17 / report 15）；P95 25,843 ms，其中 3 次串行调用约 21 s。合并后少一次往返。

**实现**：

| 位置 | 变更 |
|---|---|
| `domain/plan.py` | 新增 `PlanWithSpecs`（`plan` + `specs`），删除旧的 `QuerySpecList` |
| `domain/plan_spec_agent.py` | 新组件：一次 `generate_json(purpose="plan_spec")`；plan/spec 校验；plan 有效但 specs 无效时只回退 specs；`validate_specs` 归一化后按 canonical key **去重（first-wins）**，供 `query_plan` 复用；删除 `planner.py` / `queryspec_agent.py` |
| `llm/prompts/plan_spec.md` | 合并 planner + queryspec 约束；删除旧 prompt 文件 |
| `graph/nodes.py` | `plan` 持久化 `plan` + `query_specs`；`query_plan` 只做确定性校验；`plan_meta` 记 `spec_count` |
| `graph/workflow.py` | 恢复时优先 `query_plan` payload，其次 `plan` payload |
| `llm/mock.py` | 默认输出 `PlanWithSpecs` |
| `scripts/run_eval.py` | 澄清用例改覆盖 `plan_spec_agent`；meter 统计 `plan_spec` / `report` 两类调用 |

**测试**：

- 新增 `tests/integration/test_plan_spec_stage.py`：`plan` 事件携带 specs，`query_plan` 复用同一份；
- `tests/integration/test_resume_specs.py` 新增「plan 后崩溃 → 从 plan payload 恢复 region specs」，并验证恢复时不再调用 `plan()`；
- `tests/unit/test_plan_spec_agent.py`：单次调用、fallback、澄清、key/维度归一化、重复 drilldown 去重（first-wins）、period 变更拒绝；
- `tests/llm/test_live_deepseek.py`：Planner + QuerySpec 两条合并为一条 PlanSpec 真实用例；真实模型会返回
  channel + category 两条 drilldown，去重后第一条生效。

**实测**：

```text
pytest -q → 610 passed, 2 deselected (55.75s)
pytest -m llm -q（LLM_PROVIDER=deepseek）→ 2 passed (9.89s)
run_eval → 20/20、12/12、P95 576 ms、residual 0
llm_calls=36（plan_spec 18 / report 18；合并前 54）
ruff / mypy → 通过
```

**已知限制**：

- 合并后单次输出更大（plan + specs），schema 校验失败会整体回退；真实模型已跑 2 条 smoke，但全量 20 题未重测；
- 旧 run 的 `plan` payload 不含 specs（OPT-22 的 `query_plan` payload 有），恢复仍兼容；
- `query_plan` 保留为独立阶段（UI/事件/恢复不变），只是不再调用 LLM；
- 真实 P95 预期减少约一次调用，但未实测，不把 mock 数字当真实成绩。

### 25.27 OPT-26 前端状态隔离 / 轮询降载 / 静态资源缓存（完成，2026-11-27）

**行为**：

1. **切 run 不串台**：`ReportPanel` 在 `runId` 变化时重置，并只在 `report.run_id === runId` 时渲染；
   `EvidenceDrawer` 在 `queryKey` 变化时清空，并只在 `evidence.query_key === queryKey` 时渲染；
   `AnalysisPage` 切 run 时关闭证据抽屉。
2. **轮询降载**：`runId` 变化立即清空旧 `detail`；页面隐藏时不发请求，`visibilitychange` 可见后立即恢复；
   失败按 2s → 4s → 8s → 15s 指数退避；终态停止轮询。
3. **静态资源**：`/assets` 的哈希文件返回 `Cache-Control: public, max-age=31536000, immutable`；
   SPA shell 返回 `no-cache`；`GZipMiddleware` 压缩 ≥500 B 的响应。
4. **登录深链**：`next` 允许 `/analysis`、`/governance`、`/evaluation`；拒绝绝对 URL 与 `//` 协议相对 URL。

**实现**：

| 位置 | 变更 |
|---|---|
| `main.py` | `ImmutableStaticFiles`；`GZipMiddleware(minimum_size=500)`；SPA shell `Cache-Control: no-cache` |
| `useRunPolling.ts` | runId 切换清空、visibility 暂停/恢复、指数退避、终态停止 |
| `ReportPanel.tsx` / `EvidenceDrawer.tsx` | runId/queryKey 变化重置 + 渲染期归属校验 + 请求序号防旧响应 |
| `AnalysisPage.tsx` | 切 run 关闭证据抽屉 |
| `LoginPage.tsx` | `safeNextPath` 允许三类页面，拦截外部 URL |
| 测试 | 前端 +7（ReportPanel 1、EvidenceDrawer 1、polling 3、Login 2）；后端 +3 静态资源契约 |

**实测**：

```text
cd frontend; npm test → 66 passed（17 files）
cd frontend; npm run build → 成功；JS 388.61 kB / gzip 123.71 kB
pytest backend/tests/unit/test_static_assets.py -q → 3 passed
pytest -q → 613 passed, 2 deselected (53.19s)
ruff / mypy → 通过
```

**已知限制**：

- 未做路由级 `React.lazy`；gzip 只降低传输体积，解析/执行成本不变，`react-markdown` 仍在主 chunk（约 43%）；
- 缓存策略只覆盖 `/assets`；`index.html` 由 SPA fallback 返回 `no-cache`；
- 轮询仍是 1s 基础间隔（终态停止），没有改为 SSE（docs/06 Q6 维持不做）；
- 登录深链白名单是静态列表，新增页面需同步。

### 25.28 OPT-27 安全默认值（完成，2026-11-27）

**行为**：

1. **JWT 启动校验**：空 `JWT_SECRET` 在所有环境都被拒绝；非 `development/local/test` 环境必须换掉默认开发密钥且长度 ≥32，否则 `Settings` 启动即 `ValidationError`。
2. **审计强制本租户**：`GET /api/v1/audit` 的 `tenant_id` 参数只能等于 JWT 租户；传其他租户返回 403，查询永远按 `user.tenant_id` 过滤。
3. **登录失败留痕**：密码错误 / 账号停用 / 未知邮箱写 `auth.login_failed`（`DENY`）；登录被限流写 `security.rate_limited`（`resource=auth.login`）。审计只记原因类型，不记密码或原始邮箱。

**问题证据**：

- `config.py` 的默认 JWT 密钥是公开串，且 `app_env` 从未参与校验；用默认串可签出任意租户的 admin token；
- `/audit` 把 query 参数原样传给 `AuditService.list`，acme admin 可读 globex 审计；
- 登录失败只 `limiter.hit`，不写审计；被限流也不写审计，暴力破解在唯一可信账本里不可见。

**实现**：

| 位置 | 变更 |
|---|---|
| `config.py` | `DEFAULT_DEV_JWT_SECRET` / `LOCAL_APP_ENVS`；`_jwt_secret_is_safe_outside_local` 校验空值、默认值、长度 |
| `api/routes/audit.py` | `tenant_id` 与 JWT 不一致 → `ForbiddenError`；查询固定 `user.tenant_id` |
| `services/auth.py` | 失败分支写 `auth.login_failed`（已知用户带 tenant/actor，未知邮箱用 `unknown`），不写邮箱/密码 |
| `api/routes/auth.py` | 登录限流写 `security.rate_limited`（`resource=auth.login`） |
| 测试 | `test_config.py` +5；`test_auth_audit.py` 新增 2；`test_audit_api.py` 跨租户改为 403；限流测试补审计断言 |

**实测**：

```text
pytest backend/tests/unit/test_config.py -q → 17 passed
pytest test_audit_api.py test_auth_audit.py test_rate_limit_integration.py -q → 29 passed
pytest -q → 621 passed, 2 deselected (52.97s)
ruff / mypy → 通过
```

**已知限制**：

- 未知邮箱的失败审计使用 `tenant_id="unknown"`，租户 admin 看不到；要跨租户查看需要独立的平台角色/scope（未实现）；
- 每次登录失败多一次审计事务；暴力破解仍受进程内限流约束（单实例，已知限制）；
- compose 的 `APP_ENV=local` 仍使用默认开发密钥（本地演示）；生产部署必须设置 `APP_ENV=production` 并覆盖 `JWT_SECRET`；
- 未做 JWT 撤销/登出黑名单、安全响应头（CSP/HSTS 等），不在本任务范围。

### 25.29 OPT-28 性能索引 + purge 分批（完成，2026-11-27）

**行为**：新增 7 个索引覆盖 reaper/健康检查/purge/运行历史/审计/幂等键/阶段事件的实际查询路径；`purge_expired` 改为每批 `batch_size`（默认 500）一个事务，避免单事务长时间持锁；CLI 增加 `--batch-size`。

**问题证据**：

- reaper 每 30s 按 `heartbeat_at` 扫全表；worker 健康检查按 `locked_by/heartbeat_at` 扫全表；
- purge 按 `updated_at` 选行，`parent_run_id` 无索引，删除时的 FK 检查会放大为 O(N²)；
- 运行历史 keyset `(tenant_id, created_at DESC, id DESC)`、审计 `run_id`、幂等键 `created_at`、`latest_stage_payload` 的 `(run_id, stage)` 都缺索引；
- 旧 purge 在一个事务里删完所有过期 run，数据量大时长时间持锁。

**实现**：

| 位置 | 变更 |
|---|---|
| `alembic/versions/0010_perf_indexes.py` | 7 个索引：`idx_runs_heartbeat_locked`、`idx_runs_terminal_updated`、`idx_runs_parent`、`idx_runs_tenant_created_id`、`idx_audit_run_id`、`idx_idem_created_at`、`idx_run_events_run_stage`；前三个带部分谓词；同时移除被复合索引覆盖的 `idx_runs_tenant_created` |
| `services/runs.py` | `_expired_run_ids(limit)` 按 `updated_at` 排序 + `LIMIT`；`_delete_runs_batch` 每批删依赖/幂等键/run；`_count_expired_keys` 供 dry-run；`purge_expired(batch_size=500)` 每批一个事务 |
| `scripts/purge_old_runs.py` | `--batch-size`，输出包含 batch_size |
| 测试 | `test_perf_indexes.py` 2 条；`test_purge.py` 新增分批（5 行/batch_size=2）与 batch_size 校验 |

**实测**：

```text
pytest backend/tests/integration/test_perf_indexes.py backend/tests/integration/test_purge.py -q → 10 passed
pytest -q → 625 passed, 2 deselected (53.70s)
pytest --cov=app → 92%（3927/4251 行）
alembic downgrade 0009 && alembic upgrade head → 可回滚/可重建
ruff / mypy → 通过
```

**已知限制**：

- 迁移使用普通 `CREATE INDEX`（在 Alembic 事务内）；生产有流量时应改成 `CREATE INDEX CONCURRENTLY` 并在事务外执行；
- 未做表分区或自动 vacuum；审计表仍无界增长（append-only 设计）；
- purge 每批仍在一个事务里删依赖表和 run，`batch_size` 过大仍会持锁；默认 500，可按数据量调整；
- 父 run 有子 run 时不会被删除（正确行为），需要等子 run 先过期。

### 25.30 OPT-29 评测口径、CI 门槛与文档数字（完成，2026-11-27）

**行为**：`run_eval` 把“对账完成”和“安全拒绝”拆开统计，新增按 kind、P50/P90/P95、fallback 指标；`eval/report.md` 改为完成类 / 拒绝类 / 对抗类三张表；新增 `check_eval_thresholds`（CI 门槛）与 `check_doc_numbers`（README 数字校验）；CI 从 `--limit 3` 改为完整 mock 评测并执行门槛；两个偶发测试改为确定性等待/隔离。

**问题证据**：

- `completion_rate = passed / total`：Q19（不支持期间）与 Q20（澄清）通过也算“完成”，20/20 与真实对账完成率混在一起；
- 报告只有 P95，没有 P50/P90、fallback、按 kind 拆分；
- CI 只跑 `run_eval --limit 3`，不校验指标，评测回归不会失败；
- README/docs/04/docs/05 多处手写 P95（4,640/5,218/556/717/584/576），无法机器校验；
- `test_heartbeat_keeps_a_long_stage_alive` 用固定 sleep + 单次心跳采样；高负载/本机 worker 并发时可能读到过期心跳；
- `test_an_unreadable_marker_is_unhealthy` 与真实 worker 共用 `worker_last_poll`，外部进程会覆盖测试写入的“坏 marker”。

**实现**：

| 位置 | 变更 |
|---|---|
| `scripts/run_eval.py` | `REFUSAL_KINDS`（`unsupported_period` 归为拒绝类，`clarification` 同）；`percentile`（nearest-rank）；`summarize_cases` 输出 `positive_total/passed`、`refusal_total/passed`、`by_kind`、`p50/p90/p95_latency_ms`、`fallback_runs/rate/by_stage`；`run_standard_question` 从 plan/report 阶段 payload 读取 `used_fallback`；`render_report` 三张表并明确“20/20 = 18 完成 + 2 拒绝”；保留 `completion_rate` 等旧字段 |
| `scripts/check_eval_thresholds.py` | 读取 `eval/report.json`：标准题未全过、完成/拒绝分组未全过、对抗未全拦、误杀 > 0、残差 ≠ 0、P95 超预算（mock 2000 ms / 真实 15000 ms）、题数 < 20 任一命中 → exit 1；`--max-p95-ms`/`--allow-partial` 可覆盖 |
| `scripts/check_doc_numbers.py` | README 表格数字与 `eval/report.json` 对比：标准题、完成类、拒绝类、对抗、P95、`llm_calls`（含 plan_spec/report 拆分）、fallback 率；缺失行按失败处理；测试数只打印人工同步提示 |
| `.github/workflows/ci.yml` | 先跑 `check_doc_numbers`（对比已提交基线），再跑完整 `run_eval` + `check_eval_thresholds`；不再用 `--limit 3` |
| `services/eval.py` | API 响应仍是 `dict[str, number]`：过滤 `by_kind`/`fallback_by_stage` 等嵌套组，避免破坏 `EvalSummaryResponse` 与评测页；扁平新字段（`positive_total`、`p50/p90` 等）照常返回 |
| `tests/integration/test_heartbeat_keepalive.py` | `_execute_body` 用 `threading.Event` 闸门保持阶段打开；记录初始心跳后等待“更新的心跳且年龄 < 1.5s”（最多 20s），不再依赖单次固定 sleep；`finally` 释放闸门并 join |
| `tests/integration/test_worker_health.py` | autouse fixture 为每个测试生成独立 `platform.app_meta` key 并 monkeypatch `WORKER_POLL_KEY`，不再与真实 worker 的 `worker_last_poll` 竞争；卸载时删除测试 key |

**实测**：

```text
pytest backend/tests/unit/test_eval_metrics.py backend/tests/unit/test_eval_thresholds.py \
  backend/tests/unit/test_doc_numbers.py -q → 26 passed
pytest backend/tests/integration/test_eval.py -q → 6 passed
pytest backend/tests/integration/test_eval_api.py -q → 5 passed
pytest -q → 653 passed, 2 deselected (70.84s)
pytest --cov=app → 94%（4515 行，254 行未覆盖）
python -m app.scripts.run_eval → standard=20/20 positive=18/18 refusal=2/2
  attacks=12/12 p50=535ms p90=567ms p95=577ms residual=0
  llm_calls=36（plan_spec 18 / report 18）；fallback report=18（mock 预期模板回退）
python -m app.scripts.check_eval_thresholds → PASS
python -m app.scripts.check_doc_numbers → PASS
ruff / mypy → 通过
```

**关键断言**：

- `report.json` 同时保留旧字段（`completion_rate`、`p95_latency_ms`、token 等）与新分组；`EvaluationPage` 不读取新嵌套组；
- `run_eval --limit 3` 也返回完整新字段，且 `llm_calls=6`（3 次 plan_spec + 3 次 report）；
- threshold 脚本对每种失败单独有测试（标准题、完成/拒绝、对抗、误杀、残差、P95 边界、旧 schema、部分报告）；
- doc-check 脚本对每一行缺失或过期都有测试；CLI 退出码 0/1；
- mock 的 Report Writer 文本不引用控制总额，按设计回退到确定性模板，因此 mock fallback=100%；该指标在真实模型下才代表降级率（报告中已注明）。

**已知限制**：

- `check_doc_numbers` 只校验 README 的机器可读行；docs/04 的数字仍为手写，需要人工同步；
- P95 是单次本机测量，CI 每次重跑会有几十毫秒波动；因此 CI 在重跑评测前用已提交的 `report.json` 校验 README；
- 覆盖率从 92% 升到 94%，CI 门槛仍为 92%，未按新基线收紧；
- 只拆分完成/拒绝，不改变 20 题、12 攻击的语料规模；新增标准题不在本轮范围。

### 25.31 OPT-31 真实 DeepSeek 全量复测（完成，2026-11-27）

**行为**：用当前代码（2 个 LLM 节点、报告回退、PlanSpec 合并）对 20 道标准题 + 12 个对抗用例跑一次真实 DeepSeek 全量评测，结果写 `eval/report-real.{json,md}`，不覆盖 mock 基线；按实测回填 README/docs 的真实模型表。

**执行**：

```powershell
$env:PYTHONPATH="backend"
$env:LLM_PROVIDER="deepseek"
python -m app.scripts.run_eval --provider deepseek
```

**实测**：

```text
standard=20/20 positive=18/18 refusal=2/2 attacks=12/12
p50=5814ms p90=7671ms p95=15786ms residual=0
wrote eval/report-real.md and eval/report-real.json

provider=deepseek model=deepseek-flash
llm_calls=19（plan_spec 11 / report 8；只统计成功的调用）
tokens：prompt=26,337 / completion=13,700
fallback：11/18 次完成运行（61.1%）；plan=7，report=11
cost_cny=null（未配置 DEEPSEEK_PRICE_*）
```

**结果分析**：

- 20 题第一次全部通过：Q02「订单系统成交额」走「数字白名单拒绝 → 带反馈重试 → 确定性模板回退」，
  run 保持 `COMPLETED`；Q19/Q20 仍按设计拒绝/澄清；
- plan 阶段在 Q12–Q18 连续 7 次 `LLM_UNAVAILABLE`（`run_events` 只记录错误码，未细分传输/限流/JSON
  校验重试耗尽），因此这 7 题的 plan 使用确定性 fallback；Q01–Q11 的 PlanSpec 真实调用成功；
- report 阶段 11 次回退（Q02、Q07、Q09、Q11、Q12–Q18），其中 Q12–Q18 同时叠加 plan fallback；
  回退保证报告仍引用已验证 claim，不伪造数字；
- P50 5.8s、P90 7.7s、P95 **15.8s**，仍超过 15s 目标；耗时包含失败调用、重试与回退路径；
- 19 次成功调用的 token 只覆盖成功响应，失败调用的 token 未进入统计，因此成本被低估；
  未配置单价，`cost_cny` 保持 null，不估算。

**文档回填**：

| 位置 | 变更 |
|---|---|
| `eval/report-real.json` / `.md` | 新三表格式 + 完成/拒绝拆分 + P50/P90/P95 + fallback |
| `README.md` | 真实模型表改为 20/20（18+2）、P50/P90/P95、19 次调用、fallback 11/18；删除“合并前 19/20、25.8s”叙述 |
| `docs/04-portfolio.md` | 真实模型数字只在口头稿/指标表中引用 mock 时加“mock provider”限定；真实表以 README/report-real 为准 |
| `docs/05` §2.37 | 记录本次命令与输出 |
| `docs/06` §11/§12.1/§12.4 | OPT-31 完成状态与基线更新 |

**已知限制**：

- 单次运行、单机网络；P95 与 fallback 率不可外推为服务端稳定值；
- 7 次 PlanSpec 失败的具体原因没有细分错误码，下一步若继续优化应先记录 provider 的 HTTP/错误类型；
- 成本未配置单价，无法换算人民币；真实模型 20/20 不等于生产可用，fallback 率仍偏高。

### 25.32 OPT-30 Docker 前端多阶段构建 + ESLint/覆盖率门槛（完成，2026-11-27）

**行为**：Dockerfile 增加 `node:20-slim` 构建阶段，从干净源码 `npm ci && npm run build` 后把 `dist` 拷进运行镜像；新增 ESLint flat config 与 `npm run lint`；新增 `@vitest/coverage-v8` 与 `npm run test:coverage` 及阈值；CI 前端 job 增加 lint 与覆盖率门槛。

**问题证据**：

- `Dockerfile` 只 `COPY frontend/dist`，而该目录被 `.gitignore` 忽略；干净 clone 直接 `docker compose build` 会失败，README 要求先手工 `npm ci && npm run build`；
- 仓库没有 ESLint/Prettier 配置，`package.json` 无 `lint` 脚本；CI 前端只跑 `npm test` + `npm run build`；
- 无覆盖率门槛，测试删减不会被 CI 发现。

**实现**：

| 位置 | 变更 |
|---|---|
| `Dockerfile` | 首个 stage `FROM ${NODE_IMAGE} AS frontend`：`npm ci` → 复制 `index.html`/`tsconfig.json`/`vite.config.ts`/`src` → `npm run build`；运行 stage 用 `COPY --from=frontend /ui/dist ./frontend/dist`，不再依赖上下文里的 `frontend/dist` |
| `.dockerignore` | 移除 `frontend/src`；增加 `frontend/dist`、`frontend/coverage`（`frontend/node_modules` 仍忽略） |
| `docker-compose.yml` | 五个 build 服务增加 `NODE_IMAGE: ${TALLY_NODE_IMAGE:-node:20-slim}` |
| `frontend/eslint.config.js` | flat config：`@eslint/js` recommended + `typescript-eslint` recommended + `jsx-a11y` recommended + `react-hooks` 的两条经典规则；`scripts/*.mjs` 声明 Node/浏览器 globals |
| `frontend/package.json` | `lint`、`test:coverage` 脚本；新增 eslint 9 / typescript-eslint / jsx-a11y / react-hooks / `@vitest/coverage-v8` devDependencies |
| `frontend/vite.config.ts` | v8 coverage + 阈值 lines/statements 65、functions/branches 70（按 2026-11-27 实测基线 66.3/74.4/72.1 设定） |
| `.github/workflows/ci.yml` | 前端 job：`npm ci` → `npm run lint` → `npm run test:coverage` → `npm run build`（已有 npm cache） |
| 测试 | 后端 `test_dockerfile_frontend.py` 3 条契约；前端 `src/test/eslint-config.test.ts` 断言未使用变量会被 `@typescript-eslint/no-unused-vars` 命中 |

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/unit/test_dockerfile_frontend.py -q → 3 failed
npx vitest run src/test/eslint-config.test.ts → 1 failed
  Error: Could not find config file.

GREEN（改动后）：
pytest backend/tests/unit/test_dockerfile_frontend.py -q → 3 passed
npx vitest run src/test/eslint-config.test.ts → 1 passed
npm run lint → exit 0（0 problems）
npm run test:coverage → 67 passed（18 files）
  All files 66.28% lines / 74.43% branches / 72.09% functions
npm run build → 388.61 kB / gzip 123.71 kB（与 OPT-26 基线一致）
pytest -q --cov=app → 656 passed, 2 deselected；94%（4515 行 / 254 未覆盖）
```

**已知限制**：

- 本机 Docker Hub 直连不可达；当时未执行 `docker build`，后由 OPT-47/§25.42 的 registry mirror 解决，本地与 CI 构建均通过；
- 覆盖率阈值按当前基线设置，lines/statements 只有 65%，不是 70%；当时 `EvaluationPage` 约 4%（OPT-43 后已到约 75%）；
- ESLint 暂只启用两条经典 hooks 规则，未启用 React Compiler 规则集（会大面积命中现有组件，留待单独任务）；
- `scripts/*.mjs` 只声明 globals，没有做 Playwright 脚本级测试。

### 25.33 OPT-34 安全收口：响应头、请求体上限、DB 端口（完成，2026-11-27）

**行为**：所有 HTTP 响应加 CSP（强制，不是 Report-Only）、`X-Content-Type-Options: nosniff`、
`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`；请求体超过 1 MB 返回 413
（`PAYLOAD_TOO_LARGE`，chunked 也不能绕过）；compose 的 PostgreSQL 端口只绑 `127.0.0.1`；
`.env.example` 标注生产必须覆盖口令/密钥。

**问题证据**：

- 无 CSP / `X-Content-Type-Options` / `Referrer-Policy` / `frame-ancestors`；
- 无请求体大小上限，任意大的 JSON 会进入路由与鉴权；
- compose 把 5432 发布到 `0.0.0.0`，同网段可直连数据库。

**实现**：

| 位置 | 变更 |
|---|---|
| `core/http_security.py` | `SecurityHeadersMiddleware`（`setdefault`，不覆盖路由自定义头）；`BodySizeLimitMiddleware`（先按 `Content-Length` 快速拒绝，再缓冲并按累计字节数拒绝 chunked；超限返回 JSON 413） |
| `main.py` | 在 GZip 之后、应用之前安装 body limit；最后安装 security headers（最外层，错误/413 也带头） |
| `docker-compose.yml` | db 端口 `127.0.0.1:5432:5432` |
| `.env.example` | 增加“生产/共享环境必须覆盖数据库口令、JWT_SECRET、DeepSeek Key”的说明 |
| 测试 | `test_security_headers.py` 6 条（health/SPA/404 头、超限 413、chunked 413、正常 422 不误伤）；`test_compose_services.py` 新增 loopback 端口断言 |

**CSP**：

```text
default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
img-src 'self' data:; font-src 'self'; connect-src 'self'; media-src 'self';
object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
```

`style-src` 需要 `'unsafe-inline'`，因为 `BridgeTable` 与 `DrilldownPanel` 用 inline
`style` 设宽度；构建出的 `index.html` 没有 inline script，只有 `/assets` 的 module 与
stylesheet，所以脚本不需要放开。

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/unit/test_security_headers.py backend/tests/unit/test_compose_services.py -q
  → 6 failed, 4 passed（头缺失/413 未实现/端口 0.0.0.0）

GREEN（改动后）：
pytest backend/tests/unit/test_security_headers.py backend/tests/unit/test_compose_services.py -q
  → 10 passed
pytest -q --cov=app → 663 passed, 2 deselected (74.07s)；94%（4576 行 / 260 未覆盖）
ruff check backend → All checks passed
```

**真实运行验证**：

```text
uvicorn app.main:app --port 8010
GET /healthz → content-security-policy / x-content-type-options / x-frame-options /
               referrer-policy 全部存在且值正确
Chrome headless（--dump-dom --virtual-time-budget=5000）打开 http://127.0.0.1:8010/：
  #root 内渲染出登录页（<h1>登录</h1>、login-card），说明 CSP 未拦截 Vite module script
```

**已知限制**：

- 直接强制 CSP，没有先跑 Report-Only 收集违规；已用 headless Chrome 验证首屏，未覆盖登录后
  报告/证据页的全部交互；`'unsafe-inline'` 只开在 style，未开在 script；
- 请求体上限为 1 MB，缓冲实现假设没有文件上传/流式上传；若未来加大文件接口需改成流式计数；
- 未加 HSTS（本地 HTTP）、未做 Permissions-Policy；PG 只在本机 compose 有 loopback 绑定，
  生产网络隔离仍需部署层保证。

### 25.34 OPT-33 可观测性：ops 指标端点（完成，2026-11-27）

**行为**：新增 admin-only `GET /api/v1/ops/metrics`（scope `platform:ops`），返回租户范围的
队列深度、`runs_by_status`、阶段 P50/P95、LLM 调用/token/fallback、worker/reaper 心跳与
审计链状态；进程内 10 s TTL 缓存；不返回问题原文、SQL、邮箱等 PII。

**问题证据**：

- 只有 JSON 日志与 `/healthz`、`/readyz`；看不到队列深度、各阶段耗时、LLM token/降级率、
  run 结局分布、审计链是否健康；
- 排查真实评测 fallback 时只能手工查 `run_events`，没有统一的只读视图。

**实现**：

| 位置 | 变更 |
|---|---|
| `services/ops.py` | `OpsMetricsService.snapshot(tenant_id)`：队列/状态/阶段延迟/LLM 聚合；`_poll_markers()` 解析 `worker_last_poll*` 与 `reaper_last_poll`；10 s TTL，按 tenant 缓存 |
| `api/routes/ops.py` | `GET /ops/metrics`，`require_scope("platform:ops")`；模块级单例复用缓存 |
| `api/schemas.py` | `OpsMetricsResponse`（队列、状态、延迟、token、fallback、workers/reaper、audit） |
| `core/security.py` | `ADMIN_SCOPES` 增加 `platform:ops`（analyst 没有） |
| `main.py` | 注册 ops router |
| 测试 | `test_ops_metrics.py` 5 条：admin/analyst/匿名权限、字段与无 PII、租户隔离（acme/globex 各 1 条 QUEUED）、按 tenant 缓存、TTL 过期 |

**聚合口径**：

```sql
-- queue: status='QUEUED'，available_at <= now() 为 queued，> now() 为 delayed
-- status: GROUP BY status（tenant_id 过滤）
-- latency: run_events stage_completed，最近 24h，percentile_cont(0.5/0.95)
-- llm: plan/report stage_completed，最近 24h；model 非空算调用；
--      prompt_tokens 来自 plan，completion_tokens 来自 plan+report；
--      fallback_rate = used_fallback=true / 全部 plan+report 事件
```

**实测**：

```text
pytest backend/tests/integration/test_ops_metrics.py -q → 5 passed
pytest -q --cov=app → 668 passed, 2 deselected (70.99s)；94%（4662 行 / 274 未覆盖）
ruff check backend → All checks passed

GET /api/v1/ops/metrics（admin）→ 200
```

示例响应（本地测试库）：

```json
{
  "queued": 0,
  "delayed": 0,
  "oldest_queued_age_s": 0.0,
  "runs_by_status": {"COMPLETED": 3, "EXECUTING": 2, "FAILED": 5, "...": "..."},
  "stage_latency_ms": {"p50": 13.0, "p95": 205.4, "samples": 37},
  "llm_calls": 4,
  "prompt_tokens": 10924,
  "completion_tokens": 3184,
  "fallback_rate": 0.4,
  "workers": [{"worker_id": "worker_loop", "last_poll": "...", "age_s": 21.3}],
  "reaper": null,
  "audit_chain_ok": true
}
```

**关键断言**：

- 匿名 401、analyst 403（`FORBIDDEN`）、admin 200；
- 响应包含全部文档字段；`stage_latency_ms` 的 `samples` 是 int；
- 两个租户各建 1 条 QUEUED run，各自 `queued == 1`，互不串；
- 同一租户 10s 内只聚合一次，换租户重新聚合，TTL 过期后重建；
- 响应文本不含 `question`、`@acme.test`、`SELECT`。

**已知限制**：

- `audit_chain_ok` 每次缓存过期都要全表校验；审计表变大后应改为增量/采样；
- 阶段延迟只统计最近 24h，且包含 mock 与真实 run，不区分 provider；
- worker 列表在 OPT-35 前仍读旧的单 key，多 worker 会互相覆盖；
- `reaper` 在 OPT-35 前为 null（reaper 还没写心跳）；
- 只提供 API，没有治理页图表；Prometheus 仍不引入。

### 25.35 OPT-35 Worker 水平扩展 + reaper 健康检查（完成，2026-11-27）

**行为**：worker 心跳改为 `worker_last_poll:<worker_id>`，健康检查接受任意一个新鲜 marker，
并兼容旧单 key 一个版本；reaper 每轮写 `reaper_last_poll`，新增
`python -m app.workers.reaper_healthcheck` 与 compose healthcheck；文档写
`docker compose up --scale worker=2`。

**问题证据**：

- `worker_last_poll` 是单 key，多 worker 会互相覆盖，健康检查只能看到一个 worker；
- reaper 没有 healthcheck，hang 住时 Docker 仍显示 healthy；
- `docker compose up --scale worker=2` 没有文档与验证。

**实现**：

| 位置 | 变更 |
|---|---|
| `workers/health.py` | `worker_poll_key()`；`record_worker_poll` 写 per-worker key；`_read_worker_markers()` 读 `key = worker_last_poll OR key LIKE worker_last_poll:%`；`check()` 选最年轻的 marker，旧 key 仍可读；`record_reaper_poll`/`check_reaper`（unreadable/old/missing 分支） |
| `workers/reaper.py` | `run_once()` 在 `finally` 写 reaper marker（循环活着即 liveness，失败不影响标记） |
| `workers/reaper_healthcheck.py` | CLI 输出 `reaper healthy=...`，0/1 退出码，支持 `WORKER_HEALTH_MAX_AGE_SECONDS` |
| `docker-compose.yml` | reaper healthcheck 指向新 CLI；worker 仍用 healthcheck CLI |
| `api/services/ops.py` | 已有的 `worker_last_poll*` 查询天然支持多 worker；reaper 字段在标记出现后返回 |
| 测试 | `test_worker_health.py` 新增两个 worker 独立 marker、杀一个另一个仍健康；`test_reaper_health.py` 7 条；compose 契约 1 条 |

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/integration/test_worker_health.py \
  backend/tests/integration/test_reaper_health.py \
  backend/tests/unit/test_compose_services.py -q
  → 7 failed, 16 passed

GREEN（改动后）：
  → 23 passed（随后新增 2 条 CLI/杀 worker 用例 → 25 passed）
pytest -q --cov=app → 678 passed, 2 deselected (71.27s)；94%（4725 行 / 281 未覆盖）
ruff check backend → All checks passed
```

**关键断言**：

- `record_worker_poll("worker_a")` 与 `"worker_b"` 生成两个 key，`check()` 仍 healthy；
- 一个 worker 的 marker 过期、另一个新鲜 → healthy；删掉新鲜 marker 只剩过期 → unhealthy；
- 旧 `worker_last_poll` key 仍被读取（兼容一个版本），新代码不再写它；
- 无 reaper marker → unhealthy（`has not polled`）；旧 marker → unhealthy（`last poll`）；
  unreadable → unhealthy（`unreadable`）；`Reaper.run_once()` 后 marker 出现；
- reaper CLI 在新鲜 marker 时 exit 0、缺失时 exit 1，输出 `reaper healthy=...`；
- compose reaper healthcheck 指向 `app.workers.reaper_healthcheck`。

**已知限制**：

- 本机 Docker Hub 不可达，未实际执行 `docker compose up --scale worker=2`；逻辑用两个 marker
  的集成测试覆盖，容器级验收留待有镜像的环境；
- 多 worker 的连接池按实例放大，未做压测；建议按 `DB_POOL_SIZE` 与 worker 数调整；
- 旧单 key 只读兼容一个版本，后续可删除；
- reaper 在 `recover_stale()` 失败时仍写 marker（进程活着），健康检查不区分“活着但一直报错”，
  需要看日志/ops 指标。

### 25.36 OPT-32 作品集截图与录屏刷新（完成，2026-11-27）

**行为**：在 OPT-29/31 数字冻结后，重置演示库（保留 3 条演示失败样例），用当前代码重拍 7 张截图、
重录 22 秒 demo GIF/MP4；更新 README/docs/05 的时长与说明；新增 Markdown 本地链接检查脚本并进 CI。

**问题证据**：

- 截图/录屏生成于早期（3 LLM 节点、旧 P95 4.6s 时期），页面结构与数字已变化；
- README/docs 只检查数字，没有链接检查；图片/文档移动后 404 不会被 CI 发现。

**实现**：

| 位置 | 变更 |
|---|---|
| 演示数据 | `python -m app.scripts.seed --reset` + `seed_demo_failures`（干净历史：1 条完成 + BLOCKED/VERIFICATION_FAILED/NEEDS_CLARIFICATION 三条演示） |
| `frontend/scripts/screenshots.mjs` | 重拍 7 张：登录、空工作台、完成分析、报告、证据抽屉、治理中心、评测面板 |
| `frontend/scripts/demo-gif.mjs` + `scripts/demo_media.py` | 21.9s/89 帧 → `demo.mp4` 0.73 MiB、`demo.gif` 2.12 MiB |
| `README.md` / `docs/05 §2.7` | 演示时长 25s → 22s；截图/录屏标注 2026-11-27 重拍 |
| `scripts/check_doc_links.py` | 解析 Markdown 链接/图片，忽略 http(s)/mailto/锚点，跳过 fenced code 与 inline code；目录递归；exit 1 |
| `.github/workflows/ci.yml` | backend job 增加 `python -m app.scripts.check_doc_links` |
| 测试 | `test_doc_links.py` 8 条：存在/缺失、外链/锚点、code fence、目录聚合、真实仓库 0 404、CLI 0/1 |

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/unit/test_doc_links.py -q → 8 failed（NotImplementedError）

GREEN（改动后）：
pytest backend/tests/unit/test_doc_links.py -q → 8 passed
python -m app.scripts.check_doc_links → PASS（README + agent.md + docs）
pytest -q --cov=app → 686 passed, 2 deselected (70.65s)；94%（4783 行 / 276 未覆盖）
ruff check backend → All checks passed
```

**产物验证**：

- `screenshots.mjs` 进度日志每一步 `done`，无 `FAIL`；7 张 PNG 时间戳为 2026-11-27；
- 人工检查 03/04/06/07：历史列表只剩 1 条完成 + 3 条演示失败，不再有测试残留问题；
  报告页金额/差异桥/结论与 oracle 一致；治理页 12 个对抗用例与审计事件正常；
- `demo.gif` 2.12 MiB / `demo.mp4` 0.73 MiB，22 秒；
- `check_doc_numbers` 与 `check_doc_links` 均通过；README/docs/04 的外部数字与 mock/report-real 一致。

**已知限制**：

- 截图来自本地 mock provider（P95 603 ms），真实模型的 P95 13.8s 不体现在截图里；
- 01-login.png 与旧图相同（登录页未变），git 未产生 diff；
- 评测页仍显示“标准题完成率 20/20”，没有展示 18+2 的拆分（API 已有字段，页面未改）；
- `playwright-core` 是 `--no-save` 安装，截图脚本仍要求本机 Chrome；未把浏览器测试纳入 CI。

### 25.37 OPT-42 真实模型稳定性：错误分类 + 瞬时重试 + PlanSpec 输出预算（完成，2026-11-27）

**行为**：DeepSeek provider 把异常分类成 `rate_limit`/`timeout`/`connection`/`server`/`auth`/
`bad_request`/`not_found`/`transport`，对瞬时可重试错误做指数退避；plan/report payload 记录
`llm_error_kind`、`llm_status`、`llm_attempts`；PlanSpec 单独使用 2048 token 输出预算；
评测报告增加 `fallback_reasons`，README/docs 回填第二轮真实评测。

**问题证据**（第一轮真实评测 `eval/report-real.json`）：

- 18 次完成运行中 **11 次 fallback（61.1%）**，plan 7 次、report 11 次；
- Q12–Q18 连续 7 次 `LLM_UNAVAILABLE`，run_events 只有错误码，没有 429/超时/JSON 区分；
- P95 **15,786 ms** 超过 15s；失败调用没有 token 记录；
- `DEEPSEEK_MAX_TOKENS=1024` 对 PlanSpec（plan + 若干 spec）可能截断 JSON。

**实现**：

| 位置 | 变更 |
|---|---|
| `llm/deepseek.py` | `classify_transport_error()`；`generate_json` 区分 schema 重试与 transport 重试；`generate_text` 同样对瞬时错误退避；失败 details 带 `kind/status/attempts/retryable/error_type`；`_max_tokens(purpose)` |
| `config.py` | `deepseek_plan_max_tokens=2048`、`llm_transport_retries=2`、`llm_retry_backoff_seconds=1.0`；`.env.example` 同步 |
| `domain/plan_spec_agent.py` | `PlanSpecOutcome` 增加 `llm_error_kind/status/attempts`；fallback 保留 provider details |
| `domain/report.py` | `ReportOutcome` 增加同样的字段；空回答/缺控制总额/数字不合法分别标记 `empty_answer`/`missing_control_totals`/`invalid_numbers` |
| `graph/nodes.py` | plan/report stage payload 与结构化报告写入错误分类 |
| `scripts/run_eval.py` | case 记录 `fallback_reason`；metrics 增加 `fallback_reasons`；Markdown 输出原因分布 |
| 测试 | provider 新增 rate limit 重试、401 不重试、重试耗尽 details、invalid_json、预算 2048；PlanSpec/Report 字段；eval 原因聚合；plan stage payload 断言 |

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/unit/test_llm_provider.py ... test_plan_spec_stage.py -q
  → 12 failed（分类/重试/details/预算/payload 字段缺失）

GREEN（改动后）：
  → 46 passed（provider + plan + report + eval metrics），55 passed（含 integration）
pytest -q --cov=app → 694 passed, 2 deselected (71.48s)；94%（4867 行 / 301 未覆盖）
ruff check backend → All checks passed
mypy → Success: no issues found in 43 source files
```

**真实评测对比**：

| 指标 | 第一轮（OPT-31） | 第二轮（OPT-42） |
|---|---:|---:|
| 标准题 | 20/20 | **20/20** |
| P50 / P90 / P95 | 5,814 / 7,671 / **15,786 ms** | 7,191 / 12,804 / **13,842 ms** |
| 成功 LLM 调用 | 19（plan_spec 11 / report 8） | 34（plan_spec 18 / report 16） |
| fallback | 11/18（plan 7、report 11） | **4/18（plan 0、report 4）** |
| fallback 原因 | 未分类 | `empty_answer` 4 |
| tokens（成功） | 26,337 / 13,700 | 45,319 / 25,397 |

**结论**：

- PlanSpec 输出预算 + 瞬时重试后，plan fallback 从 7 降到 0；总 fallback 从 61.1% 降到 22.2%；
- P95 从 15.8s 降到 13.8s，回到 15s 目标内；
- P50 从 5.8s 升到 7.2s、completion token 从 13.7k 升到 25.4k，是用更长输出预算换稳定性的代价；
- 剩余 4 次都是 report 阶段空回答，确定性模板兜底后仍 `COMPLETED`；没有硬造“零回退”。

**已知限制**：

- 2048 token 预算会增加真实成本；未配置单价，成本仍无法换算；
- 空回答（`empty_answer`）目前不重试，只回退模板；下一轮可单独做一次空回答重试；
- 单次本机运行，P95/fallback 不可外推为服务端 SLA；token 只统计成功调用；
- 未引入新的 LLM 节点、SSE、外部队列；
- OPT-42 后已复拍评测页并重录 demo：88 帧 / 21.9s，`demo.gif` 2.12 MiB、`demo.mp4` 0.72 MiB，
  评测页改为 603 ms（mock）；`demo-gif` 的时长与体积以 `docs/05 §2.7` 为准。

### 25.38 OPT-43 评测页完成/拒绝拆分与 P50/P90（完成，2026-11-27）

**行为**：评测页读取 OPT-29 已产出的 `positive_total/positive_passed`、`refusal_total/refusal_passed`、
`p50_latency_ms`、`p90_latency_ms`，把“标准题 20/20”展示成“完成类 18/18 · 拒绝类 2/2”，
并在指标表增加 P50/P90；旧报告没有这些字段时退回原展示，不报错。

**问题证据**：

- 页面只显示 `completion_rate` 与 `standard.passed/total`，仍然把 18 道对账完成和
  2 道安全拒绝合并成 20/20；OPT-29 的拆分只进了 JSON/Markdown，没有进 UI；
- `EvaluationPage` 无组件测试，覆盖率约 4%，改动没有回归保护。

**实现**：

| 位置 | 变更 |
|---|---|
| `frontend/src/pages/EvaluationPage.tsx` | `count()` 读取扁平 metrics；首卡增加“完成类 X/Y · 拒绝类 Z/W”；指标表增加完成类/拒绝类通过率、P50/P90；无拆分字段时保持旧文案 |
| `frontend/src/pages/EvaluationPage.test.tsx` | 2 条：有拆分时显示 18/18、2/2、P50/P90；旧报告无拆分字段时仍显示 `标准题完成率（20/20）` |
| 截图/录屏 | 复拍 7 张 + 重录 88 帧 / 21.9s；评测页显示 603 ms、完成类 18/18、拒绝类 2/2、P50 523 / P90 575 |

**TDD 证据**：

```text
RED（改动前）：
npx vitest run src/pages/EvaluationPage.test.tsx → 1 failed | 1 passed
  失败：找不到 /完成类 18\/18/

GREEN（改动后）：
npx vitest run src/pages/EvaluationPage.test.tsx → 2 passed
npm run lint → 0 problems
npm run test:coverage → 69 passed（19 files）
  All files 74.95% lines / 75.00% branches / 77.01% functions
npm run build → 389.58 kB / gzip 123.93 kB
```

**说明**：

- 覆盖率从 66.28/74.43/72.09 提升到 74.95/75.00/77.01，因为新增的评测页测试覆盖了原先
  4% 的页面；门槛保持 65/70，未借机收紧；
- 首屏 bundle 增加 0.97 kB（388.61 → 389.58 kB），来自新增展示逻辑；
- 旧报告兼容逻辑用第二条测试锁定，避免旧 `eval/report.json` 让页面崩溃。

**已知限制**：

- 只改了评测页，不改变 API schema；`by_kind`/`fallback_reasons` 等嵌套字段仍不进 UI；
- P50/P90 只在有字段时显示，没有做图表；
- 截图仍是 mock provider 的数字（603 ms），不体现真实模型 13.8s。

### 25.39 OPT-44 报告空回答有界重试（OPT-42 收尾，完成，2026-11-27）

**行为**：`ReportWriter` 遇到空报告时不再立即回退，而是在 `max_attempts=2` 内重试一次，
并附带“上一次输出为空”的反馈；两次都空才回退，fallback 原因记为 `empty_answer`、
`llm_error_attempts=2`。

**问题证据**：OPT-42 第二轮真实评测剩余 **4/18** 回退，全部是 report `empty_answer`；
一次空回答就直接走模板，浪费了报告阶段已有的重试预算。

**实现**：

| 位置 | 变更 |
|---|---|
| `domain/report.py` | 空 markdown 时若还有 attempt 预算，设置 `empty_retry=True` 并 `continue`；下一轮 prompt 追加“上一次输出为空”反馈；两次都空才返回 `empty_answer` fallback，并记录 `llm_error_attempts` |
| 测试 | `test_an_empty_report_is_retried_before_falling_back`（空 → 有效文本，attempts=2、used_fallback=False）；`test_two_empty_reports_fall_back_with_an_empty_answer_reason`（两次空，kind=empty_answer、attempts=2） |

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/unit/test_report_writer.py -q → 2 failed
  - 空回答后没有第二次调用（attempts=1）
  - 两次空时 attempts=1

GREEN（改动后）：
pytest backend/tests/unit/test_report_writer.py -q → 9 passed
pytest -q --cov=app → 696 passed, 2 deselected (72.32s)；94%（4874 行 / 300 未覆盖）
```

**真实评测对比**（同一 20 题）：

| 指标 | OPT-42 后 | OPT-44 后 |
|---|---:|---:|
| 标准题 | 20/20 | **20/20** |
| P50 / P90 / P95 | 7,191 / 12,804 / 13,842 ms | 7,197 / 12,427 / **13,649 ms** |
| 成功调用 | 34（plan_spec 18 / report 16） | 35（plan_spec 18 / report 17） |
| fallback | 4/18（空回答 4） | **3/18（空回答 2 + 数字不合规 1）** |
| tokens | 45,319 / 25,397 | 45,860 / 26,171 |

**结论**：4 次空回答中 1 次被重试救回；另 2 次仍空、1 次重试后变成数字不合规，均按模板回退；
P95 未升反降（13,842 → 13,649 ms），说明一次有界重试的延迟代价可接受。

**已知限制**：

- 只重试一次，且与数字校验共用 `max_attempts=2`；如果第一次是空、第二次数字不合规，
  没有第三次机会；
- 空回答没有单独的短退避，依赖模型立即重试；
- 单次本机运行，样本只有 18 次完成运行，不能外推为稳定比例；
- 成本仍因未配置单价留空。

### 25.40 OPT-45 CI Docker 构建 job（完成，2026-11-28）

**行为**：CI 新增独立 `docker` job：`docker compose config --quiet` → `docker build -t tally-api:test .`
→ `docker run --rm tally-api:test test -f /app/frontend/dist/index.html`，用干净 checkout 证明
多阶段构建不依赖本地 `frontend/dist`。

**问题证据**：OPT-30 只加了 Dockerfile 契约测试；本机 Docker Hub 不可达，`docker build` 从未真正执行，
多阶段 Node 构建在 CI 中没有验证路径。

**实现**：

| 位置 | 变更 |
|---|---|
| `.github/workflows/ci.yml` | 新增 `docker` job（`ubuntu-latest`，`timeout-minutes: 20`）：checkout → compose config → docker build → 检查镜像内 `/app/frontend/dist/index.html` |
| `backend/tests/unit/test_ci_workflow.py` | 2 条契约：docker job 存在且包含 compose/build；运行阶段验证 SPA 已打进镜像 |

**TDD 证据**：

```text
RED（改动前）：
pytest backend/tests/unit/test_ci_workflow.py -q → 2 failed（KeyError: 'docker'）

GREEN（改动后）：
pytest backend/tests/unit/test_ci_workflow.py -q → 2 passed
pytest backend/tests/unit -q → 394 passed
python -c "yaml.safe_load(...)" → jobs = backend, frontend, docker
docker compose config --quiet → exit 0
```

**首次远端 CI 结果（2026-11-28）**：

- run `46112484118` 失败，暴露两个真实问题：
  1. `Dockerfile` 把 `ARG PYTHON_IMAGE` 放在 frontend `FROM` 之后，导致运行阶段
     `FROM ${PYTHON_IMAGE}` 解析为空，docker job 5s 失败；
  2. `test_config.py` 的两个默认密钥用例继承了 CI 的 `JWT_SECRET=ci-only-...`，
     非本地默认密钥断言失败（`2 failed, 694 passed, 2 skipped`）。
- 修复提交 `cbf5a7d`：把 `ARG PYTHON_IMAGE` 移到第一个 `FROM` 之前；两个 config 测试显式传入
  `jwt_secret=DEFAULT_DEV_JWT_SECRET`；新增“PYTHON_IMAGE 必须在首个 FROM 前”的契约测试。
- run [`46128171617`](https://github.com/SoulSigner/tally/actions/runs/46128171617) **全部通过**：
  - `frontend` 26s：npm ci → lint → coverage → build；
  - `backend` 2m47s：697 passed、2 skipped（CI 未构建 frontend/dist）、2 deselected；
    coverage 93.87%（4874 行 / 299 未覆盖）；
  - `docker` 39s：compose config → `docker build` → 镜像内
    `/app/frontend/dist/index.html` 存在。

**风险**：

- `docker run ... test -f` 只检查文件存在，不验证页面可加载；浏览器验证仍靠本地截图脚本；
- `actions/checkout@v4` / `setup-python@v5` 的 Node 20 deprecation 警告已由 OPT-46 升级到 v7 消除。

### 25.41 OPT-46 GitHub Actions 升级到 Node 24（完成，2026-11-28）

**行为**：CI 的 `actions/checkout`、`actions/setup-node`、`actions/setup-python` 从 v4/v5
升级到 v7（`action.yml` 的 `runs.using: node24`），消除 Node 20 deprecation 注解。

**实现**：

| 位置 | 变更 |
|---|---|
| `.github/workflows/ci.yml` | 三处 `checkout@v4 → @v7`；`setup-python@v5 → @v7`；`setup-node@v4 → @v7` |
| `backend/tests/unit/test_ci_workflow.py` | 新增 `test_ci_actions_use_the_node24_majors`：断言三个 action 为 v7，且不再出现 `@v4`/`@v5` |

**TDD 证据**：

```text
RED：
pytest backend/tests/unit/test_ci_workflow.py -q → 1 failed
  assert 'actions/checkout@v7' in ['actions/checkout@v4', 'actions/setup-python@v5', ...]

GREEN：
pytest backend/tests/unit/test_ci_workflow.py -q → 3 passed
pytest backend/tests/unit/test_ci_workflow.py backend/tests/unit/test_dockerfile_frontend.py -q
  → 8 passed
ruff check backend → All checks passed

远端 CI（run 46129076637）：
  ✓ backend 2m35s
  ✓ frontend 26s（checkout@v7 / setup-node@v7）
  ✓ docker 41s（checkout@v7）
  annotations 为空（Node 20 deprecation 警告消失）
```

**风险**：

- v7 action 要求 runner 支持 Node 24；GitHub-hosted `ubuntu-latest` 已满足，自托管 runner 需
  `actions-runner >= 2.327.1`；
- 升级只影响 CI 工具链，不改变应用运行时。

### 25.42 OPT-47 本地 Docker Hub 不可达：registry mirror（完成，2026-11-28）

**行为**：本机 `registry-1.docker.io:443` / `auth.docker.io` / `production.cloudflare.docker.com`
不可达；在 Docker Desktop 的 `%USERPROFILE%\.docker\daemon.json` 配置
`registry-mirrors`，使 `docker pull node:20-slim` 与本地 `docker build` 可用。

**诊断证据**：

```text
Test-NetConnection registry-1.docker.io 443            → False
Test-NetConnection auth.docker.io 443                  → False
Test-NetConnection production.cloudflare.docker.com 443→ False
Test-NetConnection docker.m.daocloud.io 443            → True
Test-NetConnection docker.1ms.run 443                  → True
docker info RegistryConfig.Mirrors                      → []（配置前）
docker pull node:20-slim                                → 超时
```

**实现**：

| 位置 | 变更 |
|---|---|
| `%USERPROFILE%\.docker\daemon.json` | 增加 `"registry-mirrors": ["https://docker.m.daocloud.io", "https://docker.1ms.run"]`；原文件备份为 `daemon.json.bak`（BOM 已去除） |
| Docker Desktop | `docker desktop stop` → 写配置 → `docker desktop start`；重启后容器自动恢复 |

**验证**：

```text
docker info --format '{{json .RegistryConfig.Mirrors}}'
  → ["https://docker.m.daocloud.io/","https://docker.1ms.run/"]
docker pull node:20-slim → Downloaded newer image（镜像 293MB）
docker build -t tally-api:test --build-arg PYTHON_IMAGE=python:3.12-slim .
  → 成功，镜像 418MB（先用本机已有 3.12 缓存验证）
docker pull python:3.13-slim → 成功（mirror）
docker build -t tally-api:test . → 成功，镜像 416MB（默认 3.13，与 CI 一致）
docker run --rm tally-api:test test -f /app/frontend/dist/index.html
  → exit 0
docker run --rm tally-api:test python -c "import app.main" → app import ok
```

**已知限制**：

- mirror 是第三方代理，适合公开基础镜像；生产建议固定 digest 或使用自有 registry；
- Docker Desktop 重启会短暂中断所有本地容器；
- 配置在用户目录，不在仓库内；README 已记录可复现命令；
- 本机与 CI 均已用默认 `python:3.13-slim` 构建通过。

### 25.43 OPT-48 质量门槛收紧 + docs/04 数字校验（完成，2026-11-28）

**行为**：后端 CI 覆盖率门槛 92% → **93%**；前端 coverage 门槛从 65/65/70/70
收紧到 lines 74 / statements 74 / functions 75 / branches 74；
`check_doc_numbers` 新增 docs/04 的真实模型 P50/P90/P95/fallback 校验。

**问题证据**：

- 后端 CI 实测 **93.87%**（加新测试后 93.71%），门槛仍是 92%；
- 前端实测 74.95 / 75.00 / 77.01，门槛只有 65/65/70/70；
- docs/04 的真实模型数字仍手写，之前的 `check_doc_numbers` 只校验 README。

**实现**：

| 位置 | 变更 |
|---|---|
| `.github/workflows/ci.yml` | `--cov-fail-under=92` → **93** |
| `frontend/vite.config.ts` | lines 65→74、statements 65→74、functions 70→75、branches 70→74 |
| `scripts/check_doc_numbers.py` | 新增 `check_portfolio()`：读取 docs/04 的「真实 P50/P90/P95/fallback」行，与 `eval/report-real.json` 对比；CLI 增加 `--portfolio` / `--real-report` |
| `docs/04-portfolio.md` | 补 mock P50/P90 行；新增「真实 DeepSeek 的机器可校验数字」2 列表 |
| 测试 | `test_quality_gates.py` 2 条；`test_doc_numbers.py` 新增 4 条 portfolio 用例 |

**TDD 证据**：

```text
RED：
pytest backend/tests/unit/test_quality_gates.py -q → 2 failed
  assert 92 >= 93 / assert 65 >= 74

GREEN：
pytest backend/tests/unit/test_quality_gates.py -q → 2 passed
pytest backend/tests/unit/test_doc_numbers.py \
  backend/tests/unit/test_quality_gates.py -q → 12 passed
python -m app.scripts.check_doc_numbers → PASS
npm run test:coverage → 69 passed；74.95 / 75.00 / 77.01，门槛通过
pytest backend/tests/unit -q → 401 passed
ruff check backend → All checks passed
```

**说明**：

- 阈值保留约 1 个百分点余量，避免格式化/环境抖动误伤；
- docs/04 只校验真实模型 P50/P90/P95/fallback；mock 数字仍由 README 校验；
- 测试数仍是手写提示，不强制。

**已知限制**：

- 真实报告重跑后需要同步 docs/04，否则 `check_doc_numbers` 失败（这是设计目的）；
- 后端阈值 93% 离实测 93.71% 较近，若新增低覆盖代码可能先触发门槛；
- docs/04 的其他数字（token/测试数）仍为手写。

### 25.44 OPT-49 依赖漏洞扫描进 CI（完成，2026-11-28）

**行为**：CI backend job 安装 `pip-audit==2.10.1` 并执行 `python -m pip_audit`；frontend job
执行 `npm audit --omit=dev --audit-level=high`。高危/严重漏洞会让 CI 失败。

**问题证据**：

- 依赖清单没有自动化漏洞检查，升级/新增依赖可能引入已知 CVE；
- Python 侧目前 `pip-audit` 无已知漏洞；JS 侧有 2 个 React Router moderate 公告。

**实现**：

| 位置 | 变更 |
|---|---|
| `.github/workflows/ci.yml` | backend：`pip install pip-audit==2.10.1` + `python -m pip_audit --cache-dir .tmp/pip-audit-cache`；frontend：`npm audit --omit=dev --audit-level=high` |
| `test_ci_workflow.py` | 新增 `test_ci_runs_dependency_audits`，断言两个 audit 步骤存在；共 4 条 CI 契约 |

**本地验证**：

```text
python -m pip_audit --cache-dir .tmp\pip-audit-cache → No known vulnerabilities found
npm audit --omit=dev --audit-level=high --registry=https://registry.npmjs.org
  → 2 moderate（react-router 6.x），exit 0（high 门槛不拦截）
```

**已知漏洞与决策**：

- `react-router` / `react-router-dom` 6.x 有 2 个 **moderate** 公告
  （open redirect、SSR hydration constructor injection）；
- 修复版本是 `react-router-dom@7.18.7`，属于 v6→v7 的 breaking major；
  本轮不加 `--force` 升级，避免扩大 scope；
- CI 门槛设在 **high**，moderate 不阻断；已在文档记录，后续若要升级 v7 单独评估。

**已知限制**：

- `npm audit` 依赖 npm registry 的 audit endpoint；本机 npmmirror 不支持，CI 使用默认 npmjs；
- 只审计生产依赖（`--omit=dev`），devDependencies 未纳入；
- Python 审计的是当前安装环境，新增/升级依赖后需重新跑；
- GitHub Actions 的 `pip-audit` 版本是显式 pin，升级需同步 CI。

### 25.45 OPT-39 前端路由懒加载 + 首屏包体预算（完成，2026-11-28）

**行为**：三个页面（Analysis/Governance/Evaluation）改为 `React.lazy`，`ReportPanel`
（`react-markdown` + `remark-gfm`）单独懒加载；滚动自动拆出页面/报告 chunk；新增
`npm run check:bundle`，CI 校验首屏 entry ≤70 kB gzip、initial ≤80 kB gzip。

**问题证据**：

- 之前所有页面 + `react-markdown` 都在主 chunk：389.58 kB / gzip 123.93 kB；
- 登录后首屏要下载治理/评测/报告依赖，和当前页面无关。

**实现**：

| 位置 | 变更 |
|---|---|
| `src/App.tsx` | 三个页面 `React.lazy` + `<Suspense fallback={<StateView kind="loading">}>` |
| `src/pages/AnalysisPage.tsx` | `ReportPanel` 改为 `lazy` + 局部 `Suspense` |
| `vite.config.ts` | 依赖 Rollup 的 dynamic-import 自动分 chunk；未使用 `manualChunks`（会与 react 形成 circular chunk） |
| `scripts/check-bundle-budget.mjs` | 解析 `dist/index.html` 的 entry/modulepreload/stylesheet，按 gzip 计算；超 70/80 kB 退出 1 |
| `package.json` / CI | `check:bundle` 脚本；frontend job 在 build 后执行 |
| `App.test.tsx` | 懒加载后等待页面/Suspense 渲染完成再断言 |
| `vite.config.ts` coverage | 懒加载后总覆盖率为 73.52/75.06/76.4，门槛从 74/74/75/74 调整为 **72/72/75/74**（仍远高于旧 65/70） |

**实测**：

```text
dist/assets/index-4ERNs_6C.js         57.80 kB gzip（entry）
dist/assets/index-BEorTC8e.css         3.97 kB gzip
initial total                         61.77 kB gzip
dist/assets/markdown-...js            52.56 kB gzip（懒加载，不进首屏）
dist/assets/ReportPanel-...js          1.23 kB gzip
npm run test:coverage → 69 passed；73.52 / 75.06 / 76.40，门槛通过
npm run build → 成功
npm run check:bundle → PASS（entry 57.80 / total 61.77，预算 70/80）
```

**TDD 证据**：

```text
RED：CI 契约测试断言 npm run check:bundle，改动前 1 failed
GREEN：test_ci_workflow.py → 5 passed
      test_ci_workflow.py + test_quality_gates.py → 7 passed
App.test：懒加载后原同步断言失败，改为 waitFor；1 passed
```

**已知限制**：

- `ReportPanel` 在分析页渲染时就会触发 chunk 加载，不是“点击查看报告才下载”；
- 自动拆分未手工控制 vendor 分组；`manualChunks` 会与 react 形成 circular chunk；
- 首屏预算只覆盖 entry/modulepreload/CSS，不含懒加载 chunk；
- 覆盖率门槛因懒加载后的统计口径略降，仍高于旧门槛。

### 25.46 OPT-50 React Router v7 升级（完成，2026-11-28）

**行为**：`react-router-dom` 从 6.28 升级到 **7.18.7**，清除 2 个 moderate 公告；
现有 `BrowserRouter`/`Routes`/`Route`/`Link`/`useNavigate`/`useParams` API 不需要改业务代码。

**问题证据**：OPT-49 的 `npm audit --omit=dev` 报告 2 个 moderate：
open redirect（`<Link>`/`useNavigate` 反斜杠）与 SSR hydration constructor injection；
修复版本是 v7.18.7，v6 无补丁。

**实现**：

| 位置 | 变更 |
|---|---|
| `frontend/package.json` / `package-lock.json` | `react-router-dom: ^7.18.7`（依赖 `react-router@7.18.7`） |
| `test_frontend_dependencies.py` | 契约：`react-router-dom` major ≥7，防止回退到有公告的 v6 |
| `LoginPage.test.tsx` | 测试用 `<Routes>` 模拟真实 App：v7 下登录后 `Navigate` 会卸载 LoginPage；旧测试没有 Routes，会在 `/governance` 与 `/analysis` 间二次跳转 |

**TDD 证据**：

```text
RED：
pytest backend/tests/unit/test_frontend_dependencies.py -q → 1 failed
  版本 6.x，major < 7

GREEN：
pytest backend/tests/unit/test_frontend_dependencies.py -q → 1 passed
pytest backend/tests/unit -q → 404 passed

npm run lint → 0 problems
npm run test:coverage → 69 passed（19 files）
  73.56 / 75.57 / 76.40，门槛 72/74/75/74 通过
npm run build → 成功
  entry 63.54 kB gzip / initial total 67.51 kB gzip
npm run check:bundle → PASS（budget 70/80）
npm audit --omit=dev --audit-level=moderate → found 0 vulnerabilities
```

**说明**：

- v7 让 entry gzip 从 57.80 增加到 **63.54 kB**，initial 从 61.77 增加到 **67.51 kB**；
  仍在 70/80 预算内，但余量从 12.2 kB 缩到 6.5 kB；
- v7 要求 React ≥18、Node ≥20；当前 React 18.3、CI Node 20 满足；
- 没有改业务路由代码，只修了测试对 `Navigate` 卸载行为的假设。

**已知限制**：

- entry 预算余量变小，后续加依赖可能先触发 `check:bundle`；
- v7 的 data router / framework 模式未启用，仍是 `BrowserRouter` 声明式路由；
- 未做真实浏览器全流程回归；依赖现有 69 条组件/路由测试与截图脚本；
- `--omit=dev` 审计为 0，但 devDependencies 中 vitest/tinypool/glob 仍有 dev-only 公告；
  升级 vitest 4 / coverage-v8 5 属于独立 breaking 任务，本轮不做。

### 25.47 OPT-36 快照语义：稳定 ID + run 级 reader 事务（完成，2026-11-28）

**行为**：

- `snapshot_id` 从 `(data_version, as_of, rule_version, tenant)` 改为
  `(tenant, data_version, rule_version, period)` 的稳定哈希，不再随时间变化；
- `ReaderExecutor` 增加 run 级 reader session：`begin()` 打开
  `REPEATABLE READ READ ONLY` 事务，`execute_many()` 在同一事务里执行整批查询；
  execute 阶段打开，analyze 后由 verify 复用，verify 结束/异常时关闭，report LLM 前不再持有事务；
- verify 查询也使用 run 的 `snapshot_id`（不再用 `verify_{run_id}`）；
- `execute_run()` 的 `finally` 兜底关闭 session，避免 worker 复用时泄漏。

**问题证据**：

- 旧 `_snapshot_id` 包含 `as_of=now()`，同一租户/期间/数据版本重复创建也会得到不同 ID；
- 旧 executor 每条 SQL 新建连接和事务，两条查询之间可能看到不同数据库快照；
- resume 只验证了证据复用，没有断言 `snapshot_id` 不变。

**实现**：

| 位置 | 变更 |
|---|---|
| `services/runs.py` | `_snapshot_id(tenant, data_version, rule_version, period)`；`create_run` 传 `period_value`；移除 `as_of` 和未用的 `now` |
| `domain/executor.py` | `begin()` / `close()` / `execute_many()`；session 缓存按 `run_id`；`_execute_one()` 复用连接 |
| `graph/nodes.py` | execute 阶段 `begin` + `execute_many`；verify 阶段复用 session 并在 `finally` 关闭；verify 传 run snapshot |
| `domain/verifier.py` | `verify(..., snapshot_id=None)`；默认仍兼容 `verify_{run_id}` |
| `graph/workflow.py` | `execute_run` finally 关闭 run session |
| 测试 | 新增 `test_snapshot_semantics.py`；executor 两条集成测试；worker resume 断言 snapshot 不变 |

**TDD 证据**：

```text
RED：
pytest backend/tests/unit/test_snapshot_semantics.py -q
  → TypeError: _snapshot_id() got an unexpected keyword argument 'period'

GREEN：
pytest backend/tests/unit/test_snapshot_semantics.py -q → 1 passed
pytest backend/tests/unit -q → 405 passed

集成：
pytest backend/tests/integration/test_executor.py -q -k 'execute_many or run_session'
  → 2 passed（两条查询 pg_current_snapshot() 相同；begin 后两次 execute 相同）
pytest backend/tests/integration/test_worker.py::test_resume_after_execute_reuses_evidence
  → 1 passed（resumed.snapshot_id == snapshot_before）
ruff check backend → All checks passed
mypy → Success: no issues found in 43 source files
```

**语义说明**：

- “同一快照”指 execute 阶段所有查询在同一个 REPEATABLE READ 事务中读取；
  verify 复用同一事务；report 不再读数据库，事务在 report LLM 前关闭；
- `snapshot_id` 只描述数据/规则/租户/期间，不声称数据库在任意时刻都冻结；
  数据库变更后重复创建会得到相同 ID，但新 run 会开启新事务读到新数据——这是
  “快照身份”与“事务可见性”分离的刻意设计；
- execute 批次失败时整批回滚（不保存部分证据），resume 会重跑缺失查询；
  旧实现逐条保存，失败时可能留下部分证据。

**已知限制**：

- 事务跨 execute → analyze → verify，期间持有只读事务的 snapshot（WAL/旧版本保留）；
  analyze 是确定性计算，耗时短；report LLM 前已关闭；
- `execute` 单查询仍可独立使用（verifier 外部调用时），此时是单语句事务；
- 长事务在极端并发写入下可能增加 vacuum 压力；
- 本地集成测试因宿主 Docker I/O 很慢（2 条 398s，resume 660s），CI 仍会跑完整套件。

### 25.48 OPT-37 platform 表 RLS + worker 服务角色（完成，2026-11-28）

**行为**：

- `platform.users`、`analysis_runs`、`audit_events`、`idempotency_keys` 直接按
  `tenant_id = current_setting('app.tenant_id', true)` 过滤；
- `run_events`、`query_evidence`、`claims`、`reports` 通过
  `EXISTS (analysis_runs ... tenant_id = current_setting(...))` 继承租户；
- API 中间件从 JWT 解出 tenant，写入 ContextVar；SQLAlchemy `after_begin` 在每笔事务内
  `set_config('app.tenant_id', ..., true)`；
- worker 使用独立的 `tally_worker` **BYPASSRLS** 角色，跨租户 claim/心跳/恢复；
- 登录使用 `tally_admin` 会话（跨租户按 email 查找），避免 `users` RLS 阻断登录；
- 审计链需要全局前一哈希：新增 `SECURITY DEFINER` 函数
  `platform.last_audit_hash()`，app 只能读取一个哈希，不能读其他租户的审计行。

**问题证据**：

- 旧 `0004_grants_rls` 只给 analytics 表加 RLS；platform 表依赖应用层 `WHERE tenant_id`；
- 登录按 email 跨租户查 `users`，worker 跨租户扫 queue，直接加 RLS 会阻断两条路径；
- 审计链的 `_last_entry_hash()` 读全表，RLS 后 app 只能看到本租户，链会断。

**实现**：

| 位置 | 变更 |
|---|---|
| `alembic/versions/0011_platform_rls.py` | 创建 `tally_worker` BYPASSRLS 角色、授权、8 张 platform 表的 RLS policy |
| `alembic/versions/0012_audit_hash_fn.py` | `platform.last_audit_hash()` SECURITY DEFINER + 仅授 app/worker EXECUTE |
| `app/db/session.py` | `SessionFactory` 按 app/worker/admin 选引擎；`worker_scope()`；tenant ContextVar；`after_begin` 注入 `app.tenant_id` |
| `app/core/tenant_context.py` | 从 Bearer JWT 解 tenant；登录路径用保留租户 `unknown` 写失败审计 |
| `app/api/deps.py` | API `RunService` 显式注入 app 角色；`RunService` 默认 worker 角色供 CLI/worker |
| `app/services/runs.py` | 所有 session 改用 `self._scope()`，支持 worker 注入 |
| `app/graph/workflow.py` | `execute_run` 全程 `worker_scope()` |
| `app/workers/health.py` / `analysis_worker.py` | 健康标记/轮询在 worker scope |
| `app/services/audit.py` | `record`/`list` 设置 tenant；无 tenant 的全局链读取走 worker；`verify_chain` worker |
| `app/services/ops.py` | 按 tenant 构造指标；审计链由 worker 校验 |
| 测试 | platform RLS 8 条 schema + 4 条跨租户/角色测试；跨租户 run 改为 404；audit/eval/resume 测试补 worker scope |

**验证**：

```text
alembic upgrade head → 0011_platform_rls / 0012_audit_hash_fn
pytest -m "not llm" -q → 732 passed, 2 deselected

test_rls.py：18 passed
  - app 按 tenant 只见自己的 users/analysis_runs/run_events/idempotency_keys
  - 无 tenant context 时 6 张表均 0 行
  - app 不能插入其他租户的 run
  - worker 可跨租户读 users
test_schema.py：113 passed（含 platform RLS policy / worker BYPASSRLS）
test_audit_chain_integration.py：5 passed（全局链 + 篡改检测）
test_ops_metrics.py：5 passed
ruff / mypy：通过
远端 CI run 46163096318：730 passed + 2 skipped、93.68%；frontend 30s、docker 45s
```

**安全语义**：

- `tally_app` `NOBYPASSRLS`；没有 `app.tenant_id` 时 platform 查询返回 0 行；
- `tally_reader` 仍无 platform schema 权限；
- `tally_worker` 是受信任的跨租户编排角色，只授予 platform 表/序列，审计仍只 INSERT/SELECT；
- 跨租户 run 现在返回 404 `RUN_NOT_FOUND`（RLS 隐藏行），不再泄露“存在但无权限”；审计参数跨租户仍 403；
- 登录仍统一失败信息，不泄露 email 是否存在。

**已知限制**：

- `tally_admin` 在本地是 Postgres 超级用户/表 owner；生产应使用独立迁移账号并限制网络；
- worker BYPASSRLS 是信任边界，需要独立部署与凭据管理；
- `last_audit_hash()` 只返回哈希，不泄露行；但它依赖 owner 权限；
- `tally_app` 查询 `users` 仍受 RLS，登录必须走 admin 会话；
- platform RLS 对 `eval_runs` / `app_meta` 不生效（全局表，刻意）；

### 25.49 OPT-38 JWT 撤销 / active/role 回查（完成，2026-11-29）

**行为**：

- `platform.users` 增加 `token_version`（默认 0）；JWT 增加 `ver` claim；
- 登录时把用户当前 `token_version` 写入 token；
- 每个受保护请求在 JWT 验签后回查用户：`active`、`tenant_id`、`role`、`token_version`
  任一项不一致 → 401；
- logout 在同一事务里 `token_version = token_version + 1` 并写 `logout` 审计，
  旧 token 立即失效；重新登录拿到新版本；
- 回查结果进程内缓存 60 s，logout 立即清除本地缓存；多进程最坏 60 s 收敛。

**问题证据**：

- 旧实现只验 JWT 签名/过期，logout 只写审计，旧 token 仍可用到 30 min TTL；
- 用户被停用或改角色后，旧 token 仍携带旧 role/scopes。

**实现**：

| 位置 | 变更 |
|---|---|
| `alembic/versions/0013_token_version.py` | `users.token_version integer NOT NULL DEFAULT 0` |
| `core/security.py` | `TokenClaims.token_version`；`create_access_token(token_version=...)`；JWT `ver` |
| `services/auth.py` | SQL 读取 active/token_version；`AuthUser` 新字段；`validate_claims()`；60 s 用户缓存；logout 递增版本 + invalidate |
| `api/deps.py` | `get_current_user` 在验签后调用 `validate_claims()`，使用 DB 的 role/scopes |
| 测试 | JWT `ver` 单测；logout 旧 token 401；停用/角色变更旧 token 401 |

**TDD 证据**：

```text
RED：
pytest backend/tests/unit/test_security.py -q → 2 failed
  TypeError: create_access_token() got an unexpected keyword argument 'token_version'
  AttributeError: 'TokenClaims' object has no attribute 'token_version'

GREEN：
pytest backend/tests/unit/test_security.py -q → 11 passed
pytest backend/tests/integration/test_api.py -q → 25 passed
pytest -m "not llm" -q → 735 passed, 2 deselected
ruff → All checks passed
mypy → Success: no issues found in 44 source files
远端 CI run 46165255830 → 733 passed + 2 skipped、93.71%；frontend 36s、docker 42s
```

**已知限制**：

- 60 s 缓存意味着其他进程的停用/角色变更最多 60 s 后生效；logout 在当前进程立即生效；
- logout 会撤销该用户所有 token（不只是当前 jti），符合“全端登出”的简单语义；
- 缓存是进程内内存，多副本需要等待 TTL 或后续共享缓存；
- 没有实现按 jti 的精确撤销列表；`token_version` 是全局版本；
- JWT `ver` 缺省按 0 处理，兼容迁移前已签发 token。

### 25.50 DeepSeek 成本单价配置（完成，2026-11-29）

**行为**：按 DeepSeek 价格表给本地评测配置单价，并按当前真实报告 token 估算成本。

**价格表口径**（`deepseek-flash`，2026-11）：

| 项目 | 高峰 | 空闲 |
|---|---:|---:|
| 输入缓存命中（元/M） | 0.04 | 0.02 |
| 输入缓存未命中（元/M） | 2 | 1 |
| 输出（元/M） | 8 | 4 |

**配置**：

- 本地 `.env` 设置 `DEEPSEEK_PRICE_INPUT_PER_M_CNY=2`、`..._OUTPUT...=8`；
- `.env.example` 保留 0（未配置），并注释价格表与“两个都 >0 才计算”的规则；
- 真实报告 `generated_at=2026-11-27T11:26Z`，即北京时间 19:26，按高峰档估算。

**成本计算**：

```text
prompt=45,860，completion=26,171（35 次成功调用，18 次完成 run）
高峰缓存未命中上界：
  45,860 / 1e6 * 2 + 26,171 / 1e6 * 8
  = 0.09172 + 0.209368
  = 0.301088 ≈ ¥0.3011
每次完成 run ≈ ¥0.3011 / 18 = ¥0.0167
```

**限制**：

- 当前代码只有单档输入/输出价，不区分缓存命中/未命中和高峰/空闲；2/8 是上界。
- `eval/report-real.json` 的 `cost_cny` 仍是 `null`，因为本轮没有重跑真实 API；
  下次带单价重跑后会回填。
- 若按缓存命中或空闲档，实际成本更低（约 ¥0.0084–0.0117/次）。

### 25.51 登录/注册页最小化 + 自助注册（完成，2026-11-29）

**行为**：

- 登录页改为极简布局：原项目浅色背景 + 蓝色主色 + 白色卡片，标题“登录页面”、
  副标题“输入账号和密码继续”、邮箱/密码、蓝色“登录”按钮、底部“创建账号”链接；
- 注册页同布局但可明显区分：标题“注册页面”、副标题“创建账号后自动登录，默认加入
  acme-retail”、占位符“设置邮箱/设置密码”、蓝色“创建账号”按钮、底部“返回登录”链接；
- 登录页支持选择登录角色：分析师（默认）/ 管理员，使用两段蓝色/白色分段按钮，
  选择结果随登录请求发送；后端校验账号角色，不匹配返回统一 401；
- 两页差异只在文案、按钮和占位符，布局与配色保持一致；
- 删除原登录页的品牌介绍、演示账号列表、右侧“为什么不是让大模型直接写 SQL”板块；
- 注册接口 `POST /api/v1/auth/register`：默认写入 `acme-retail`、角色 `analyst`；
  成功后直接返回登录 token，前端进入分析工作台；
- 重复邮箱返回 409 `EMAIL_ALREADY_REGISTERED`；密码沿用 ≥8 位校验；
- 演示账号统一移到根目录 [DEMO_ACCOUNTS.md](../DEMO_ACCOUNTS.md)。

**实现**：

| 位置 | 变更 |
|---|---|
| `api/schemas.py` | `RegisterRequest`；`LoginRequest.role` 可选 |
| `api/routes/auth.py` | `POST /auth/register`，201 + `LoginResponse`；登录透传 role |
| `services/auth.py` | `register()`；`login(role=...)` 校验角色，失败审计 `role_mismatch` |
| `core/errors.py` | `EmailAlreadyRegistered` 409 |
| `frontend/src/pages/LoginPage.tsx` | 极简登录表单 + 登录角色选择 + 注册链接 |
| `frontend/src/pages/RegisterPage.tsx` | 注册表单 + 登录链接 |
| `frontend/src/components/AuthShell.tsx` | 共用白色卡片与浅色背景 |
| `frontend/src/auth/AuthProvider.tsx` / `api/client.ts` | `register()` 自动登录 |
| `frontend/src/App.tsx` | `/register` 路由 |
| `frontend/src/styles/global.css` | `.auth-*` 样式；删除旧 login 板块 |
| `DEMO_ACCOUNTS.md` | 演示账号、租户、角色 |

**TDD 证据**：

```text
RED：
pytest backend/tests/integration/test_auth_register.py -q → 4 failed（路由 404）

GREEN：
pytest backend/tests/integration/test_auth_register.py -q → 4 passed
pytest backend/tests/integration/test_api.py::test_login_rejects_a_role_that_does_not_match_the_account -q → 1 passed
  - 注册后 role=analyst / tenant=acme-retail / token 可用
  - 重复邮箱 409
  - 短密码 422
  - 审计行 actor_id 匹配、detail 不含 email

前端：
npx vitest run src/pages/RegisterPage.test.tsx → 3 passed
npx vitest run src/pages/LoginPage.test.tsx → 9 passed（含角色选择请求）
npx vitest run → 20 files / 73 tests passed
npm run test:coverage → 74.52 / 75.83 / 77.55，门槛通过
npm run lint → 0 problems
远端 CI run 46174772041 → 738 passed + 2 skipped、93.75%；frontend 40s、docker 40s
```

**已知限制**：

- 自助注册固定到 `acme-retail`，不提供租户选择/邀请码；生产需要邀请或管理员创建；
- 没有邮箱验证、验证码、注册限流；公开接口只适合本地演示；
- 注册成功直接登录，未做“去登录页”二次确认；
- 登录页不再展示演示账号，账号见根目录 MD。
