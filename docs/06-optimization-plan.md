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

> 第二轮 OPT-21/22/23/24/25/26/27/28 后：mock P95 **576 ms**、后端 **625 passed**（默认，另 2 条 llm）、前端 **66 passed**；见 §11。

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
| OPT-29 | 评测口径（按 kind、fallback 率、P50/P90）+ CI 指标门槛 + 文档数字单一来源 | P2 | 未开始 |
| OPT-30 | Docker 前端多阶段构建 + ESLint/覆盖率门槛 | P2 | 未开始 |

> OPT-29 及之后的任务卡尚未细化到「TDD 用例 + 验收命令」，启动前先补任务卡再动代码。
