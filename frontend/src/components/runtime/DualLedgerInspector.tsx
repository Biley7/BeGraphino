import { useState } from 'react';
import type { ProgressLedger, TaskLedger } from '../../types/api';

function ExpandableText({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  if (text.length <= 160) return <span>{text}</span>;
  return (
    <span>
      {open ? text : `${text.slice(0, 160)}…`}{' '}
      <button type="button" onClick={() => setOpen((o) => !o)} className="text-2xs text-info underline-offset-2 hover:underline">
        {open ? 'less' : 'more'}
      </button>
    </span>
  );
}

function ListField({ label, items, ordered = false, mono = false }: { label: string; items: string[] | undefined; ordered?: boolean; mono?: boolean }) {
  const List = ordered ? 'ol' : 'ul';
  return (
    <div className="py-2">
      <div className="flex items-baseline justify-between">
        <span className="font-mono text-2xs text-muted">{label}</span>
        <span className="num text-2xs text-faint">{items === undefined ? 'not reported' : items.length}</span>
      </div>
      {items && items.length ? (
        <List className={`mt-1 space-y-0.5 text-xs text-ink ${mono ? 'font-mono text-2xs' : ''}`}>
          {items.map((item, i) => (
            <li key={`${i}-${item.slice(0, 24)}`} className="flex gap-2">
              <span className="num w-4 shrink-0 text-right text-2xs text-faint">{ordered ? `${i + 1}.` : '·'}</span>
              <span className="min-w-0 break-words">
                <ExpandableText text={item} />
              </span>
            </li>
          ))}
        </List>
      ) : items ? (
        <p className="mt-0.5 text-2xs text-faint">empty</p>
      ) : null}
    </div>
  );
}

function ScalarField({ label, value, tone }: { label: string; value: string; tone?: 'pass' | 'block' | 'warn' | 'faint' }) {
  const color = { pass: 'text-pass', block: 'text-block', warn: 'text-warn', faint: 'text-faint' }[tone ?? 'faint'];
  return (
    <div className="flex items-baseline justify-between gap-3 py-1">
      <span className="font-mono text-2xs text-muted">{label}</span>
      <span className={`num text-xs ${tone ? color : 'text-ink'}`}>{value}</span>
    </div>
  );
}

const num = (v: number | undefined) => (v === undefined ? '—' : String(v));

/** Magentic-One dual ledger: planning state (TaskLedger) beside execution progress (ProgressLedger). */
export function DualLedgerInspector({ task, progress, stallThreshold }: { task: TaskLedger; progress: ProgressLedger; stallThreshold: number | null }) {
  const stalls = progress.stall_count;
  const stallTone = stalls === undefined ? 'faint' : stalls === 0 ? undefined : stallThreshold !== null && stalls >= stallThreshold ? 'block' : 'warn';
  return (
    <div className="grid grid-cols-1 divide-y divide-line md:grid-cols-2 md:divide-x md:divide-y-0">
      <div className="px-3 py-1.5">
        <div className="flex items-baseline justify-between border-b border-line pb-1.5">
          <h3 className="text-xs font-semibold text-ink">TaskLedger</h3>
          <span className="text-2xs text-muted">what the run believes · plan</span>
        </div>
        <div className="divide-y divide-line">
          <ScalarField label="replan_count" value={num(task.replan_count)} tone={task.replan_count ? 'warn' : undefined} />
          <ListField label="plan_steps" items={task.plan_steps} ordered />
          <ListField label="verified_facts" items={task.verified_facts} />
          <ListField label="unknowns_to_check" items={task.unknowns_to_check} />
        </div>
      </div>
      <div className="px-3 py-1.5">
        <div className="flex items-baseline justify-between border-b border-line pb-1.5">
          <h3 className="text-xs font-semibold text-ink">ProgressLedger</h3>
          <span className="text-2xs text-muted">what the run has done · execution</span>
        </div>
        <div className="divide-y divide-line">
          <ScalarField label="current_node_id" value={progress.current_node_id ?? '—'} />
          <ScalarField label="step_count" value={num(progress.step_count)} />
          <ScalarField
            label="stall_count"
            value={`${num(stalls)}${stallThreshold !== null ? ` / reset at ${stallThreshold}` : ''}`}
            tone={stallTone as 'warn' | 'block' | 'faint' | undefined}
          />
          <ScalarField
            label="verifier_passed"
            value={progress.verifier_passed === undefined ? '—' : String(progress.verifier_passed)}
            tone={progress.verifier_passed === undefined ? 'faint' : progress.verifier_passed ? 'pass' : undefined}
          />
          <ListField label="active_grounding_hints" items={progress.active_grounding_hints} mono />
          <div className="py-2">
            <span className="font-mono text-2xs text-muted">last_error</span>
            {progress.last_error ? (
              <p className="mt-1 border-l-2 border-block pl-2 font-mono text-2xs break-words text-block">
                <ExpandableText text={progress.last_error} />
              </p>
            ) : (
              <p className="mt-0.5 text-2xs text-faint">{progress.last_error === null ? 'null' : 'not reported'}</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
