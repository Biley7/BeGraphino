import type { StreamStatus } from '../../lib/api';
import type { Tone } from '../../lib/semantics';
import { StatusTag } from '../ui/StatusTag';

const MAP: Record<StreamStatus | 'idle', { label: string; tone: Tone }> = {
  idle: { label: 'SSE idle', tone: 'neutral' },
  connecting: { label: 'SSE connecting', tone: 'neutral' },
  open: { label: 'SSE live', tone: 'pass' },
  reconnecting: { label: 'SSE reconnecting', tone: 'warn' },
  closed: { label: 'SSE closed', tone: 'neutral' },
};

export function StreamIndicator({ status, detail }: { status: StreamStatus | 'idle'; detail?: string | null }) {
  const { label, tone } = MAP[status];
  return <StatusTag label={label} tone={tone} plain pulse={status === 'open' || status === 'connecting'} title={detail ?? `/api/events stream: ${status}`} />;
}
