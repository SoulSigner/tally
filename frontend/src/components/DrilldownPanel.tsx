import type { DrilldownPayload } from "../api/types";
import { formatCents, formatPercent } from "../lib/format";

interface DrilldownPanelProps {
  drilldown: DrilldownPayload | null;
}

const DIMENSION_LABELS: Record<string, string> = {
  channel: "渠道构成",
};

export default function DrilldownPanel({ drilldown }: DrilldownPanelProps) {
  if (!drilldown) {
    return null;
  }
  if (drilldown.rows.length === 0) {
    return (
      <section className="card">
        <header className="card__header">
          <div>
            <h2>渠道构成</h2>
            <p className="card__hint">来自 drilldown 证据，可追溯到 query 与结果 hash</p>
          </div>
        </header>
        <p className="muted">本期没有渠道数据。</p>
      </section>
    );
  }
  const title = DIMENSION_LABELS[drilldown.dimension] ?? `${drilldown.dimension} 构成`;
  const total = drilldown.rows.reduce((sum, row) => sum + row.gross_bookings_cents, 0);

  return (
    <section className="card">
      <header className="card__header">
        <div>
          <h2>{title}</h2>
          <p className="card__hint">
            订单成交额按渠道拆分，合计 {formatCents(total)}；占比来自同一份 drilldown 证据
          </p>
        </div>
      </header>
      <ol className="drilldown">
        {drilldown.rows.map((row) => {
          const percent = row.share_basis_points / 100;
          return (
            <li key={row.key} className="drilldown__item">
              <div className="drilldown__label">
                <strong>{row.label}</strong>
                <span className="muted">{row.order_count.toLocaleString("zh-CN")} 单</span>
              </div>
              <div
                className="drilldown__bar"
                role="progressbar"
                aria-label={`${row.label} 订单成交额占比`}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(percent)}
                aria-valuetext={formatPercent(row.share_basis_points)}
              >
                <span style={{ width: `${Math.min(100, percent)}%` }} />
              </div>
              <span className="drilldown__amount num">{formatCents(row.gross_bookings_cents)}</span>
              <span className="drilldown__share num">{formatPercent(row.share_basis_points)}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
