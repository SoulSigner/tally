import type { RunEvent, RunSummary } from "../api/types";
import { STAGE_LABELS, STAGE_ORDER, formatDuration } from "../lib/format";

interface RunTimelineProps {
  run: RunSummary;
  events: RunEvent[];
}

export default function RunTimeline({ run, events }: RunTimelineProps) {
  const completed = new Map<string, number | null>();
  for (const event of events) {
    if (event.event_type === "stage_completed") {
      completed.set(event.stage, event.duration_ms);
    }
  }
  const currentIndex = run.current_stage ? STAGE_ORDER.indexOf(run.current_stage) : -1;

  return (
    <section className="card">
      <header className="card__header">
        <div>
          <h2>执行阶段</h2>
          <p className="card__hint">
            {run.status} · 已尝试 {run.attempt} 次 · 快照 {run.snapshot_id?.slice(0, 12) ?? "—"}
          </p>
        </div>
      </header>
      <ol className="timeline">
        {STAGE_ORDER.map((stage, index) => {
          const isDone = completed.has(stage);
          const isCurrent =
            !isDone && (run.current_stage === stage || currentIndex === index);
          const state = isDone ? "done" : isCurrent ? "current" : "pending";
          return (
            <li key={stage} className={`timeline__item timeline__item--${state}`}>
              <span className="timeline__dot" aria-hidden="true" />
              <span className="timeline__label">{STAGE_LABELS[stage] ?? stage}</span>
              <span className="timeline__meta num">
                {isDone ? formatDuration(completed.get(stage) ?? null) : isCurrent ? "进行中" : "等待"}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
