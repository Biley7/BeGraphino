import type { ReactNode } from 'react';
import type { Tone } from '../../lib/semantics';
import { Glyph } from './StatusTag';

const RULE: Record<Tone, string> = {
  neutral: 'border-l-line-strong bg-subtle/60',
  pass: 'border-l-pass bg-pass-bg',
  warn: 'border-l-warn bg-warn-bg',
  block: 'border-l-block bg-block-bg',
  info: 'border-l-info bg-info-bg',
};

interface NoticeProps {
  tone?: Tone;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
  role?: 'status' | 'alert';
}

/** Inline system message with a semantic left rule. */
export function Notice({ tone = 'neutral', title, children, action, className = '', role = 'status' }: NoticeProps) {
  return (
    <div role={role} className={`flex items-start gap-2.5 border-l-2 px-3 py-2 ${RULE[tone]} ${className}`}>
      <span className="pt-[5px]">
        <Glyph tone={tone} />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-ink">{title}</p>
        {children ? <div className="mt-0.5 text-xs break-words text-ink-2">{children}</div> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

/** Quiet empty state used inside regions (no illustration, no filler data). */
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-1.5 px-4 py-6">
      <p className="text-sm font-medium text-ink-2">{title}</p>
      {children ? <div className="max-w-prose text-xs text-muted">{children}</div> : null}
      {action ? <div className="pt-1">{action}</div> : null}
    </div>
  );
}
