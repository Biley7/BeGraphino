import { useId, useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import type { ApprovalPhase } from '../../hooks/useGovernedRun';
import { describeError } from '../../lib/api';
import { isObject, readString } from '../../lib/guards';
import { prettyJson } from '../../lib/format';
import type { EvidenceEntry, JsonObject } from '../../types/api';
import { Button } from '../ui/Button';
import { Hash } from '../ui/Hash';
import { Notice } from '../ui/Notice';
import { runStatusTone } from '../../lib/semantics';
import { StatusTag } from '../ui/StatusTag';

/** The firewall's own explanation, read from the REQUIRE_APPROVAL evidence entry for this tool. */
function policyReason(entries: EvidenceEntry[] | undefined, tool: string | null): string | null {
  const entry = [...(entries ?? [])].reverse().find((e) => e.policy_verdict === 'REQUIRE_APPROVAL' && (!tool || e.tool_name === tool));
  if (!entry) return null;
  try {
    const payload: unknown = JSON.parse(entry.payload_summary);
    return isObject(payload) ? readString(payload, 'error') : null;
  } catch {
    return null;
  }
}

interface ApprovalPanelProps {
  pending: JsonObject;
  approval: ApprovalPhase;
  evidence: EvidenceEntry[] | undefined;
  onResolve: (approved: boolean, reason: string) => void;
}

/** Human-in-the-loop gate for an IRREVERSIBLE_WRITE. Nothing is approved without an explicit click. */
export function ApprovalPanel({ pending, approval, evidence, onResolve }: ApprovalPanelProps) {
  const [reason, setReason] = useState('');
  const reasonId = useId();
  const tool = readString(pending, 'tool_name');
  const args = pending.args;
  const rationale = policyReason(evidence, tool);
  const busy = approval.phase === 'submitting';

  return (
    <section aria-labelledby={`${reasonId}-h`} className="border border-warn-line border-l-[3px] border-l-warn bg-surface">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-warn-line bg-warn-bg px-3 py-2">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-warn" aria-hidden="true" />
          <h2 id={`${reasonId}-h`} className="text-sm font-semibold text-ink">
            Approval required · <span className="font-mono">{tool ?? 'unknown tool'}</span>
          </h2>
        </div>
        <StatusTag label={readString(pending, 'reversibility') ?? 'IRREVERSIBLE_WRITE'} tone="warn" />
      </header>
      <div className="grid grid-cols-1 gap-4 p-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-2">
          <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
            <dt className="text-muted">node</dt>
            <dd className="font-mono">{readString(pending, 'node_id') ?? '—'}</dd>
            <dt className="text-muted">tool_hash</dt>
            <dd>
              <Hash value={readString(pending, 'tool_hash')} head={16} tail={8} copy label="tool hash" />
            </dd>
            <dt className="text-muted">args_hash</dt>
            <dd>
              <Hash value={readString(pending, 'args_hash')} head={16} tail={8} copy label="args hash" />
            </dd>
            <dt className="text-muted">approval_id</dt>
            <dd>
              <Hash value={readString(pending, 'approval_id')} head={16} tail={8} copy label="approval id" />
            </dd>
            <dt className="text-muted">policy reason</dt>
            <dd className="text-ink">{rationale ?? <span className="text-faint">not reported in the evidence tape</span>}</dd>
          </dl>
          <p className="text-2xs text-muted">
            The tool hash is the SHA-256 manifest digest pinned at registration. If the manifest changes before approval, the backend refuses to
            execute it (BLOCK_RUG_PULL).
          </p>
        </div>
        <div className="min-w-0">
          <span className="label-caps">Arguments</span>
          <pre className="scroll-thin mt-1 max-h-40 overflow-auto border border-line bg-[#fbfcfd] p-2 font-mono text-2xs text-ink">
            {args === undefined ? 'not reported' : prettyJson(args)}
          </pre>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-2 border-t border-line px-3 py-2.5">
        <label htmlFor={reasonId} className="min-w-[220px] flex-1">
          <span className="label-caps">Reason (optional, recorded on the evidence tape)</span>
          <input id={reasonId} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} className="field mt-1" disabled={busy} />
        </label>
        <Button variant="danger" onClick={() => onResolve(false, reason)} disabled={busy} loading={busy && approval.phase === 'submitting' && !approval.approved}>
          Deny action
        </Button>
        <Button variant="approve" onClick={() => onResolve(true, reason)} disabled={busy} loading={busy && approval.phase === 'submitting' && approval.approved}>
          Approve &amp; resume
        </Button>
      </div>
      {approval.phase === 'error' ? (
        <div className="px-3 pb-3">
          <Notice tone="block" role="alert" title={`${approval.approved ? 'Approval' : 'Denial'} was not applied`}>
            {describeError(approval.error)}
          </Notice>
        </div>
      ) : null}
    </section>
  );
}

/** Result of the last approval decision (shown after the run leaves AWAITING_APPROVAL). */
export function ApprovalResult({ approval }: { approval: ApprovalPhase }) {
  if (approval.phase !== 'resolved') return null;
  const { outcome } = approval;
  return (
    <Notice tone={approval.approved ? 'pass' : 'block'} title={approval.approved ? 'Approved by operator · run resumed' : 'Denied by operator'}>
      <span className="inline-flex flex-wrap items-center gap-2">
        Backend outcome <StatusTag label={outcome.status} tone={runStatusTone(outcome.status)} plain />
        {outcome.stop_reason ? <span className="text-muted">· {outcome.stop_reason}</span> : null}
      </span>
    </Notice>
  );
}
