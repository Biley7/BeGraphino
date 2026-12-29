import { isObject, readBoolean, readString } from '../../lib/guards';
import { formatClock } from '../../lib/format';
import { httpLabel, httpTone } from '../../lib/semantics';
import type { SandboxHealth } from '../../types/api';
import { EmptyState } from '../ui/Notice';
import { StatusTag } from '../ui/StatusTag';

/** Live Payment/Order sandbox: overall HTTP status and per-handler contract probes. */
export function TargetService({ sandbox, at, offline }: { sandbox: SandboxHealth | null; at: number | null; offline: boolean }) {
  if (!sandbox) {
    return <EmptyState title={offline ? 'Sandbox status unavailable: backend offline.' : 'Waiting for the first sandbox health report…'} />;
  }
  const rows = Object.entries(sandbox.details).filter(([, v]) => isObject(v));
  return (
    <div>
      <div className="flex items-center justify-between gap-3 px-3 py-2.5">
        <div className="flex items-baseline gap-3">
          <span className={`num text-xl leading-6 font-semibold ${httpTone(sandbox.http_status) === 'pass' ? 'text-pass' : 'text-block'}`}>
            {httpLabel(sandbox.http_status)}
          </span>
          <span className="text-xs text-muted">
            {sandbox.failing_scenarios.length ? `${sandbox.failing_scenarios.length} failing probe${sandbox.failing_scenarios.length > 1 ? 's' : ''}` : 'all probes pass'}
          </span>
        </div>
        <span className={`font-mono text-2xs ${offline ? 'text-warn' : 'text-faint'}`}>
          {offline ? 'stale · ' : ''}
          {at ? formatClock(new Date(at).toISOString()) : ''}
        </span>
      </div>
      <div className="overflow-x-auto border-t border-line">
      <table className="data-table">
        <thead>
          <tr>
            <th>Scenario probe</th>
            <th>Handler</th>
            <th>State</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([id, value]) => {
            const detail = isObject(value) ? value : null;
            const healthy = readBoolean(detail, 'healthy');
            return (
              <tr key={id}>
                <td className="font-mono">
                  {id}
                  <span className="block text-2xs font-sans text-muted">{readString(detail, 'detail') ?? ''}</span>
                </td>
                <td className="font-mono text-2xs text-ink-2">{readString(detail, 'handler') ?? '—'}</td>
                <td>
                  {healthy === null ? (
                    <span className="text-2xs text-faint">—</span>
                  ) : (
                    <StatusTag label={healthy ? 'Healthy' : 'Failing'} tone={healthy ? 'pass' : 'block'} plain />
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
    </div>
  );
}
