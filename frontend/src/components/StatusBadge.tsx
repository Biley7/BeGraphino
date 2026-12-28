import type { SemanticTone } from '../types/ui';

interface StatusBadgeProps {
  label: string;
  tone?: SemanticTone;
}

const TONE_CLASSES: Record<SemanticTone, string> = {
  neutral: 'border-slate-300 bg-slate-100 text-slate-700',
  pass: 'border-emerald-700/40 bg-emerald-50 text-emerald-800',
  warn: 'border-amber-700/40 bg-amber-50 text-amber-800',
  block: 'border-rose-700/40 bg-rose-50 text-rose-800',
};

const DOT_CLASSES: Record<SemanticTone, string> = {
  neutral: 'bg-slate-400',
  pass: 'bg-emerald-600',
  warn: 'bg-amber-600',
  block: 'bg-rose-600',
};

export function StatusBadge({ label, tone = 'neutral' }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 border px-2 py-0.5 font-mono text-[11px] font-medium tracking-wider uppercase ${TONE_CLASSES[tone]}`}
    >
      <span className={`h-1.5 w-1.5 ${DOT_CLASSES[tone]}`} aria-hidden="true" />
      {label}
    </span>
  );
}
