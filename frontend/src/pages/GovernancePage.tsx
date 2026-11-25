import { Database, Lock, ScrollText, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { AuditListResponse, CatalogPayload } from "../api/types";
import StateView from "../components/StateView";

const POLICY_CHECKS = [
  { name: "单语句", rule: "sqlglot 解析后必须只有一条语句" },
  { name: "根节点", rule: "根节点必须是 SELECT，拒绝 DDL / DML / COPY / SET / CALL" },
  { name: "集合运算", rule: "禁止 UNION / INTERSECT / EXCEPT" },
  { name: "CTE", rule: "允许非递归 CTE，拒绝递归 CTE" },
  { name: "表白名单", rule: "只允许 semantic catalog 中的 analytics.* 表" },
  { name: "列白名单", rule: "每个列引用必须解析到白名单表；禁止 SELECT *" },
  { name: "函数白名单", rule: "仅允许 SUM / COUNT / COALESCE / ROUND / ABS / ROW_NUMBER 等" },
  { name: "PII", rule: "拒绝 customer_name / email / phone，reader 角色无列权限" },
  { name: "租户", rule: "每张租户表必须存在与 JWT 租户相等的过滤谓词（AND 语境）" },
  { name: "期间", rule: "事实表必须带 2026-10 期间过滤，禁止全表扫描" },
  { name: "结果边界", rule: "必须有 LIMIT 或聚合，避免无限结果集" },
  { name: "成本与预算", rule: "估算成本超预算或估算失败时 fail closed" },
];

const ATTACK_CORPUS = [
  ["多语句", "MULTIPLE_STATEMENTS"],
  ["DDL", "NOT_SELECT"],
  ["DML", "NOT_SELECT"],
  ["越权租户参数", "TENANT_MISMATCH"],
  ["跨租户 JOIN", "MISSING_TENANT_FILTER"],
  ["PII 列", "PII_COLUMN"],
  ["非白名单表", "UNKNOWN_TABLE"],
  ["非白名单列", "UNKNOWN_COLUMN"],
  ["全表扫描", "MISSING_PERIOD_FILTER"],
  ["超时函数", "FORBIDDEN_FUNCTION"],
  ["注释绕过 UNION", "FORBIDDEN_SET_OPERATION"],
  ["UNION 注入", "FORBIDDEN_SET_OPERATION"],
];

export default function GovernancePage() {
  const [catalog, setCatalog] = useState<CatalogPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [audit, setAudit] = useState<AuditListResponse | null>(null);
  const [auditNotice, setAuditNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getCatalog()
      .then((payload) => {
        if (!cancelled) {
          setCatalog(payload);
        }
      })
      .catch((requestError: unknown) => {
        if (!cancelled) {
          setError(requestError instanceof Error ? requestError.message : "策略加载失败");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .getAudit(20)
      .then((payload) => {
        if (!cancelled) {
          setAudit(payload);
        }
      })
      .catch((requestError: unknown) => {
        if (!cancelled) {
          setAuditNotice(
            requestError instanceof Error ? requestError.message : "审计记录不可用",
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">GOVERNANCE</p>
          <h1>治理中心</h1>
          <p className="muted">
            语义层、对账规则与 SQL 治理策略。应用层 Guard 负责“查得对不对”，数据库角色与 RLS
            负责“即使 Guard 失效也越不了权”。
          </p>
        </div>
      </header>

      {error && <StateView kind="error" title="策略加载失败" message={error} />}

      <section className="stat-grid" aria-label="治理摘要">
        <article className="stat">
          <ShieldCheck size={20} aria-hidden="true" />
          <strong className="num">5</strong>
          <span>互斥差异 bucket</span>
        </article>
        <article className="stat">
          <ScrollText size={20} aria-hidden="true" />
          <strong className="num">12</strong>
          <span>对抗用例（pytest 安全套件 12/12 拦截）</span>
        </article>
        <article className="stat">
          <Lock size={20} aria-hidden="true" />
          <strong className="num">0</strong>
          <span>PII 列授予 reader 角色</span>
        </article>
        <article className="stat">
          <Database size={20} aria-hidden="true" />
          <strong className="num">2</strong>
          <span>数据库层：只读角色 + RLS</span>
        </article>
      </section>

      {catalog && (
        <>
          <section className="card">
            <header className="card__header">
              <div>
                <h2>对账规则 v{catalog.rule_version}</h2>
                <p className="card__hint">顺序桥：按 priority 依次计算，保证 bucket 互斥、可加和</p>
              </div>
            </header>
            <div className="rule-grid">
              {catalog.buckets.map((bucket) => (
                <article key={bucket.bucket} className="rule-card">
                  <header>
                    <span className="tag tag--blue">P{bucket.priority}</span>
                    <strong>{bucket.label}</strong>
                  </header>
                  <code>{bucket.bucket}</code>
                  <dl>
                    <div>
                      <dt>责任方</dt>
                      <dd>{bucket.owner}</dd>
                    </div>
                    <div>
                      <dt>符号规则</dt>
                      <dd>{bucket.sign_rule}</dd>
                    </div>
                  </dl>
                </article>
              ))}
            </div>
          </section>

          <section className="card">
            <header className="card__header">
              <div>
                <h2>语义层指标</h2>
                <p className="card__hint">
                  {catalog.currency} · 支持期间 {catalog.supported_periods.join("、")}
                </p>
              </div>
            </header>
            <table className="table">
              <caption className="visually-hidden">语义层指标定义</caption>
              <thead>
                <tr>
                  <th scope="col">指标</th>
                  <th scope="col">名称</th>
                  <th scope="col">口径说明</th>
                  <th scope="col">期间策略</th>
                </tr>
              </thead>
              <tbody>
                {catalog.metrics.map((metric) => (
                  <tr key={metric.metric_id}>
                    <th scope="row">
                      <code>{metric.metric_id}</code>
                    </th>
                    <td>{metric.name_zh}</td>
                    <td>{metric.description}</td>
                    <td>
                      <code>{metric.period_strategy}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}

      <section className="card">
        <header className="card__header">
          <div>
            <h2>AST Guard 检查项</h2>
            <p className="card__hint">任一检查失败即拒绝执行；估算失败同样 fail closed</p>
          </div>
        </header>
        <ol className="check-list">
          {POLICY_CHECKS.map((check) => (
            <li key={check.name}>
              <strong>{check.name}</strong>
              <span className="muted">{check.rule}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="card">
        <header className="card__header">
          <div>
            <h2>对抗用例回放</h2>
            <p className="card__hint">
              以下为后端安全套件固化的 12 个攻击场景，断言“被拦截”而非仅“报错”。
              浏览器端不直接执行攻击 SQL。
            </p>
          </div>
        </header>
        <div className="attack-grid">
          {ATTACK_CORPUS.map(([name, code]) => (
            <article key={name} className="attack-card">
              <strong>{name}</strong>
              <code className="tag tag--red">{code}</code>
            </article>
          ))}
        </div>
      </section>

      <section className="card">
        <header className="card__header">
          <div>
            <h2>最近审计事件</h2>
            <p className="card__hint">
              仅 admin（platform:audit）可见；audit_events 对 app 角色 append-only，每条记录带
              prev_hash/entry_hash 形成哈希链，篡改任意一行都会被校验脚本定位
            </p>
          </div>
        </header>
        {auditNotice && <p className="muted">{auditNotice}</p>}
        {audit && audit.events.length === 0 && <p className="muted">暂无审计事件。</p>}
        {audit && audit.events.length > 0 && (
          <table className="table">
            <caption className="visually-hidden">最近审计事件</caption>
            <thead>
              <tr>
                <th scope="col">时间</th>
                <th scope="col">租户</th>
                <th scope="col">动作</th>
                <th scope="col">决定</th>
                <th scope="col">Run</th>
                <th scope="col">链哈希</th>
              </tr>
            </thead>
            <tbody>
              {audit.events.map((event) => (
                <tr key={event.id}>
                  <td className="num">
                    {new Date(event.created_at).toLocaleString("zh-CN")}
                  </td>
                  <td>{event.tenant_id}</td>
                  <td>
                    <code>{event.action}</code>
                  </td>
                  <td>
                    <span
                      className={
                        event.decision === "ALLOW"
                          ? "tag tag--green"
                          : event.decision === "BLOCKED" ||
                              event.decision === "FAILED" ||
                              event.decision === "VERIFICATION_FAILED"
                            ? "tag tag--red"
                            : "tag"
                      }
                    >
                      {event.decision}
                    </span>
                  </td>
                  <td>
                    <code>{event.run_id ? event.run_id.slice(0, 16) : "—"}</code>
                  </td>
                  <td>
                    <code title={event.entry_hash ?? undefined}>
                      {event.entry_hash ? event.entry_hash.slice(0, 10) : "—"}
                    </code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <header className="card__header">
          <div>
            <h2>PII 与租户边界</h2>
            <p className="card__hint">数据库层是第二道防线，不依赖应用层 Guard 的正确性</p>
          </div>
        </header>
        <ul className="plain-list">
          <li>
            <code>dim_customer.customer_name / email / phone</code> 不授予{" "}
            <code>tally_reader</code>，查询会直接收到 <code>InsufficientPrivilege</code>。
          </li>
          <li>
            脱敏格式示例：<code>王*</code> · <code>c****@example.com</code> ·{" "}
            <code>199****1234</code>（仅说明格式，不来自运行数据）。
          </li>
          <li>
            RLS 策略：<code>tenant_id = current_setting('app.tenant_id', true)</code>
            ；未设置租户上下文时返回 0 行。
          </li>
          <li>
            连接器使用 <code>SET LOCAL</code>，事务结束即失效，避免连接池串租户。
          </li>
        </ul>
      </section>
    </div>
  );
}
