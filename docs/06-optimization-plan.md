# Tally 优化与迭代计划

> 版本：v1.0（本轮完成）  
> 日期：2026-11-26  
> 状态：**本轮执行完成：18/19 任务完成；仅 OPT-03（远端 CI）因仓库无 git remote 未开始**  
> 基线：`v0.1.0`（HEAD `4dbdab4`）；后端 454 tests / 90% 覆盖率；前端 19 tests；评测 20/20、12/12、P95 5,218 ms（mock provider）  
> 目标：在不扩大既定 scope 的前提下，提升**可信度、安全性、演示体验与工程化水平**

---

## 1. 文档目的

本文件把“还能优化什么”固化为可执行的任务卡（ID、依赖、TDD 方案、验收标准、估算），供后续逐项启动。**当前不写任何实现代码、不改测试、不改运行配置**；启动时按任务卡逐条走 RED → GREEN。

---

## 2. 基线与差距证据

| 维度 | 当前基线 | 已确认差距 |
|---|---|---|
| 测试 | 454 passed，后端 90%，前端 19 passed | worker/reaper 主循环覆盖仍低；无真实 LLM 用例 |
| 恢复 | 阶段级恢复 + SIGKILL 演练通过 | `RunService.heartbeat()` 无调用方，长阶段仍可能被 reaper 误回收 |
| 真实模型 | Mock + fake-client 单测 | `llm` marker 无用例，真实 DeepSeek 未跑，成本未测 |
| 安全 | JWT、RBAC、AST Guard、只读角色 + RLS、PII 列权限 | 无限流、无 PII 输出扫描、无审计哈希链、Guard 拒绝未写独立审计 |
| 演示 | 截图 + 26 秒录屏 + 审计/评测页 | 无运行历史/深链；失败分支无法在 UI 复现；澄清流程无 UI |
| 工程 | Docker Compose + CI 文件 + 验收报告 | CI 未远端首跑；无 Python 锁文件；Docker 改动源码即重装依赖；日志非 JSON |

---

## 3. 优化原则

1. **不扩大承诺范围**：不做多月份、多币种、Redis/K8s、通用 ChatBI、完整 SSO（见计划书非目标）。
2. **先可信度，后炫技**：真实模型、恢复正确性、审计完整性优先于新页面。
3. **每项任务必须先有失败测试**（unit / integration / security / frontend 按层级选择），并提交 TDD 证据。
4. **不削弱既有断言**，不用 mock 数据当作真实模型成绩。
5. **文档随实现同步**：任务完成后更新 `docs/03-development.md` 对应实现记录与 `docs/05-verification.md`。
6. **可回滚**：数据库变更走 Alembic；行为变更保留旧路径的开关或 fallback。

---

## 4. 优先级与里程碑

### 4.1 总览

| 里程碑 | 主题 | 任务 | 估算 |
|---|---|---|---|
| M1 | 演示可信度 | OPT-01、OPT-04、OPT-05、OPT-06 | 约 22–26 h |
| M2 | 真实模型闭环 | OPT-02、OPT-03 | 约 12–16 h（含外部条件） |
| M3 | 安全与治理 | OPT-07、OPT-08、OPT-09、OPT-10、OPT-14 | 约 28–34 h |
| M4 | 产品体验 | OPT-12、OPT-13、OPT-15、OPT-16 | 约 26–32 h |
| M5 | 工程化 | OPT-11、OPT-17、OPT-18、OPT-19、OPT-20 | 约 30–36 h |

> 建议本轮先做 **M1 + M2**（约 35–42 h，面试前性价比最高），M3 视安全叙事需要追加，M4/M5 按余力推进。

### 4.2 推荐执行顺序

```text
OPT-01 心跳续期
  → OPT-04 前端 401
  → OPT-05 失败分支演示 + OPT-06 运行历史/深链
  → OPT-02 真实 DeepSeek（需 Key）→ OPT-03 CI 远端首跑
  → M3 安全治理（OPT-07 → 08 → 09 → 10 → 14）
  → M4 产品体验（OPT-12 → 13 → 15 → 16）
  → M5 工程化（OPT-17 → 11 → 18 → 19 → 20）
```

---

## 5. 任务卡

## M1 演示可信度

### OPT-01 长阶段心跳续期
- **优先级**：P0 ｜ **估算**：6 h ｜ **依赖**：无
- **现状证据**：`backend/app/services/runs.py` 中 `heartbeat()` 仅定义、无调用方；心跳只在 `claim_next` 与 `mark_stage_started` 时写一次。
- **目标行为**：run 执行期间，每 `HEARTBEAT_INTERVAL_SECONDS` 续一次心跳；终止/异常时停止线程；reaper 不会回收仍在执行的 run。
- **实现要点**：
  - `RunService.touch_heartbeat(run_id, worker_id)` 轻量 UPDATE；
  - `AnalysisWorker.execute()` 启动 daemon 线程（或 `contextmanager`），按间隔续心跳，`finally` 停止；
  - 配置：`heartbeat_interval_seconds`（默认 15），校验 `interval < stale_heartbeat_seconds`；
  - worker_id 校验失败即停止续期并记录。
- **TDD**：
  - unit：心跳线程在超时前至少调用 2 次（fake clock / 可注入 clock）；
  - integration：节点执行 70s（或把 stale 调到 2s、节点 sleep 4s）期间 heartbeat 保持新鲜，reaper 不回收；
  - integration：run 结束后线程停止，无残留 UPDATE。
- **验收**：慢节点场景下 run 不被 requeue；正常 run 仍 COMPLETED；新增测试全绿。
- **风险**：线程持有 DB 连接；需复用短连接，不能占住事务。

### OPT-04 前端全局 401 处理
- **优先级**：P0 ｜ **估算**：3 h ｜ **依赖**：无
- **现状证据**：`frontend/src/api/client.ts` 抛 `ApiError`，仅 `EvaluationPage` 判断 403；token 过期后页面停留在错误态。
- **目标行为**：任意 API 返回 401 → 清空内存 token → 跳转 `/login` 并保留提示。
- **实现要点**：`AuthProvider` 注册 `onUnauthorized` 回调；`apiFetch` 检测 401 调用；避免登录接口自身 401 触发循环。
- **TDD**：frontend 单测 mock `api.getRun` 抛 401 → 断言 token 清空、路由到 login；成功请求不触发。
- **验收**：修改 JWT TTL 为 1 分钟后过期，页面自动回登录；登录失败仍显示表单错误。

### OPT-05 失败分支演示（安全可复现）
- **优先级**：P0 ｜ **估算**：6 h ｜ **依赖**：OPT-06（列表入口）
- **现状证据**：BLOCKED / VERIFICATION_FAILED / NEEDS_CLARIFICATION 只有 pytest 覆盖，UI 无入口。
- **目标行为**：提供**只读、非执行**的失败 run 样例，可在 UI 展示阻断原因与审计记录；不得允许浏览器直接执行攻击 SQL。
- **实现要点**：
  - 新脚本 `app/scripts/seed_demo_failures.py`：直接写入 3 条终态 run（BLOCKED/VERIFICATION_FAILED/NEEDS_CLARIFICATION）+ 事件 + 审计，标记 `is_demo=true`（需迁移加列或复用 `question` 前缀，二选一需决策）；
  - 或 API 暴露 `POST /api/v1/analyses/demo-failures`（admin only）生成样例；
  - 前端在历史列表用标签区分“演示样例”；
  - 列表/详情展示失败原因、阶段、audit 链接。
- **TDD**：integration 脚本幂等；security 断言样例不可执行查询；frontend 三态渲染测试。
- **验收**：现场可从历史列表打开 3 种失败态，且不产生真实查询；`pytest` 安全套件不受影响。

### OPT-06 运行历史与深链
- **优先级**：P0 ｜ **估算**：8 h ｜ **依赖**：无
- **现状证据**：`app/api/routes/analyses.py` 无 `GET /analyses` 列表；token 仅内存，刷新后无法回到已完成 run。
- **目标行为**：`GET /api/v1/analyses?limit&before_created_at` 返回当前租户/用户可见 run（不含他人跨租户）；前端增加历史侧栏/页面；已完成 run 可通过 URL + 重新登录回到详情。
- **实现要点**：
  - SQL 过滤 `tenant_id`；admin 仅本租户（OPT-27 起 `/audit` 也强制本租户）；
  - 返回 `id/status/period/question/created_at/error_code` 摘要；
  - 前端 `useRuns` 列表 + 点击进入 `/analysis/{id}`；
  - token 持久化策略需决策（见 §7），默认仍内存。
- **TDD**：integration 分页/租户隔离/排序；frontend 列表渲染与点击导航。
- **验收**：两个租户互不可见；刷新后（重新登录）历史仍在；深链可用。

## M2 真实模型闭环

### OPT-02 真实 DeepSeek 验证与评测回填
- **优先级**：P0（外部依赖）｜ **估算**：8 h + Key ｜ **依赖**：`DEEPSEEK_API_KEY`
- **现状证据**：`llm` marker 无用例；`eval/report.json` provider=mock。
- **目标行为**：真实模型下 Planner/QuerySpec/Report Writer 全部通过 schema 校验与数字白名单；记录真实 token/延迟/成本；失败样例写入评测报告。
- **实现要点**：
  - `pytest -m llm` 最小 3 条：Planner、QuerySpec、Report（各 1 次真实调用，设 token 上限）；
  - `run_eval --provider deepseek` 支持（当前写死 mock）；
  - 成本计算：按 DeepSeek 单价 × usage；写入 `eval/report.json`；
  - `eval/report.md` 区分 mock/real 两段，不混合。
- **TDD**：llm 用例默认跳过；CI 不跑；本地手动执行并提交输出。
- **验收**：真实 Key 下 20 题结果、P95、成本、失败案例真实可复现；README 数字同步。
- **风险**：模型输出不稳定；需保留 fallback 并如实记录失败率。

### OPT-03 CI 远端首跑
- **优先级**：P0 ｜ **估算**：4 h ｜ **依赖**：可推送的远端仓库
- **现状证据**：`.github/workflows/ci.yml` 已提交，未远端运行。
- **目标行为**：push 后 backend（PG service + 迁移 + seed + golden + ruff + pytest + eval smoke）与 frontend（npm ci/test/build）均绿。
- **实现要点**：修复 service 容器角色初始化、Python 3.13 依赖、npm cache 路径；必要时拆 job。
- **验收**：远端绿色 run 链接 + 徽章（可选）。

## M3 安全与治理

### OPT-07 登录与创建限流
- **优先级**：P1 ｜ **估算**：5 h ｜ **依赖**：限流存储决策（§7）
- **现状**：错误码有 `RATE_LIMITED`，无实现。
- **目标**：登录失败（IP+email）与创建 run（user）按窗口限流，返回 429 与 `Retry-After`；不影响正常演示。
- **TDD**：integration 连续失败 N 次 → 429；窗口后恢复；合法用户不被误伤。
- **验收**：攻击脚本无法暴力尝试；审计记录限流事件。

### OPT-08 PII 输出扫描
- **优先级**：P1 ｜ **估算**：4 h ｜ **依赖**：无
- **现状**：DB 列权限 + Guard 已阻止 PII 查询；报告输出无兜底扫描。
- **目标**：报告/claims 文本命中邮箱、手机号、身份证等正则 → 拒绝（VERIFICATION_FAILED）或脱敏，并写审计。
- **TDD**：unit 构造含 PII 的 report → 拒绝；正常报告不误杀；与数字白名单共存。
- **验收**：PII 样例 0 泄漏；合法报告通过。

### OPT-09 审计哈希链 + Guard 拒绝审计
- **优先级**：P1 ｜ **估算**：8 h ｜ **依赖**：Alembic 迁移
- **现状**：`audit_events` append-only，无 `prev_hash`；Guard 拒绝只写 run_events。
- **目标**：每条审计包含 `prev_hash`/`entry_hash`；提供校验脚本；DENY 决策写审计。
- **实现要点**：迁移加列 + 触发器或应用层计算（需串行化处理并发）；`python -m app.scripts.verify_audit_chain`；Guard 拒绝写 `decision=DENY`。
- **TDD**：集成构造篡改行 → 链校验失败；正常追加 → 通过；并发追加不破坏链。
- **验收**：篡改可检测；审计查询 API 返回 hash 字段。

### OPT-10 结构化 JSON 日志
- **优先级**：P1 ｜ **估算**：6 h ｜ **依赖**：无
- **现状**：worker 使用 plain text；API 用 uvicorn 默认；request_id 未进日志。
- **目标**：API/worker 输出 JSON，字段含 `request_id/run_id/tenant_id/actor_id/stage/latency_ms/error_code`；禁止密码/JWT/PII/完整结果集。
- **TDD**：unit 捕获 log record → 断言字段与脱敏；integration 请求头 request_id 贯穿日志。
- **验收**：`docker compose logs api` 为 JSON；审计与日志一致。

### OPT-14 幂等键/运行记录 TTL
- **优先级**：P2 ｜ **估算**：4 h ｜ **依赖**：无
- **现状**：`idempotency_keys` 与旧 run 无清理策略。
- **目标**：脚本/定时任务清理超过 N 天的幂等键与终态 run（可选保留审计）；不删除进行中 run。
- **TDD**：integration 构造旧数据 → 清理后仍保留近期与审计；不误删。
- **验收**：可重复执行、幂等、dry-run 可用。

## M4 产品体验

### OPT-12 澄清流程 UI 闭环
- **优先级**：P1 ｜ **估算**：10 h ｜ **依赖**：真实模型（或可配置的澄清场景）
- **现状**：API 支持 `parent_run_id`/`clarification`；前端无 UI；Mock Planner 不触发澄清。
- **目标**：`NEEDS_CLARIFICATION` 时展示问题与输入框，提交后创建子 run；详情展示父子关系。
- **TDD**：backend integration 子 run 继承上下文且从 PLANNING 重跑；frontend 表单与跳转；Mock 场景可稳定复现。
- **验收**：一次澄清后完成对账；审计记录父子 run。

### OPT-13 渠道下钻面板 + 验证
- **优先级**：P1 ｜ **估算**：6 h ｜ **依赖**：无
- **现状**：Compiler 支持 drilldown，API/UI 只展示 bridge；渠道数据仅在 evidence。
- **目标**：详情 API 暴露 drilldown 结果（channel/region）；前端展示构成条；Verifier 增加“各渠道合计=控制总额”检查（已部分有测试）。
- **TDD**：integration 渠道合计恒等；frontend 渲染 5 渠道；Verifier 篡改渠道 → FAILED。
- **验收**：UI 可见渠道构成且可追溯到 evidence。

### OPT-15 报告 PDF 导出
- **优先级**：P2 ｜ **估算**：8 h ｜ **依赖**：导出方案决策（§7）
- **现状**：只有 Markdown 查看/下载。
- **目标**：一键导出 PDF（含 KPI、差异桥、引用与时间戳）；内容与已验证报告一致。
- **方案**：优先浏览器打印样式（`@media print` + 服务端无依赖）；若需服务端渲染再引入库（需批准）。
- **TDD**：frontend 打印视图快照/结构断言；后端无变更；手工验收 PDF 分页。
- **验收**：PDF 数字与报告完全一致，无 PII。

### OPT-16 可访问性与错误边界
- **优先级**：P2 ｜ **估算**：6 h ｜ **依赖**：无
- **现状**：抽屉无 focus trap；无 ErrorBoundary；部分空态不统一。
- **目标**：抽屉焦点捕获/归还、Esc 关闭（已有）；Skip link；ErrorBoundary 防白屏；`aria-live` 覆盖阶段变化；键盘可完成主流程。
- **TDD**：frontend 键盘 Tab/Esc 测试；错误边界渲染 fallback。
- **验收**：键盘全流程可用；Lighthouse 可访问性无阻断问题（手工记录）。

## M5 工程化

### OPT-11 重试退避与调度
- **优先级**：P1 ｜ **估算**：5 h ｜ **依赖**：无
- **现状**：`recover_stale()` 直接 `available_at = now()`，失败立即重试。
- **目标**：指数退避（如 5s/30s/2min，上限），超 `MAX_ATTEMPTS` 失败；审计记录退避原因。
- **TDD**：integration 连续 stale → available_at 递增；到上限 FAILED；正常 run 不受影响。
- **验收**：无重试风暴；指标可观测（事件字段）。

### OPT-17 uv 锁文件 + Docker 分层
- **优先级**：P1 ｜ **估算**：6 h ｜ **依赖**：无
- **现状**：无 Python 锁文件；`Dockerfile` 在 pip 前 COPY 源码 → 改代码即全量重装。
- **目标**：`uv.lock` 提交；Docker 先装依赖（`uv sync --frozen --no-install-project`），再 COPY 源码；构建缓存命中。
- **TDD/验收**：两次构建（只改代码）第二次 < 60s；`pip check` 通过；镜像可启动。
- **风险**：uv 版本固定；离线镜像源配置需文档化。

### OPT-18 Worker 健康检查与优雅停机
- **优先级**：P2 ｜ **估算**：4 h ｜ **依赖**：无
- **现状**：compose 仅 API 有 healthcheck；SIGTERM 不等待当前 run。
- **目标**：worker healthcheck（能连接 DB + 最近轮询时间）；收到 SIGTERM 时停止领取新任务，等待当前 run 完成或超时后退出（run 可通过阶段恢复续跑）。
- **TDD**：integration 发 SIGTERM → 当前 run 完成或安全 requeue；healthcheck 端点/脚本可用。
- **验收**：`docker compose ps` worker healthy；停机不产生双跑。

### OPT-19 类型检查与 OpenAPI 类型生成
- **优先级**：P2 ｜ **估算**：8 h ｜ **依赖**：无
- **现状**：CI 只有 ruff；前端 `types.ts` 手写。
- **目标**：mypy（核心模块）进 CI；`openapi-typescript` 生成前端类型并与手写差异对比。
- **TDD/验收**：`mypy backend/app` 通过（按模块逐步启用）；类型生成脚本可运行；CI 增加步骤。
- **风险**：一次性全量类型可能过大，先覆盖 domain/api/schemas。

### OPT-20 测试覆盖补齐
- **优先级**：P2 ｜ **估算**：8 h ｜ **依赖**：无
- **现状**：后端 90%；worker/reaper 主循环、部分错误分支未覆盖；前端 6 个测试文件。
- **目标**：后端 ≥ 92%；worker 主循环/优雅停机/重试路径覆盖；前端补 AnalysisPage 轮询与 Login 成功流程。
- **TDD**：先补失败断言再补实现（如发现缺陷按 bug 流程）。
- **验收**：覆盖率报告与门槛写入 CI（不阻断低于阈值的 PR 需团队决定）。

---

## 6. 暂不实施声明

- 本文件创建时**不启动任何任务**；不新增代码、迁移、依赖或 CI 变更。
- 启动任一任务前，需用户明确指定任务 ID（例如“开始 OPT-01”），并按任务卡的 TDD 流程执行。
- 任务卡只是方案，不是承诺；范围变化时先更新本文件再动代码。

---

## 7. 待确认问题（启动前）

| # | 问题 | 影响任务 | 建议默认 |
|---|---|---|---|
| Q1 | DeepSeek Key 何时可用、预算上限 | OPT-02 | 先完成其他项，Key 到位再跑 |
| Q2 | 是否允许把 JWT 放 `sessionStorage` 以改善刷新/深链 | OPT-06 | 默认仍内存；历史列表缓解 |
| Q3 | 限流存储：进程内 vs Postgres | OPT-07 | 单实例演示用进程内，文档标注 |
| Q4 | 审计哈希链用应用层计算还是 DB 触发器 | OPT-09 | 已定：应用层 + advisory lock 串行化（docs/03 §25.6） |
| Q5 | PDF 导出：浏览器打印 vs 服务端库 | OPT-15 | 先用打印 CSS，避免新依赖 |
| Q6 | SSE 是否进入本轮（计划书 Should） | 新增 | 默认不做，保持轮询 |

---

## 8. 启动检查清单（每项任务通用）

```text
[ ] 复述行为与验收标准
[ ] 确认测试层级与命令
[ ] 先写最小失败测试并确认 RED（失败原因是功能缺失）
[ ] 最小实现 → GREEN
[ ] 回归：ruff + pytest（+ frontend test/build）
[ ] 更新 docs/03 实现记录与 docs/05 验收证据
[ ] 提交（commit message 含任务 ID）
```

---

## 9. 状态看板（2026-11-26 执行结果）

| ID | 任务 | 优先级 | 状态 |
|---|---|---|---|
| OPT-01 | 长阶段心跳续期 | P0 | **完成**（2026-11-26，见 §10 与 docs/03 §25.1） |
| OPT-02 | 真实 DeepSeek 验证与回填 | P0 | **完成**（2026-11-26：全量真实评测 19/20、12/12、P95 25,843ms、tokens 44,685/32,255；成本待配单价，见 docs/03 §25.20） |
| OPT-03 | CI 远端首跑 | P0 | 未开始（外部阻塞：仓库仍未配置 git remote） |
| OPT-04 | 前端全局 401 | P0 | **完成**（2026-11-26，见 docs/03 §25.2） |
| OPT-05 | 失败分支演示 | P0 | **完成**（2026-11-26，见 docs/03 §25.4） |
| OPT-06 | 运行历史与深链 | P0 | **完成**（2026-11-26，见 docs/03 §25.3） |
| OPT-07 | 登录/创建限流 | P1 | **完成**（2026-11-26，见 docs/03 §25.8） |
| OPT-08 | PII 输出扫描 | P1 | **完成**（2026-11-26，见 docs/03 §25.5） |
| OPT-09 | 审计哈希链 + DENY 审计 | P1 | **完成**（2026-11-26，见 docs/03 §25.6） |
| OPT-10 | 结构化 JSON 日志 | P1 | **完成**（2026-11-26，见 docs/03 §25.7） |
| OPT-11 | 重试退避与调度 | P1 | **完成**（2026-11-26，见 docs/03 §25.10） |
| OPT-12 | 澄清流程 UI | P1 | **完成**（2026-11-26，见 docs/03 §25.16） |
| OPT-13 | 渠道下钻面板 + 验证 | P1 | **完成**（2026-11-26，见 docs/03 §25.13） |
| OPT-14 | 幂等键/运行 TTL | P2 | **完成**（2026-11-26，见 docs/03 §25.9） |
| OPT-15 | 报告 PDF 导出 | P2 | **完成**（2026-11-26，见 docs/03 §25.14） |
| OPT-16 | 可访问性与错误边界 | P2 | **完成**（2026-11-26，见 docs/03 §25.12） |
| OPT-17 | uv 锁文件 + Docker 分层 | P1 | **完成**（2026-11-26，见 docs/03 §25.15） |
| OPT-18 | Worker healthcheck/优雅停机 | P2 | **完成**（2026-11-26，见 docs/03 §25.11） |
| OPT-19 | mypy + OpenAPI 类型生成 | P2 | **完成**（2026-11-26，见 docs/03 §25.18；生成类型为参考，CI 只跑 mypy） |
| OPT-20 | 测试覆盖补齐 | P2 | **完成**（2026-11-26，见 docs/03 §25.17） |

### 9.1 本轮结果汇总（2026-11-26）

| 指标 | 本轮开始时 | 本轮结束时 |
|---|---|---|
| 后端测试 | 454 passed | **587 passed**（默认，另 3 条 llm） |
| 后端覆盖率 | 90% | **92%**（CI 门槛 92%） |
| 前端测试 | 19 passed | **53 passed**（16 个文件） |
| 类型检查 | 无 | **mypy strict 覆盖 core/domain/api（42 文件）** |
| 评测（mock） | 20/20、12/12、P95 5,218 ms | 20/20、12/12、**P95 4,640 ms** |
| 评测（真实 DeepSeek） | 未测（无 Key） | **19/20、12/12、P95 25,843 ms**；tokens 44,685/32,255；成本待配单价 |
| 迁移 | 0006 | **0009**（is_demo、审计哈希链、清理授权） |
| 容器 | 仅 API healthcheck | **api + worker 均 healthy**，JSON 日志、worker drain 实测 |
| 提交 | `6c1066a` | 本轮 26 个 commit（`52a78f1` → `0ca9099`） |

> 第二轮 OPT-21…OPT-35 + OPT-32/42/43/44 后：mock P50/P90/P95 **523/575/603 ms**、
> 后端 **696 passed**（默认，另 2 条 llm）、覆盖率 **94%**、前端 **69 passed** + lint/coverage；
> 真实 DeepSeek 20/20、P95 13,649 ms、fallback 3/18；见 §11。

未完成项均因外部条件：真实 DeepSeek Key、可推送的远端仓库。

---

## 10. 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-11-26 | v0.1 | 首版计划，未开始实施 |
| 2026-11-26 | v0.2 | 启动执行：OPT-01 完成（心跳续期 + `heartbeat()` 准入条件修正），回归 `pytest -q` 463 passed、`ruff` 通过 |
| 2026-11-26 | v0.3 | OPT-04 完成（全局 401 → 清 token + 登录页提示；登录接口不自触发），前端 24 tests + build 通过 |
| 2026-11-26 | v0.4 | OPT-06 完成（`GET /analyses` 租户隔离列表 + 最近运行卡片 + `?next=` 深链恢复），回归 `pytest -q` 469 passed、前端 29 tests + build 通过 |
| 2026-11-26 | v0.5 | OPT-05 完成（`is_demo` 迁移 0007 + `seed_demo_failures` 幂等脚本 + 列表“演示样例”标签），回归 `pytest -q` 474 passed、前端 30 tests + build 通过 |
| 2026-11-26 | v0.6 | OPT-08 完成（PII 正则扫描 + 报告/claims 拒绝落库，只记类型不记原值），回归 `pytest -q` 486 passed、`ruff` 通过 |
| 2026-11-26 | v0.7 | OPT-09 完成（0008 迁移 + 哈希链写入/校验脚本 + Guard DENY 审计 + 登出改走链），回归 `pytest -q` 498 passed、前端 31 tests + build 通过 |
| 2026-11-26 | v0.8 | OPT-10 完成（JSON 日志 + 请求追踪字段 + 脱敏 + `api.server` 入口），回归 `pytest -q` 508 passed、`ruff` 通过 |
| 2026-11-26 | v0.9 | OPT-07 完成（进程内滑动窗口限流 + `Retry-After` + 限流审计；分页游标改复合键防跳行），回归 `pytest -q` 518 passed、`ruff` 通过 |
| 2026-11-26 | v0.10 | OPT-14 完成（`purge_old_runs` 保留策略 + 0009 删除授权，审计与进行中 run 不动），回归 `pytest -q` 524 passed、`ruff` 通过 |
| 2026-11-26 | v0.11 | OPT-11 完成（回收退避 5→10→20…封顶 120s + 退避事件/审计），回归 `pytest -q` 529 passed、`ruff` 通过 |
| 2026-11-26 | v0.12 | OPT-18 完成（poll 标记 + healthcheck CLI + draining 日志 + compose 健康检查/停机宽限），回归 `pytest -q` 537 passed、`ruff` 通过 |
| 2026-11-26 | v0.13 | OPT-16 完成（ErrorBoundary + Skip link + 抽屉焦点陷阱/还原），前端 36 tests + build 通过 |
| 2026-11-26 | v0.14 | OPT-13 完成（详情 drilldown + 渠道构成面板 + Verifier `channel_breakdown` 独立复算），回归 `pytest -q` 539 passed、前端 39 tests + build 通过 |
| 2026-11-26 | v0.15 | OPT-15 完成（打印/导出 PDF：`@media print` + 按钮，零服务端依赖），前端 43 tests + build 通过 |
| 2026-11-26 | v0.16 | OPT-17 完成（`uv.lock` + uv 依赖分层 + `COPY --chown`，源码级重建 4.9s；容器内 api/worker healthy、JSON 日志、drain 实测） |
| 2026-11-26 | v0.17 | OPT-12 完成（澄清表单 → 子 run + 父子关系链接；后端合同特征测试），回归 `pytest -q` 540 passed、前端 50 tests + build 通过 |
| 2026-11-26 | v0.18 | OPT-20 完成（覆盖率 90%→93%，新增入口/健康检查/SPA/Guard/数字白名单等 33 条用例；CI 加覆盖率门槛与审计链自检），回归 575 passed、前端 52 tests + build |
| 2026-11-26 | v0.19 | OPT-19 完成（mypy strict 覆盖 core/domain/api 并进 CI；OpenAPI dump + `openapi-typescript` 生成参考类型提交），`uv lock` 更新 |
| 2026-11-26 | v1.1 | 下午续作：历史列表 keyset 分页；真实 DeepSeek 打通（模型名修正、token 上限、`llm` 3 条真实用例），白名单按真实输出改进并修复死循环 |
| 2026-11-26 | v1.2 | OPT-02 完成：真实模型全量评测 19/20、12/12、P95 25,843 ms；修复分维度 Verifier、QuerySpec 归一化、planner/queryspec/report 三类 prompt；真实结果独立写 `eval/report-real.*` |
| 2026-11-26 | v1.3 | 第二轮启动：OPT-21 完成（Verifier bucket 三合一，4,523ms → 20ms；mock P95 4,640 → 556ms；全量 590 passed） |
| 2026-11-26 | v1.4 | OPT-22 完成（query_plan 持久化完整 QuerySpec，恢复不再退回 fallback；region 崩溃恢复用例）；顺带修复快照哈希被误判为手机号的 PII 误报；回归 594 passed、评测 20/20、P95 572ms |
| 2026-11-26 | v1.5 | OPT-23 完成（compose 默认启动 reaper，崩溃 run 自动回收；部署契约 + 崩溃→回收→完成集成用例）；回归 598 passed |
| 2026-11-27 | v1.6 | OPT-24 完成（数字白名单 NFKC/万·亿/小数/科学计数 + CJK 边界；报告未知数字带反馈重试一次，仍失败回退确定性模板；PII/HTML 仍硬拒）；回归 607 passed、评测 20/20、P95 717ms |
| 2026-11-27 | v1.7 | OPT-25 完成（Planner + QuerySpec 合并为 PlanSpec Agent，一次调用产出 plan + specs；query_plan 改为确定性校验；架构不变量 3→2 个 LLM 节点）；回归 609 passed、评测 20/20、P95 584ms、llm_calls 54→36 |
| 2026-11-27 | v1.8 | OPT-25 补丁：真实 DeepSeek 会返回两条 drilldown，归一化后按 canonical key 去重（first-wins）而非整单回退；真实 PlanSpec + Report smoke 2 passed；回归 610 passed、评测 20/20、P95 576ms |
| 2026-11-27 | v1.9 | OPT-26 完成（切 run 报告/证据不串台；隐藏页暂停 + 指数退避；`/assets` immutable + gzip、shell no-cache；登录 `/governance`/`/evaluation` 深链；拒绝外部 next）；回归 613 passed、前端 66 passed、build 388.61 kB/gzip 123.71 kB |
| 2026-11-27 | v1.10 | OPT-27 完成（非本地环境强制强 JWT_SECRET；`/audit` 强制本租户、跨租户 403；登录失败/限流写 DENY 审计且不含密码/邮箱）；回归 621 passed |
| 2026-11-27 | v1.11 | OPT-28 完成（迁移 0010 七个性能索引含 partial；purge 分批每批 500 + `--batch-size`；可回滚/重建）；回归 625 passed、覆盖率 92% |
| 2026-11-27 | v1.12 | 写入 OPT-29 起后续计划（§12：基线/排期/7 张任务卡/条件任务/决策/DoD/风险），**未启动任务** |
| 2026-11-27 | v1.13 | OPT-29 完成（完成类/拒绝类拆分 18/18 + 2/2；by_kind、P50/P90、fallback；`check_eval_thresholds` + `check_doc_numbers` 进 CI；两个偶发测试改确定性等待/隔离）；回归 653 passed、覆盖率 94%、评测 P50 535 / P90 567 / P95 577 ms、llm_calls 36 |
| 2026-11-27 | v1.14 | OPT-31 完成（真实 DeepSeek 全量 20 题：20/20（18 完成 + 2 拒绝）、12/12、P50 5,814 / P90 7,671 / P95 15,786 ms、19 次成功调用、fallback 11/18；P95 仍超 15s 目标；`report-real.*` 更新） |
| 2026-11-27 | v1.15 | OPT-30 完成（Dockerfile node stage 内构建 SPA、运行镜像 `COPY --from`；ESLint flat config + `npm run lint`；coverage 门槛 65/70；CI 前端加 lint/coverage；新增 3 条 Dockerfile 契约 + 1 条 ESLint meta test；前端 67 passed）；本机 Docker Hub 不可达，`docker build` 未实测 |
| 2026-11-27 | v1.16 | OPT-34 完成（CSP/nosniff/frame DENY/no-referrer 中间件；1 MB 请求体上限含 chunked 防护；compose db 绑 `127.0.0.1:5432`；`.env.example` 标注生产口令必须覆盖；Chrome headless 在 CSP 下渲染登录页）；回归 663 passed、覆盖率 94% |
| 2026-11-27 | v1.17 | OPT-33 完成（admin/`platform:ops` 的 `GET /ops/metrics`：队列、runs_by_status、阶段 P50/P95、LLM token/fallback、worker/reaper、审计链；租户隔离 + 10s TTL + 无 PII）；回归 668 passed、覆盖率 94% |
| 2026-11-27 | v1.18 | OPT-35 完成（worker marker 改 per-worker + 旧 key 只读兼容；reaper 每轮写 `reaper_last_poll` + `reaper_healthcheck` + compose healthcheck；两 worker/杀一个用例；本机未跑 `--scale`）；回归 678 passed、覆盖率 94% |
| 2026-11-27 | v1.19 | OPT-32 完成（干净 seed 后重拍 7 张截图、22s demo GIF/MP4；README/docs/05 时长与说明更新；`check_doc_links` + 8 条测试进 CI）；回归 686 passed、覆盖率 94%；Wave A/B 全部完成 |
| 2026-11-27 | v1.20 | OPT-42 完成（provider 错误分类 + 瞬时重试 + PlanSpec 2048 token；plan fallback 7→0、总 fallback 11/18→4/18、P95 15,786→13,842 ms；fallback_reasons 进报告）；回归 694 passed、覆盖率 94% |
| 2026-11-27 | v1.21 | OPT-43 完成（评测页显示完成类 18/18 · 拒绝类 2/2 + P50/P90，旧报告兼容；前端 69 passed、页面覆盖率 4%→75%；截图/录屏复拍）；bundle 388.61→389.58 kB |
| 2026-11-27 | v1.22 | OPT-44 完成（报告空回答在 max_attempts=2 内重试一次；真实 fallback 4/18→3/18、P95 13,842→13,649 ms、调用 34→35；回归 696 passed、覆盖率 94%） |
| 2026-11-28 | v1.23 | OPT-45 完成（CI 新增 docker job：compose config + docker build + 镜像内 dist 检查；2 条契约测试；本机 Docker Hub 不可达、无 remote，CI 未实际运行；全量回归因宿主 Docker I/O 未跑完，unit 394 passed） |
| 2026-11-28 | v1.24 | 首次远端 CI（run 46112484118）失败：`PYTHON_IMAGE` ARG 在 FROM 后、config 测试继承 CI `JWT_SECRET`；修复 cbf5a7d 后 run 46128171617 全绿（frontend 26s / backend 697 passed + 2 skipped, 93.87% / docker 39s） |
| 2026-11-28 | v1.25 | OPT-46 完成（Actions 升到 checkout/setup-node/setup-python v7，Node 24；run 46129076637 三 job 全绿、annotations 为空） |
| 2026-11-28 | v1.26 | 本机 Docker Hub 不可达已解决：`daemon.json` 增加 `docker.m.daocloud.io` / `docker.1ms.run` mirrors；`docker pull node:20-slim` 与本地 `docker build` 成功，镜像内 dist 检查通过 |
| 2026-11-28 | v1.27 | OPT-48 完成（后端 coverage 门槛 92→93；前端 65/70→74/74/75/74；`check_doc_numbers` 校验 docs/04 真实 P50/P90/P95/fallback） |
| 2026-11-28 | v1.28 | OPT-49 完成（CI 加 pip-audit + npm audit high；Python 无已知漏洞，React Router 2 个 moderate 已记录；audit 步骤有契约测试） |
| 2026-11-28 | v1.29 | OPT-49 远端 CI run 46132736223 全绿（pip-audit 无漏洞、npm audit high 通过；backend 704 passed + 2 skipped、93.71%；frontend 39s；docker 40s） |
| 2026-11-28 | v1.30 | OPT-39 完成（三页 + ReportPanel 懒加载；首屏 entry 57.80 kB gzip / total 61.77 kB；`check:bundle` 预算 70/80 进 CI；前端 69 passed，覆盖率门槛 72/74/75/74） |
| 2026-11-28 | v1.31 | OPT-39 远端 CI run 46134549999 全绿（bundle 57.80/61.77 kB；backend 705 passed + 2 skipped、93.71%；frontend 38s；docker 44s） |
| 2026-11-28 | v1.32 | OPT-50 完成（react-router-dom 6.28→7.18.7；npm audit moderate 0；契约测试拒绝 v6；首屏 63.54/67.51 kB gzip，仍在预算内） |
| 2026-11-28 | v1.33 | OPT-50 远端 CI run 46136063398 全绿（npm audit 0；bundle 63.54/67.51 kB；backend 706 passed + 2 skipped、93.71%；frontend 48s；docker 40s） |
| 2026-11-28 | v1.34 | OPT-36 完成（snapshot_id 稳定哈希；execute 所有查询共享 REPEATABLE READ 事务，verify 复用、report 前关闭；resume 断言 ID 不变；unit 405 passed） |
| 2026-11-28 | v1.35 | OPT-36 远端 CI run 46154091523 全绿（backend 709 passed + 2 skipped、93.72%；frontend 27s；docker 42s） |
| 2026-11-28 | v1.36 | OPT-37 完成（platform 8 表 RLS；app 请求级 `app.tenant_id`；worker `tally_worker` BYPASSRLS；登录 admin、审计链 SECURITY DEFINER；backend 732 passed） |
| 2026-11-28 | v1.37 | OPT-37 远端 CI run 46163096318 全绿（backend 730 passed + 2 skipped、93.68%；frontend 30s；docker 45s） |
| 2026-11-29 | v1.38 | OPT-38 完成（users.token_version + JWT ver；logout 撤销旧 token；active/role/tenant/version 每请求回查，60s 缓存；backend 735 passed） |
| 2026-11-29 | v1.39 | OPT-38 远端 CI run 46165255830 全绿（backend 733 passed + 2 skipped、93.71%；frontend 36s；docker 42s） |
| 2026-11-29 | v1.40 | DeepSeek 成本单价配置（本地 2/8 元/M）；按真实报告 token 估算约 ¥0.3011 / 18 次 ≈ ¥0.0167/次；`cost_cny` 待重跑回填 |
| 2026-11-29 | v1.41 | 登录/注册页最小化 + 自助注册（固定 acme-retail/analyst，201 自动登录，重复邮箱 409）；演示账号移至根目录 `DEMO_ACCOUNTS.md` |
| 2026-11-29 | v1.42 | 登录/注册页 CI run 46170815106 全绿（backend 737 passed + 2 skipped、93.75%；frontend 39s；docker 44s） |
| 2026-11-29 | v1.43 | 登录/注册页改用 Tally 原有浅色/蓝色配色，并在副标题、按钮文案、占位符、底部链接上做可识别差异；前端 72 passed |
| 2026-11-29 | v1.44 | 登录页新增角色选择（分析师/管理员）；后端校验角色匹配，不匹配统一 401 并审计 role_mismatch；前端 73 passed |
| 2026-11-29 | v1.45 | 角色选择 CI run 46174772041 全绿（backend 738 passed + 2 skipped、93.75%；frontend 40s；docker 40s） |
| 2026-11-29 | v1.46 | 角色选择从原生 select 改为分析师/管理员分段按钮，选中态蓝色；前端 73 passed |

---

## 11. 第二轮优化（2026-11-26 起）

> 第一轮 18/19 完成后做了一次独立审计（性能 / 安全 / 前端 / 恢复一致性），
> 以下为第二轮任务卡，编号从 OPT-21 起，仍按 `agent.md` 的 RED → GREEN 流程执行。

| ID | 任务 | 优先级 | 状态 |
|---|---|---|---|
| OPT-21 | Verifier bucket 三合一（一条分组 SQL，`MIN(id)` 去重走 hash join） | P0 | **完成**（4,523ms → 20ms；mock P95 4,640 → 556ms；见 docs/03 §25.21、docs/05 §2.28） |
| OPT-22 | 恢复一致性：QuerySpec 写入 stage payload，修复 resume 丢 LLM 查询规格 | P0 | **完成**（query_plan payload 存完整 specs + `build_state` 回填；region 恢复用例；见 docs/03 §25.22、docs/05 §2.29） |
| OPT-23 | compose 部署 reaper，崩溃的 run 可自动回收 | P0 | **完成**（默认启动 `reaper` 服务，同镜像 + 依赖 db/api healthy + restart；崩溃→回收→第二 worker 完成用例；见 docs/03 §25.24、docs/05 §2.30） |
| OPT-24 | 数字白名单 NFKC/万·亿归一 + 报告失败回退模板 | P0 | **完成**（NFKC/单位/小数/科学计数 + CJK 边界；未知数字先反馈重试一次再回退模板；见 docs/03 §25.25、docs/05 §2.31） |
| OPT-25 | planner + queryspec 合并为一次 LLM 调用（**需先确认架构不变量**） | P1 | **完成**（PlanSpec Agent 一次调用产出 plan + specs；query_plan 改为确定性校验；重复 drilldown first-wins；2 次 LLM/run；见 docs/03 §25.26、docs/05 §2.32） |
| OPT-26 | 前端切 run 串台 / 轮询降载 / gzip + immutable 缓存 | P1 | **完成**（报告/证据按 run/query 归属渲染；隐藏页暂停 + 指数退避；`/assets` immutable + gzip；登录三类深链；前端 66 tests；见 docs/03 §25.27、docs/05 §2.33） |
| OPT-27 | 安全默认值：JWT 启动校验、`/audit` 强制租户、登录失败审计 | P1 | **完成**（非本地环境拒绝默认/短 JWT 密钥；跨租户审计 403；登录失败/限流 DENY 审计不含密码/邮箱；见 docs/03 §25.28、docs/05 §2.34） |
| OPT-28 | 索引 0010（heartbeat/parent_run_id/updated_at/tenant+created+id）+ purge 分批 | P2 | **完成**（7 个索引含 3 个 partial；purge 每批 500 一个事务，`--batch-size`；见 docs/03 §25.29、docs/05 §2.35） |
| OPT-29 | 评测口径（按 kind、fallback 率、P50/P90）+ CI 指标门槛 + 文档数字单一来源 | P2 | **完成**（完成类 18/18 与拒绝类 2/2 拆分；by_kind、P50/P90、fallback；`check_eval_thresholds` + `check_doc_numbers` 进 CI；两个偶发测试改确定性等待/隔离；见 docs/03 §25.30、docs/05 §2.36） |
| OPT-30 | Docker 前端多阶段构建 + ESLint/覆盖率门槛 | P2 | **完成**（node stage 内 `npm ci && npm run build`，运行镜像只拷 dist；ESLint flat config + `npm run lint` 0 problems；coverage 门槛已收紧到 lines/statements 74、functions 75、branches 74（OPT-48）；CI 加 lint/coverage；docker build 已由 OPT-45 的 CI job 验证；见 docs/03 §25.32、docs/05 §2.38） |
| OPT-31 | 真实 DeepSeek 全量复测（外部 Key） | P0（外部） | **完成**（2026-11-27：20/20（18 完成 + 2 拒绝）、12/12、P50 5,814 / P90 7,671 / P95 15,786 ms；19 次成功调用；fallback 11/18；见 docs/03 §25.31、docs/05 §2.37） |
| OPT-33 | 可观测性：ops 指标端点 | P1 | **完成**（admin/`platform:ops` 的 `GET /api/v1/ops/metrics`：队列、runs_by_status、阶段 P50/P95、LLM token/fallback、worker/reaper、审计链；按租户 + 10s TTL；见 docs/03 §25.34、docs/05 §2.40） |
| OPT-34 | 安全收口：响应头、请求体上限、DB 端口 | P1 | **完成**（CSP 强制 + nosniff/frame DENY/no-referrer；1 MB 请求体上限含 chunked 绕过防护；compose db 改 `127.0.0.1:5432`；Chrome headless 在 CSP 下渲染出登录页；见 docs/03 §25.33、docs/05 §2.39） |
| OPT-35 | Worker 水平扩展 + reaper 健康检查 | P2 | **完成**（`worker_last_poll:<worker_id>` 多标记 + 旧 key 只读兼容；reaper 每轮 `reaper_last_poll` + `reaper_healthcheck` + compose healthcheck；两个 worker/杀一个用例；本机未跑 `--scale`；见 docs/03 §25.35、docs/05 §2.41） |
| OPT-32 | 作品集、截图与录屏刷新（数字冻结后） | P0 | **完成**（干净 seed 后重拍 7 张截图 + 22s demo GIF/MP4；README/docs/05 时长与说明更新；新增 `check_doc_links` 并进 CI；见 docs/03 §25.36、docs/05 §2.42） |
| OPT-42 | 真实模型稳定性：错误分类 + 瞬时重试 + PlanSpec 输出预算 | P0 | **完成**（plan fallback 7→0、总 fallback 11/18→4/18、P95 15,786→13,842 ms；错误 kind/status/attempts 写入 payload；`fallback_reasons`；见 docs/03 §25.37、docs/05 §2.43） |
| OPT-43 | 评测页完成/拒绝拆分 + P50/P90 | P1 | **完成**（UI 显示完成类 18/18 · 拒绝类 2/2、P50 523 / P90 575；旧报告兼容；前端 69 tests、页面覆盖率 4%→75%；截图/录屏复拍；见 docs/03 §25.38、docs/05 §2.44） |
| OPT-44 | 报告空回答有界重试（OPT-42 收尾） | P1 | **完成**（空回答在 `max_attempts=2` 内重试一次；真实 fallback 4/18→3/18、P95 13,842→13,649 ms、调用 34→35；见 docs/03 §25.39、docs/05 §2.45） |
| OPT-45 | CI Docker 构建 job | P1 | **完成**（`docker` job：compose config → docker build → 检查镜像内 `frontend/dist/index.html`；首次 run 失败暴露 `PYTHON_IMAGE` ARG 位置与 config 测试环境依赖，修复后 run `46128171617` 三 job 全绿；见 docs/03 §25.40、docs/05 §2.46） |
| OPT-46 | GitHub Actions 升级到 Node 24 | P2 | **完成**（checkout/setup-node/setup-python 升到 v7，契约测试拒绝 v4/v5；run `46129076637` 三 job 全绿、annotations 为空；见 docs/03 §25.41、docs/05 §2.47） |
| OPT-47 | 本地 Docker Hub registry mirror | P1 | **完成**（`daemon.json` 加 `docker.m.daocloud.io` / `docker.1ms.run`；`docker pull node:20-slim` 与本地多阶段 `docker build` 成功，镜像内 dist 检查通过；见 docs/03 §25.42、docs/05 §2.48） |
| OPT-48 | 质量门槛收紧 + docs/04 数字校验 | P1 | **完成**（后端 coverage 92→93；前端 65/70→74/74/75/74，OPT-39 后调整为 72/72/75/74；`check_doc_numbers` 校验 docs/04 真实 P50/P90/P95/fallback；见 docs/03 §25.43、docs/05 §2.49） |
| OPT-49 | 依赖漏洞扫描进 CI | P2 | **完成**（pip-audit 无已知漏洞；npm audit high 门槛通过，2 个 React Router moderate 已记录；CI 契约测试；见 docs/03 §25.44、docs/05 §2.50） |
| OPT-39 | 前端路由级懒加载 + 包体预算 | P2 | **完成**（三页 + ReportPanel 懒加载；首屏 entry 57.80 kB gzip / total 61.77 kB；`check:bundle` 预算 70/80 进 CI；见 docs/03 §25.45、docs/05 §2.51） |
| OPT-50 | React Router v7 升级 | P1 | **完成**（`react-router-dom@7.18.7`；npm audit moderate 0；契约测试拒绝 v6；entry 63.54/67.51 kB gzip 仍在预算内；见 docs/03 §25.46、docs/05 §2.52） |
| OPT-36 | 快照语义：稳定 `snapshot_id` + run 级 reader 事务 | P2 | **完成**（ID 改为 tenant/data_version/rule_version/period 稳定哈希；execute 所有查询共享 REPEATABLE READ 事务，verify 复用并在 report 前关闭；resume 断言 ID 不变；见 docs/03 §25.47、docs/05 §2.53） |
| OPT-37 | platform 表 RLS + worker 服务角色 | P3 | **完成**（8 张 platform 表 RLS；app 请求级 tenant，worker `tally_worker` BYPASSRLS；登录 admin、审计链 SECURITY DEFINER；见 docs/03 §25.48、docs/05 §2.54） |
| OPT-38 | JWT 撤销/登出黑名单 + active/role 回查 | P3 | **完成**（`users.token_version` + JWT `ver`；logout 递增并撤销旧 token；每请求回查 active/role/tenant/version，60s 缓存；见 docs/03 §25.49、docs/05 §2.55） |

> OPT-36 起为条件/候选任务，见 §12.5；§11 只保留状态。
>
> **§12 状态：Wave A/B + OPT-42…OPT-50 + OPT-36/37/38 + OPT-39 完成。**

---

## 12. 后续计划（OPT-29 起，2026-11-27 制定；OPT-29 已完成）

> 本节是任务卡，不是承诺。启动前先确认 §12.6 的决策项；每项仍按 `agent.md` 的
> RED → GREEN 流程执行，完成后回写 §11 状态、docs/03 实现记录与 docs/05 验证证据。

### 12.1 当前基线（2026-11-27，OPT-29 完成后）

| 项 | 当前值 |
|---|---|
| 后端测试 | **740 selected**（CI：738 passed + 2 skipped；另 2 条 `llm`） |
| 后端覆盖率 | **93.75%**（CI：4874 行，299 行未覆盖） |
| 前端测试 / 构建 | **73 passed**（含 ESLint 配置 meta test + 评测页拆分）+ lint 0 problems + coverage 门槛；首屏 entry **63.89 kB / gzip 68.03 kB**（React Router v7），markdown 拆到懒加载 chunk |
| 评测（mock） | **20/20（完成类 18/18 + 拒绝类 2/2）**、12/12、P50 **523 ms** / P90 **575 ms** / P95 **603 ms**、`llm_calls=36`（plan_spec 18 / report 18）、fallback report 18（mock 模板回退） |
| 评测（真实 DeepSeek） | **20/20（完成类 18/18 + 拒绝类 2/2）**、12/12、P50 **7,197** / P90 **12,427** / P95 **13,649 ms**、35 次成功调用（plan_spec 18 / report 17）、fallback 3/18（16.7%；空回答 2 + 数字不合规 1）；P95 在 15s 目标内 |
| 迁移 | HEAD `0010_perf_indexes`（7 索引 + 冗余索引清理） |
| 部署 | compose `db/api/worker/reaper`；CI 三 job 全绿；本机 Docker Hub 已配置 registry mirror |
| 已知债务 | docs/04 的 token/测试数仍手写、真实模型空回答 2/18 + 数字不合规 1/18、真实报告 `cost_cny` 待下次评测回填（已按 2/8 元/M 估算约 ¥0.0167/次）、devDependencies（vitest/tinypool）仍有 dev-only 公告、自助注册无邮箱验证/限流 |

### 12.2 计划原则

1. **不扩大既定 scope**：单期间、单币种、本地部署；不引入 Redis/Celery/Kafka/K8s/SSE，不新增 LLM 节点。
2. **先可信度，再功能**：真实评测、CI 门槛、文档一致性优先于新页面/新指标。
3. **每项先写失败测试**；验收必须有命令与真实输出，不能只改文档。
4. **可回滚**：数据库改动走 Alembic 且验证 downgrade；行为改动保留 fallback/开关。
5. **数字单一来源**：能机器校验的数字不重复手写；不能校验的标注测量时间与 commit。
6. **外部依赖显式阻塞**：DeepSeek Key、可推送 git remote 未就绪时，不把预期写成实测。

### 12.3 排期总览

| 阶段 | 任务 | 主题 | 估算 |
|---|---|---|---|
| Wave A（必做） | OPT-29 / OPT-31 / OPT-32 | 评测可信度 → 真实复测 → 作品集数字冻结 | 约 18 h（含外部 Key） |
| Wave B（工程收口） | OPT-30 / OPT-33 / OPT-34 / OPT-35 | 前端可复现构建与 lint、观测、安全头、worker 扩展 | 约 25 h |
| Wave C（按余力） | OPT-36 / OPT-39 | 快照语义、前端懒加载与包体预算 | 约 10 h |
| 条件任务 | OPT-37 / OPT-38 | platform RLS、JWT 撤销（需决策） | 约 12 h |
| 外部/可选 | OPT-40 / OPT-41 | 远端 CI 首跑、依赖漏洞扫描 | 约 4 h |

> 推荐顺序：**Wave A/B + OPT-42 已完成**；OPT-36/39 是按余力的功能项，OPT-37/38 需要先做安全决策，
> OPT-40/41 依赖远端仓库/依赖源。不要为了“做完清单”而扩大既定 scope。

### 12.4 任务卡（Wave A / B）

#### OPT-29 评测口径、CI 指标门槛与文档数字单一来源

> 状态：**已完成**（2026-11-27）；实现记录见 docs/03 §25.30，验证证据见 docs/05 §2.36。

- **优先级**：P0 ｜ **估算**：8 h ｜ **依赖**：无
- **现状证据**：
  - `run_eval.py` 的 `completion_rate = passed / total`，Q19（不支持期间）与 Q20（澄清）通过也算“完成”，20/20 与真实对账完成率混在一起；
  - 报告只有 P95，没有 P50/P90、fallback 率、按 kind 拆分；
  - CI 的评测步骤是 `run_eval --limit 3`，不校验任何指标，回归不会失败；
  - README、docs/04、docs/05 手写 P95/测试数/拦截数，已经出现过 4,640/5,218/556/717/584/576 多个版本。
- **目标行为**：
  1. `eval/report.json` 增加 `metrics.positive_total/positive_passed/refusal_total/refusal_passed`、`fallback_runs/fallback_rate`、`p50/p90/p95`、按 kind 的通过率；保留现有字段以免前端评测页破坏。
  2. 报告 Markdown 分“完成类 / 拒绝类 / 对抗类”三张表，明确 `20/20` 中哪些是安全拒绝而非对账完成。
  3. 新增 `app/scripts/check_eval_thresholds.py`：读取 `report.json`，标准题未全过、对抗未全拦、误杀 > 0、残差 ≠ 0、P95 超阈值（mock 2000 ms）任一命中即 exit 1；CI 用完整 mock 评测（不用 `--limit 3`）并调用它。
  4. 新增 `app/scripts/check_doc_numbers.py`：校验 README 中可机器读取的数字（P95、20/20、12/12、llm_calls）与 `eval/report.json` 一致；测试数允许人工同步，但脚本输出提示。
  5. 顺手治理两个偶发测试：`test_heartbeat_keeps_a_long_stage_alive` 与 `test_an_unreadable_marker_is_unhealthy` 在高负载下偶发；先复现，再修线程 join/状态清理，不做无依据的放宽。
- **TDD**：
  - unit：`percentile`（P50/P90/P95）、按 kind 汇总、fallback 率、混入拒绝题时的完成率；
  - unit：threshold 脚本对正常/被篡改 JSON 的 exit code；doc-check 脚本对临时 README 的通过/失败；
  - integration/eval：`run_eval --limit 3` 返回新字段且旧字段仍在。
- **验收命令**：
  ```powershell
  pytest backend/tests/unit/test_eval_metrics.py backend/tests/unit/test_eval_thresholds.py -q
  $env:PYTHONPATH="backend"; python -m app.scripts.run_eval
  python -m app.scripts.check_eval_thresholds
  python -m app.scripts.check_doc_numbers
  pytest -q
  ```
- **风险**：JSON schema 变化影响 `EvaluationPage`；新增指标要向后兼容；全量 mock 评测进 CI 会增加约 40–60 s。

#### OPT-30 Docker 前端多阶段构建 + ESLint + 前端覆盖率门槛

> 状态：**已完成**（2026-11-27）；Dockerfile 契约测试 3 passed、`npm run lint` 0 problems、
> `npm run test:coverage` 67 passed（66.28% lines / 74.43% branches / 72.09% functions）；
> 本机 Docker Hub 不可达已通过 registry mirror 解决；`docker build` 与镜像内 dist 检查均通过。
> 见 docs/03 §25.42、docs/05 §2.48。

- **优先级**：P1 ｜ **估算**：8 h ｜ **依赖**：无
- **现状证据**：
  - [Dockerfile](../Dockerfile) 只 `COPY frontend/dist`，而 `frontend/dist` 被 `.gitignore` 忽略；干净 clone 直接 `docker compose build` 会失败，README 要求先手工 `npm ci && npm run build`；
  - 仓库没有 ESLint/Prettier 配置，`package.json` 无 `lint` 脚本；
  - CI 前端只跑 `npm test` + `npm run build`，无覆盖率门槛、无 lint。
- **目标行为**：
  1. Dockerfile 改多阶段：`node:20-slim` 里 `npm ci && npm run build`，最终镜像只拷贝 `dist`；`.dockerignore` 调整；`docker build` 从干净源码可复现。
  2. 加 ESLint flat config（typescript-eslint + react-hooks + jsx-a11y），`npm run lint`；先修现有违规，不一次性引入大量风格规则。
  3. 加 `@vitest/coverage-v8` 与 `npm run test:coverage`，阈值按实测基线设定（建议 lines/functions ≥70%，branches 先不设或 ≥60%）。
  4. CI 前端 job：`npm ci` → `npm run lint` → `npm run test:coverage` → `npm run build`；加 npm 缓存。
- **TDD/验证**：
  - Dockerfile 契约测试（检查 `FROM node`、`npm run build`、最终 stage `COPY --from`）；
  - ESLint 用一条明确违规的临时 fixture 验证规则生效（测试后删除或放 `frontend/tests/fixtures`）；
  - 覆盖率命令与阈值在 `vitest.config.ts` 中可验证。
- **验收命令**：
  ```powershell
  docker build -t tally-api:test .        # 不需要预先 frontend/dist
  cd frontend; npm ci; npm run lint; npm run test:coverage; npm run build
  ```
- **风险**：Node/npm 源不可用时构建失败（保留本机构建回退说明）；ESLint 首次接入可能暴露很多问题，需拆分提交；覆盖率基线要先测量再定阈值。

#### OPT-31 真实 DeepSeek 全量复测（外部 Key）

> 状态：**已完成**（2026-11-27）；实测 20/20（18 完成 + 2 拒绝）、12/12、
> P50 5,814 / P90 7,671 / P95 15,786 ms、19 次成功调用、fallback 11/18；
> P95 仍超 15s 目标，成本因未配置单价留空；见 docs/03 §25.31、docs/05 §2.37。

- **优先级**：P0（外部依赖）｜ **估算**：4 h + Key ｜ **依赖**：`DEEPSEEK_API_KEY`、预算
- **现状证据**：`eval/report-real.*` 仍是 OPT-24/25 前数据（19/20、P95 25,843 ms、50 次调用）；合并后只跑过 2 条 live smoke（9.89 s）。
- **目标行为**：
  1. `run_eval --provider deepseek` 跑完 20 题；预期 Q02 因「数字重试→模板回退」变为完成，真实完成率与 P95 以实测为准。
  2. 记录 `llm_calls`（预期 2/run）、tokens、fallback 率、P50/P90/P95；配置 `DEEPSEEK_PRICE_INPUT/OUTPUT_PER_M_CNY` 后回填 `cost_cny`。
  3. 真实结果继续写 `report-real.*`，不覆盖 mock 基线；README/docs/04 的真实表只引用这次结果，若未达预期如实记录失败案例。
- **TDD/验证**：
  - `llm` 标记用例保持 2 条（PlanSpec、Report）；如加评测脚本测试，必须默认跳过；
  - 手工命令与输出写入 docs/05 的迭代验证小节（编号顺延）；
  - 检查 `report-real.json` 的 `provider`、`llm_calls_by_purpose`、`cost_cny` 不为空/不伪造。
- **风险**：模型输出波动、Key 限流/欠费、成本；失败时保留失败样本，不静默重试。

#### OPT-32 作品集、截图与录屏刷新（数字冻结后）

> 状态：**已完成**（2026-11-27）；干净 seed 后重拍 7 张截图、重录 22s GIF/MP4，更新 README/docs/05；
> 新增 `check_doc_links` 并进 CI；见 docs/03 §25.36、docs/05 §2.42。

- **优先级**：P0 ｜ **估算**：6 h ｜ **依赖**：OPT-29、OPT-31
- **现状证据**：截图/录屏生成于早期（3 LLM 节点、P95 4.6 s）；`docs/04` 与 README 已改文案，但图片仍可能显示旧阶段/旧数字；`screenshots.mjs`/`demo-gif.mjs` 依赖本机 Chrome 路径。
- **目标行为**：
  1. 按当前代码重新 seed/eval，跑 `frontend/scripts/screenshots.mjs` 与录屏脚本，替换 7 张截图与 demo GIF/MP4。
  2. 更新 README 图片说明、docs/04 的演示脚本/数字、docs/05 §2.7 的产物尺寸。
  3. 检查所有对外数字（2 LLM、P95、测试数、迁移 0010）只有一处来源或互相一致；检查图片链接无 404。
- **TDD/验证**：
  - 新增文档链接检查脚本（当前无）；
  - `python -m app.scripts.check_doc_numbers`（OPT-29 产出）通过；
  - 手工核对录屏里不出现旧版“Planner → QuerySpec”文案。
- **风险**：截图脚本依赖 Chrome/FFmpeg 本机路径；录屏耗时可重跑；不要用旧截图充数。

#### OPT-33 可观测性：ops 指标端点

> 状态：**已完成**（2026-11-27）；`GET /api/v1/ops/metrics`（admin / `platform:ops`）按租户
> 返回队列、状态、阶段 P50/P95、LLM token/fallback、worker/reaper、审计链；10s TTL，
> 不含 PII。见 docs/03 §25.34、docs/05 §2.40。

- **优先级**：P1 ｜ **估算**：8 h ｜ **依赖**：无
- **现状证据**：只有 JSON 日志与 `/healthz`、`/readyz`；看不到队列深度、各阶段耗时、LLM token/降级率、run 结局分布。
- **目标行为**：
  1. admin-only `GET /api/v1/ops/metrics`（或 `/api/v1/eval/ops`）返回 JSON：`queued`、`delayed`、`oldest_queued_age_s`、`runs_by_status`、`stage_latency_ms{p50,p95}`、`llm_calls/tokens/fallback_rate`、`workers`/`reaper` 最近心跳、`audit_chain_ok`。
  2. 查询复用现有索引；短 TTL 缓存（如 10 s）避免每次全表聚合；不返回 PII/问题原文。
  3. 治理页或评测页增加只读指标区（可选，优先 API + 文档）。
- **TDD**：integration 断言字段/权限/租户范围/无 PII；unit 测缓存与空库；注入一条失败 run 验证 `runs_by_status`。
- **验收**：`GET` 200（admin）、403（analyst）、401（匿名）；空库不报错；文档记录字段含义。
- **风险**：聚合查询成本；先加索引（0010 已覆盖部分）；必要时用 `run_events` 采样而非全量。

#### OPT-34 安全收口：响应头、请求体上限、DB 端口

> 状态：**已完成**（2026-11-27）；CSP 直接强制（构建产物无内联脚本，inline style 需
> `'unsafe-inline'`）；1 MB 请求体上限（含 chunked）；compose db 绑 `127.0.0.1`；
> Chrome headless 在 CSP 下渲染出登录页。见 docs/03 §25.33、docs/05 §2.39。

- **优先级**：P1 ｜ **估算**：4 h ｜ **依赖**：无
- **现状证据**：无 CSP/`X-Content-Type-Options`/`Referrer-Policy`/`frame-ancestors`；无请求体大小上限；compose 把 5432 发布到 `0.0.0.0`。
- **目标行为**：
  1. 安全响应头中间件（CSP 兼容当前 Vite 产物；`nosniff`、`Referrer-Policy`、`X-Frame-Options: DENY` 或 `frame-ancestors 'none'`）。
  2. 请求体上限（如 1 MB）→ 413，避免无界 JSON；不破坏现有 2 KB question。
  3. compose db 端口改 `127.0.0.1:5432:5432`；`.env.example` 标注生产口令必须覆盖。
- **TDD**：TestClient 断言头存在、`/` 与 `/api` 都有；超大 body 413；compose 契约测试。
- **验收**：`curl -I`/TestClient 头正确；浏览器正常加载；`docker compose config` 通过。
- **风险**：CSP 可能挡住内联样式（先检查 `global.css`/React 注入）；可先 `Content-Security-Policy-Report-Only` 再强制。

#### OPT-35 Worker 水平扩展 + 健康标记 + reaper 健康检查

> 状态：**已完成**（2026-11-27）；per-worker marker + 旧 key 只读兼容；reaper marker 与
> `reaper_healthcheck`、compose healthcheck；本机 Docker Hub 不可达，未跑 `--scale` 容器验收。
> 见 docs/03 §25.35、docs/05 §2.41。

- **优先级**：P2 ｜ **估算**：5 h ｜ **依赖**：OPT-23（reaper 已部署）
- **现状证据**：单 worker 串行；`worker_last_poll` 是单 key，多 worker 会互相覆盖；reaper 无 healthcheck，hang 不会被发现。
- **目标行为**：
  1. worker 健康标记改为 `worker_last_poll:{worker_id}`；`check()` 接受任意一个新鲜标记；旧单 key 兼容一个版本。
  2. reaper 每轮写 `reaper_last_poll`，新增 `python -m app.workers.reaper_healthcheck`（或复用 healthcheck CLI 的 `--reaper`）；compose healthcheck。
  3. 文档写明 `docker compose up --scale worker=2`；测试两个 worker 各自健康、杀一个另一个仍健康。
- **TDD**：integration 两个 marker + 一旧一新鲜；reaper marker 超时 unhealthy；compose 契约。
- **验收**：`docker compose up --scale worker=2` 两实例 healthy；kill 一个后服务继续；`docker compose ps` reaper healthy。
- **风险**：DB 连接池 × worker 数；健康标记写放大（每轮一次，可接受）。

#### OPT-42 真实模型稳定性：错误分类 + 瞬时重试 + PlanSpec 输出预算

> 状态：**已完成**（2026-11-27）；plan fallback 7→0、总 fallback 11/18→4/18、
> P95 15,786→13,842 ms；错误 kind/status/attempts 写入 payload；`fallback_reasons` 进报告。
> 见 docs/03 §25.37、docs/05 §2.43。

- **优先级**：P0 ｜ **估算**：6 h ｜ **依赖**：OPT-31 真实评测
- **现状证据**：第一轮真实评测 fallback 11/18（plan 7、report 11），Q12–Q18 连续
  `LLM_UNAVAILABLE` 且无错误细分；P95 15,786 ms 超 15s；PlanSpec 输出预算仅 1024。
- **目标行为**：
  1. 把 429/超时/连接/5xx 与 401/400 分开，瞬时错误指数退避重试；
  2. plan/report payload 记录 `llm_error_kind/status/attempts`；评测报告输出 `fallback_reasons`；
  3. PlanSpec 使用独立 2048 token 预算，report 保持 1024；
  4. 重跑真实 20 题，按实测更新 README/docs。
- **结果**：20/20；plan fallback 0；report fallback 4（空回答）；P95 13.8s；P50 7.2s、
  completion token 25.4k（更长预算的代价）；成本仍因未配单价留空。
- **风险**：2048 token 提高成本；空回答未重试；单次本机测量不可外推。

#### OPT-43 评测页完成/拒绝拆分与 P50/P90

> 状态：**已完成**（2026-11-27）；UI 显示完成类 18/18 · 拒绝类 2/2、P50 523 / P90 575；
> 旧报告无拆分字段时兼容；前端 69 tests，评测页覆盖率 4%→75%；截图/录屏已复拍。
> 见 docs/03 §25.38、docs/05 §2.44。

- **优先级**：P1 ｜ **估算**：3 h ｜ **依赖**：OPT-29（API 已有拆分字段）、OPT-42（新基线）
- **现状证据**：页面只显示 `completion_rate` 与 `20/20`，把 18 道对账完成和 2 道安全拒绝混在一起；
  `EvaluationPage` 无组件测试。
- **结果**：首卡与指标表拆分展示；P50/P90 只在字段存在时显示；旧报告回退原文案。
- **风险**：仅展示层，嵌套 `by_kind`/`fallback_reasons` 仍未进 UI；bundle +0.97 kB。

#### OPT-44 报告空回答有界重试（OPT-42 收尾）

> 状态：**已完成**（2026-11-27）；空回答在 `max_attempts=2` 内重试一次；真实 fallback
> 4/18→3/18、P95 13,842→13,649 ms、调用 34→35。见 docs/03 §25.39、docs/05 §2.45。

- **优先级**：P1 ｜ **估算**：2 h ｜ **依赖**：OPT-42
- **现状证据**：OPT-42 后 4/18 回退全是 report 空回答，一次空就回退。
- **结果**：1 次空回答被救回；剩余 2 次空 + 1 次数字不合规仍走模板；P95 未升。
- **风险**：只重试一次，与数字校验共用 attempt 预算；样本 18 次完成运行。

#### OPT-45 CI Docker 构建 job

> 状态：**已完成**（2026-11-28）；CI 新增 `docker` job：compose config → docker build →
> 镜像内 `/app/frontend/dist/index.html` 检查；首次远端 run 暴露 ARG/环境问题，修复后
> run `46128171617` 三 job 全绿。见 docs/03 §25.40、docs/05 §2.46。

- **优先级**：P1 ｜ **估算**：1 h ｜ **依赖**：OPT-30
- **现状证据**：OPT-30 只有 Dockerfile 契约测试；本机无法 `docker build`。
- **结果**：CI 有可执行的多阶段构建验收路径；首次远端运行才算真正验证。
- **风险**：Node 镜像拉取/`npm ci` 网络；`test -f` 只验证文件存在。

#### OPT-46 GitHub Actions 升级到 Node 24

> 状态：**已完成**（2026-11-28）；checkout/setup-node/setup-python 升到 v7（`runs.using: node24`），
> 契约测试拒绝 v4/v5；run `46129076637` 三 job 全绿、annotations 为空。
> 见 docs/03 §25.41、docs/05 §2.47。

- **优先级**：P2 ｜ **估算**：0.5 h ｜ **依赖**：OPT-45 首次远端 CI
- **现状证据**：首次 CI 出现 Node 20 deprecation 注解，action 被强制跑在 Node 24。
- **结果**：升级到 v7 后注解消失；自托管 runner 需 `actions-runner >= 2.327.1`。
- **风险**：v7 是新 major，后续如遇输入变化按 release notes 调整。

#### OPT-47 本地 Docker Hub registry mirror

> 状态：**已完成**（2026-11-28）；`daemon.json` 加 `docker.m.daocloud.io` / `docker.1ms.run`；
> `docker pull node:20-slim` 与本地多阶段 `docker build` 成功，镜像内 dist 检查通过。
> 见 docs/03 §25.42、docs/05 §2.48。

- **优先级**：P1 ｜ **估算**：0.5 h ｜ **依赖**：无
- **现状证据**：`registry-1.docker.io:443`/`auth.docker.io` 不可达，`docker pull` 超时。
- **结果**：mirror 可达；本地 build 成功（默认 `python:3.13-slim`，416MB；3.12 缓存 418MB）。
- **风险**：第三方代理，生产固定 digest 或自有 registry；Docker Desktop 重启会中断容器。

#### OPT-48 质量门槛收紧 + docs/04 数字校验

> 状态：**已完成**（2026-11-28）；后端 coverage 门槛 92→93；前端
> lines/statements 74、functions 75、branches 74；`check_doc_numbers` 校验 docs/04
> 真实 P50/P90/P95/fallback。见 docs/03 §25.43、docs/05 §2.49。

- **优先级**：P1 ｜ **估算**：1 h ｜ **依赖**：OPT-43/44 的覆盖率与真实数字
- **现状证据**：实测 coverage 93.87%、前端 74.95/75.00/77.01，门槛仍为 92、65/70。
- **结果**：门槛接近实测；docs/04 真实数字过期会让 CI 失败。
- **风险**：阈值余量约 1 个百分点；真实报告更新后必须同步 docs/04。

#### OPT-49 依赖漏洞扫描进 CI

> 状态：**已完成**（2026-11-28）；backend 安装 `pip-audit==2.10.1` 并执行
> `python -m pip_audit`；frontend 执行 `npm audit --omit=dev --audit-level=high`。
> Python 无已知漏洞；React Router 2 个 moderate 已记录。见 docs/03 §25.44、docs/05 §2.50。

- **优先级**：P2 ｜ **估算**：2 h ｜ **依赖**：CI 可用
- **现状证据**：此前无自动依赖漏洞检查。
- **结果**：高危/严重漏洞会阻断 CI；两个 audit 步骤有契约测试。
- **风险**：npm audit 依赖 registry endpoint；本机 npmmirror 不支持；只审计生产依赖。

#### OPT-39 前端路由级懒加载 + 包体预算

> 状态：**已完成**（2026-11-28）；三页 + ReportPanel 懒加载；首屏 entry 57.80 kB gzip /
> total 61.77 kB；`check:bundle` 预算 70/80 进 CI。见 docs/03 §25.45、docs/05 §2.51。

- **优先级**：P2 ｜ **估算**：4 h ｜ **依赖**：无
- **现状证据**：主 chunk 389.58 kB / gzip 123.93 kB，markdown 占用大且首屏不需要。
- **结果**：首屏 61.77 kB gzip；markdown 拆成懒加载 chunk 52.56 kB gzip；CI 有预算门槛。
- **风险**：ReportPanel 渲染时即请求 chunk；预算不覆盖懒加载 chunk；覆盖率门槛略降。

#### OPT-50 React Router v7 升级

> 状态：**已完成**（2026-11-28）；`react-router-dom@7.18.7`；npm audit moderate 0；
> 契约测试拒绝 v6；首屏 63.54/67.51 kB gzip，仍在 70/80 预算内。
> 见 docs/03 §25.46、docs/05 §2.52。

- **优先级**：P1 ｜ **估算**：1 h ｜ **依赖**：OPT-49 的 audit 结果
- **现状证据**：react-router 6.x 有 2 个 moderate 公告，v6 无补丁。
- **结果**：升级 v7 后 audit 0；现有 BrowserRouter API 无需改业务代码；LoginPage 测试改用 Routes。
- **风险**：entry gzip +5.74 kB，预算余量只剩约 6.5 kB。

### 12.5 条件任务 / 候选（需决策或外部条件）

| ID | 任务 | 优先级 | 触发条件 | 估算 |
|---|---|---|---|---|
| OPT-36 | 快照语义：稳定 `snapshot_id` + run 级 reader 事务 | P2 | **完成**（2026-11-28；见 docs/03 §25.47、docs/05 §2.53） |
| OPT-37 | platform 表 RLS（应用层 WHERE 之外的 DB 防线） | P3 | **完成**（2026-11-28；见 docs/03 §25.48、docs/05 §2.54） |
| OPT-38 | JWT 撤销/登出黑名单 + active/role 回查 | P3 | **完成**（2026-11-29；见 docs/03 §25.49、docs/05 §2.55） |
| OPT-39 | 前端路由级懒加载 + 包体预算（拆 react-markdown） | P2 | 首屏性能成为演示重点时 | 4 h |
| OPT-40 | 远端 CI 首跑（GitHub Actions 绿色 + 徽章） | P0（外部） | 仓库配置 remote 后 | 2 h |
| OPT-41 | 依赖漏洞扫描（pip-audit / npm audit）进 CI | P2 | 想补供应链安全叙事时 | 2 h |

**OPT-36 要点**：`snapshot_id` 改为 `(tenant,data_version,rule_version,period)` 的稳定哈希；executor 在 run 级复用一个 `REPEATABLE READ READ ONLY` 连接/事务，而不是每条 SQL 新建连接；测试两条查询看到同一快照、resume 不改变 snapshot_id。

**OPT-37 要点**：2026-11-28 已完成。`platform.*` 的 8 张租户表加 RLS；API 在事务内注入
`app.tenant_id`，worker 用独立 `tally_worker` BYPASSRLS 角色，登录用 admin 会话，
审计链用 `SECURITY DEFINER` 的 `last_audit_hash()`；跨租户 run 改为 404。见 docs/03 §25.48。

**OPT-38 要点**：2026-11-29 已完成。`users.token_version` + JWT `ver`；logout 递增版本并撤销
旧 token；每个请求回查 active/role/tenant/token_version，60 s 进程内缓存；logout 立即清缓存。
见 docs/03 §25.49。

**OPT-39 要点**：`React.lazy` 三页 + `ReportPanel` 懒加载；Vite 手动 chunk；CI 增加 gzip 体积预算（如首屏 <100 kB）；不要引入大型 UI 框架。

### 12.6 启动前需要确认的决策

| # | 问题 | 影响 | 建议默认 |
|---|---|---|---|
| Q1 | DeepSeek Key/预算何时可用 | OPT-31、OPT-32 | Key 到位再跑；先做 29/30 |
| Q2 | 可观测性用 JSON 端点还是 Prometheus 依赖 | OPT-33 | JSON 端点，零新依赖 |
| Q3 | CSP 是否直接强制，还是先 Report-Only | OPT-34 | 先 Report-Only 一轮，再强制 |
| Q4 | worker 扩展用 `--scale` 还是 compose `deploy.replicas` | OPT-35 | 文档化 `--scale`，不引入 Swarm |
| Q5 | platform 表是否要 RLS | OPT-37 | **已决定：加 RLS**；app 请求级 tenant，worker 独立 BYPASSRLS 角色，登录 admin |
| Q6 | 是否接受 JWT 每请求回查/撤销表 | OPT-38 | **已决定：做**；`users.token_version` + 60s 缓存，logout 立即撤销 |
| Q7 | 是否接受路由懒加载带来的 Suspense 改动 | OPT-39 | 接受；设包体预算 |
| Q8 | 远端仓库/CI 何时可用 | OPT-40 | 外部阻塞，保持本地等价命令 |

### 12.7 明确不做（除非重新决策）

- SSE/WebSocket（Q6 维持轮询）；
- Redis/Celery/Kafka/K8s/多实例限流存储；
- 第二期间、多币种、公网部署、完整会计系统；
- 让 LLM 直接写 SQL、新增 LLM 节点/“8 个 Agent”叙事；
- 为通过 lint/覆盖率而弱化断言或删除测试；
- 把 mock 的 P95 / 20/20 写成真实模型成绩。

### 12.8 每项任务的通用完成清单

```text
[ ] 复述行为与验收标准
[ ] 先写最小失败测试，确认 RED（失败原因是功能缺失）
[ ] 最小实现 → GREEN
[ ] 回归：ruff + mypy + pytest（+ frontend lint/test/build；+ security/integration）
[ ] 数据库变更：alembic upgrade + downgrade 验证
[ ] 更新 docs/03 实现记录、docs/05 验证证据、docs/06 §11 状态、README 数字
[ ] 若有评测/性能变化：重跑 run_eval，更新 report.json / report-real
[ ] commit message 含 OPT-xx；最终回复附 TDD Evidence
```

### 12.9 风险与回滚

- **OPT-29**：schema 字段只增不删；前端评测页读取旧字段时保持兼容。
- **OPT-30**：Docker 构建依赖 npm registry；保留本地 `npm ci && npm run build` 回退；ESLint/覆盖率阈值先按基线设置，不为了绿而删规则。
- **OPT-31**：真实模型波动/费用；失败样本如实保留，不静默重试；结果写独立文件。
- **OPT-33**：聚合查询可能变慢；加 TTL 缓存/索引，必要时降级为采样。
- **OPT-34**：CSP 可能破坏页面；先 Report-Only，确认无违规再强制。
- **OPT-35**：连接池随 worker 数放大；调整 `pool_size`/`max_overflow` 并压测。
- **OPT-36**：长事务增加 WAL/锁风险；只覆盖 reader 查询，不跨 LLM 调用。
- **OPT-37/38**：涉及认证/权限边界，必须单独评审、独立提交，不与功能混在一起。
