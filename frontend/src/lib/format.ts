export function formatCents(cents: number): string {
  const sign = cents < 0 ? "-" : "";
  const absolute = Math.abs(cents);
  const yuan = Math.floor(absolute / 100).toLocaleString("zh-CN");
  return `${sign}¥${yuan}.${String(absolute % 100).padStart(2, "0")}`;
}

export function formatPercent(basisPoints: number | null): string {
  if (basisPoints === null) {
    return "—";
  }
  return `${(basisPoints / 100).toFixed(1)}%`;
}

export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null) {
    return "—";
  }
  if (milliseconds < 1000) {
    return `${milliseconds} ms`;
  }
  return `${(milliseconds / 1000).toFixed(2)} s`;
}

export function formatTimestamp(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return "—";
  }
  return parsed.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const STAGE_LABELS: Record<string, string> = {
  plan: "规划",
  ground: "指标解析",
  query_plan: "查询规格",
  compile: "SQL 编译",
  govern: "策略门",
  execute: "只读执行",
  analyze: "差异分析",
  verify: "独立验证",
  report: "报告生成",
};

export const STATUS_LABELS: Record<string, string> = {
  QUEUED: "排队中",
  RUNNING: "执行中",
  PLANNING: "规划中",
  GROUNDING: "解析中",
  QUERY_PLANNING: "生成查询规格",
  COMPILING: "编译中",
  GOVERNING: "策略检查",
  EXECUTING: "查询执行中",
  ANALYZING: "差异分析中",
  VERIFYING: "独立验证中",
  REPORTING: "生成报告中",
  COMPLETED: "已完成",
  NEEDS_CLARIFICATION: "需要澄清",
  BLOCKED: "已阻断",
  FAILED: "失败",
  VERIFICATION_FAILED: "验证失败",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

export const STAGE_ORDER = [
  "plan",
  "ground",
  "query_plan",
  "compile",
  "govern",
  "execute",
  "analyze",
  "verify",
  "report",
];
