import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { EvidencePayload } from "../api/types";
import { useFocusTrap } from "../hooks/useFocusTrap";
import StateView from "./StateView";

interface EvidenceDrawerProps {
  runId: string;
  queryKey: string | null;
  onClose: () => void;
}

export default function EvidenceDrawer({ runId, queryKey, onClose }: EvidenceDrawerProps) {
  const [evidence, setEvidence] = useState<EvidencePayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const drawerRef = useRef<HTMLElement | null>(null);
  useFocusTrap(drawerRef, Boolean(queryKey));

  useEffect(() => {
    // A different query (or run) must never render the previous SQL while the
    // new request is in flight.
    setEvidence(null);
    setError(null);
    if (!queryKey) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    api
      .getEvidence(runId, queryKey)
      .then((payload) => {
        if (!cancelled) {
          setEvidence(payload);
        }
      })
      .catch((requestError: unknown) => {
        if (!cancelled) {
          setError(requestError instanceof Error ? requestError.message : "证据加载失败");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [runId, queryKey]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  if (!queryKey) {
    return null;
  }

  // The effect clears stale state, but a render can still happen before it
  // runs; never show another query's SQL even for one frame.
  const current = evidence?.query_key === queryKey ? evidence : null;

  return (
    <aside
      ref={drawerRef}
      tabIndex={-1}
      className="drawer"
      role="dialog"
      aria-modal="true"
      aria-label={`查询证据 ${queryKey}`}
    >
      <header className="drawer__header">
        <div>
          <h2>查询证据</h2>
          <code>{queryKey}</code>
        </div>
        <button type="button" className="button button--ghost" onClick={onClose} aria-label="关闭证据">
          <X size={18} aria-hidden="true" />
        </button>
      </header>
      <div className="drawer__body">
        {loading && <StateView kind="loading" title="正在读取证据" />}
        {error && <StateView kind="error" title="证据加载失败" message={error} />}
        {current && (
          <>
            <dl className="evidence-meta">
              <div>
                <dt>用途</dt>
                <dd>{current.purpose}</dd>
              </div>
              <div>
                <dt>返回行数</dt>
                <dd className="num">{current.row_count ?? "—"}</dd>
              </div>
              <div>
                <dt>耗时</dt>
                <dd className="num">{current.latency_ms ?? "—"} ms</dd>
              </div>
              <div>
                <dt>快照</dt>
                <dd>
                  <code>{current.snapshot_id}</code>
                </dd>
              </div>
              <div>
                <dt>SQL hash</dt>
                <dd>
                  <code>{current.sql_hash}</code>
                </dd>
              </div>
              <div>
                <dt>结果 hash</dt>
                <dd>
                  <code>{current.result_hash}</code>
                </dd>
              </div>
            </dl>
            <h3>参数化 SQL</h3>
            <pre className="code-block">{current.sql}</pre>
            <h3>参数</h3>
            <pre className="code-block">{JSON.stringify(current.params, null, 2)}</pre>
            <h3>结果摘要</h3>
            <pre className="code-block">{JSON.stringify(current.result, null, 2)}</pre>
          </>
        )}
      </div>
    </aside>
  );
}
