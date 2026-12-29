import { API_BASE_URL, describeError } from '../../lib/api';
import { formatClock } from '../../lib/format';
import { httpLabel, httpTone, type Tone } from '../../lib/semantics';
import { useHealth } from '../../state/contexts';
import { Glyph } from '../ui/StatusTag';

function Segment({ label, value, tone, title }: { label: string; value: string; tone: Tone; title?: string }) {
  const color = { neutral: 'text-ink-2', pass: 'text-pass', warn: 'text-warn', block: 'text-block', info: 'text-info' }[tone];
  return (
    <div className="flex items-center gap-2 px-3 first:pl-0" title={title}>
      <span className="label-caps">{label}</span>
      <span className={`inline-flex items-center gap-1.5 font-mono text-xs font-medium whitespace-nowrap ${color}`}>
        <Glyph tone={tone} pulse={tone === 'neutral' && value === 'CONNECTING'} />
        {value}
      </span>
    </div>
  );
}

function ModelSegment({ label, cascade, rpm, className }: { label: string; cascade: string[] | undefined; rpm: number | undefined; className: string }) {
  if (!cascade || cascade.length === 0) return null;
  const [primary, ...rest] = cascade;
  const title = `${label} cascade (${rpm ?? '—'} RPM): ${cascade.join(' → ')}`;
  return (
    <div className={`items-center gap-2 px-3 ${className}`} title={title}>
      <span className="label-caps">{label}</span>
      <span className="font-mono text-xs text-ink">{primary}</span>
      {rest.length ? <span className="font-mono text-2xs text-faint">+{rest.length}</span> : null}
    </div>
  );
}

/** Live backend status from `GET /api/health` (polled). Nothing is shown as healthy before a 200. */
export function BackendHealth() {
  const { status, health, sandbox, error, lastSuccessAt } = useHealth();

  const apiTone: Tone = status === 'ok' ? 'pass' : status === 'degraded' ? 'warn' : status === 'offline' ? 'block' : 'neutral';
  const apiValue = status === 'ok' ? '200 OK' : status === 'degraded' ? 'DEGRADED' : status === 'offline' ? 'OFFLINE' : 'CONNECTING';
  const apiTitle =
    status === 'offline'
      ? `${describeError(error)}${lastSuccessAt ? ` · last healthy ${formatClock(new Date(lastSuccessAt).toISOString())}` : ''}`
      : status === 'degraded'
        ? `Backend reports status "${health?.status}" (storage ok=${String(health?.storage.ok)})`
        : `${API_BASE_URL}/api/health`;

  const live = status === 'ok' || status === 'degraded';
  return (
    <div className="flex items-center divide-x divide-line" role="status" aria-live="polite" aria-label="Backend health">
      <Segment label="API" value={apiValue} tone={apiTone} title={apiTitle} />
      {live && sandbox ? (
        <Segment
          label="Sandbox"
          value={httpLabel(sandbox.http_status)}
          tone={httpTone(sandbox.http_status)}
          title={sandbox.failing_scenarios.length ? `Failing probes: ${sandbox.failing_scenarios.join(', ')}` : 'All contract probes pass'}
        />
      ) : null}
      {live ? (
        <>
          <ModelSegment label="Titan" cascade={health?.models.titan} rpm={health?.rpm.titan} className="hidden xl:flex" />
          <ModelSegment label="Mimas" cascade={health?.models.mimas} rpm={health?.rpm.mimas} className="hidden 2xl:flex" />
        </>
      ) : null}
    </div>
  );
}
