import { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { api, describeError } from '../../lib/api';
import { formatClock } from '../../lib/format';
import { nowMs } from '../../lib/time';
import type { ChaosConfig, ChaosSwitch, ChaosUpdateResponse, SandboxHealth } from '../../types/api';
import { Button } from '../ui/Button';
import { Notice } from '../ui/Notice';
import { Switch } from '../ui/Switch';

const CHAOS_SWITCHES: Array<{ key: ChaosSwitch; description: string; scenario: string }> = [
  { key: 'webhook_drift', description: 'Payment webhook payload schema drift', scenario: 'schema_drift' },
  { key: 'retry_storm_429', description: 'Upstream HTTP 429 retry storm', scenario: 'retry_storm' },
  { key: 'mcp_poisoning', description: 'Poisoned output from the telemetry MCP tool', scenario: 'mcp_poison' },
  { key: 'mcp_rug_pull', description: 'MCP tool manifest changed after registration', scenario: 'mcp_poison' },
  { key: 'iam_regression', description: 'IAM policy regression widening a service role', scenario: 'iam_blast_radius' },
];

const ALL_OFF: Required<ChaosConfig> = {
  webhook_drift: false,
  retry_storm_429: false,
  mcp_poisoning: false,
  mcp_rug_pull: false,
  iam_regression: false,
};

const PRESETS: Array<{ id: string; label: string; config: ChaosConfig }> = [
  { id: 'webhook-rugpull', label: 'Break Payment Webhook + MCP Rug-Pull', config: { ...ALL_OFF, webhook_drift: true, mcp_rug_pull: true } },
  { id: 'iam', label: 'Trigger IAM Blast-Radius Regression', config: { ...ALL_OFF, iam_regression: true } },
];

function normalize(config: ChaosConfig | undefined): Required<ChaosConfig> {
  return { ...ALL_OFF, ...Object.fromEntries(Object.entries(config ?? {}).filter(([, v]) => typeof v === 'boolean')) };
}

type Pending = { label: string; config: ChaosConfig; reset: boolean } | null;

interface ChaosSwitchboardProps {
  sandbox: SandboxHealth | null;
  offline: boolean;
  onConfirmed: (response: ChaosUpdateResponse) => void;
}

/**
 * `POST /api/sandbox/chaos?reset_handlers=` with a full ChaosConfig body. Switch positions only
 * ever show the configuration the backend confirmed (`active_chaos`); in-flight changes are
 * shown as pending and further submissions are blocked until the response arrives.
 */
export function ChaosSwitchboard({ sandbox, offline, onConfirmed }: ChaosSwitchboardProps) {
  const [pending, setPending] = useState<Pending>(null);
  const [error, setError] = useState<{ label: string; message: string } | null>(null);
  const [confirmed, setConfirmed] = useState<{ label: string; at: number; status: number } | null>(null);
  const active = normalize(sandbox?.active_chaos);
  const disabled = !sandbox || offline || pending !== null;

  const submit = async (label: string, config: ChaosConfig, reset: boolean) => {
    if (pending) return;
    setPending({ label, config, reset });
    setError(null);
    try {
      const response = await api.sandboxChaos(config, reset);
      onConfirmed(response);
      setConfirmed({ label, at: nowMs(), status: response.http_status });
    } catch (e) {
      setError({ label, message: describeError(e) });
    } finally {
      setPending(null);
    }
  };

  const matchesPreset = (config: ChaosConfig) => CHAOS_SWITCHES.every(({ key }) => (config[key] ?? false) === active[key]);

  return (
    <div className="divide-y divide-line">
      <div className="px-3 py-1">
        {CHAOS_SWITCHES.map(({ key, description }) => {
          const isPending = pending !== null && (pending.config[key] ?? false) !== active[key];
          return (
            <Switch
              key={key}
              id={`chaos-${key}`}
              label={key}
              description={description}
              checked={active[key]}
              pending={isPending}
              disabled={disabled}
              onChange={(next) => submit(`${key}=${next}`, { ...active, [key]: next }, false)}
            />
          );
        })}
      </div>

      <div className="space-y-1.5 px-3 py-2.5">
        <span className="label-caps">Demo presets</span>
        <div className="flex flex-col gap-1.5">
          {PRESETS.map((p) => {
            const on = sandbox ? matchesPreset(p.config) : false;
            return (
              <button
                key={p.id}
                type="button"
                disabled={disabled}
                onClick={() => submit(p.label, p.config, false)}
                aria-pressed={on}
                aria-busy={pending?.label === p.label || undefined}
                className={`flex w-full flex-col items-start rounded-xs border px-2.5 py-1.5 text-left transition-colors duration-100 disabled:opacity-45 ${
                  on ? 'border-block-line bg-block-bg' : 'border-line-strong bg-surface hover:bg-subtle'
                }`}
              >
                <span className="flex w-full items-center justify-between gap-2 text-xs font-medium text-ink">
                  {p.label}
                  {on ? <span className="font-mono text-2xs text-block">ACTIVE</span> : pending?.label === p.label ? <span className="font-mono text-2xs text-muted">applying…</span> : null}
                </span>
                <span className="font-mono text-2xs text-muted">{CHAOS_SWITCHES.filter((s) => p.config[s.key]).map((s) => s.key).join(' + ')}</span>
              </button>
            );
          })}
        </div>
        <div className="flex items-center justify-between gap-2 pt-1">
          <span className="text-2xs text-muted">Reset clears every switch and restores pristine handlers.</span>
          <Button
            size="sm"
            variant="danger"
            disabled={disabled}
            loading={pending?.label === 'reset'}
            onClick={() => submit('reset', ALL_OFF, true)}
            icon={<RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Reset sandbox
          </Button>
        </div>
      </div>

      {pending || error || confirmed ? (
        <div className="px-3 py-2" aria-live="polite">
          {pending ? (
            <p className="font-mono text-2xs text-muted">
              POST /api/sandbox/chaos?reset_handlers={String(pending.reset)} · awaiting confirmation…
            </p>
          ) : error ? (
            <Notice tone="block" role="alert" title={`Chaos update rejected (${error.label})`}>
              {error.message}
            </Notice>
          ) : confirmed ? (
            <p className="font-mono text-2xs text-muted">
              confirmed {confirmed.label} · sandbox HTTP {confirmed.status} · {formatClock(new Date(confirmed.at).toISOString())}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
