import type { BridgeRow } from "../api/types";
import { formatCents } from "../lib/format";

interface CompositionPanelProps {
  rows: BridgeRow[];
}

export default function CompositionPanel({ rows }: CompositionPanelProps) {
  const ranked = [...rows]
    .filter((row) => row.amount_cents !== 0)
    .sort((left, right) => Math.abs(right.amount_cents) - Math.abs(left.amount_cents))
    .slice(0, 3);

  return (
    <section className="card">
      <header className="card__header">
        <div>
          <h2>主要差异构成</h2>
          <p className="card__hint">按金额绝对值排序；负数表示减少财务确认收入</p>
        </div>
      </header>
      <ol className="composition">
        {ranked.map((row, index) => (
          <li key={row.bucket} className="composition__item">
            <span className="composition__rank">{index + 1}</span>
            <div>
              <strong>{row.label}</strong>
              <span className="muted">责任方：{row.owner}</span>
            </div>
            <span className="composition__amount num">{formatCents(row.amount_cents)}</span>
            <span className="composition__share num">{row.share_text}</span>
          </li>
        ))}
      </ol>
      {ranked.length === 0 && <p className="muted">本期没有非零差异。</p>}
    </section>
  );
}
