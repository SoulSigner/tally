import { Send } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api/client";
import type { RunSummary } from "../api/types";

interface ClarificationPanelProps {
  run: RunSummary;
}

/**
 * `NEEDS_CLARIFICATION` runs grow a child run: the answer is passed as the
 * `clarification` field and `parent_run_id` keeps the audit trail linked.
 */
export default function ClarificationPanel({ run }: ClarificationPanelProps) {
  const navigate = useNavigate();
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: React.FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (!answer.trim()) {
      setError("请输入补充说明");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const clarification = answer.trim();
      const created = await api.createRun({
        question: `${run.question}\n补充说明：${clarification}`,
        period: run.period ?? "2026-10",
        parent_run_id: run.id,
        clarification,
      });
      navigate(`/analysis/${created.run_id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "创建子任务失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="card clarification" aria-labelledby="clarification-title">
      <header className="card__header">
        <div>
          <h2 id="clarification-title">需要补充信息</h2>
          <p className="card__hint">
            该 run 停在规划阶段：提交补充说明后会创建子 run 并从头执行，父子关系写入审计。
          </p>
        </div>
      </header>
      <p className="clarification__question">
        {run.error_message ?? "问题信息不足，请补充对账期间与口径。"}
      </p>
      <form className="form" onSubmit={submit} noValidate>
        <label className="field">
          <span>补充说明</span>
          <textarea
            name="clarification"
            rows={3}
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            placeholder="例如：期间 2026-10；按财务确认收入口径，差异按 5 类拆分。"
          />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="button-row">
          <button type="submit" className="button button--primary" disabled={submitting}>
            <Send size={16} aria-hidden="true" />
            {submitting ? "创建中…" : "提交补充信息"}
          </button>
        </div>
      </form>
    </section>
  );
}
