import type { BridgeRow } from "../api/types";
import { formatCents } from "../lib/format";

interface BridgeTableProps {
  rows: BridgeRow[];
}

export default function BridgeTable({ rows }: BridgeTableProps) {
  const maxAmount = Math.max(1, ...rows.map((row) => Math.abs(row.amount_cents)));

  return (
    <div className="card">
      <header className="card__header">
        <div>
          <h2>差异桥</h2>
          <p className="card__hint">顺序桥：每一步只处理剩余差异，五类 bucket 互斥且可加和</p>
        </div>
      </header>
      <table className="table bridge-table">
        <caption className="visually-hidden">五类差异桥金额与责任方</caption>
        <thead>
          <tr>
            <th scope="col">差异类型</th>
            <th scope="col" className="num">
              金额
            </th>
            <th scope="col" className="num">
              记录数
            </th>
            <th scope="col" className="num">
              占差额
            </th>
            <th scope="col">责任方</th>
            <th scope="col" aria-label="金额占比条" />
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.bucket}>
              <th scope="row">
                <span className="bucket-label">{row.label}</span>
                <code className="bucket-key">{row.bucket}</code>
              </th>
              <td className={`num ${row.amount_cents < 0 ? "negative" : ""}`}>
                {formatCents(row.amount_cents)}
              </td>
              <td className="num">{row.count.toLocaleString("zh-CN")}</td>
              <td className="num">{row.share_text}</td>
              <td>{row.owner}</td>
              <td aria-hidden="true" className="bar-cell">
                <span
                  className="bar"
                  style={{ width: `${Math.round((Math.abs(row.amount_cents) / maxAmount) * 100)}%` }}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
