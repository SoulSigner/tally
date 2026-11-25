import { Link } from "react-router-dom";

import type { RunSummary } from "../api/types";

interface RunRelationsProps {
  run: RunSummary;
  childRuns: RunSummary[];
}

export default function RunRelations({ run, childRuns }: RunRelationsProps) {
  if (!run.parent_run_id && childRuns.length === 0) {
    return null;
  }

  return (
    <div className="run-relations">
      {run.parent_run_id && (
        <p>
          <Link to={`/analysis/${run.parent_run_id}`}>← 父 run {run.parent_run_id}</Link>
        </p>
      )}
      {childRuns.length > 0 && (
        <p>
          衍生 run：
          {childRuns.map((child, index) => (
            <span key={child.id}>
              {index > 0 && "、"}
              <Link to={`/analysis/${child.id}`}>{child.id}</Link>
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
