# Tally

收入对账与指标口径治理 Agent。财务确认收入与订单系统成交额对不上时，Tally 用**结构化 QuerySpec + 确定性 SQL 编译 + AST 策略门 + 只读角色/RLS + 独立 Verifier**，把差异拆成 5 类可复算的 bucket，并给出每个数字都能追溯到 SQL、快照和结果哈希的报告。

> 核心不是“8 个自主 Agent”，而是 **3 个 LLM 决策节点 + 6 个确定性组件 + 独立验证 + 数据库层治理**。

## 当前状态

| 里程碑 | 状态 |
|---|---|
| P1（第 1 周）数据与治理底座 | 完成（318 tests passed） |
| P2（第 2 周）后端与编排骨架 | 完成（371 tests passed） |
| P3（第 3 周）Agent 与验证 | 完成（430 tests passed） |
| P4（第 4 周）报告与前端 | 完成（前端 13 tests + build 通过） |
| P5（第 5 周）评测与加固 | 未开始 |
| P6（第 6 周）作品集与缓冲 | 未开始 |

## 文档

- [项目计划书](docs/01-plan.md)
- [架构设计书](docs/02-architecture.md)
- [开发文档](docs/03-development.md)
- [作品集与面试手册](docs/04-portfolio.md)
- [开发规则](agent.md)

## 环境要求

- Python 3.13
- Node.js 20（前端在 P4 引入）
- Docker Desktop（PostgreSQL 16）
- Windows 优先，命令保持跨平台

## 本地启动

```powershell
# 1. 依赖
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. 数据库
copy .env.example .env
docker compose up -d db
# 若本机无法拉取 postgres:16，可改用本机已有镜像：
#   $env:TALLY_DB_IMAGE="pgvector/pgvector:pg16"   # 同一 PostgreSQL 16 上游镜像

# 3. 迁移 + 合成数据 + 标准答案
$env:PYTHONPATH="backend"
alembic upgrade head
python -m app.scripts.seed --reset
python -m app.scripts.build_golden
```

`build_golden` 的 P1 实测结果（整数分）：

```text
acme-retail: gross=879200000 recognized=842000000 difference=-37200000 residual=0
  timing -18000000(25) duplicate -6100000(20) refund -9200000(120)
  fee -3400000(4325) rounding -500000(204)
globex-demo: gross=38020346 recognized=37871885 difference=-148461 residual=0
```

## 运行完整应用

```powershell
# 终端 1：API
$env:PYTHONPATH="backend"
uvicorn app.main:app --port 8000

# 终端 2：Worker
$env:PYTHONPATH="backend"
python -m app.workers.analysis_worker

# 终端 3：前端开发服务器（Vite 代理 /api 到 8000）
cd frontend
npm install
npm run dev
```

生产形态下 `npm run build` 的产物由 FastAPI 直接托管：打开 `http://127.0.0.1:8000` 即可使用三页控制台。
默认 `LLM_PROVIDER=mock`（确定性、离线）；配置 `DEEPSEEK_API_KEY` 并设置 `LLM_PROVIDER=deepseek` 后启用真实模型，
真实调用测试标记为 `llm`，只在本地手动运行。

## 测试

```powershell
ruff check backend
pytest -q                      # 单元测试；数据库不可用时集成/安全 DB 用例自动跳过
pytest backend/tests/integration -q
pytest backend/tests/security -q
```

## 演示账号（本地合成数据）

| 账号 | 密码 | 租户 | 角色 |
|---|---|---|---|
| `analyst@acme.test` | `tally-demo-2026` | `acme-retail` | analyst |
| `admin@acme.test` | `tally-demo-2026` | `acme-retail` | admin |
| `analyst@globex.test` | `tally-demo-2026` | `globex-demo` | analyst |

这些账号只存在于本地合成数据中，不包含真实客户信息。

## 免责声明

本项目为作品集项目：使用合成数据、本地 Docker Compose，不做公网部署。安全表述为“多层治理 + 对抗测试”，不代表企业级合规或“绝对安全”。
