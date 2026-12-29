import { Fragment, useState } from 'react';
import { ChevronDown, ChevronRight, Download, RefreshCw } from 'lucide-react';
import type { EvidenceState } from '../../hooks/useGovernedRun';
import { describeError } from '../../lib/api';
import { downloadText, safeFilename } from '../../lib/download';
import { formatClock, formatInt, formatMs, formatUsd, prettyJson, truncateHash } from '../../lib/format';
import { MAST_DESCRIPTIONS, verdictTone } from '../../lib/semantics';
import type { RunStateResponse } from '../../types/api';
import { Button } from '../ui/Button';
import { CopyButton } from '../ui/CopyButton';
import { EmptyState, Notice } from '../ui/Notice';
import { CodeChip, StatusTag } from '../ui/StatusTag';

function payloadText(summary: string): string {
  try {
    return prettyJson(JSON.parse(summary));
  } catch {
    return summary;
  }
}

function FullHash({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="flex items-start gap-2">
      <span className="w-20 shrink-0 font-mono text-2xs text-muted">{label}</span>
      <span className="min-w-0 font-mono text-2xs break-all text-ink">{value ?? '—'}</span>
      {value ? <CopyButton text={value} label={`Copy ${label}`} iconOnly /> : null}
    </div>
  );
}

interface EvidenceTapeProps {
  runId: string;
  run: RunStateResponse | null;
  evidence: EvidenceState | null;
  error: unknown;
  loading: boolean;
  onRefresh: () => void;
}

/** SHA-256 hash-chained evidence tape. Chain status is exactly the backend's `chain_valid`. */
export function EvidenceTape({ runId, run, evidence, error, loading, onRefresh }: EvidenceTapeProps) {
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const chain = evidence?.data ?? null;
  const entries = chain?.entries ?? [];

  const toggle = (idx: number) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line px-3 py-2">
        {chain ? (
          chain.chain_valid ? (
            <StatusTag label="Chain valid" tone="pass" title="Backend recomputed every SHA-256 link (EvidenceTape.verify_chain)" />
          ) : (
            <StatusTag label="Tamper detected" tone="block" title="Backend chain verification failed" />
          )
        ) : (
          <StatusTag label={loading ? 'Verifying…' : 'Not verified'} tone="neutral" />
        )}
        <dl className="flex flex-wrap gap-x-5 gap-y-1">
          {(
            [
              ['entries', chain ? formatInt(chain.entry_count) : '—'],
              ['run tokens', run ? formatInt(run.total_tokens) : '—'],
              ['run cost', run ? formatUsd(run.total_cost_usd) : '—'],
              ['run latency', run ? formatMs(run.latency_ms) : '—'],
            ] as Array<[string, string]>
          ).map(([k, v]) => (
            <div key={k} className="flex items-baseline gap-1.5">
              <dt className="label-caps">{k}</dt>
              <dd className="num text-xs text-ink">{v}</dd>
            </div>
          ))}
        </dl>
        <div className="ml-auto flex items-center gap-1.5">
          {evidence ? <span className="font-mono text-2xs text-faint">fetched {formatClock(new Date(evidence.fetchedAt).toISOString())}</span> : null}
          <Button size="sm" variant="ghost" onClick={onRefresh} loading={loading} icon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}>
            Re-verify
          </Button>
          <Button
            size="sm"
            disabled={!evidence}
            onClick={() => evidence && downloadText(`evidence_${safeFilename(runId)}.json`, evidence.raw)}
            icon={<Download className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Download verifiable evidence JSON
          </Button>
        </div>
      </div>

      {error ? (
        <div className="px-3 py-2">
          <Notice tone={chain ? 'warn' : 'block'} title={chain ? 'Evidence refresh failed; showing the last verified response' : 'Evidence unavailable'}>
            {describeError(error)}
          </Notice>
        </div>
      ) : null}

      {!chain ? (
        !error ? <EmptyState title={loading ? 'Fetching evidence tape…' : 'Evidence is fetched when the run pauses or finishes.'} /> : null
      ) : entries.length === 0 ? (
        <EmptyState title="No evidence entries recorded for this run." />
      ) : (
        <div className="scroll-thin max-h-[480px] overflow-auto">
          <table className="data-table min-w-[1100px]">
            <thead>
              <tr>
                <th className="w-6" aria-label="Expand" />
                <th className="text-right">step</th>
                <th>time</th>
                <th>node_id</th>
                <th>operator_type</th>
                <th>model_used</th>
                <th>tool_name</th>
                <th>tool_hash</th>
                <th>policy_verdict</th>
                <th>mast_flags</th>
                <th>prev_hash</th>
                <th>entry_hash</th>
              </tr>
            </thead>
            <tbody className="font-mono [&>tr>td]:whitespace-nowrap">
              {entries.map((e) => {
                const open = expanded.has(e.step_idx);
                return (
                  <Fragment key={e.step_idx}>
                    <tr className={`is-interactive ${open ? 'is-selected' : ''}`} onClick={() => toggle(e.step_idx)}>
                      <td>
                        <button
                          type="button"
                          aria-expanded={open}
                          aria-label={`${open ? 'Collapse' : 'Expand'} step ${e.step_idx}`}
                          onClick={(ev) => {
                            ev.stopPropagation();
                            toggle(e.step_idx);
                          }}
                          className="text-muted hover:text-ink"
                        >
                          {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                        </button>
                      </td>
                      <td className="num text-right">{e.step_idx}</td>
                      <td className="text-faint">{formatClock(e.timestamp)}</td>
                      <td>{e.node_id}</td>
                      <td className="font-sans">{e.operator_type}</td>
                      <td className="text-ink-2">{e.model_used}</td>
                      <td>{e.tool_name ?? <span className="text-faint">—</span>}</td>
                      <td className="text-ink-2">{e.tool_hash ? truncateHash(e.tool_hash, 8, 4) : <span className="text-faint">—</span>}</td>
                      <td>{e.policy_verdict ? <CodeChip code={e.policy_verdict} tone={verdictTone(e.policy_verdict)} /> : <span className="text-faint">—</span>}</td>
                      <td>
                        {e.mast_flags?.length ? (
                          <span className="flex gap-1.5">
                            {e.mast_flags.map((f) => (
                              <CodeChip key={f} code={f} tone="block" title={MAST_DESCRIPTIONS[f]} />
                            ))}
                          </span>
                        ) : (
                          <span className="text-faint">—</span>
                        )}
                      </td>
                      <td className="text-ink-2">{truncateHash(e.prev_hash, 8, 4)}</td>
                      <td className="text-ink">{truncateHash(e.entry_hash, 8, 4)}</td>
                    </tr>
                    {open ? (
                      <tr>
                        <td />
                        <td colSpan={11} className="bg-[#fbfcfd] !whitespace-normal">
                          <div className="grid grid-cols-1 gap-3 py-1 xl:grid-cols-2">
                            <div className="space-y-1">
                              <FullHash label="entry_hash" value={e.entry_hash} />
                              <FullHash label="prev_hash" value={e.prev_hash} />
                              <FullHash label="tool_hash" value={e.tool_hash} />
                              <div className="flex gap-4 pt-1 text-2xs text-muted">
                                <span>tokens {e.tokens_in}/{e.tokens_out}</span>
                                <span>cost {formatUsd(e.cost_usd)}</span>
                                <span>latency {formatMs(e.latency_ms)}</span>
                              </div>
                            </div>
                            <div>
                              <span className="font-mono text-2xs text-muted">payload_summary</span>
                              <pre className="scroll-thin mt-0.5 max-h-48 overflow-auto border border-line bg-surface p-2 text-2xs whitespace-pre-wrap text-ink">
                                {payloadText(e.payload_summary)}
                              </pre>
                            </div>
                          </div>
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
