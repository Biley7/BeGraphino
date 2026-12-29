import type { Tone } from '../../lib/semantics';

const TONE: Record<Tone, string> = {
  neutral: 'text-ink-2 bg-subtle border-line',
  pass: 'text-pass bg-pass-bg border-pass-line',
  warn: 'text-warn bg-warn-bg border-warn-line',
  block: 'text-block bg-block-bg border-block-line',
  info: 'text-info bg-info-bg border-info-line',
};

interface StatusTagProps {
  label: string;
  tone?: Tone;
  title?: string;
  /** Plain variant: glyph + text without a filled background. */
  plain?: boolean;
  pulse?: boolean;
  className?: string;
}

export function Glyph({ tone, pulse = false }: { tone: Tone; pulse?: boolean }) {
  return <span aria-hidden="true" className={`glyph glyph-${tone} ${pulse ? 'animate-pulse-soft' : ''}`} />;
}

export function StatusTag({ label, tone = 'neutral', title, plain = false, pulse = false, className = '' }: StatusTagProps) {
  if (plain) {
    const text = TONE[tone].split(' ')[0];
    return (
      <span title={title} className={`inline-flex items-center gap-1.5 font-mono text-2xs font-medium tracking-wide uppercase ${text} ${className}`}>
        <Glyph tone={tone} pulse={pulse} />
        {label}
      </span>
    );
  }
  return (
    <span
      title={title}
      className={`inline-flex h-5 items-center gap-1.5 rounded-xs border px-1.5 font-mono text-2xs font-medium tracking-wide whitespace-nowrap uppercase ${TONE[tone]} ${className}`}
    >
      <Glyph tone={tone} pulse={pulse} />
      {label}
    </span>
  );
}

/** Compact code chip for MAST codes / verdicts inside dense rows. */
export function CodeChip({ code, tone = 'neutral', title }: { code: string; tone?: Tone; title?: string }) {
  const text = TONE[tone].split(' ')[0];
  return (
    <span title={title} className={`inline-flex items-center font-mono text-2xs font-medium whitespace-nowrap ${text}`}>
      {code}
    </span>
  );
}
