import type { ReactNode } from 'react';
import { truncateHash } from '../../lib/format';
import { CopyButton } from './CopyButton';

interface HashProps {
  value: string | null | undefined;
  head?: number;
  tail?: number;
  copy?: boolean;
  className?: string;
  label?: string;
}

/** Truncated monospace hash/identifier with the full value in the tooltip and an optional copy action. */
export function Hash({ value, head = 8, tail = 6, copy = false, className = '', label = 'value' }: HashProps) {
  if (!value) return <span className="font-mono text-faint">—</span>;
  return (
    <span className={`inline-flex min-w-0 items-center gap-1 ${className}`}>
      <span className="truncate font-mono" title={value}>
        {truncateHash(value, head, tail)}
      </span>
      {copy ? <CopyButton text={value} label={`Copy ${label}`} iconOnly /> : null}
    </span>
  );
}

/** Label / value grid with aligned monospace values. */
export function KeyValueGrid({ rows, className = '' }: { rows: Array<[string, ReactNode]>; className?: string }) {
  return (
    <dl className={`grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs ${className}`}>
      {rows.map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-muted">{key}</dt>
          <dd className="min-w-0 text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
