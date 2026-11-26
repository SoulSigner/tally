import { RefreshCw } from "lucide-react";
import { useNavigate } from "react-router-dom";

import type { RunSummary } from "../api/types";
import { formatTimestamp, statusLabel } from "../lib/format";

const FAILED_STATUSES = new Set(["BLOCKED", "FAILED", "VERIFICATION_FAILED"]);

function statusTone(status: string): string {
  if (status === "COMPLETED") {
    return "tag tag--green";
  }
  if (FAILED_STATUSES.has(status)) {
    return "tag tag--red";
  }
  return "tag tag--blue";
}

interface RunHistoryProps {
  runs: RunSummary[];
  currentRunId?: string;
  loading?: boolean;
  loadingMore?: boolean;
  hasMore?: boolean;
  error?: string | null;
  onRefresh?: () => void;
  onLoadMore?: () => void;
}

export default function RunHistory({
  runs,
  currentRunId,
  loading = false,
  loadingMore = false,
  hasMore = false,
  error = null,
  onRefresh,
  onLoadMore,
}: RunHistoryProps) {
  const navigate = useNavigate();

  return (
    <section className="card run-history" aria-labelledby="run-history-title">
      <header className="card__header card__header--row">
        <div>
          <h2 id="run-history-title">最近运行</h2>
          <p className="card__hint">
            点击打开历史 run；刷新页面重新登录后，深链仍可回到详情
          </p>
        </div>
        {onRefresh && (
          <button type="button" className="button button--ghost" onClick={onRefresh}>
            <RefreshCw size={14} aria-hidden="true" />
            刷新
          </button>
        )}
      </header>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {loading && runs.length === 0 ? (
        <p className="muted">加载中…</p>
      ) : runs.length === 0 ? (
        <p className="muted">还没有历史运行。</p>
      ) : (
        <ul className="run-history__list">
          {runs.map((run) => (
            <li key={run.id}>
              <button
                type="button"
                className="run-history__item"
                aria-current={run.id === currentRunId ? "true" : undefined}
                onClick={() => navigate(`/analysis/${run.id}`)}
              >
                <span className="run-history__tags">
                  <span className={statusTone(run.status)}>{statusLabel(run.status)}</span>
                  {run.is_demo && <span className="tag">演示样例</span>}
                </span>
                <span className="run-history__question">{run.question}</span>
                <span className="run-history__meta">
                  {run.period ?? "—"} · {formatTimestamp(run.created_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {hasMore && onLoadMore && (
        <div className="run-history__more">
          <button
            type="button"
            className="button button--ghost"
            onClick={onLoadMore}
            disabled={loadingMore}
          >
            {loadingMore ? "加载中…" : "加载更早"}
          </button>
        </div>
      )}
    </section>
  );
}
