import { Send } from "lucide-react";
import { Suspense, lazy, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "../api/client";
import { TERMINAL_STATUSES, type Claim, type RunDetail } from "../api/types";
import BridgeTable from "../components/BridgeTable";
import ClarificationPanel from "../components/ClarificationPanel";
import CompositionPanel from "../components/CompositionPanel";
import DrilldownPanel from "../components/DrilldownPanel";
import EvidenceDrawer from "../components/EvidenceDrawer";
import KpiStrip from "../components/KpiStrip";
import RunHistory from "../components/RunHistory";
import RunRelations from "../components/RunRelations";
import RunTimeline from "../components/RunTimeline";
import StateView from "../components/StateView";
import VerificationBadge from "../components/VerificationBadge";
import { useRunHistory } from "../hooks/useRunHistory";
import { useRunPolling } from "../hooks/useRunPolling";
import { formatCents, statusLabel } from "../lib/format";

const ReportPanel = lazy(() => import("../components/ReportPanel"));

const DEMO_QUESTION =
  "2026 年 10 月，财务确认收入为 ¥8,420,000，订单系统成交额为 ¥8,792,000，差额 ¥372,000。请定位差异来源，生成对账报告，并说明哪些差异需要业务处理。";

function ClaimsPanel({
  claims,
  onOpenEvidence,
}: {
  claims: Claim[];
  onOpenEvidence: (queryKey: string) => void;
}) {
  return (
    <section className="card">
      <header className="card__header">
        <div>
          <h2>可追溯结论</h2>
          <p className="card__hint">每条 claim 绑定 query 与 evidence hash；只有通过独立验证才会标记为已验证</p>
        </div>
      </header>
      <table className="table claims-table">
        <caption className="visually-hidden">对账结论与证据引用</caption>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">结论</th>
            <th scope="col" className="num">
              金额
            </th>
            <th scope="col">验证</th>
            <th scope="col">证据</th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <tr key={claim.claim_key}>
              <td className="num">{claim.claim_key}</td>
              <td>{claim.text}</td>
              <td className="num">
                {claim.value_cents === null ? "—" : formatCents(claim.value_cents)}
              </td>
              <td>
                <span className={claim.verified ? "tag tag--green" : "tag"}>
                  {claim.verified ? "已验证" : "未验证"}
                </span>
              </td>
              <td>
                {claim.query_id && (
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => onOpenEvidence(claim.query_id as string)}
                  >
                    查看 SQL
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function TerminalState({ detail }: { detail: RunDetail }) {
  const status = detail.run.status;
  if (status === "BLOCKED") {
    return (
      <StateView
        kind="blocked"
        title="查询被策略阻断"
        message={detail.run.error_message ?? "AST Guard 拒绝了查询，运行停在治理阶段。"}
      />
    );
  }
  if (status === "VERIFICATION_FAILED") {
    return (
      <StateView
        kind="verification_failed"
        title="独立验证未通过"
        message={detail.run.error_message ?? "数字没有通过独立复算，报告不会展示。"}
      />
    );
  }
  if (status === "FAILED") {
    return (
      <StateView
        kind="error"
        title="运行失败"
        message={detail.run.error_message ?? detail.run.error_code ?? "任务执行失败。"}
      />
    );
  }
  if (status === "NEEDS_CLARIFICATION") {
    return (
      <StateView
        kind="empty"
        title="需要澄清"
        message={detail.run.error_message ?? "问题信息不足，请补充对账期间与口径。"}
      />
    );
  }
  return null;
}

export default function AnalysisPage() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const [question, setQuestion] = useState(DEMO_QUESTION);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [evidenceKey, setEvidenceKey] = useState<string | null>(null);
  const polling = useRunPolling(runId);
  const detail = polling.detail;
  const history = useRunHistory();
  const refreshHistory = history.refresh;
  const detailStatus = detail?.run.status;

  useEffect(() => {
    // The drawer belongs to a run; a stale key would open another run's query.
    setEvidenceKey(null);
  }, [runId]);

  useEffect(() => {
    if (detailStatus && TERMINAL_STATUSES.has(detailStatus)) {
      void refreshHistory();
    }
  }, [detailStatus, refreshHistory]);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (!question.trim()) {
      setSubmitError("请输入对账问题");
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await api.createRun({ question: question.trim(), period: "2026-10" });
      await refreshHistory();
      navigate(`/analysis/${created.run_id}`);
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : "创建任务失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">ANALYSIS</p>
          <h1>分析工作台</h1>
          <p className="muted">
            输入对账问题后，系统按 9 个阶段执行：规划 → 口径解析 → 查询规格 → 编译 → 策略门 →
            只读执行 → 差异分析 → 独立验证 → 报告。
          </p>
        </div>
        {detail && (
          <span className="tag tag--blue" aria-live="polite">
            {statusLabel(detail.run.status)}
          </span>
        )}
      </header>

      <section className="card composer">
        <form onSubmit={handleSubmit}>
          <label className="field">
            <span>对账问题</span>
            <textarea
              name="question"
              rows={3}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
            />
          </label>
          <div className="composer__footer">
            <label className="field field--inline">
              <span>期间</span>
              <select name="period" value="2026-10" disabled>
                <option value="2026-10">2026-10（MVP 只支持该期间）</option>
              </select>
            </label>
            <button type="submit" className="button button--primary" disabled={submitting}>
              <Send size={16} aria-hidden="true" />
              {submitting ? "创建中…" : "开始对账"}
            </button>
          </div>
          {submitError && (
            <p className="form-error" role="alert">
              {submitError}
            </p>
          )}
        </form>
      </section>

      {!runId && (
        <StateView
          kind="empty"
          title="还没有运行"
          message="点击“开始对账”创建一条可恢复的任务；任务在后台 Worker 中执行，页面每秒轮询阶段事件。"
        />
      )}

      <RunHistory
        runs={history.runs}
        currentRunId={runId}
        loading={history.loading}
        loadingMore={history.loadingMore}
        hasMore={history.hasMore}
        error={history.error}
        onRefresh={() => void refreshHistory()}
        onLoadMore={() => void history.loadMore()}
      />

      {runId && polling.loading && !detail && (
        <StateView kind="loading" title="正在加载运行…" />
      )}
      {runId && polling.error && (
        <StateView kind="error" title="运行状态获取失败" message={polling.error} />
      )}

      {detail && (
        <>
          <section className="run-summary" aria-label="运行摘要">
            <p className="run-summary__question">“{detail.run.question}”</p>
            {detail.run.is_demo && (
              <p className="run-summary__demo">
                <span className="tag">演示样例 · 只读</span>
                该 run 由 <code>seed_demo_failures</code> 预置，未执行任何 SQL；
                <Link to="/governance">在治理中心查看审计</Link>
              </p>
            )}
            <dl className="run-summary__meta">
              <div>
                <dt>期间</dt>
                <dd>{detail.run.period ?? "—"}</dd>
              </div>
              <div>
                <dt>规则版本</dt>
                <dd>{detail.run.rule_version ?? "—"}</dd>
              </div>
              <div>
                <dt>快照</dt>
                <dd>
                  <code>{detail.run.snapshot_id?.slice(0, 12) ?? "—"}</code>
                </dd>
              </div>
              <div>
                <dt>结论数</dt>
                <dd className="num">{detail.claims.length}</dd>
              </div>
            </dl>
            {!TERMINAL_STATUSES.has(detail.run.status) && (
              <p className="run-summary__polling">每 1 秒刷新阶段事件…</p>
            )}
          </section>

          <TerminalState detail={detail} />
          {detail.run.status === "NEEDS_CLARIFICATION" && (
            <ClarificationPanel run={detail.run} />
          )}
          <RunRelations
            run={detail.run}
            childRuns={history.runs.filter(
              (candidate) => candidate.parent_run_id === detail.run.id,
            )}
          />
          <RunTimeline run={detail.run} events={detail.events} />
          <KpiStrip
            kpis={detail.kpis}
            residualCents={detail.verification?.residual_cents ?? null}
          />
          <VerificationBadge
            verification={detail.verification}
            runStatus={detail.run.status}
          />
          {detail.bridge && <BridgeTable rows={detail.bridge} />}
          {detail.bridge && <CompositionPanel rows={detail.bridge} />}
          <DrilldownPanel drilldown={detail.drilldown} />
          <Suspense fallback={<p className="muted">报告组件加载中…</p>}>
            <ReportPanel runId={detail.run.id} reportUrl={detail.report_url} />
          </Suspense>
          {detail.claims.length > 0 && (
            <ClaimsPanel claims={detail.claims} onOpenEvidence={setEvidenceKey} />
          )}
          <EvidenceDrawer
            runId={detail.run.id}
            queryKey={evidenceKey}
            onClose={() => setEvidenceKey(null)}
          />
        </>
      )}
    </div>
  );
}
