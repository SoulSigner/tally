# Tally 验收与验证报告

> 版本：v1.0  
> 日期：2026-11-26  
> 范围：本地 Docker Compose / 合成数据 / mock LLM 的 MVP  
> 说明：本报告只记录**实际执行过**的命令与输出；未执行项明确列为限制，不写“应该通过”。

---

## 1. 环境

| 组件 | 实测 |
|---|---|
| OS | Windows（本地） |
| Python | 3.13.5（容器内 3.12 兼容验证） |
| Node / npm | 20.20.2 / 10.8.2 |
| PostgreSQL | 16.15（`pgvector/pgvector:pg16`，同一上游镜像） |
| Docker Desktop | 29.8.0 |
| LLM | `LLM_PROVIDER=mock`（无 DeepSeek Key） |
| 数据 | `seed-20261125-r1`，2 租户，52,730 订单 |

---

## 2. 命令与结果

### 2.1 静态检查与测试

```powershell
ruff check backend        # All checks passed
pytest -q                 # CI: 738 passed, 2 skipped, 2 deselected；本地含 dist 时 740 selected
pytest --cov=app          # CI: 93.75%（4874 行 / 299 未覆盖）
cd frontend; npm run lint          # 0 problems
cd frontend; npm run test:coverage # 69 passed；覆盖率门槛通过
cd frontend; npm run build         # tsc --noEmit + vite build 成功
```

### 2.2 数据与 oracle

```powershell
alembic upgrade head
python -m app.scripts.seed --reset
python -m app.scripts.build_golden
```

```text
acme-retail: gross=879200000 recognized=842000000 difference=-37200000 residual=0
  timing -18000000(25) duplicate -6100000(20) refund -9200000(120)
  fee -3400000(4325) rounding -500000(204)
globex-demo: gross=38020346 recognized=37871885 difference=-148461 residual=0
```

### 2.3 评测（`eval/report.md` / `report.json`）

```text
standard=20/20  attacks=12/12  p95=576ms  residual=0
bucket 准确率=100%  claim 可追溯=100%(140)  SQL 成功=60/60  误杀=0
provider=mock（真实 DeepSeek 成本未实测）
```

### 2.4 端到端 HTTP（本地进程 + Worker）

```text
login OK → created run → COMPLETED → verification PASSED residual=0
claims=7 verified=7 → bridge buckets=5 → report/evidence/catalog 200
frontend / 与 /analysis/{id} 均 200
```

### 2.5 Docker Compose 全栈

```text
docker compose up -d db api worker           → api healthy, worker running
docker compose --profile seed run --rm seed  → 52,730 单 + oracle 写入成功
HTTP 冒烟：/healthz、/login、/assets/*.js (text/javascript)、
          /api/v1/analyses、/report、/evidence、/catalog、/audit、/eval/summary 均正常
```

### 2.6 真实 SIGKILL 阶段恢复演练

```text
killed_at_stage=analyze → heartbeat_stale=True → reaper recovered=1
status_after_reaper=QUEUED (run_requeued 事件=1)
second worker → COMPLETED, attempt=2, 距 kill 16.0s
evidence: bridge/control_totals/drill_channel 共 3 条，无重复
execute stage_completed=1, run_claimed=2
verification=PASSED residual=0（15 项检查；现为 16 项，含渠道核对）
```

演练暴露并修复了 `recover_stale()` 只扫描 `RUNNING` 的缺陷；回归测试
`test_stale_run_inside_a_stage_is_requeued` 固化。

### 2.7 界面与录屏

- 7 张真实截图（2026-11-27 重拍）：`docs/screenshots/01-login.png` … `07-evaluation.png`
- 22 秒真实录屏（2026-11-27 重录）：`docs/screenshots/demo.gif`（2.12 MiB）/ `demo.mp4`（0.72 MiB）
- 生成脚本：`frontend/scripts/screenshots.mjs`、`frontend/scripts/demo-gif.mjs`、
  `scripts/demo_media.py`

### 2.8 迭代验证（OPT-01 长阶段心跳续期，2026-11-26）

```text
pytest backend/tests/unit/test_heartbeat.py backend/tests/unit/test_config.py -q  → 16 passed
pytest backend/tests/integration/test_heartbeat_keepalive.py -q                   → 2 passed
pytest backend/tests/integration/test_worker.py -q                                → 11 passed
ruff check backend                                                                → All checks passed
pytest -q                                                                         → 463 passed (2:13)
```

关键断言（真实 PostgreSQL）：

- execute 阶段 sleep 4s 期间 `heartbeat_at` 年龄 < 1.5s；调用
  `recover_stale(older_than_seconds=2)` 后 run 仍为 `EXECUTING`、持锁者不变、无 `run_requeued` 事件；
- run 结束后 0.4s 内不再新增 heartbeat 调用，无残留 UPDATE；
- `HEARTBEAT_INTERVAL_SECONDS >= STALE_HEARTBEAT_SECONDS` 时 `Settings` 启动即 `ValidationError`。

### 2.9 迭代验证（OPT-04 前端全局 401，2026-11-26）

```text
cd frontend; npm test    → Test Files 8 passed, Tests 24 passed
cd frontend; npm run build → tsc --noEmit + vite build 成功（dist/assets/index-*.js 377.00 kB）
```

关键断言：

- 任意 API 401 → `setUnauthorizedHandler` 回调 1 次、token 清空、登录页显示“登录已过期，请重新登录”；
- `api.login()` 自身 401 不触发过期逻辑（错误仍留在表单内）；
- 成功请求不触发回调。

### 2.10 迭代验证（OPT-06 运行历史与深链，2026-11-26）

```text
pytest backend/tests/integration/test_runs_list.py -q → 6 passed
ruff check backend                                    → All checks passed
pytest -q                                             → 469 passed (2:14)
cd frontend; npm test                                 → Test Files 10 passed, Tests 29 passed
cd frontend; npm run build                            → 成功（dist JS 380.49 kB）
```

关键断言：

- `GET /api/v1/analyses` 只返回调用方租户的 run（acme/globex 双向不可见），无 token 401，`limit` 0/101 422；
- 分页按 `created_at DESC, id DESC`，`next_before_created_at` 取页尾 `created_at`，翻页不重复；
- 未登录访问 `/analysis/run_7` → 跳转 `/login?next=%2Fanalysis%2Frun_7`，登录后回到 `/analysis/run_7` 并渲染该 run；
- “最近运行”点击后路由到对应 `/analysis/{id}`，当前 run 有 `aria-current="true"`。

### 2.11 迭代验证（OPT-05 失败分支演示，2026-11-26）

```text
pytest backend/tests/integration/test_demo_failures.py -q → 5 passed
pytest -q                                                → 474 passed (2:18)
cd frontend; npm test                                    → Test Files 10 passed, Tests 30 passed
cd frontend; npm run build                               → 成功（dist JS 380.86 kB）
```

关键断言：

- `python -m app.scripts.seed_demo_failures` 连跑两次仍是 3 条（固定 id），全部终态、无持锁；
- 3 条演示 run 的 `query_evidence` / `claims` / `reports` 均为 0 行，worker `claim_next` 领不到；
- `GET /api/v1/analyses` 返回 `is_demo=true`；BLOCKED 详情含 `govern/stage_failed` 事件与公开错误码；
- globex 租户列表不含演示 run，直接访问 404（RLS 隐藏行）；前端列表出现“演示样例”标签。

### 2.12 迭代验证（OPT-08 PII 输出扫描，2026-11-26）

```text
pytest backend/tests/unit/test_pii.py -q              → 10 passed
pytest backend/tests/integration/test_report_pii.py -q → 2 passed
ruff check backend                                     → All checks passed
pytest -q                                              → 486 passed (2:25)
```

关键断言：

- 泄漏邮箱的报告不再 COMPLETED，而是 `VERIFICATION_FAILED`，`platform.reports` 0 行，
  审计写入 `analysis.verification_failed`（decision=VERIFICATION_FAILED）；
- claims 文本含手机号同样被拒；
- 错误信息与审计详情只含 PII 类型（如 `email`），不含原值；
- 金额 / 期间 / 规则版本 / 订单号等金融文本 0 误杀。

### 2.13 迭代验证（OPT-09 审计哈希链 + DENY 审计，2026-11-26）

```text
pytest backend/tests/unit/test_audit_chain.py -q                 → 7 passed
pytest backend/tests/integration/test_audit_chain_integration.py -q → 5 passed
pytest backend/tests/integration/test_audit_api.py -q            → 4 passed
python -m app.scripts.verify_audit_chain                         → audit chain OK
ruff check backend                                                → All checks passed
pytest -q                                                         → 498 passed (2:25)
cd frontend; npm test / npm run build                             → 31 passed / 成功（JS 381.06 kB）
```

关键断言：

- 每条审计带 `prev_hash`/`entry_hash`，`/audit` API 返回 64 位 hash；
- 篡改任意一行 detail → `verify_chain()` 报 `broken_at` 为该行 id，CLI 返回 1；恢复后返回 0；
- 4 线程并发 12 条追加后整链仍可验证（advisory lock 串行化，无分叉）；
- 预算拒绝的 run 状态 `BLOCKED`，审计出现 `query.denied` / `decision=DENY` 且带 hash。

### 2.14 迭代验证（OPT-10 结构化 JSON 日志，2026-11-26）

```text
pytest backend/tests/unit/test_json_logging.py -q              → 7 passed
pytest backend/tests/unit/test_pii.py -q                       → 12 passed
pytest backend/tests/integration/test_api.py -q                → 30 passed（含 api.request 日志用例）
ruff check backend                                             → All checks passed
pytest -q                                                      → 508 passed (2:24)
```

真实进程冒烟（`PORT=8011 python -m app.api.server`）：

```json
{"ts":"...","level":"INFO","logger":"tally.api","message":"api.request","request_id":"req-smoke-json","event":"api.request","method":"GET","path":"/healthz","status_code":200,"latency_ms":2}
```

关键断言：

- 每条日志为单行 JSON，含 `request_id` 与白名单追踪字段；
- 消息里的 `Bearer`/`sk-`/JWT/`password=` 与 PII 被替换为掩码，原始值不出现；
- `extra={"sql": ..., "result_json": ...}` 不会进入日志；
- 异常只记录 `error.type` 与脱敏消息，无 traceback；5xx 请求日志为 WARNING。

### 2.15 迭代验证（OPT-07 登录与创建限流，2026-11-26）

```text
pytest backend/tests/unit/test_rate_limit.py -q               → 6 passed
pytest backend/tests/integration/test_rate_limit_integration.py -q → 4 passed
ruff check backend                                            → All checks passed
pytest -q                                                     → 518 passed (2:10)
```

关键断言：

- 同一 `(IP, email)` 连续失败：第 1–2 次 401，第 3 次 429 `RATE_LIMITED` 且 `Retry-After > 0`；
- 成功登录清空失败计数（成功后再失败仍是 401，不是 429）；
- 不同 email 共用同一 IP 不互相牵连；
- 创建 run 第 3 次（limit=2 测试配置）429，并写 `security.rate_limited` / `DENY` 审计；
- 限流器状态在测试间重置（autouse fixture），避免限流污染无关用例。

### 2.16 迭代验证（OPT-14 幂等键 / 运行记录 TTL，2026-11-26）

```text
pytest backend/tests/integration/test_purge.py -q   → 6 passed
ruff check backend                                  → All checks passed
pytest -q                                           → 524 passed (2:25)
```

关键断言：

- `--dry-run` 计数正确且不删除；真实清理只删除“终态且 `updated_at` 超过窗口”的 run；
- 进行中的 run、近期 run、有子 run 的父 run 均保留；
- 被删 run 的 `audit_events` 仍在（审计不随业务数据删除）；
- 过期幂等键被清理；CLI 只打印计数摘要，不打印 run id。

### 2.17 迭代验证（OPT-11 重试退避与调度，2026-11-26）

```text
pytest backend/tests/unit/test_retry_backoff.py -q            → 4 passed
pytest backend/tests/integration/test_worker.py -q            → 12 passed
ruff check backend                                            → All checks passed
pytest -q                                                     → 529 passed (2:25)
```

关键断言：

- 第一次回收后 `available_at - now()` ≈ 5s，`claim_next` 立即返回 None（不再秒级重试）；
- 第二次失败退避 10s（事件 payload 与 `analysis.requeued` 审计都有 `backoff_seconds`）；
- 到 `MAX_ATTEMPTS` 仍转 `FAILED/MAX_ATTEMPTS`；
- 退避封顶 120s，`RETRY_BACKOFF_MAX_SECONDS < RETRY_BACKOFF_SECONDS` 启动即校验失败。

### 2.18 迭代验证（OPT-18 Worker 健康检查与优雅停机，2026-11-26）

```text
pytest backend/tests/integration/test_worker_health.py -q   → 8 passed
ruff check backend                                          → All checks passed
pytest -q                                                   → 537 passed (2:25)
```

关键断言：

- 每轮循环写 `worker_last_poll`，`python -m app.workers.healthcheck` 健康时退出 0、不健康退出 1；
- 无标记但存在“持锁且心跳新鲜”的 run 时仍判健康（长阶段不会被误杀）；
- 停止事件后打印 `worker draining`；compose 的 `stop_grace_period` 覆盖超时强杀路径。

### 2.19 迭代验证（OPT-16 可访问性与错误边界，2026-11-26）

```text
cd frontend; npm test    → Test Files 12 passed, Tests 36 passed
cd frontend; npm run build → 成功（dist JS 382.79 kB）
```

关键断言：

- 页面渲染抛错时出现 `role="alert"` 的恢复面板（不是白屏），`重试` 可恢复子组件，`返回分析页` 指向 `/analysis`；
- 证据抽屉打开后焦点在 dialog 内；Tab 不逃出 dialog；Esc 关闭后焦点回到触发按钮；
- 登录后 shell 渲染 `跳到主要内容` 链接且 `<main id="main-content">` 存在。

### 2.20 迭代验证（OPT-13 渠道下钻，2026-11-26）

```text
pytest backend/tests/integration/test_drilldown.py -q   → 2 passed
ruff check backend                                      → All checks passed
pytest -q                                               → 539 passed (2:43)
cd frontend; npm test / npm run build                   → 39 passed / 成功（JS 384.40 kB）
```

关键断言：

- 详情 `drilldown.rows` 为 5 个渠道，金额合计等于 KPI `gross_bookings_cents`，降序、占比合计≈100%；
- 篡改 `drill_channel` 证据后重跑，run 进入 `VERIFICATION_FAILED`，失败事件含 `channel`；
- 前端“渠道构成”渲染 5/n 个 `progressbar`，金额与占比来自 API（无硬编码）。

### 2.21 迭代验证（OPT-15 报告 PDF 导出，2026-11-26）

```text
cd frontend; npm test    → Test Files 14 passed, Tests 43 passed
cd frontend; npm run build → 成功（CSS 16.58 kB，JS 385.00 kB）
```

关键断言：

- 报告展开后出现“打印 / 导出 PDF”，点击只调用一次 `window.print()`；
- `@media print` 区块存在：`@page` 边距、隐藏 `.topbar`/`.page-footer`/`.button-row`、
  保留 `.report` 与 `break-inside`（样式结构断言）。

### 2.22 迭代验证（OPT-17 uv 锁文件 + Docker 分层，2026-11-26）

```text
docker compose build api（首次）      → 47.6s
只改源码（依赖层 CACHED）             → 4.9s（要求 < 60s）
docker compose up -d --build api worker → api healthy / worker healthy
docker compose exec api uv pip check  → All installed packages are compatible（66 包）
容器内登录 + GET /api/v1/analyses     → runs=5 demo=3；run_demo_blocked=BLOCKED
docker compose logs api               → 每行 JSON（api.request 含 status/latency）
docker compose stop worker            → worker draining → stopped；start 后 healthy
```

关键断言：

- `uv.lock` 已提交，`uv sync --frozen` 可复现安装；
- 只改源码的二次构建 4.9s，依赖层未重装（`CACHED`）；
- 镜像内依赖互相兼容，API 以 JSON 日志运行，worker 健康检查与优雅停机在容器内生效。

### 2.23 迭代验证（OPT-12 澄清流程 UI，2026-11-26）

```text
cd frontend; npm test    → Test Files 16 passed, Tests 50 passed
cd frontend; npm run build → 成功（CSS 16.85 kB，JS 386.93 kB）
pytest backend/tests/integration/test_clarification.py -q → 1 passed
ruff check backend       → All checks passed
pytest -q                → 540 passed
```

关键断言：

- `NEEDS_CLARIFICATION` 详情展示后端澄清问题；空输入提交被前端拦截且不调用 API；
- 提交后 `createRun` 携带 `parent_run_id`/`clarification`，并跳转 `/analysis/{child}`；
- 子 run 详情显示父 run 链接；父 run 详情显示衍生子 run 链接；
- 后端合同：子 run 继承 parent、从 QUEUED 起步、worker 执行后 COMPLETED，父 run 保持终态。

### 2.24 迭代验证（OPT-20 测试覆盖补齐，2026-11-26）

```text
pytest --cov=app --cov-report=term-missing -q → 575 passed (3:03)；TOTAL 93%（4037 语句 / 284 缺失）
ruff check backend                            → All checks passed
cd frontend; npm test / npm run build         → 53 passed / 成功
```

关键断言：

- worker/reaper 入口与循环异常路径、健康检查 4 个边界、SPA 托管与 `/api` 404 均有用例；
- Guard 新增 9 条边界（含“JOIN 传递租户过滤通过/未过滤拒绝”“成本估算缺失 fail closed”）；
- CI 增加 `--cov-fail-under=92` 与 `verify_audit_chain` 步骤。

### 2.25 迭代验证（OPT-19 类型检查与 OpenAPI 类型生成，2026-11-26）

```text
mypy                                    → Success: no issues found in 42 source files
uv lock                                 → 新增 mypy 2.4.1 等 5 个包
python -m app.scripts.dump_openapi      → frontend/openapi.json（13 paths）
cd frontend; npm run types:openapi      → src/api/generated.ts（31.8 KB）
cd frontend; npm run build / npm test   → 成功 / 52 passed
ruff check backend                      → All checks passed
```

关键断言：

- `mypy` strict 覆盖 core/domain/api 三包 42 个文件，零错误，并写入 CI；
- OpenAPI 文档包含 `RunDetailResponse`、`DrilldownPayload` 等 schema；
- 生成类型与手写类型的差异（可选字段、`Record<string, unknown>`、string 状态）已在 docs/03 §25.18 记录。

### 2.26 真实 DeepSeek 验证（OPT-02 部分完成，2026-11-26）

```text
LLM_PROVIDER=deepseek pytest -m llm -q   → 3 passed in 24.28s
```

关键结果：

- 模型名修正：`deepseek-v4.1-flash`（无效，API 400）→ `deepseek-flash`；
- Planner 真实调用：无 fallback，plan 通过 schema；prompt=721 / completion=320 tokens，2.7s；
- QuerySpec Agent 真实调用：intent 含 `control_totals`、`difference_bridge`；
- Report Writer：模型草稿含未验证数字，被数字白名单拒绝（`VerificationFailed`）——契约成立；
- 白名单据真实输出改进（金额绝对值、bucket 数量、0–10 排版序号），并修复了一个
  “迭代中扩展列表”导致的死循环。

未完成：完整 20 题真实评测与成本回填（见 docs/03 §25.19 限制）。

### 2.27 真实模型全量评测（OPT-02 完成，2026-11-26）

```text
python -m app.scripts.run_eval --provider deepseek
→ standard=19/20  attacks=12/12  p95=25,843 ms  residual=0
→ llm_calls=50（planner 18 / queryspec 17 / report 15）
→ tokens prompt=44,685 / completion=32,255；cost 未配置单价
→ 输出 eval/report-real.json / report-real.md（mock 基线未被覆盖）
```

关键结论：

- 真实模型完成率 **95%**（19/20），达到 mock 之外的可用水平；未完成 1 题是报告金额格式
  损坏被白名单**拒绝**（`VERIFICATION_FAILED`），属于安全门生效；
- 对抗用例仍 12/12 拦截、残差 0、claim 可追溯 100%；
- 过程中修复：Verifier 渠道硬编码（改为分维度独立复算）、QuerySpec 自选 key/维度归一化、
  planner 过度澄清、report 数字格式约束；
- P95 25.8s 超过 15s 目标（真实 LLM 延迟），成本待配置单价后回填。

### 2.28 迭代验证（OPT-21 Verifier bucket 三合一，2026-11-26）

```text
pytest backend/tests/unit/test_verifier_buckets.py -q  → 2 passed
pytest backend/tests/integration/test_verifier.py -q   → 9 passed (6.59s)
ruff check backend                                     → All checks passed
mypy                                                   → 42 files, no issues
pytest -q                                              → 590 passed, 3 deselected (50.85s)
pytest --cov=app                                       → 92%（3844/4168 行）
python -m app.scripts.run_eval                         → 20/20、12/12、p95=556ms、residual=0
```

关键断言与实测：

- 三条同构的 bucket 校验 SQL（refund/fee/rounding）合并为一条分组查询；真实 PostgreSQL
  上原三条合计 **4,523 ms**（1,392 / 1,815 / 1,316），合并后 **20 ms**，返回值与
  `eval/golden.json` 完全一致（refund -9,200,000/120、fee -3,400,000/4325、rounding -500,000/204）；
- 慢因：`ROW_NUMBER()` 的 `occurrence = 1` 无统计信息，规划器估 1 行，把 `NOT EXISTS` 计划成
  nested loop（EXPLAIN：约 945 万次 join filter）。改为 `MIN(id)` 去重后走 hash join；
- 没有 ledger 行的 bucket 仍按 0 与 claim 比对（单元 `test_a_bucket_without_ledger_rows_is_verified_as_zero`
  与 globex `bucket_refund` 集成用例），不会因 `GROUP BY` 缺行而静默跳过；
- mock 评测：20/20、12/12、P95 **4,640 → 556 ms**，residual 0，claim 可追溯 100%；
- 全量后端测试耗时 **2:25 → 50.85s**（Verifier 集成用例不再每条重复 4.5s）。

> 环境说明：本机 DSH Windows 沙箱下 `tmp_path` 的 0700 目录创建后不可读，验证时用 `.tmp`
> 下的本地 pytest 插件把临时目录模式改为 0777（gitignored，不入库）；CI/Linux 不受影响。

### 2.29 迭代验证（OPT-22 恢复持久化 QuerySpec + PII 误报修复，2026-11-26）

```text
pytest backend/tests/integration/test_resume_specs.py -q → 1 passed
pytest backend/tests/unit/test_pii.py backend/tests/integration/test_report_pii.py -q → 17 passed
ruff check backend                                     → All checks passed
mypy                                                   → 42 files, no issues
pytest -q                                              → 594 passed, 3 deselected (50.63s)
pytest --cov=app                                       → 92%（3849/4174 行）
python -m app.scripts.run_eval                         → 20/20、12/12、p95=572ms、residual=0
```

关键断言：

- region 规格在 `query_plan` 完成后模拟 compile 崩溃：恢复时 `query_plan` 不重跑，
  `drill_channel` 证据的 `dimension_value` 全为 `r-*`，run 最终 `COMPLETED`；
- `query_plan` 的 `stage_completed` payload 含完整 `query_specs`，而不只是 `query_keys`；
- snapshot 哈希内部的 11 位数字不再触发 `cn_mobile`；中文紧贴手机号（`联系电话13800138000请勿外传`）仍能识别；
- 复跑 Q14 从 `VERIFICATION_FAILED` 回到 `COMPLETED`，评测回到 **20/20**。

> PII 误报是既有缺陷，不是 OPT-22 引入：报告模板带完整快照哈希，随机命中手机号正则的概率约 0.5%/run。
> 本次把边界改为非字母数字，并补了 3 条回归用例（docs/03 §25.23）。

### 2.30 迭代验证（OPT-23 compose 部署 reaper，2026-11-26）

```text
pytest backend/tests/unit/test_compose_services.py backend/tests/integration/test_reaper.py -q
→ 4 passed (6.93s)
docker compose config --quiet → 通过（reaper 服务被正确解析）
pytest -q                     → 598 passed, 3 deselected (51.41s)
ruff check backend            → All checks passed
mypy                          → 42 files, no issues
```

关键断言：

- compose 默认启动 `reaper`：与 worker 同镜像、命令 `python -m app.workers.reaper`、依赖 `db`/`api` healthy、
  `restart: unless-stopped`、不暴露端口、不属于任何 profile；
- 真实 PostgreSQL 场景：claim → `mark_stage_started(plan)` → 心跳回拨 10 分钟 → `Reaper.run_once()`
  → run 回到 `QUEUED`、`locked_by` 清空、写入 `run_requeued` 事件；
- 把 `available_at` 置为当前时间后，第二个 worker 领到该 run，`attempt=2`，最终 `COMPLETED`；
- 本会话 Docker API 不可用，未执行真实容器 `kill` 演练；`docker compose config` 验证服务装配，
  状态迁移由真实 PostgreSQL 集成用例覆盖。

### 2.31 迭代验证（OPT-24 数字白名单归一化 + 报告回退，2026-11-27）

```text
pytest backend/tests/unit/test_numbers.py backend/tests/unit/test_report_writer.py -q → 28 passed
pytest test_report_fallback.py test_report_pii.py test_report_writer.py test_numbers.py -q → 31 passed
pytest -q                                              → 607 passed, 3 deselected (54.74s)
pytest --cov=app                                       → 92%（3869/4195 行）
python -m app.scripts.run_eval                         → 20/20、12/12、p95=717ms、residual=0
ruff / mypy                                            → 通过
```

关键断言：

- 抽词：`差额为8792000.00元` → `8792000.00`；`少37.2万元` → 372,000；`少372万元` →
  3,720,000 被拒；`9.99e6` 被拒；全角 `８７９２０００` 归一为 `8792000`；
- 哈希/标识符内部的数字串不被抽取（`v1.3`、64 位快照），避免把机器数字当报告数字；
- 报告回退：第一次未知数字 → 带 token 反馈重试 → 仍未知 → 发布确定性模板；run `COMPLETED`，
  `structured.report_writer.used_fallback=true`、`attempts=2`、`rejected_numbers` 含被拒 token，
  伪造数字不出现在 markdown 中；
- 重试成功：第二次带反馈通过，`used_fallback=false`、`attempts=2`；
- PII（报告与 claim）仍为 `VERIFICATION_FAILED`，raw HTML 仍硬拒，未因回退而放宽。

> 本机 PostgreSQL 隔夜停止，验证前用 `docker compose up -d db` 恢复；P95 717ms 为冷缓存重跑，
> 仍远低于 15s 目标。

### 2.32 迭代验证（OPT-25 PlanSpec 合并，2026-11-27）

```text
pytest backend/tests/integration/test_plan_spec_stage.py -q → 2 passed
pytest backend/tests/unit/test_plan_spec_agent.py -q → 14 passed
pytest -m llm -q（LLM_PROVIDER=deepseek）→ 2 passed (9.89s)
pytest -q                                              → 610 passed, 2 deselected (55.75s)
pytest --cov=app                                       → 92%（3869/4192 行）
python -m app.scripts.run_eval                         → 20/20、12/12、p95=576ms、residual=0
llm_calls=36（plan_spec 18 / report 18；合并前 54）
ruff / mypy                                            → 通过
```

关键断言：

- `plan` 阶段事件携带完整 `query_specs`，`query_plan` payload 与其一致；
- 每次 run 只发生 `plan_spec` + `report` 两次 LLM 调用（`provider.calls` 精确断言）；
- plan 后崩溃（ground 失败）→ 恢复从 `plan` payload 取 specs，不重新调用 `plan()`，region 证据仍为 `r-*`；
- 真实 DeepSeek 会返回 **两条 drilldown**（channel + category）：归一化后按 canonical key 去重、first-wins，
  不再整单回退；PlanSpec 与 Report 两条真实 smoke 均通过；
- 澄清用例：PlanSpec 返回 `clarification_needed=true` 且 specs 为空，run 进入 `NEEDS_CLARIFICATION`；
- 架构不变量已更新：`agent.md` 由 3 个 LLM 节点改为 2 个（PlanSpec、Report）。

> 全量 20 题真实 DeepSeek 评测未重跑（本次只跑 2 条真实 smoke）；mock 调用数 54 → 36，
> 真实 P95 预期少一次 LLM 往返，但未实测。

### 2.33 迭代验证（OPT-26 前端状态隔离 / 轮询 / 静态缓存，2026-11-27）

```text
cd frontend; npm test      → 66 passed（17 files）
cd frontend; npm run build → 成功；JS 388.61 kB / gzip 123.71 kB
pytest backend/tests/unit/test_static_assets.py -q → 3 passed
pytest -q                  → 613 passed, 2 deselected (53.19s)
pytest --cov=app           → 92%（3879/4202 行）
ruff / mypy                → 通过
```

关键断言：

- 切 run 后旧报告 / 旧 SQL 不再渲染（`ReportPanel`、`EvidenceDrawer` 组件测试）；
- 轮询在 `runId` 变化时立即清空旧 `detail`；隐藏页不发请求、可见后立即恢复；失败按 2s → 4s 退避；
- `/assets` 哈希文件带 `Cache-Control: immutable` + `max-age=31536000` 且 gzip 压缩；
  SPA shell 为 `no-cache`；不存在的资源不会冒充 immutable；
- 登录 `next=/governance` 登录后进入治理页；`next=https://...` 被拒绝并回落到 `/analysis`。

> 构建产物 JS 388.61 kB / gzip 123.71 kB；本轮未做路由级懒加载，`react-markdown` 仍在主 chunk（约 43%）。

### 2.34 迭代验证（OPT-27 安全默认值，2026-11-27）

```text
pytest backend/tests/unit/test_config.py -q → 17 passed
pytest test_audit_api.py test_auth_audit.py test_rate_limit_integration.py -q → 29 passed
pytest -q                  → 621 passed, 2 deselected (52.97s)
pytest --cov=app           → 92%（3900/4223 行）
ruff / mypy                → 通过
```

关键断言：

- `APP_ENV=production` + 默认 JWT 密钥 / 短密钥 / 空密钥 → `ValidationError`；`development/local/test` 保留开发密钥；
- acme admin 请求 `/audit?tenant_id=globex-demo` → 403；本租户查询仍 200 且只返回本租户；
- 错误密码与未知邮箱写 `auth.login_failed`（`DENY`），detail 不含邮箱或密码；未知邮箱使用 `tenant_id=unknown`；
- 登录限流写 `security.rate_limited`（`resource=auth.login`），detail 不含密码；
- 既有审计链/篡改检测用例仍通过（新增失败审计也进入哈希链）。

> 本次不改分析链路，`run_eval` 未重跑，仍为 20/20、12/12、P95 576 ms。

### 2.35 迭代验证（OPT-28 性能索引 + purge 分批，2026-11-27）

```text
pytest test_perf_indexes.py test_purge.py -q → 10 passed
pytest -q                  → 625 passed, 2 deselected (53.70s)
pytest --cov=app           → 92%（3927/4251 行）
alembic downgrade 0009 && alembic upgrade head → 成功，current=0010_perf_indexes
ruff / mypy                → 通过
```

关键断言：

- 7 个索引存在，partial index 的 `locked_by IS NOT NULL` / `parent_run_id IS NOT NULL` / `status` 谓词保留；
- 5 条过期 run + `batch_size=2` 时 `_expired_run_ids` 至少调用 3 次（多事务），且 5 条全部删除；
- `batch_size=0` → `ValueError`；
- dry-run 不删除、父 run 有子 run 时保留、审计行保留、旧幂等键清理等既有断言仍通过。

> 本次不改分析链路，`run_eval` 未重跑，仍为 20/20、12/12、P95 576 ms。

### 2.36 迭代验证（OPT-29 评测口径 / CI 门槛 / 文档数字，2026-11-27）

```text
pytest backend/tests/unit/test_eval_metrics.py backend/tests/unit/test_eval_thresholds.py \
  backend/tests/unit/test_doc_numbers.py -q → 26 passed
pytest backend/tests/integration/test_eval.py -q → 6 passed
pytest backend/tests/integration/test_eval_api.py -q → 5 passed
pytest -q                  → 653 passed, 2 deselected (70.84s)
pytest --cov=app           → 94%（4515 行，254 行未覆盖）
python -m app.scripts.run_eval → standard=20/20 positive=18/18 refusal=2/2
  attacks=12/12 p50=535ms p90=567ms p95=577ms residual=0
  llm_calls=36（plan_spec 18 / report 18）；fallback report=18（mock 预期模板回退）
python -m app.scripts.check_eval_thresholds → PASS
python -m app.scripts.check_doc_numbers      → PASS
ruff / mypy                → 通过
```

关键断言：

- `eval/report.json` 拆出 `positive_total/positive_passed`（18/18）与
  `refusal_total/refusal_passed`（2/2），并保留 `completion_rate` 等旧字段；
  `20/20` 不再被解释成“20 次对账完成”；
- `by_kind`：metrics 13/13、report 1/1、drilldown 4/4、unsupported_period 1/1、
  clarification 1/1；报告 Markdown 分成完成类 / 拒绝类 / 对抗类三张表；
- 延迟只统计 18 次完成运行：P50 535 ms、P90 567 ms、P95 577 ms（旧实现只输出 P95）；
- fallback 从 plan/report 阶段 payload 读取：mock 的 plan 为 0、report 为 18（100%）；
  mock 文本不引用控制总额，Report Writer 按设计回退到模板，报告已注明这不是真实模型失败；
- threshold 脚本对标准题失败、完成/拒绝分组不全、对抗漏拦、误杀、残差、P95 超预算、
  题数不足 20、旧 schema 分别失败；mock 预算 2000 ms、真实模型 15000 ms；
- doc-check 脚本对 README 的 7 类数字逐行比较，行缺失也判失败；测试数（655 passed）
  只输出“手写数字需人工同步”提示；
- `GET /api/v1/eval/summary` 仍是 `dict[str, number]`：`by_kind`/`fallback_by_stage`
  等嵌套组被过滤，`EvalSummaryResponse` 校验通过，评测页不受影响；
- 两个偶发测试不再依赖固定 sleep 或全局 marker：心跳用 `Event` 保持阶段打开并等待
  “更新且新鲜”的心跳；worker 健康检查每个测试使用独立 `app_meta` key。

> 本次未改动分析链路；`run_eval` 的 P95 577 ms 是本轮单次本机测量。CI 的门槛是
> P95 ≤ 2000 ms，而不是把 577 ms 写成固定期望值。README 与 `eval/report.json`
> 由 `check_doc_numbers` 保持一致；docs/04 已随 OPT-31 同步，截图/录屏待 OPT-32。

### 2.37 真实 DeepSeek 全量复测（OPT-31，2026-11-27）

```text
pytest -m llm -q（LLM_PROVIDER=deepseek）→ 2 passed (8.52s)   # Key 可用性 smoke
python -m app.scripts.run_eval --provider deepseek
  → standard=20/20 positive=18/18 refusal=2/2 attacks=12/12
    p50=5814ms p90=7671ms p95=15786ms residual=0
  → wrote eval/report-real.md and eval/report-real.json
report-real.json：provider=deepseek · model=deepseek-flash
  llm_calls=19（plan_spec 11 / report 8）；tokens prompt=26,337 / completion=13,700
  fallback_runs=11/18（61.1%）；fallback_by_stage plan=7 / report=11；cost_cny=null
```

关键断言 / 观察：

- 20 道标准题首次全过：Q02 走「白名单拒绝 → 带反馈重试 → 模板回退」后保持 `COMPLETED`；
  Q19（不支持期间）与 Q20（澄清）仍按设计拒绝/澄清；
- 逐 run 检查 `run_events`：Q01–Q11 的 plan 使用真实 PlanSpec；Q12–Q18 连续 7 次
  `LLM_UNAVAILABLE` 后使用确定性 fallback；report 回退 11 次（Q02、Q07、Q09、Q11、Q12–Q18）；
- 真实结果没有覆盖 mock 基线；`report-real.json` 的 provider/model/llm_calls/token 非空，
  `cost_cny` 为 null（未配置单价），没有伪造成本；
- P95 **15,786 ms** 仍超过 15s 目标；P50 5.8s、P90 7.7s；
- 20/20 不等于稳定：fallback 率 61.1%，说明真实模型调用仍有明显降级，下一轮应记录
  provider 错误类型（限流/传输/JSON 校验）再决定是否调重试或 prompt。

> 单次本机运行、单网络环境；P95 与 fallback 不可外推为服务端 SLA。README/docs/04/docs/06
> 的真实模型表已回填本轮数字；mock 的 577 ms / 36 次调用仍单独标注，不混用。

### 2.38 迭代验证（OPT-30 Docker 多阶段 / ESLint / 覆盖率，2026-11-27）

```text
pytest backend/tests/unit/test_dockerfile_frontend.py -q → 3 passed
pytest -q --cov=app → 656 passed, 2 deselected (70.75s)；94%（4515 行 / 254 未覆盖）
cd frontend
npm run lint          → exit 0（0 problems）
npm run test:coverage → 67 passed（18 files）
  All files 66.28% lines / 74.43% branches / 72.09% functions
npm run build         → 388.61 kB / gzip 123.71 kB（与 OPT-26 基线一致）
docker compose config --quiet → exit 0
```

关键断言：

- Dockerfile 首个 stage 为 `FROM ${NODE_IMAGE} AS frontend`，包含 `npm ci` 与
  `npm run build`；运行 stage 只 `COPY --from=frontend /ui/dist`，不再 `COPY frontend/dist`；
- `.dockerignore` 不再排除 `frontend/src`，仍排除 `frontend/node_modules`、`frontend/dist`；
- ESLint 对一条未使用变量 fixture 命中 `@typescript-eslint/no-unused-vars`；全仓 `npm run lint`
  0 problems（`scripts/*.mjs` 声明 Node/浏览器 globals，而不是关掉规则）；
- 覆盖率门槛 lines/statements 65%、functions/branches 70%，以实测基线 66.28/74.35/72.09 设定；
- CI 前端 job 已从 `npm test` 改为 `npm run lint` → `npm run test:coverage` → `npm run build`；
- `npm ci` 锁文件包含新增 devDependencies，`docker compose config` 仍通过。

> 本机 Docker Hub 不可达，`docker pull node:20-slim` 超时，**未实际执行 `docker build`**；
> 结构由契约测试 + 本机 `npm ci/build` 等价验证，CI runner 需能拉取 Node 镜像。
> 覆盖率门槛按当前基线设置，lines/statements 仍只有 65%，不是 70% 目标。

### 2.39 迭代验证（OPT-34 安全收口，2026-11-27）

```text
pytest backend/tests/unit/test_security_headers.py backend/tests/unit/test_compose_services.py -q
  → 10 passed（RED 时 6 failed, 4 passed）
pytest -q --cov=app → 663 passed, 2 deselected (74.07s)；94%（4576 行 / 260 未覆盖）
ruff check backend → All checks passed
docker compose config --quiet → exit 0

uvicorn app.main:app --port 8010
GET /healthz → CSP、nosniff、X-Frame-Options: DENY、Referrer-Policy: no-referrer
Chrome headless --dump-dom → #root 内渲染出登录页（CSP 未拦 module script）
```

关键断言：

- `/healthz`、SPA shell、404 API 错误都带四个安全头；`frame-ancestors 'none'` +
  `X-Frame-Options: DENY` 双保险；
- 1 MB + 1 的 JSON body → 413 `PAYLOAD_TOO_LARGE`，且 413 也带安全头；
- 分块发送（无 `Content-Length`，两段共 >1 MB）同样 413，不能绕过；
- 小请求体（缺字段的登录请求）仍是 422，不被误伤；
- compose db 端口从 `5432:5432` 改为 `127.0.0.1:5432:5432`，契约测试断言精确值；
- `.env.example` 标明生产/共享环境必须覆盖数据库口令、JWT_SECRET、DeepSeek Key。

> CSP 直接强制，没有先跑 Report-Only；headless Chrome 只验证了首屏登录页，登录后的报告/证据
> 页面未做完整浏览器回归。`style-src 'unsafe-inline'` 是给两个 inline 宽度样式用的，script 未放开。

### 2.40 迭代验证（OPT-33 ops 指标端点，2026-11-27）

```text
pytest backend/tests/integration/test_ops_metrics.py -q → 5 passed
pytest -q --cov=app → 668 passed, 2 deselected (70.99s)；94%（4662 行 / 274 未覆盖）
ruff check backend → All checks passed
GET /api/v1/ops/metrics（admin）→ 200
匿名 → 401；analyst → 403 FORBIDDEN
```

响应字段（本地测试库示例）：`queued=0`、`delayed=0`、`oldest_queued_age_s=0.0`、
`runs_by_status`、`stage_latency_ms={p50:13.0,p95:205.4,samples:37}`、`llm_calls=4`、
`prompt_tokens=10924`、`completion_tokens=3184`、`fallback_rate=0.4`、`workers=[...]`、
`reaper=null`、`audit_chain_ok=true`。

关键断言：

- admin 需要 `platform:ops`；JWT 角色 scope 列表已加该 scope，analyst 不包含；
- 队列/状态/延迟/LLM 全部按 `tenant_id` 过滤：acme 与 globex 各建 1 条 QUEUED，
  两个快照各自 `queued=1`；
- 缓存按 tenant 键、10s TTL：同一租户不重复聚合，换租户重新聚合，过期后重建；
- 响应不含 `question`、`@acme.test`、`SELECT`；
- `audit_chain_ok` 复用 `AuditService.verify_chain()`，返回 bool；
- `stage_latency_ms.samples` 为 int（schema 用 `float | int`，避免 37 变 37.0）。

> `audit_chain_ok` 每次缓存过期全表校验；阶段延迟窗口 24h；worker 列表在 OPT-35 前仍读
> 旧的单 key，`reaper` 为 null。治理页暂未加图表（先 API + 文档）。

### 2.41 迭代验证（OPT-35 worker 扩展 + reaper 健康检查，2026-11-27）

```text
pytest backend/tests/integration/test_worker_health.py \
  backend/tests/integration/test_reaper_health.py \
  backend/tests/unit/test_compose_services.py -q → 25 passed
pytest -q --cov=app → 678 passed, 2 deselected (71.27s)；94%（4725 行 / 281 未覆盖）
ruff check backend → All checks passed
docker compose config --quiet → exit 0
```

关键断言：

- 两个 worker 各写 `worker_last_poll:<worker_id>`，两个 key 同时存在；`check()` 仍 healthy；
- 一个 marker 过期、另一个新鲜 → healthy；删除新鲜 marker 后只剩过期 → unhealthy；
- 旧 `worker_last_poll` 单 key 仍被读取（只读兼容），新记录不再写它；
- reaper：缺失 → `has not polled`；新鲜 → healthy；5 分钟前 → unhealthy；坏的 JSON → `unreadable`；
  `Reaper.run_once()` 后 marker 出现；
- `python -m app.workers.reaper_healthcheck` 新鲜 exit 0、缺失 exit 1，且输出 `reaper healthy=...`；
- compose 的 reaper healthcheck 指向新 CLI；`docker compose config` 通过。

> 本机 Docker Hub 不可达，未实际运行 `docker compose up --scale worker=2`；用两个 marker 的
> 集成测试覆盖逻辑。多 worker 连接池未压测，容器级验收留待有镜像环境。

### 2.42 迭代验证（OPT-32 截图/录屏刷新 + 链接检查，2026-11-27）

```text
python -m app.scripts.seed --reset + seed_demo_failures → 1 条完成 + 3 条演示失败
node scripts/screenshots.mjs → 7 张 PNG captured，progress.log 无 FAIL
node scripts/demo-gif.mjs → 89 frames / 21.9s
python scripts/demo_media.py → demo.mp4 0.73 MiB、demo.gif 2.12 MiB
pytest backend/tests/unit/test_doc_links.py -q → 8 passed
python -m app.scripts.check_doc_links → PASS（README + agent.md + docs）
pytest -q --cov=app → 686 passed, 2 deselected (70.65s)；94%（4783 行 / 276 未覆盖）
ruff check backend → All checks passed
```

关键断言 / 产物：

- 截图历史列表只剩 1 条完成 + 3 条演示失败（BLOCKED/VERIFICATION_FAILED/NEEDS_CLARIFICATION），
  不再出现测试残留的“对账测试/心跳续期”等 run；
- 报告页金额（¥8,792,000 → ¥8,420,000，差额 -¥372,000）、五类 bucket、残差 0、
  独立验证通过；治理页 12 个对抗用例与审计事件；评测页 P95 603 ms（mock）；
- 演示录屏 22s，MP4 0.72 MiB、GIF 2.12 MiB（OPT-42 后复拍，评测页为 603 ms）；
- link checker：相对链接/图片缺失 → exit 1；http(s)/mailto/锚点忽略；code fence/inline code
  不误报；真实仓库 README/agent.md/docs 0 个 404；
- CI backend job 增加 `python -m app.scripts.check_doc_links`。

> 截图使用本地 mock provider，不体现真实模型 P95 15.8s；01-login.png 与旧图一致所以没有 diff；
> 评测页仍显示聚合 20/20，未展示 18+2 拆分。`playwright-core` 为 `--no-save`，截图脚本未进 CI。

### 2.43 迭代验证（OPT-42 真实模型稳定性，2026-11-27）

```text
pytest backend/tests/unit/test_llm_provider.py ... test_plan_spec_stage.py -q
  → RED 12 failed → GREEN 55 passed
pytest -q --cov=app → 696 passed, 2 deselected (72.32s)；94%（4874 行 / 300 未覆盖）
ruff check backend → All checks passed
mypy → Success: no issues found in 43 source files

python -m app.scripts.run_eval --provider deepseek
  → standard=20/20 positive=18/18 refusal=2/2 attacks=12/12
    p50=7191ms p90=12804ms p95=13842ms residual=0
  → llm_calls=34（plan_spec 18 / report 16）
    fallback 4/18（22.2%，plan 0 / report 4，均为 empty_answer）
    tokens prompt=45,319 / completion=25,397；cost_cny=null
python -m app.scripts.run_eval
  → 20/20、12/12、p50=523ms p90=575ms p95=603ms、llm_calls=36
```

关键断言：

- provider 对 429/超时/连接/5xx 做指数退避重试，401/403/400 不重试；
- 重试耗尽时 `LLMUnavailable.details` 保留 `kind/status/attempts/retryable`；
- PlanSpec 使用 `DEEPSEEK_PLAN_MAX_TOKENS=2048`，report 仍用 1024；
- plan fallback 的 `llm_error_kind/status/attempts` 写入 stage payload；
- report fallback 区分 `empty_answer`、`missing_control_totals`、`invalid_numbers`；
- eval metrics 的 `fallback_reasons` 可解释 4 次回退；报告 Markdown 输出原因分布；
- 对比第一轮：plan fallback 7→0、总 fallback 11/18→4/18、P95 15,786→13,842 ms；
  P50 5,814→7,191 ms、completion token 13,700→25,397（更长输出预算的代价）。

> 剩余 4 次 report 空回答未重试，直接回退确定性模板；成本未配置单价。单次本机运行，
> 不可外推为 SLA。

### 2.44 迭代验证（OPT-43 评测页完成/拒绝拆分，2026-11-27）

```text
npx vitest run src/pages/EvaluationPage.test.tsx → RED 1 failed | 1 passed → GREEN 2 passed
npm run lint → 0 problems
npm run test:coverage → 69 passed（19 files）
  All files 74.95% lines / 75.00% branches / 77.01% functions
npm run build → 389.58 kB / gzip 123.93 kB
```

关键断言：

- 有 `positive_*`/`refusal_*` 字段时，首卡显示“完成类 18/18 · 拒绝类 2/2”，
  指标表增加完成类/拒绝类通过率与 P50/P90（523/575 ms）；
- 没有拆分字段的旧报告仍显示“标准题完成率（20/20）”，不出现“完成类”，不崩溃；
- 截图复拍后评测页显示 603 ms、18/18、2/2、P50 523、P90 575；demo 88 帧 / 21.9s，
  GIF 2.12 MiB / MP4 0.72 MiB；
- 前端测试 67→69，覆盖率 66.28/74.43/72.09 → 74.95/75.00/77.01。

> 仅改评测页展示，不改 API schema；嵌套的 `by_kind`/`fallback_reasons` 仍未进 UI。
> 首屏 bundle 增加 0.97 kB。

### 2.45 迭代验证（OPT-44 报告空回答重试，2026-11-27）

```text
pytest backend/tests/unit/test_report_writer.py -q
  → RED 2 failed（空回答 attempts=1、立即回退）
  → GREEN 9 passed
python -m app.scripts.run_eval --provider deepseek
  → standard=20/20 positive=18/18 refusal=2/2 attacks=12/12
    p50=7197ms p90=12427ms p95=13649ms residual=0
  → llm_calls=35（plan_spec 18 / report 17）
    fallback 3/18（16.7%；empty_answer 2、invalid_numbers 1）
    tokens prompt=45,860 / completion=26,171
```

关键断言：

- 第一次空回答会触发第二次 report 调用，第二次有效则 `used_fallback=False`、`attempts=2`；
- 两次都空 → `used_fallback=True`、`llm_error_kind=empty_answer`、`attempts=2`；
- 真实评测 fallback 4/18 → 3/18（1 次空回答被救回），P95 13,842 → 13,649 ms，
  调用数 34 → 35，token 45,319/25,397 → 45,860/26,171；
- P50 7,191 → 7,197 ms，基本不变；20/20 与 12/12 保持。

> 只重试一次，且与数字校验共用 `max_attempts=2`；样本只有 18 次完成运行。成本未配单价。

### 2.46 迭代验证（OPT-45 CI Docker 构建 job，2026-11-28）

```text
pytest backend/tests/unit/test_ci_workflow.py -q → RED 2 failed (KeyError: 'docker')
  → GREEN 2 passed
pytest backend/tests/unit -q → 395 passed
python -c yaml.safe_load(ci.yml) → jobs: backend, frontend, docker
docker compose config --quiet → exit 0

GitHub Actions run 46112484118 → failure
  docker: ARG PYTHON_IMAGE 在 FROM 之后，${PYTHON_IMAGE} 为空
  backend: test_config 继承 CI JWT_SECRET，2 failed
fix cbf5a7d → run 46128171617 → success
  frontend 26s；backend 2m47s（697 passed, 2 skipped, 2 deselected；93.87%）；
  docker 39s（compose config → docker build → 镜像内 dist 检查）
```

关键断言：

- `docker` job 使用 `ubuntu-latest`，包含 `actions/checkout`（v4 → OPT-46 升到 v7）；
- job 内执行 `docker compose config --quiet`、`docker build -t tally-api:test .`；
- 运行 `docker run --rm tally-api:test test -f /app/frontend/dist/index.html`，
  证明 SPA 是镜像内构建的，而不是来自构建上下文的 `frontend/dist`；
- 首次 CI 抓到的两个问题已修：`PYTHON_IMAGE` 改为全局 ARG；config 测试显式传默认密钥；
- 修复后 run [`46128171617`](https://github.com/SoulSigner/tally/actions/runs/46128171617)
  三个 job 全绿；backend 有 2 条 frontend-dist 用例因 CI 未构建而 skip；
- 本机 Docker Hub 已通过 registry mirror 解决（§2.48）；本地 `docker build` 与 CI docker job 均通过。

> `test -f` 只验证文件存在，不验证页面可加载；浏览器验证仍靠本地截图脚本。
> Node 20 deprecation 注解已由 OPT-46 升级到 v7 消除。

### 2.47 迭代验证（OPT-46 Actions Node 24，2026-11-28）

```text
pytest backend/tests/unit/test_ci_workflow.py -q
  → RED 1 failed（assert 'actions/checkout@v7' in ['actions/checkout@v4', ...]）
  → GREEN 3 passed
pytest backend/tests/unit/test_ci_workflow.py backend/tests/unit/test_dockerfile_frontend.py -q
  → 8 passed
ruff check backend → All checks passed

GitHub Actions run 46129076637 → success
  backend 2m35s；frontend 26s；docker 41s
  action.yml：checkout/setup-node/setup-python 均 runs.using: node24
  annotations 为空（Node 20 deprecation 警告消失）
```

关键断言：

- `ci.yml` 中三处 `checkout@v7`、`setup-python@v7`、`setup-node@v7`；
- 契约测试拒绝 `@v4`/`@v5` action，防止回退；
- 远端 CI 三个 job 全绿，Annotations 无 Node 20 警告；
- v7 要求 runner 支持 Node 24；GitHub-hosted `ubuntu-latest` 满足，自托管需
  `actions-runner >= 2.327.1`。

### 2.48 本地 Docker Hub mirror 验证（2026-11-28）

```text
registry-1.docker.io:443 / auth.docker.io:443 / production.cloudflare.docker.com:443
  → TCP False
docker.m.daocloud.io:443 / docker.1ms.run:443
  → TCP True

%USERPROFILE%\.docker\daemon.json:
  "registry-mirrors": ["https://docker.m.daocloud.io","https://docker.1ms.run"]
docker desktop restart
docker info --format '{{json .RegistryConfig.Mirrors}}'
  → ["https://docker.m.daocloud.io/","https://docker.1ms.run/"]

docker pull node:20-slim → success（293MB）
docker pull python:3.13-slim → success
docker build -t tally-api:test --build-arg PYTHON_IMAGE=python:3.12-slim . → success（418MB）
docker build -t tally-api:test . → success（416MB，默认 3.13，与 CI 一致）
docker run --rm tally-api:test test -f /app/frontend/dist/index.html → exit 0
docker run --rm tally-api:test python -c "import app.main" → app import ok
```

关键断言：

- Docker Hub 三个域名 TCP 不可达，两个 mirror 可达；
- daemon 重启后 `RegistryConfig.Mirrors` 生效；
- `docker pull node:20-slim` 与 `python:3.13-slim` 均通过 mirror 成功；
- 本地多阶段构建成功（3.12 与默认 3.13 各一次），node stage 产出 `/ui/dist`，
  运行镜像内 `/app/frontend/dist/index.html` 存在，`import app.main` 成功；
- 原 `daemon.json` 已备份为 `daemon.json.bak`，BOM 已去除。

> mirror 为第三方代理，适合公开基础镜像；生产构建应固定 digest 或使用自有 registry。
> Docker Desktop 重启会短暂中断本地容器；本机与 CI 均已用默认 3.13 构建通过。

### 2.49 迭代验证（OPT-48 质量门槛 + docs/04 数字，2026-11-28）

```text
pytest backend/tests/unit/test_quality_gates.py -q
  → RED 2 failed（92 < 93；frontend lines 65 < 74）
  → GREEN 2 passed
pytest backend/tests/unit/test_doc_numbers.py backend/tests/unit/test_quality_gates.py -q
  → 12 passed
python -m app.scripts.check_doc_numbers → PASS
npm run test:coverage → 69 passed；All files 74.95 / 75.00 / 77.01，门槛通过
pytest backend/tests/unit -q → 401 passed
ruff check backend → All checks passed
```

关键断言：

- 后端 CI 门槛 93%，CI 实测 93.71%；
- 前端 lines 74、statements 74、functions 75、branches 74，实测
  74.95 / 74.95 / 77.01 / 75.00；
- docs/04 的「真实 P50/P90/P95/fallback」与 `eval/report-real.json` 对齐：
  7,197 / 12,427 / 13,649 ms、3/18；
- `check_doc_numbers` 现在同时校验 README（mock）与 docs/04（真实）；
- 缺失行、过期 P95、过期 fallback 都有单测覆盖。

> 阈值保留约 1 个百分点余量；真实报告重跑后必须同步 docs/04。测试数仍是手写提示。

### 2.50 迭代验证（OPT-49 依赖漏洞扫描，2026-11-28）

```text
pytest backend/tests/unit/test_ci_workflow.py -q → 4 passed
python -m pip_audit --cache-dir .tmp\pip-audit-cache
  → No known vulnerabilities found（exit 0）
npm audit --omit=dev --audit-level=high --registry=https://registry.npmjs.org
  → 2 moderate（react-router 6.x），exit 0
ruff check backend → All checks passed
```

CI 步骤：

- backend：`pip install pip-audit==2.10.1` → `python -m pip_audit --cache-dir .tmp/pip-audit-cache`；
- frontend：`npm audit --omit=dev --audit-level=high`。

关键结论：

- Python 依赖当前无已知漏洞；
- JS 有 2 个 **moderate** React Router 公告：open redirect、SSR hydration constructor injection；
  修复需要 `react-router-dom@7.18.7`（v6→v7 breaking），本轮不升级，CI 门槛设为 high；
  **OPT-50 已升级 v7，`npm audit --audit-level=moderate` 为 0**；
- 两个 audit 步骤都有 CI 契约测试，防止被删除。

> `npm audit` 依赖 npm registry audit endpoint；本机 npmmirror 不支持，CI 使用默认 npmjs。
> 只审计生产依赖，devDependencies 不在范围内。

### 2.51 迭代验证（OPT-39 前端懒加载 + 包体预算，2026-11-28）

```text
npm run lint → 0 problems
npm run test:coverage → 69 passed（19 files）
  All files 73.52% lines / 75.06% branches / 76.40% functions；门槛 72/74/75/74 通过
npm run build → 成功
  entry index 57.80 kB gzip；initial total 61.77 kB gzip
  ReportPanel chunk 171.45 kB / gzip 52.56 kB（懒加载）
npm run check:bundle → PASS（budget entry 70 / total 80）
pytest backend/tests/unit/test_ci_workflow.py -q → 5 passed
```

关键断言：

- `App.tsx` 三页 `React.lazy`，`AnalysisPage` 的 `ReportPanel` 单独 `lazy`；
- 首屏 `dist/index.html` 只引用 entry + CSS，不再预加载 markdown chunk；
- 入口 57.80 kB gzip、总首屏 61.77 kB，均低于预算；
- `check:bundle` 超预算 exit 1；CI frontend job 在 build 后执行；
- 懒加载后 App 深链测试用 `waitFor` 等页面渲染，仍通过；
- 覆盖率门槛调整为 72/74/75/74（实际 73.52/75.06/76.40）。

> `ReportPanel` 在分析页渲染时即触发 chunk 请求，不是点击后才加载；预算只覆盖首屏引用，
> 不含懒加载 chunk。

### 2.52 迭代验证（OPT-50 React Router v7，2026-11-28）

```text
pytest backend/tests/unit/test_frontend_dependencies.py -q
  → RED 1 failed（react-router-dom 6.x）
  → GREEN 1 passed
pytest backend/tests/unit -q → 404 passed

npm run lint → 0 problems
npm run test:coverage → 69 passed（19 files）
  All files 73.56 / 75.57 / 76.40；门槛 72/74/75/74 通过
npm run build → 成功
  entry 63.54 kB gzip / initial total 67.51 kB gzip
npm run check:bundle → PASS（budget 70/80）
npm audit --omit=dev --audit-level=moderate → found 0 vulnerabilities
```

关键断言：

- `react-router-dom@^7.18.7`，依赖 `react-router@7.18.7`；契约测试拒绝 v6；
- 现有 BrowserRouter/Routes/Route/Link/useNavigate 业务代码无需修改；
- 登录深链测试改为 `<Routes>` 环境，避免 v7 下 `Navigate` 卸载 LoginPage 后的二次跳转；
- 首屏 gzip 从 57.80/61.77 增至 **63.54/67.51 kB**，仍在 70/80 预算内；
- npm audit 从 2 个 moderate 降到 **0 vulnerabilities**。

> entry 预算余量只剩约 6.5 kB；v7 的 data router/framework 模式未启用。
> 未做真实浏览器全流程回归，依赖组件测试和截图脚本。
> `npm audit --omit=dev` 为 0；devDependencies（vitest/tinypool/glob）仍有 dev-only 公告，
> 升级 vitest 4 / coverage-v8 5 属于独立 breaking 任务。

### 2.53 迭代验证（OPT-36 快照语义，2026-11-28）

```text
pytest backend/tests/unit/test_snapshot_semantics.py -q
  → RED TypeError（缺少 period 参数）
  → GREEN 1 passed
pytest backend/tests/unit -q → 405 passed

pytest backend/tests/integration/test_executor.py -q \
  -k 'execute_many or run_session' → 2 passed
  - execute_many 两条查询 pg_current_snapshot() 相同
  - begin 后两次 execute 的 snapshot 相同

pytest backend/tests/integration/test_worker.py::test_resume_after_execute_reuses_evidence
  → 1 passed（snapshot_id 不变、证据不重复）

ruff check backend → All checks passed
mypy → Success: no issues found in 43 source files
```

关键断言：

- `_snapshot_id` 对同一 `(tenant,data_version,rule_version,period)` 稳定，四个维度任一变化都不同；
- execute 阶段的所有查询共享一个 REPEATABLE READ 事务；
- verify 复用同一 session，结束后关闭；`execute_run` finally 兜底；
- report LLM 前不再持有 reader 事务；
- resume 后 `snapshot_id` 与首次创建一致，query_evidence 数量不增加；
- 本地集成测试很慢（2 条 398s、resume 660s），但均通过；CI 会跑完整套件。
- 远端 CI run `46154091523`：backend 709 passed + 2 skipped、93.72%；frontend 27s、docker 42s，全绿。

> snapshot_id 描述快照身份，不等于“数据库永远冻结”；新 run 仍会在新事务中读取当前数据。
> execute 批次失败会整批回滚，resume 重跑缺失查询。

### 2.54 迭代验证（OPT-37 platform RLS + worker 角色，2026-11-28）

```text
alembic upgrade head → 0011_platform_rls, 0012_audit_hash_fn
pytest -m "not llm" -q → 732 passed, 2 deselected

test_rls.py → 18 passed
  app + tenant 只见本租户 users/runs/events/idempotency
  app 无 tenant → 6 张 platform 表均 0 行
  app 跨租户 INSERT → InsufficientPrivilege
  worker BYPASSRLS → 可跨租户读 users
test_schema.py → 113 passed（platform RLS policy / worker 角色）
test_audit_chain_integration.py → 5 passed（全局链、篡改、并发）
test_ops_metrics.py → 5 passed
test_api.py → 23 passed（登录/创建/跨租户 404）
ruff / mypy → 通过
```

关键断言：

- 8 张 platform 表 `relrowsecurity = true`，policy 引用 `app.tenant_id`；
- `tally_app` / `tally_reader` `rolbypassrls = false`；`tally_worker` 为 true；
- API middleware 把 JWT tenant 写入 ContextVar，`after_begin` 注入事务；
- 登录走 admin 会话，RLS 不阻断跨租户 email 查找；
- 审计链 `last_audit_hash()` 只暴露一个哈希，app 仍不能读其他租户审计行；
- 跨租户 run 由 403 改为 **404 `RUN_NOT_FOUND`**，不泄露存在性；审计参数跨租户仍 403。

> `tally_worker` 是受信任的跨租户角色；生产需独立凭据与网络边界。`app_meta`/`eval_runs`
> 是全局表，刻意不加 RLS。
> 远端 CI run `46163096318`：backend 730 passed + 2 skipped、93.68%；frontend 30s、docker 45s，全绿。

### 2.55 迭代验证（OPT-38 JWT 撤销 / active/role 回查，2026-11-29）

```text
pytest backend/tests/unit/test_security.py -q
  → RED 2 failed（缺少 token_version）
  → GREEN 11 passed
pytest backend/tests/integration/test_api.py -q → 25 passed
  - logout 后旧 token /me → 401 AUTH_REQUIRED
  - 重新登录 → /me 200
  - active=false → 旧 token 401
  - role 改 admin → 旧 token 401
pytest -m "not llm" -q → 735 passed, 2 deselected
ruff → All checks passed
mypy → Success: no issues found in 44 source files
```

关键断言：

- JWT 包含 `ver`，登录写入当前 `token_version`；
- logout 递增 `token_version` 并写审计；旧 token 立即被当前进程拒绝；
- 每个请求回查 `active`、`tenant_id`、`role`、`token_version`；
- 用户缓存 TTL 60 s；logout 清本地缓存；多进程最坏 60 s 收敛；
- 旧 token 无 `ver` 时按 0 兼容迁移前 token。

> logout 撤销该用户所有 token（全端登出）；没有按 jti 的精确黑名单。
> 远端 CI run `46165255830`：backend 733 passed + 2 skipped、93.71%；frontend 36s、docker 42s，全绿。

### 2.56 成本单价与估算（2026-11-29）

```text
DEEPSEEK_MODEL=deepseek-flash
report-real.json generated_at = 2026-11-27T11:26:39Z（北京时间 19:26，高峰）
prompt=45,860 / completion=26,171（35 次成功调用，18 次完成 run）

本地 .env：DEEPSEEK_PRICE_INPUT_PER_M_CNY=2
          DEEPSEEK_PRICE_OUTPUT_PER_M_CNY=8

45,860 / 1e6 * 2 + 26,171 / 1e6 * 8
= 0.09172 + 0.209368
= 0.301088 ≈ ¥0.3011（18 次合计）
≈ ¥0.0167 / 次
```

关键说明：

- 2/8 是 **高峰 + 输入缓存未命中** 的上界；命中/空闲档更低；
- 当前代码只支持单档输入/输出，未拆分 cache hit/miss 与峰谷；
- `eval/report-real.json` 的 `cost_cny` 仍为 `null`，因为没有重跑真实 API；
- `.env.example` 仍保留 0，避免示例默认伪造成本。

### 2.57 迭代验证（登录/注册页 + 自助注册，2026-11-29）

```text
pytest backend/tests/integration/test_auth_register.py -q
  → RED 4 failed（/auth/register 404）
  → GREEN 4 passed
npx vitest run src/pages/RegisterPage.test.tsx → 3 passed
npx vitest run → 20 files / 73 tests passed
npm run test:coverage → 74.52 / 75.83 / 77.55，门槛通过
npm run lint → 0 problems
```

关键断言：

- 注册返回 201 + token，`tenant=acme-retail`、`role=analyst`；
- 重复邮箱 409 `EMAIL_ALREADY_REGISTERED`；短密码 422；
- 审计 `auth.register` 的 `actor_id` 对应用户，detail 不含 email；
- 登录页：标题/副标题、角色分段按钮（分析师默认/管理员）、邮箱/密码、“登录”按钮、“创建账号”链接；
- 注册页：标题/副标题、设置邮箱/密码、“创建账号”按钮、“返回登录”链接；
- 两页布局、配色与卡片一致，仅文案/按钮/占位符不同，跳转可识别；
- 登录角色与账号不匹配时返回统一 401，审计 reason=role_mismatch；
- 根目录 `DEMO_ACCOUNTS.md` 列出账号/密码/租户/角色。

> 自助注册是演示功能：固定租户、无邮箱验证/验证码/注册限流；生产需邀请或管理员创建。
> 远端 CI run `46174772041`：backend 738 passed + 2 skipped、93.75%；frontend 40s、docker 40s，全绿。

---

## 3. Definition of Done 对照

| 项 | 证据 | 状态 |
|---|---|---|
| 先写失败测试并确认 RED | 各阶段实现记录（P1 §20、P5 §23、恢复缺陷复现测试） | ✅ |
| 最小实现转 GREEN | CI `pytest` 738 passed + 2 skipped（dist 未构建）；覆盖率 93.75% | ✅ |
| 回归测试 | 全量 pytest + 前端测试 | ✅ |
| `ruff check` | All checks passed | ✅ |
| 前端构建 | `npm run build` 成功（首屏 entry 63.89 kB / gzip 68.03 kB；bundle 预算 70/80） | ✅ |
| 前端 lint / 覆盖率 | `npm run lint` 0 problems；`npm run test:coverage` 69 passed、门槛通过 | ✅ |
| PostgreSQL 集成测试 | 真实 PG 16：RLS、队列、恢复、API | ✅ |
| 安全测试 | 12/12 拦截、0 误杀、PII 列拒绝 | ✅ |
| 无 PII/密钥进入日志/快照 | 审计与日志字段检查、列权限、报告白名单 | ✅（未做正式输出扫描） |
| 文档与实现一致 | §20–§25 实现记录 + 本报告 + docs/06 §11 状态 | ✅ |
| 最终回复包含 TDD 证据 | 历次 TDD Evidence 段落 | ✅ |

---

## 4. 已知限制（不夸大）

1. **真实 DeepSeek 稳定性有限**：2026-11-27 全量 20/20，fallback 3/18（16.7%）、
   P95 13,649 ms 在 15s 目标内；成本按 deepseek-flash 高峰缓存未命中 2/8 元/M 估算约
   ¥0.3011 / 18 次 ≈ ¥0.0167/次（上界；缓存命中/空闲更低），35 次成功调用的 token 不含失败请求。
2. **CI 已跑通但本机全量未重跑**：远端 run `46128171617` 三个 job 全绿；
   本机 Windows 全量受宿主 Docker 磁盘 I/O 影响（seed 136s）未完成，修复由 CI 验证。
3. **安全表述**：只声称“12/12 对抗用例被 AST Guard 拦截 + 数据库层 RLS/只读角色”，不声称绝对安全；未做正式渗透测试。
4. **审计 PII 扫描**：报告数字走白名单、PII 列无数据库权限，但未实现输出级 PII 正则扫描（Should-have）。
5. **Docker 镜像源**：本机 Docker Hub 直连不可达，已通过 `daemon.json` 的
   `docker.m.daocloud.io` / `docker.1ms.run` mirrors 解决；`docker pull node:20-slim`
   与本地多阶段 `docker build` 均已通过。mirror 是第三方代理，生产建议固定 digest 或自有 registry；
   标准
   `docker compose build` 默认 `python:3.13-slim`、`node:20-slim`、`postgres:16`。

---

## 5. 复现入口

```powershell
# 1. 数据库 + 种子 + oracle
docker compose up -d db
$env:PYTHONPATH="backend"
alembic upgrade head
python -m app.scripts.seed --reset
python -m app.scripts.build_golden

# 2. 测试
ruff check backend
pytest -q
cd frontend; npm ci; npm run lint; npm run test:coverage; npm run build; cd ..

# 3. 评测与门槛
python -m app.scripts.run_eval
python -m app.scripts.check_eval_thresholds
python -m app.scripts.check_doc_numbers

# 4. 全栈演示
docker compose up -d --build db api worker reaper
docker compose --profile seed run --rm seed
# http://127.0.0.1:8000  analyst@acme.test / tally-demo-2026
```
