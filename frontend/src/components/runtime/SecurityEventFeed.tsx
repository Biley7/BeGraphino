import { useMemo, useState } from 'react';
import { isObject, readBoolean, readNumber, readObject, readString, readStringArray } from '../../lib/guards';
import { formatClock, formatUsd } from '../../lib/format';
import { MAST_DESCRIPTIONS, runStatusTone, verdictTone, type Tone } from '../../lib/semantics';
import type { BusEvent } from '../../types/api';
import { EmptyState } from '../ui/Notice';
import { CodeChip, Glyph } from '../ui/StatusTag';

type Category = 'firewall' | 'mast' | 'approval' | 'recovery' | 'lifecycle' | 'step' | 'sandbox';

interface FeedItem {
  key: string;
  seq: number;
  source: 'run' | 'sandbox';
  timestamp: string;
  type: string;
  category: Category;
  tone: Tone;
  node: string | null;
  tool: string | null;
  codes: Array<{ code: string; tone: Tone; title?: string }>;
  text: string;
}

const CATEGORY_LABEL: Record<Category, string> = {
  firewall: 'FIREWALL',
  mast: 'MAST',
  approval: 'APPROVAL',
  recovery: 'RECOVERY',
  lifecycle: 'RUN',
  step: 'STEP',
  sandbox: 'SANDBOX',
};

const GOVERNANCE: ReadonlySet<Category> = new Set(['firewall', 'mast', 'approval', 'recovery']);

function toItem(e: BusEvent, source: 'run' | 'sandbox'): FeedItem {
  const d = e.data;
  const base = {
    key: `${source}-${e.seq}`,
    seq: e.seq,
    source,
    timestamp: e.timestamp,
    type: e.type,
    node: readString(d, 'node_id'),
    tool: readString(d, 'tool_name'),
    codes: [] as FeedItem['codes'],
  };
  switch (e.type) {
    case 'policy_blocked': {
      const verdict = readString(d, 'policy_verdict') ?? 'BLOCK';
      const patterns = readStringArray(d, 'signatures');
      const executed = readBoolean(d, 'handler_executed');
      const parts = [
        patterns?.length ? `matched patterns: ${patterns.join(', ')}` : null,
        executed !== null ? `handler_executed=${executed}` : null,
        readString(d, 'reason'),
      ].filter(Boolean);
      return { ...base, category: 'firewall', tone: verdictTone(verdict), codes: [{ code: verdict, tone: verdictTone(verdict) }], text: parts.join(' · ') };
    }
    case 'mast_detected': {
      const flags = readStringArray(d, 'flags') ?? [];
      const reasons = readObject(d, 'reasons');
      const text = reasons
        ? Object.values(reasons)
            .filter((v): v is string => typeof v === 'string')
            .join(' · ')
        : '';
      const phase = readString(d, 'phase');
      return {
        ...base,
        category: 'mast',
        tone: 'block',
        codes: flags.map((f) => ({ code: f, tone: 'block' as Tone, title: MAST_DESCRIPTIONS[f] })),
        text: `${phase ? `[${phase}] ` : ''}${text}`,
      };
    }
    case 'approval_required':
      return {
        ...base,
        category: 'approval',
        tone: 'warn',
        codes: [{ code: 'REQUIRE_APPROVAL', tone: 'warn' }],
        text: `${readString(d, 'reversibility') ?? 'irreversible'} write paused for operator decision`,
      };
    case 'approval_resolved': {
      const approved = readBoolean(d, 'approved');
      return {
        ...base,
        category: 'approval',
        tone: approved ? 'pass' : 'block',
        codes: [{ code: approved ? 'APPROVED' : 'DENIED_BY_HUMAN', tone: approved ? 'pass' : 'block' }],
        text: `approval ${readString(d, 'approval_id')?.slice(0, 12) ?? ''}… resolved`,
      };
    }
    case 'stall_reset': {
      const dropped = readStringArray(d, 'dropped_artifacts');
      return {
        ...base,
        category: 'recovery',
        tone: 'warn',
        codes: [{ code: 'STALL RESET', tone: 'warn' }],
        text: `stall_count=${readNumber(d, 'stall_count') ?? '—'} · replan_count=${readNumber(d, 'replan_count') ?? '—'}${dropped?.length ? ` · dropped ${dropped.join(', ')}` : ''}`,
      };
    }
    case 'step_executed': {
      const outcome = readString(d, 'outcome');
      const tone: Tone = outcome === 'pass' ? 'pass' : outcome === 'block' ? 'block' : outcome === 'approval_required' ? 'warn' : outcome === 'fail' ? 'block' : 'neutral';
      const cost = readNumber(d, 'cost_usd');
      const parts = [
        readString(d, 'operator'),
        outcome ? `outcome=${outcome}` : null,
        readNumber(d, 'attempt') !== null ? `attempt ${readNumber(d, 'attempt')}` : null,
        readString(d, 'next') ? `→ ${readString(d, 'next')}` : null,
        readNumber(d, 'tokens') !== null ? `${readNumber(d, 'tokens')} tok` : null,
        cost !== null ? formatUsd(cost) : null,
        readString(d, 'error'),
      ].filter(Boolean);
      return { ...base, category: 'step', tone, text: parts.join(' · ') };
    }
    case 'run_started':
      return { ...base, category: 'lifecycle', tone: 'info', text: `${readString(d, 'scenario_id') ?? ''} · ${readString(d, 'workflow_id') ?? ''}` };
    case 'run_completed': {
      const status = readString(d, 'status');
      return {
        ...base,
        category: 'lifecycle',
        tone: runStatusTone(status),
        codes: status ? [{ code: status, tone: runStatusTone(status) }] : [],
        text: [readString(d, 'stop_reason'), readNumber(d, 'evidence_count') !== null ? `${readNumber(d, 'evidence_count')} evidence entries` : null].filter(Boolean).join(' · '),
      };
    }
    case 'run_error':
      return { ...base, category: 'lifecycle', tone: 'block', codes: [{ code: 'RUN ERROR', tone: 'block' }], text: readString(d, 'error') ?? '' };
    case 'chaos_updated': {
      const chaos = readObject(d, 'chaos');
      const on = chaos ? Object.entries(chaos).filter(([, v]) => v === true).map(([k]) => k) : [];
      const healthy = readBoolean(d, 'healthy');
      return {
        ...base,
        category: 'sandbox',
        tone: healthy === false ? 'block' : 'neutral',
        text: `chaos ${on.length ? on.join(' + ') : 'cleared'}${readBoolean(d, 'reset_handlers') ? ' · handlers reset' : ''}${healthy !== null ? ` · ${healthy ? '200 OK' : '500 FAIL'}` : ''}`,
      };
    }
    case 'workflow_deployed':
      return { ...base, category: 'sandbox', tone: 'info', text: `deployed ${readString(d, 'workflow_id') ?? ''}` };
    case 'sandbox_patch_promoted':
      return {
        ...base,
        category: 'sandbox',
        tone: readBoolean(d, 'applied') ? 'pass' : 'neutral',
        text: `verified patch promoted to ${readString(d, 'handler') ?? 'handler'} · sha256 ${readString(d, 'sha256')?.slice(0, 12) ?? '—'}`,
      };
    default:
      return { ...base, category: 'lifecycle', tone: 'neutral', text: isObject(d) ? JSON.stringify(d).slice(0, 160) : '' };
  }
}

interface FeedProps {
  runEvents: BusEvent[];
  sandboxEvents: BusEvent[];
}

/** Chronological SSE feed: firewall verdicts, MAST detections, approvals, recovery and lifecycle. */
export function SecurityEventFeed({ runEvents, sandboxEvents }: FeedProps) {
  const [filter, setFilter] = useState<'governance' | 'all'>('governance');
  const items = useMemo(() => {
    const all = [...runEvents.map((e) => toItem(e, 'run')), ...sandboxEvents.map((e) => toItem(e, 'sandbox'))];
    // `seq` is per session, so the merged feed orders by backend timestamp (UTC ISO-8601),
    // then by seq within the same session.
    all.sort((a, b) => {
      const ta = Date.parse(a.timestamp);
      const tb = Date.parse(b.timestamp);
      if (ta !== tb && Number.isFinite(ta) && Number.isFinite(tb)) return ta - tb;
      return a.source === b.source ? a.seq - b.seq : a.source.localeCompare(b.source);
    });
    return all;
  }, [runEvents, sandboxEvents]);
  const shown = filter === 'all' ? items : items.filter((i) => GOVERNANCE.has(i.category) || i.type === 'run_completed' || i.type === 'run_error');
  const counts = {
    firewall: items.filter((i) => i.category === 'firewall').length,
    mast: items.filter((i) => i.category === 'mast').length,
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-1.5">
        <div className="flex gap-3 font-mono text-2xs">
          <span className={counts.firewall ? 'text-block' : 'text-muted'}>{counts.firewall} firewall</span>
          <span className={counts.mast ? 'text-block' : 'text-muted'}>{counts.mast} MAST</span>
          <span className="text-muted">{items.length} total</span>
        </div>
        <div role="radiogroup" aria-label="Feed filter" className="flex border border-line-strong">
          {(['governance', 'all'] as const).map((f) => (
            <button
              key={f}
              type="button"
              role="radio"
              aria-checked={filter === f}
              onClick={() => setFilter(f)}
              className={`h-6 px-2 text-2xs ${filter === f ? 'bg-ink text-white' : 'text-ink-2 hover:bg-subtle'}`}
            >
              {f === 'governance' ? 'Governance' : 'All events'}
            </button>
          ))}
        </div>
      </div>
      {shown.length === 0 ? (
        <EmptyState title={items.length ? 'No governance events yet.' : 'No events received.'}>
          {items.length ? 'Switch to All events to see step and lifecycle events.' : 'Events stream in from /api/events once a run starts.'}
        </EmptyState>
      ) : (
        <ol className="scroll-thin max-h-[420px] min-h-0 flex-1 overflow-y-auto" aria-live="polite" aria-relevant="additions">
          {shown.map((i) => (
            <li
              key={i.key}
              className={`grid grid-cols-[86px_74px_minmax(0,1fr)] gap-x-2 border-b border-line px-3 py-1.5 text-2xs ${
                i.category === 'firewall' ? 'bg-block-bg/50' : ''
              }`}
            >
              <span className="num pt-px text-faint" title={i.timestamp}>
                {formatClock(i.timestamp)}
              </span>
              <span className={`inline-flex items-start gap-1.5 pt-px font-mono font-semibold tracking-wide ${i.category === 'firewall' ? 'text-block' : i.category === 'mast' ? 'text-block' : 'text-muted'}`}>
                <span className="pt-[3px]">
                  <Glyph tone={i.tone} />
                </span>
                {CATEGORY_LABEL[i.category]}
              </span>
              <span className="min-w-0">
                <span className="flex flex-wrap items-baseline gap-x-2">
                  {i.codes.map((c) => (
                    <CodeChip key={c.code} code={c.code} tone={c.tone} title={c.title} />
                  ))}
                  <span className="font-mono text-ink-2">{i.type}</span>
                  {i.node ? <span className="font-mono text-ink">@{i.node}</span> : null}
                  {i.tool ? <span className="font-mono text-ink">{i.tool}</span> : null}
                </span>
                {i.text ? <span className="mt-0.5 block break-words text-muted">{i.text}</span> : null}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
