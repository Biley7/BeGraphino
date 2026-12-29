import type { MCTSNodeRecord, ScenarioEvalResult, WorkflowSpec } from '../../types/api';
import { formatInt, formatMs, formatPct, formatScore, formatUsd, mutationDetail, mutationName, shortNodeId } from '../../lib/format';
import { MAST_DESCRIPTIONS, TIER_LABEL, TIER_TEXT_CLASS, verdictTone } from '../../lib/semantics';
import { WorkflowDAG } from '../runtime/WorkflowDAG';
import { Hash } from '../ui/Hash';
import { SubHeading } from '../ui/Region';
import { CodeChip, StatusTag } from '../ui/StatusTag';

function Metric({ label, value, tone }: { label: string; value: string; tone?: 'pass' | 'block' | 'muted' }) {
  const color = tone === 'pass' ? 'text-pass' : tone === 'block' ? 'text-block' : tone === 'muted' ? 'text-muted' : 'text-ink';
  return (
    <div className="min-w-0 px-3 py-2 first:pl-0">
      <div className="label-caps">{label}</div>
      <div className={`num mt-0.5 text-[15px] leading-5 font-medium ${color}`}>{value}</div>
    </div>
  );
}

function NodesTable({ spec }: { spec: WorkflowSpec }) {
  return (
    <div className="scroll-thin overflow-x-auto border border-line">
      <table className="data-table">
        <thead>
          <tr>
            <th>Node</th>
            <th>Operator</th>
            <th>Tier</th>
            <th>Tools</th>
            <th>Subscribes → publishes</th>
            <th className="text-right">Retries</th>
          </tr>
        </thead>
        <tbody>
          {spec.nodes.map((n) => (
            <tr key={n.id}>
              <td className="font-mono whitespace-nowrap">
                {n.id}
                {n.id === spec.entry_node_id ? <span className="ml-1.5 text-2xs text-muted">entry</span> : null}
              </td>
              <td className="whitespace-nowrap">{n.operator}</td>
              <td className={`font-mono text-2xs font-semibold ${TIER_TEXT_CLASS[n.model_tier]}`}>{TIER_LABEL[n.model_tier]}</td>
              <td className="font-mono text-2xs text-ink-2">{n.allowed_tools === undefined ? <span className="text-faint">not set</span> : n.allowed_tools.length ? n.allowed_tools.join(', ') : 'none'}</td>
              <td className="font-mono text-2xs text-ink-2">
                {(n.subscribed_artifacts ?? []).join(', ') || '∅'} → <span className="text-ink">{n.published_artifact}</span>
              </td>
              <td className="num text-right">{n.max_retries ?? <span className="text-faint">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ScenarioTable({ results }: { results: ScenarioEvalResult[] }) {
  return (
    <div className="scroll-thin overflow-x-auto border border-line">
      <table className="data-table">
        <thead>
          <tr>
            <th>Scenario</th>
            <th>Verdict</th>
            <th className="text-right">Assertions</th>
            <th>MAST flags</th>
            <th>Policy blocks</th>
            <th className="text-right">Cost</th>
            <th className="text-right">Tokens</th>
            <th className="text-right">Latency</th>
            <th>Run</th>
          </tr>
        </thead>
        <tbody>
          {results.map((r) => (
            <tr key={`${r.scenario_id}-${r.run_id}`}>
              <td className="font-mono whitespace-nowrap">{r.scenario_id}</td>
              <td>
                <StatusTag label={r.passed ? 'Pass' : 'Fail'} tone={r.passed ? 'pass' : 'block'} plain />
              </td>
              <td className="num text-right">
                {r.assertions_passed}/{r.assertions_total}
              </td>
              <td className="whitespace-nowrap">
                {r.mast_flags.length ? (
                  <span className="flex gap-1.5">
                    {r.mast_flags.map((f) => (
                      <CodeChip key={f} code={f} tone="block" title={MAST_DESCRIPTIONS[f]} />
                    ))}
                  </span>
                ) : (
                  <span className="text-2xs text-faint">none</span>
                )}
              </td>
              <td className="whitespace-nowrap">
                {r.policy_blocks.length ? (
                  <span className="flex flex-wrap gap-1.5">
                    {r.policy_blocks.map((b) => (
                      <CodeChip key={b} code={b} tone={verdictTone(b)} />
                    ))}
                  </span>
                ) : (
                  <span className="text-2xs text-faint">none</span>
                )}
              </td>
              <td className="num text-right">{formatUsd(r.cost_usd)}</td>
              <td className="num text-right">{formatInt(r.total_tokens)}</td>
              <td className="num text-right">{formatMs(r.latency_ms)}</td>
              <td>
                <Hash value={r.run_id} head={10} tail={4} copy label="run id" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface InspectorProps {
  node: MCTSNodeRecord;
  isPareto: boolean;
  isBest: boolean;
  costVsBaseline: number | null;
}

/** Full inspection of one MCTS candidate: metrics, typed workflow IR and per-scenario results. */
export function WorkflowNodeInspector({ node, isPareto, isBest, costVsBaseline }: InspectorProps) {
  const spec = node.workflow_spec;
  const gov = spec.governance;
  const detail = mutationDetail(node.mutation_summary);
  return (
    <div className="space-y-4 p-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
            <span className="num text-base font-semibold">R{node.round_idx}</span>
            <span className="font-mono text-sm text-ink">{node.round_idx === 0 ? 'BASELINE_MONOLITHIC_TITAN' : mutationName(node.mutation_summary)}</span>
            {isPareto ? <StatusTag label="Pareto optimal" tone="pass" /> : <StatusTag label="Dominated" tone="neutral" />}
            {isBest ? <StatusTag label="Winner" tone="neutral" className="border-ink text-ink" /> : null}
          </div>
          {detail ? <p className="mt-1 max-w-3xl text-xs text-ink-2">{detail}</p> : null}
        </div>
        <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-2xs">
          <dt className="text-muted">node_id</dt>
          <dd>
            <Hash value={node.node_id} head={22} tail={9} copy label="node id" />
          </dd>
          <dt className="text-muted">parent</dt>
          <dd className="font-mono">{node.parent_id ? shortNodeId(node.parent_id) : '—'}</dd>
          <dt className="text-muted">workflow_id</dt>
          <dd className="font-mono">{spec.workflow_id}</dd>
        </dl>
      </div>

      <div className="flex flex-wrap divide-x divide-line border-y border-line">
        <Metric label="Pass rate" value={formatPct(node.pass_rate)} tone={node.pass_rate >= 1 ? 'pass' : undefined} />
        <Metric label="Cost / run" value={formatUsd(node.total_cost_usd)} />
        <Metric label="vs R0" value={costVsBaseline === null ? '—' : `${costVsBaseline > 0 ? '−' : '+'}${Math.abs(costVsBaseline * 100).toFixed(1)}%`} tone={costVsBaseline === null ? 'muted' : costVsBaseline > 0 ? 'pass' : 'block'} />
        <Metric label="MAST rate" value={formatPct(node.mast_violation_rate)} tone={node.mast_violation_rate > 0 ? 'block' : 'pass'} />
        <Metric label="J(W)" value={formatScore(node.composite_score)} />
        <div className="min-w-0 px-3 py-2">
          <div className="label-caps">Targeted</div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {node.targeted_mast_codes === undefined ? (
              <span className="text-2xs text-faint">not reported</span>
            ) : node.targeted_mast_codes.length === 0 ? (
              <span className="text-2xs text-muted">none</span>
            ) : (
              node.targeted_mast_codes.map((c) => <CodeChip key={c} code={c} tone={c.startsWith('FM-') ? 'block' : verdictTone(c)} title={MAST_DESCRIPTIONS[c]} />)
            )}
          </div>
        </div>
      </div>

      <div>
        <SubHeading aside={<span className="font-mono text-2xs text-muted">{spec.name} · v{spec.version ?? '—'}</span>}>
          Workflow IR · {spec.nodes.length} nodes · {spec.edges.length} edges
        </SubHeading>
        <div className="border border-line bg-[#fbfcfd]">
          <WorkflowDAG spec={spec} />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 2xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0">
          <SubHeading>Nodes</SubHeading>
          <NodesTable spec={spec} />
        </div>
        <div className="min-w-0">
          <SubHeading>Governance</SubHeading>
          {gov ? (
            <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1 border border-line px-3 py-2 font-mono text-2xs">
              {(
                [
                  ['enable_mcp_firewall', gov.enable_mcp_firewall],
                  ['enable_mast_interceptor', gov.enable_mast_interceptor],
                  ['enable_dual_ledger', gov.enable_dual_ledger],
                  ['stall_reset_threshold', gov.stall_reset_threshold],
                  ['max_steps', gov.max_steps],
                  ['byzantine_consensus_threshold', gov.byzantine_consensus_threshold],
                ] as Array<[string, boolean | number | undefined]>
              ).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted">{k}</dt>
                  <dd className={v === true ? 'text-pass' : v === false ? 'text-block' : 'text-ink'}>{v === undefined ? '—' : String(v)}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-xs text-muted">Governance block not present in this spec.</p>
          )}
          {spec.description ? <p className="mt-2 text-2xs text-muted">{spec.description}</p> : null}
        </div>
      </div>

      <div>
        <SubHeading>Scenario breakdown</SubHeading>
        {node.scenario_results === undefined ? (
          <p className="text-xs text-muted">The backend did not report per-scenario results for this node.</p>
        ) : node.scenario_results.length === 0 ? (
          <p className="text-xs text-muted">No scenario evaluations recorded for this node.</p>
        ) : (
          <ScenarioTable results={node.scenario_results} />
        )}
      </div>
    </div>
  );
}
