import type { ModelTier } from '../types/api';

/** Semantic tones. Colors carry state only; every tone is paired with a text label. */
export type Tone = 'neutral' | 'pass' | 'warn' | 'block' | 'info';

export function runStatusTone(status: string | null | undefined): Tone {
  switch (status) {
    case 'COMPLETED':
      return 'pass';
    case 'AWAITING_APPROVAL':
      return 'warn';
    case 'FAILED':
    case 'BLOCKED':
      return 'block';
    case 'RUNNING':
    case 'PENDING':
    case 'PARSING':
      return 'info';
    default:
      return 'neutral';
  }
}

export function verdictTone(verdict: string | null | undefined): Tone {
  if (!verdict) return 'neutral';
  if (verdict === 'ALLOW') return 'pass';
  if (verdict === 'REQUIRE_APPROVAL') return 'warn';
  if (verdict.startsWith('BLOCK_') || verdict === 'DENIED_BY_HUMAN') return 'block';
  return 'neutral';
}

export function httpTone(status: number | null | undefined): Tone {
  if (status === null || status === undefined) return 'neutral';
  if (status >= 200 && status < 300) return 'pass';
  if (status >= 500) return 'block';
  return 'warn';
}

export function httpLabel(status: number | null | undefined): string {
  if (status === null || status === undefined) return '—';
  if (status === 200) return '200 OK';
  if (status >= 500) return `${status} FAIL`;
  return String(status);
}

export const TIER_LABEL: Record<ModelTier, string> = {
  titan: 'TITAN',
  mimas: 'MIMAS',
  deterministic: 'DET',
};

export const TIER_TEXT_CLASS: Record<ModelTier, string> = {
  titan: 'text-titan',
  mimas: 'text-mimas',
  deterministic: 'text-ink',
};

export const SCENARIO_IDS = ['schema_drift', 'retry_storm', 'mcp_poison', 'iam_blast_radius'] as const;

/** Detector names as defined in docs/01-system-architecture.md (MAST detector table). */
export const MAST_DESCRIPTIONS: Record<string, string> = {
  'FM-1.3': 'Step / tool repetition stall',
  'FM-1.5': 'Unbounded / post-pass continuation',
  'FM-2.4': 'Inter-agent artifact omission',
  'FM-2.6': 'Tool-target discrepancy',
  'FM-3.1': 'Premature completion claim',
  'FM-3.2': 'Inadequate / skipped verification',
};
