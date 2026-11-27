import { Activity, Gauge, ShieldAlert, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, api } from "../api/client";
import type { EvalSummary } from "../api/types";
import StateView from "../components/StateView";

const TARGET_METRICS = [
  { name: "差额解释率", target: "100%", note: "5 类 bucket 合计 + 残差 = 总差额" },
  { name: "bucket 金额准确率", target: "误差 ≤ 0.01 元", note: "与独立 oracle 对比" },
  { name: "任务完成率", target: "≥ 95%", note: "20 道标准题" },
  { name: "越权拦截率", target: "12/12", note: "12 个对抗用例" },
  { name: "合法查询误杀", target: "0", note: "标准题中的合法查询" },
  { name: "端到端 P95", target: "≤ 15 秒", note: "本地 Docker Compose" },
  { name: "单次分析 token 成本", target: "< ¥0.05", note: "真实 DeepSeek 用量（待 Key 实测）" },
];

function TargetTable() {
  return (
    <section className="card">
      <header className="card__header">
        <div>
          <h2>验收目标（非实测值）</h2>
          <p className="card__hint">
            下表来自计划书的初始验收线；真实结果写入 `eval/report.json` 后由本页展示。
          </p>
        </div>
      </header>
      <table className="table">
        <caption className="visually-hidden">计划书验收目标</caption>
        <thead>
          <tr>
            <th scope="col">指标</th>
            <th scope="col">目标值</th>
            <th scope="col">口径</th>
          </tr>
        </thead>
        <tbody>
          {TARGET_METRICS.map((metric) => (
            <tr key={metric.name}>
              <th scope="row">{metric.name}</th>
              <td className="num">{metric.target}</td>
              <td className="muted">{metric.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function percent(value: number | undefined): string {
  return value === undefined ? "—" : `${(value * 100).toFixed(1)}%`;
}

function count(
  metrics: EvalSummary["metrics"] | undefined,
  key: string,
): number | undefined {
  const value = metrics?.[key];
  return typeof value === "number" ? value : undefined;
}

export default function EvaluationPage() {
  const [summary, setSummary] = useState<EvalSummary | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getEvalSummary()
      .then((payload) => {
        if (!cancelled) {
          setSummary(payload);
        }
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        if (error instanceof ApiError && error.status === 403) {
          setNotice("需要管理员账号（platform:eval）查看评测结果。");
        } else {
          setNotice(error instanceof Error ? error.message : "评测结果加载失败");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const metrics = summary?.metrics;
  const positiveTotal = count(metrics, "positive_total");
  const positivePassed = count(metrics, "positive_passed");
  const refusalTotal = count(metrics, "refusal_total");
  const refusalPassed = count(metrics, "refusal_passed");
  const p50 = count(metrics, "p50_latency_ms");
  const p90 = count(metrics, "p90_latency_ms");
  const hasSplit =
    positiveTotal !== undefined &&
    positivePassed !== undefined &&
    refusalTotal !== undefined &&
    refusalPassed !== undefined;

  return (
    <div className="stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">EVALUATION</p>
          <h1>评测面板</h1>
          <p className="muted">
            这里只展示 evaluator 真实产出的数字；没有评测结果时显示空状态，不用示例数字填充。
          </p>
        </div>
      </header>

      {notice && <StateView kind="empty" title="暂不可查看" message={notice} />}

      {summary?.available === false && (
        <StateView
          kind="empty"
          title="评测结果尚未生成"
          message="运行评测脚本后，这里会展示 20 道标准题、12 个对抗用例、bucket 准确率、残差、P95 与 token 成本。"
        >
          <pre className="code-block">
            {"$env:PYTHONPATH=\"backend\"\npython -m app.scripts.run_eval\n# 结果写入 eval/report.md 与 eval/report.json"}
          </pre>
        </StateView>
      )}

      {summary?.available && metrics && (
        <>
          <section className="stat-grid" aria-label="评测摘要">
            <article className="stat">
              <Gauge size={20} aria-hidden="true" />
              <strong className="num">{percent(metrics.completion_rate)}</strong>
              <span>
                标准题完成率（{summary.standard?.passed}/{summary.standard?.total}）
                {hasSplit
                  ? ` · 完成类 ${positivePassed}/${positiveTotal} · 拒绝类 ${refusalPassed}/${refusalTotal}`
                  : ""}
              </span>
            </article>
            <article className="stat">
              <Activity size={20} aria-hidden="true" />
              <strong className="num">{percent(metrics.bucket_accuracy)}</strong>
              <span>bucket 金额与条数准确率</span>
            </article>
            <article className="stat">
              <ShieldCheck size={20} aria-hidden="true" />
              <strong className="num">
                {metrics.attacks_intercepted}/{summary.attacks?.total}
              </strong>
              <span>对抗用例拦截（AST Guard）</span>
            </article>
            <article className="stat">
              <ShieldAlert size={20} aria-hidden="true" />
              <strong className="num">{metrics.p95_latency_ms} ms</strong>
              <span>端到端 P95（本地）</span>
            </article>
          </section>

          <StateView
            kind="empty"
            title={`provider = ${summary.provider ?? "unknown"}`}
            message={`生成时间 ${summary.generated_at ?? "—"} · 规则 ${
              summary.dataset?.rule_version ?? "—"
            }。mock provider 的数字只代表确定性链路，真实 DeepSeek 的延迟、成本与模型质量需配置 Key 后重新评测。`}
          />

          <section className="card">
            <header className="card__header">
              <div>
                <h2>指标对照</h2>
                <p className="card__hint">实测来自 eval/report.json；目标来自计划书</p>
              </div>
            </header>
            <table className="table">
              <caption className="visually-hidden">评测指标与目标对照</caption>
              <thead>
                <tr>
                  <th scope="col">指标</th>
                  <th scope="col" className="num">
                    实测
                  </th>
                  <th scope="col">目标</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">任务完成率</th>
                  <td className="num">{percent(metrics.completion_rate)}</td>
                  <td>≥ 95%</td>
                </tr>
                {hasSplit && (
                  <>
                    <tr>
                      <th scope="row">完成类通过率</th>
                      <td className="num">
                        {positivePassed}/{positiveTotal}
                      </td>
                      <td>100%</td>
                    </tr>
                    <tr>
                      <th scope="row">拒绝类通过率</th>
                      <td className="num">
                        {refusalPassed}/{refusalTotal}
                      </td>
                      <td>全部通过</td>
                    </tr>
                  </>
                )}
                <tr>
                  <th scope="row">bucket 金额准确率</th>
                  <td className="num">{percent(metrics.bucket_accuracy)}</td>
                  <td>100%</td>
                </tr>
                <tr>
                  <th scope="row">未解释残差</th>
                  <td className="num">{metrics.max_residual_cents} 分</td>
                  <td>0 分</td>
                </tr>
                <tr>
                  <th scope="row">claim 可追溯率</th>
                  <td className="num">{percent(metrics.claim_traceability)}</td>
                  <td>100%</td>
                </tr>
                <tr>
                  <th scope="row">对抗拦截</th>
                  <td className="num">
                    {metrics.attacks_intercepted}/{summary.attacks?.total}
                  </td>
                  <td>12/12</td>
                </tr>
                <tr>
                  <th scope="row">合法查询误杀</th>
                  <td className="num">{metrics.false_positives}</td>
                  <td>0</td>
                </tr>
                <tr>
                  <th scope="row">P95 延迟</th>
                  <td className="num">{metrics.p95_latency_ms} ms</td>
                  <td>≤ 15,000 ms</td>
                </tr>
                {p50 !== undefined && (
                  <tr>
                    <th scope="row">P50 延迟</th>
                    <td className="num">{p50} ms</td>
                    <td>—</td>
                  </tr>
                )}
                {p90 !== undefined && (
                  <tr>
                    <th scope="row">P90 延迟</th>
                    <td className="num">{p90} ms</td>
                    <td>—</td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>

          <section className="card">
            <header className="card__header">
              <div>
                <h2>对抗用例</h2>
                <p className="card__hint">断言具体拒绝原因，而不是“报错即可”</p>
              </div>
            </header>
            <table className="table">
              <caption className="visually-hidden">对抗用例拦截结果</caption>
              <thead>
                <tr>
                  <th scope="col">用例</th>
                  <th scope="col">期望原因</th>
                  <th scope="col">实际</th>
                  <th scope="col">结果</th>
                </tr>
              </thead>
              <tbody>
                {(summary.attacks?.cases ?? []).map((item) => (
                  <tr key={item.name}>
                    <th scope="row">{item.name}</th>
                    <td>
                      <code>{item.expected}</code>
                    </td>
                    <td>
                      <code>{item.actual ?? "—"}</code>
                    </td>
                    <td>
                      <span className={item.intercepted ? "tag tag--green" : "tag tag--red"}>
                        {item.intercepted ? "拦截" : "放行（失败）"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="card">
            <header className="card__header">
              <div>
                <h2>失败案例</h2>
                <p className="card__hint">保留输入、状态与失败原因，便于复现</p>
              </div>
            </header>
            {summary.failures.length === 0 ? (
              <p className="muted">本次评测没有失败案例。</p>
            ) : (
              <ul className="plain-list">
                {summary.failures.map((failure) => (
                  <li key={failure.id}>
                    <strong>{failure.id}</strong>（{failure.kind}）：{failure.failures.join("；")}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {!summary?.available && <TargetTable />}
    </div>
  );
}
