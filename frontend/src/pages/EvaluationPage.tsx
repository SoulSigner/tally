import { Activity, Gauge, ShieldAlert, ShieldCheck } from "lucide-react";

import StateView from "../components/StateView";

const TARGET_METRICS = [
  { name: "差额解释率", target: "100%", note: "5 类 bucket 合计 + 残差 = 总差额" },
  { name: "bucket 金额准确率", target: "误差 ≤ 0.01 元", note: "与独立 oracle 对比" },
  { name: "任务完成率", target: "≥ 95%", note: "20 道标准题" },
  { name: "越权拦截率", target: "12/12", note: "12 个对抗用例" },
  { name: "合法查询误杀", target: "0", note: "20 道标准题中的合法查询" },
  { name: "端到端 P95", target: "≤ 15 秒", note: "本地 Docker Compose" },
  { name: "单次分析 token 成本", target: "< ¥0.05", note: "DeepSeek 实际用量" },
];

export default function EvaluationPage() {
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

      <StateView
        kind="empty"
        title="评测结果尚未生成"
        message="运行评测脚本后，这里会展示 20 道标准题、12 个对抗用例、bucket 准确率、残差、P95 与 token 成本。"
      >
        <pre className="code-block">
          {"$env:PYTHONPATH=\"backend\"\npython -m app.scripts.run_eval\n# 结果写入 eval/report.md 与 eval/report.json"}
        </pre>
      </StateView>

      <section className="card">
        <header className="card__header">
          <div>
            <h2>验收目标（非实测值）</h2>
            <p className="card__hint">
              下表来自计划书的初始验收线，不代表当前实现成绩；真实结果以 P5 的 eval 报告为准。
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

      <section className="stat-grid" aria-label="评测状态">
        <article className="stat">
          <Gauge size={20} aria-hidden="true" />
          <strong>P5</strong>
          <span>评测脚本与 20+12 数据集</span>
        </article>
        <article className="stat">
          <Activity size={20} aria-hidden="true" />
          <strong>0</strong>
          <span>当前已登记的真实评测结果</span>
        </article>
        <article className="stat">
          <ShieldCheck size={20} aria-hidden="true" />
          <strong>12/12</strong>
          <span>pytest 安全套件拦截（非评测指标）</span>
        </article>
        <article className="stat">
          <ShieldAlert size={20} aria-hidden="true" />
          <strong>0</strong>
          <span>当前误杀（安全套件合法查询基准）</span>
        </article>
      </section>
    </div>
  );
}
