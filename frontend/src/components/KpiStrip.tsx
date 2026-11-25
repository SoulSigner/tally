import type { Kpis } from "../api/types";
import { formatCents } from "../lib/format";

interface KpiStripProps {
  kpis: Kpis | null;
  residualCents: number | null;
}

export default function KpiStrip({ kpis, residualCents }: KpiStripProps) {
  const cards = [
    {
      label: "订单系统成交额",
      value: kpis ? formatCents(kpis.gross_bookings_cents) : "—",
      tone: "neutral" as const,
    },
    {
      label: "财务确认收入",
      value: kpis ? formatCents(kpis.recognized_revenue_cents) : "—",
      tone: "neutral" as const,
    },
    {
      label: "总差额",
      value: kpis ? formatCents(kpis.difference_cents) : "—",
      tone: kpis && kpis.difference_cents < 0 ? ("negative" as const) : ("neutral" as const),
    },
    {
      label: "未解释残差",
      value: residualCents === null ? "—" : formatCents(residualCents),
      tone: residualCents === 0 ? ("positive" as const) : ("negative" as const),
    },
  ];

  return (
    <section className="kpi-strip" aria-label="控制总额">
      {cards.map((card) => (
        <article key={card.label} className={`kpi kpi--${card.tone}`}>
          <span className="kpi__label">{card.label}</span>
          <strong className="kpi__value num">{card.value}</strong>
        </article>
      ))}
    </section>
  );
}
