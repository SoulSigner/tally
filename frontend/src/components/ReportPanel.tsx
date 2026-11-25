import { Copy, Download, FileText, Printer } from "lucide-react";
import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { api } from "../api/client";
import type { ReportPayload } from "../api/types";
import StateView from "./StateView";

interface ReportPanelProps {
  runId: string;
  reportUrl: string | null;
}

export default function ReportPanel({ runId, reportUrl }: ReportPanelProps) {
  const [report, setReport] = useState<ReportPayload | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const loadReport = async (): Promise<void> => {
    setLoading(true);
    setError(null);
    try {
      const payload = await api.getReport(runId);
      setReport(payload);
      setOpen(true);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "报告加载失败");
    } finally {
      setLoading(false);
    }
  };

  const copyMarkdown = async (): Promise<void> => {
    if (!report) {
      return;
    }
    try {
      await navigator.clipboard.writeText(report.markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setError("浏览器不允许写入剪贴板");
    }
  };

  const downloadMarkdown = (): void => {
    if (!report) {
      return;
    }
    const blob = new Blob([report.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${report.run_id}-report.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="card">
      <header className="card__header card__header--row">
        <div>
          <h2>对账报告</h2>
          <p className="card__hint">
            {reportUrl
              ? "报告中的每个数字都来自已验证 claim，并记录 query 与 evidence hash"
              : "任务完成并通过独立验证后可查看报告"}
          </p>
        </div>
        <div className="button-row">
          <button
            type="button"
            className="button button--primary"
            onClick={report ? () => setOpen((value) => !value) : loadReport}
            disabled={!reportUrl || loading}
          >
            <FileText size={16} aria-hidden="true" />
            {loading ? "加载中…" : open ? "收起报告" : "查看报告"}
          </button>
          {report && (
            <>
              <button type="button" className="button button--ghost" onClick={copyMarkdown}>
                <Copy size={16} aria-hidden="true" />
                {copied ? "已复制" : "复制"}
              </button>
              <button type="button" className="button button--ghost" onClick={downloadMarkdown}>
                <Download size={16} aria-hidden="true" />
                下载
              </button>
              <button
                type="button"
                className="button button--ghost"
                onClick={() => window.print()}
              >
                <Printer size={16} aria-hidden="true" />
                打印 / 导出 PDF
              </button>
            </>
          )}
        </div>
      </header>
      {error && <StateView kind="error" title="报告加载失败" message={error} />}
      {report && open && (
        <article className="report markdown">
          <Markdown remarkPlugins={[remarkGfm]}>{report.markdown}</Markdown>
        </article>
      )}
    </section>
  );
}
