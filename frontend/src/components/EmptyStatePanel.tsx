import type { ReactNode } from 'react';
import type { SemanticTone } from '../types/ui';
import { StatusBadge } from './StatusBadge';

interface EmptyStatePanelProps {
  code: string;
  title: string;
  subtitle?: string;
  statusLabel?: string;
  statusTone?: SemanticTone;
  contractRef?: string;
  children?: ReactNode;
  className?: string;
}

/**
 * Sharp 1px-bordered Swiss engineering container for empty/pending Control Tower views.
 */
export function EmptyStatePanel({
  code,
  title,
  subtitle,
  statusLabel = 'PENDING BACKEND',
  statusTone = 'neutral',
  contractRef,
  children,
  className = '',
}: EmptyStatePanelProps) {
  return (
    <section
      className={`flex flex-col border border-slate-300 bg-white ${className}`}
      aria-label={title}
    >
      <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/80 px-4 py-2.5">
        <div className="flex min-w-0 items-baseline gap-2.5">
          <span className="font-mono text-[11px] font-semibold tracking-widest text-slate-500">
            {code}
          </span>
          <h2 className="truncate text-xs font-semibold tracking-wider text-slate-900 uppercase">
            {title}
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {contractRef ? (
            <span className="hidden font-mono text-[10px] text-slate-500 sm:inline">
              {contractRef}
            </span>
          ) : null}
          <StatusBadge label={statusLabel} tone={statusTone} />
        </div>
      </header>

      {subtitle ? (
        <p className="border-b border-slate-200 px-4 py-2 text-xs text-slate-600">{subtitle}</p>
      ) : null}

      <div className="flex flex-1 flex-col p-4">{children}</div>
    </section>
  );
}
