# Tally

[![CI](https://github.com/SoulSigner/tally/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/SoulSigner/tally/actions/workflows/ci.yml)

收入对账与指标口径治理 Agent。财务确认收入与订单系统成交额对不上时，Tally 用**结构化 QuerySpec + 确定性 SQL 编译 + AST 策略门 + 只读角色/RLS + 独立 Verifier**，把差异拆成 5 类可复算的 bucket，并给出每个数字都能追溯到 SQL、快照和结果哈希的报告。

> 核心不是“8 个自主 Agent”，而是 **2 个 LLM 决策节点 + 6 个确定性组件 + 独立验证 + 数据库层治理**。
> PlanSpec Agent 一次调用同时产出计划与查询规格；Report Writer 负责报告表达。

## 当前状态

| 里程碑 | 状态 |
|---|---|
| P1（第 1 周）数据与治理底座 | 完成（数据 / 角色 / RLS / SQL 管线） |
| P2（第 2 周）后端与编排骨架 | 完成（API / 队列 / Worker / 阶段恢复） |
| P3（第 3 周）Agent 与验证 | 完成（PlanSpec / Analyst / 独立 Verifier） |
| P4（第 4 周）报告与前端 | 完成（Report Writer / 报告 API / React 三页） |
| P5（第 5 周）评测与加固 | 完成（20/20 标准题，12/12 拦截，P95 见下方实测） |
| P6（第 6 周）作品集与缓冲 | 完成（审计/截图/录屏/评测面板；真实 Key 与远端 CI 待外部验证） |

后端测试 **735 selected**（CI：733 passed + 2 skipped，因未构建 `frontend/dist`；另 2 条真实 DeepSeek `llm` 用例），覆盖率 **93.71%**（CI）；前端 69 tests + lint + build 通过。



## 文档

- [项目计划书](docs/01-plan.md)
- [架构设计书](docs/02-architecture.md)
- [开发文档](docs/03-development.md)
- [作品集与面试手册](docs/04-portfolio.md)
- [验收与验证报告](docs/05-verification.md)
- [优化与迭代计划](docs/06-optimization-plan.md)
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
python -m app.scripts.seed_demo_failures   # 可选：3 条只读失败分支演示 run（BLOCKED/验证失败/需澄清）
```

`build_golden` 的 P1 实测结果（整数分）：

```text
acme-retail: gross=879200000 recognized=842000000 difference=-37200000 residual=0
  timing -18000000(25) duplicate -6100000(20) refund -9200000(120)
  fee -3400000(4325) rounding -500000(204)
globex-demo: gross=38020346 recognized=37871885 difference=-148461 residual=0
```

## 运行完整应用

### 方式一：Docker Compose（推荐）

```powershell
# 前端由 Dockerfile 的 node 阶段构建，不需要本地 frontend/dist
copy .env.example .env
docker compose up -d --build db api worker reaper
docker compose --profile seed run --rm seed
# 打开 http://127.0.0.1:8000
```

`reaper` 随栈启动，周期性把心跳过期的 run 改回 `QUEUED`：worker 被 kill/OOM 后无需手工回收。
`reaper` 有独立 `reaper_last_poll` marker 与 healthcheck；worker 可水平扩展
（`docker compose up -d --scale worker=2`），每个 worker 写自己的
`worker_last_poll:<worker_id>`，健康检查接受任意一个新鲜 marker。

本机验证记录（2026-11-26）：`api healthy`、`worker claimed & completed`、
`/healthz 200`、前端 `/` 与深链 `/analysis/{id}` 均返回 200、报告与证据接口正常。

> 离线/镜像源受限时的等价命令：用本机已有的 PostgreSQL 16 / Python / Node 镜像覆盖构建参数
> ```powershell
> $env:TALLY_DB_IMAGE="pgvector/pgvector:pg16"   # 同一 PostgreSQL 16 上游镜像
> $env:TALLY_PYTHON_IMAGE="python:3.12-slim"     # 本机已有镜像；项目兼容 3.12+
> $env:TALLY_NODE_IMAGE="node:20-slim"           # 前端构建阶段；本机需已有该镜像
> $env:TALLY_PIP_INDEX_URL="https://mirrors.aliyun.com/pypi/simple/"
> docker compose build
> ```
>
> CI 另有独立 `docker` job：从干净 checkout 执行 `docker compose config --quiet`、
> `docker build -t tally-api:test .`，并检查镜像内 `/app/frontend/dist/index.html`。

### Docker Hub 不可达时（本机已配置 registry mirror）

本机对 `registry-1.docker.io:443` 不可达，但 `docker.m.daocloud.io` / `docker.1ms.run`
可达。已在 `%USERPROFILE%\.docker\daemon.json` 加入 mirror（原文件备份为
`daemon.json.bak`）：

```json
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://docker.1ms.run"
  ]
}
```

重启 Docker Desktop 并验证：

```powershell
docker desktop restart
docker info --format '{{json .RegistryConfig.Mirrors}}'
# ["https://docker.m.daocloud.io/","https://docker.1ms.run/"]

docker pull node:20-slim
docker pull python:3.13-slim
docker build -t tally-api:test .
docker run --rm tally-api:test test -f /app/frontend/dist/index.html
```

> mirror 是第三方镜像代理，适合公开基础镜像；生产构建建议固定 digest，或配置自有 registry。
> 本地先用 `python:3.12-slim` 缓存验证，随后默认 `python:3.13-slim` 构建通过（与 CI 一致）。

### 方式二：本地进程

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
mypy                           # 核心模块（core/domain/api）strict 类型检查
pytest -q                      # 单元测试；数据库不可用时集成/安全 DB 用例自动跳过
pytest backend/tests/integration -q
pytest backend/tests/security -q
$env:LLM_PROVIDER="deepseek"; pytest -m llm -q   # 真实 DeepSeek（本地手动，需 Key；CI 排除）

cd frontend
npm run lint                   # ESLint flat config（TS + react-hooks + jsx-a11y）
npm run test:coverage          # 69 tests + 覆盖率门槛（lines/statements 74、functions 75、branches 74）
npm run build
```

> CI 门槛：后端 coverage ≥ **93%**；前端 lines/statements ≥ **72%**、functions ≥ **75%**、
> branches ≥ **74%**。`check_doc_numbers` 同时校验 README 与 docs/04 的真实模型数字。
> CI 还执行 `pip-audit`、`npm audit --omit=dev --audit-level=high`，以及首屏 bundle 预算
> （entry ≤70 kB gzip、initial ≤80 kB；当前 63.54 / 67.51 kB，React Router v7）。

## 评测结果（实测）

```powershell
$env:PYTHONPATH="backend"
python -m app.scripts.run_eval
```

| 指标 | 实测 |
|---|---|
| 标准题合计（18 完成 + 2 拒绝） | 20/20 |
| 完成类（对账完成，18 题） | 18/18 |
| 拒绝类（不支持期间 / 澄清，2 题） | 2/2 |
| bucket 金额准确率 | 100%（18 次运行 × 5 bucket） |
| 未解释残差 | 0 分 |
| 对抗用例拦截 | 12/12 |
| 合法查询误杀 | 0 |
| claim 可追溯率 | 100%（126 claims，18 次运行 × 7） |
| SQL 执行成功率 | 54/54（18 次运行 × 3 条） |
| P50 端到端延迟 | 523 ms |
| P90 端到端延迟 | 575 ms |
| P95 端到端延迟 | 603 ms |
| LLM 调用次数 | 36（plan_spec 18 / report 18） |
| fallback 率 | 100%（18/18） |

> 以上为 `LLM_PROVIDER=mock` 的确定性链路结果（本地 PostgreSQL 16）。`20/20` 中只有
> 18 题是完成对账，Q19（不支持期间）与 Q20（澄清）是安全拒绝；拒绝题通过不代表对账完成。
> mock 的 Report Writer 文本不引用控制总额，会按设计回退到确定性模板，所以 mock 的
> fallback 率为 100%，该指标在真实模型下才反映模型降级。真实 DeepSeek 的延迟、token
> 成本与模型质量必须配置 Key 后重新评测，不能把 mock 数字当作真实模型成绩。完整报告见
> `eval/report.md`，原始数据见 `eval/report.json`；CI 用
> `python -m app.scripts.check_eval_thresholds` 校验这些门槛，用
> `python -m app.scripts.check_doc_numbers` 校验本表数字。
> 评测面板通过 `GET /api/v1/eval/summary`（admin / `platform:eval`）读取该 JSON，页面不使用示例数字。

运维指标：`GET /api/v1/ops/metrics`（admin / `platform:ops`）返回队列深度、`runs_by_status`、
阶段 P50/P95、LLM token/fallback、worker/reaper 心跳与审计链状态；按租户统计，10 s TTL 缓存，
不含问题原文或 PII。实现见 [开发文档 §25.34](docs/03-development.md)。

### 真实 DeepSeek 评测（`deepseek-flash`）

```powershell
$env:PYTHONPATH="backend"
python -m app.scripts.run_eval --provider deepseek   # 写 eval/report-real.{json,md}，不覆盖 mock 基线
```

| 指标 | 真实模型实测（2026-11-27） |
|---|---:|
| 标准题合计（18 完成 + 2 拒绝） | **20/20** |
| 完成类（对账完成） | 18/18 |
| 拒绝类（不支持期间 / 澄清） | 2/2 |
| 对抗用例拦截 | 12/12 |
| 未解释残差 | 0 分 |
| claim 可追溯率 | 100%（126 claims） |
| 端到端 P50 / P90 / P95 | **7,197 / 12,427 / 13,649 ms** |
| token（成功调用计量） | prompt 45,860 / completion 26,171（35 次调用：plan_spec 18 / report 17） |
| LLM fallback | 3/18 次运行（16.7%）：plan 0、report 3（空回答 2 + 数字不合规 1） |
| 成本 | 按 deepseek-flash 高峰缓存未命中 2/8 元/M 估算：18 次完成 run 合计约 **¥0.3011**，约 **¥0.0167/次**（上界；缓存命中/空闲更低；`cost_cny` 待下次真实评测回填） |

> 本轮全量 20 题继续 **20/20**；在 OPT-42 的错误分类 + 瞬时重试 + PlanSpec 2048 预算之上，
> 报告阶段又对“空回答”做了一次有界重试：fallback 从 **4/18 降到 3/18**，其中 1 次空回答
> 被重试救回，仍有 2 次空回答和 1 次数字不合规走确定性模板；P50 7.2s、P95 13.6s，
> 仍处于 15s 目标内。真实结果写 `eval/report-real.{json,md}`，不覆盖 mock 基线；
> mock 的 36 次调用与 603 ms 不能当作真实模型成绩。详见
> [开发文档 §25.39](docs/03-development.md)。

## 演示录屏（真实运行，22 秒）

![Tally 演示](docs/screenshots/demo.gif)

> 登录 → 发起对账 → 9 个阶段推进 → 差异桥 → 报告 → SQL 证据 → 治理审计 → 评测面板。
> 也提供 MP4：[demo.mp4](docs/screenshots/demo.mp4)（0.7 MB，画质更好）。

## 界面截图（真实运行）

截图由 `frontend/scripts/screenshots.mjs` 自动登录、发起对账并等待 `独立验证通过` 后截取。

| 登录 | 分析工作台 |
|---|---|
| ![登录页](docs/screenshots/01-login.png) | ![分析工作台](docs/screenshots/03-analysis.png) |

| 对账报告 | 查询证据 |
|---|---|
| ![对账报告](docs/screenshots/04-report.png) | ![查询证据](docs/screenshots/05-evidence.png) |

| 治理中心（含审计） | 评测面板 |
|---|---|
| ![治理中心](docs/screenshots/06-governance.png) | ![评测面板](docs/screenshots/07-evaluation.png) |

## 演示账号（本地合成数据）

| 账号 | 密码 | 租户 | 角色 |
|---|---|---|---|
| `analyst@acme.test` | `tally-demo-2026` | `acme-retail` | analyst |
| `admin@acme.test` | `tally-demo-2026` | `acme-retail` | admin |
| `analyst@globex.test` | `tally-demo-2026` | `globex-demo` | analyst |

这些账号只存在于本地合成数据中，不包含真实客户信息。

## 免责声明

本项目为作品集项目：使用合成数据、本地 Docker Compose，不做公网部署。安全表述为“多层治理 + 对抗测试”，不代表企业级合规或“绝对安全”。
