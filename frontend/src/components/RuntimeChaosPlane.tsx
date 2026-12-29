import { useCallback, useMemo, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { useEventStream } from '../hooks/useEventStream';
import { useGovernedRun } from '../hooks/useGovernedRun';
import { useScenarios } from '../hooks/useScenarios';
import { describeError } from '../lib/api';
import { isObject, readString } from '../lib/guards';
import { formatClock, formatDateTime } from '../lib/format';
import { runStatusTone } from '../lib/semantics';
import type { BusEvent, ChaosUpdateResponse, EvidenceEntry, WorkflowSpec } from '../types/api';
import { useHealth, useWorkflowRegistry } from '../state/contexts';
import { ApprovalPanel, ApprovalResult } from './runtime/ApprovalPanel';
import { ChaosSwitchboard } from './runtime/ChaosSwitchboard';
import { DualLedgerInspector } from './runtime/DualLedgerInspector';
import { EvidenceTape } from './runtime/EvidenceTape';
import { ExecutionLauncher, RunHistory, type LaunchedRun } from './runtime/ExecutionLauncher';
import { SecurityEventFeed } from './runtime/SecurityEventFeed';
import { StreamIndicator } from './runtime/StreamIndicator';
import { TargetService } from './runtime/TargetService';
import { WorkflowDAG, type NodeRunInfo, type NodeRunState } from './runtime/WorkflowDAG';
import { Button } from './ui/Button';
import { Hash } from './ui/Hash';
import { EmptyState, Notice } from './ui/Notice';
import { Region } from './ui/Region';
import { StatusTag } from './ui/StatusTag';

const SANDBOX_REFRESH_EVENTS = new Set(['chaos_updated', 'workflow_deployed', 'sandbox_patch_promoted']);

/** Per-node execution state from the run's SSE events (latest event per node wins). */
function deriveRunInfo(events: BusEvent[]): Map<string, NodeRunInfo> {
  const info = new Map<string, NodeRunInfo>();
  const set = (node: string, state: NodeRunState, outcome: string | null, step = false) => {
    const prev = info.get(node);
    info.set(node, { state, attempts: (prev?.attempts ?? 0) + (step ? 1 : 0), lastOutcome: outcome ?? prev?.lastOutcome ?? null });
  };
  for (const e of events) {
    const node = readString(e.data, 'node_id');
    if (!node) continue;
    if (e.type === 'step_executed') {
      const outcome = readString(e.data, 'outcome');
      const state: NodeRunState =
        outcome === 'pass' ? 'passed' : outcome === 'block' ? 'blocked' : outcome === 'approval_required' ? 'awaiting_approval' : outcome === 'fail' ? 'failed' : 'idle';
      set(node, state, outcome, true);
    } else if (e.type === 'policy_blocked') {
      set(node, 'blocked', readString(e.data, 'policy_verdict'));
    } else if (e.type === 'approval_required') {
      set(node, 'awaiting_approval', 'approval_required');
    }
  }
  return info;
}

/** Node ids in first-seen order (used only when the workflow spec is not known to the UI). */
function observedTrace(events: BusEvent[], entries: EvidenceEntry[] | undefined): Array<{ id: string; operator: string | null }> {
  const seen = new Map<string, string | null>();
  for (const e of events) {
    const node = readString(e.data, 'node_id');
    if (node && !seen.has(node)) seen.set(node, readString(e.data, 'operator'));
  }
  for (const entry of entries ?? []) {
    if (entry.operator_type !== 'GovernedExecutor' && !seen.has(entry.node_id)) seen.set(entry.node_id, entry.operator_type);
  }
  return [...seen].filter(([id]) => !id.startsWith('__')).map(([id, operator]) => ({ id, operator }));
}

export default function RuntimeChaosPlane() {
  const health = useHealth();
  const { specFor, lastDeployment } = useWorkflowRegistry();
  const scenarios = useScenarios();
  const [runs, setRuns] = useState<LaunchedRun[]>([]);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [selectedDagNode, setSelectedDagNode] = useState<string | null>(null);

  const offline = health.status === 'offline';
  const sandbox = health.sandbox;
  const deployedId = health.health?.deployed_workflow_id ?? null;

  const refreshHealth = health.refresh;
  const onSandboxEvent = useCallback(
    (e: BusEvent) => {
      if (SANDBOX_REFRESH_EVENTS.has(e.type)) refreshHealth();
    },
    [refreshHealth],
  );
  const sandboxStream = useEventStream('sandbox', { replay: 20, onEvent: onSandboxEvent });

  const active = runs.find((r) => r.runId === activeRunId) ?? null;
  const ctrl = useGovernedRun(active?.runId ?? null, active?.sessionId ?? null);
  const run = ctrl.run;

  const spec: WorkflowSpec | null = active?.spec ?? specFor(run?.workflow_id) ?? null;
  const runInfo = useMemo(() => deriveRunInfo(ctrl.stream.events), [ctrl.stream.events]);
  const trace = useMemo(() => (spec ? [] : observedTrace(ctrl.stream.events, ctrl.evidence?.data.entries)), [spec, ctrl.stream.events, ctrl.evidence]);
  const pending = run?.status === 'AWAITING_APPROVAL' && isObject(run.pending_approval) ? run.pending_approval : null;
  const currentNode = run?.status === 'RUNNING' ? run.progress_ledger.current_node_id ?? null : null;

  const onLaunched = (launched: LaunchedRun) => {
    setRuns((prev) => [...prev, launched]);
    setActiveRunId(launched.runId);
    setSelectedDagNode(null);
  };

  const onChaos = (response: ChaosUpdateResponse) => health.applySandbox(response.health);

  return (
    <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(320px,380px)_minmax(0,1fr)]">
      <aside className="space-y-3" aria-label="Sandbox and execution controls">
        <Region
          title="Target microservice"
          index="2.1"
          meta="Payment / Order sandbox"
          actions={<StreamIndicator status={sandboxStream.status} detail={sandboxStream.lastError} />}
        >
          <TargetService sandbox={sandbox} at={health.sandboxAt} offline={offline} />
        </Region>
        <Region title="Chaos switchboard" index="2.2" meta="ChaosConfig">
          <ChaosSwitchboard sandbox={sandbox} offline={offline} onConfirmed={onChaos} />
        </Region>
        <Region title="Execute" index="2.3" meta="RunExecuteRequest">
          {scenarios.error && !scenarios.data ? (
            <div className="px-3 pt-2.5">
              <Notice tone="warn" title="Scenario metadata unavailable" action={<Button size="sm" onClick={scenarios.reload}>Retry</Button>}>
                {describeError(scenarios.error)}
              </Notice>
            </div>
          ) : null}
          <ExecutionLauncher scenarios={scenarios.scenarios} deployedWorkflowId={deployedId} offline={offline} onLaunched={onLaunched} />
          <RunHistory
            runs={runs}
            activeId={activeRunId}
            onSelect={(id) => {
              setActiveRunId(id);
              setSelectedDagNode(null);
            }}
          />
        </Region>
      </aside>

      <div className="min-w-0 space-y-3">
        {!active ? (
          <>
            <Region title="Governed run" index="2.4">
              <EmptyState title="No run selected">
                Pick a scenario and workflow, then execute a governed run. The run's workflow graph, dual ledger, firewall and MAST events, and
                evidence tape appear here from live backend data.
                {lastDeployment ? (
                  <span className="mt-1 block">
                    Deployed from Act 1: <span className="font-mono text-ink-2">{lastDeployment.workflowId}</span> at{' '}
                    {formatClock(new Date(lastDeployment.at).toISOString())}.
                  </span>
                ) : null}
              </EmptyState>
            </Region>
            <Region title="MCP firewall & MAST interceptor" index="2.6" meta="sandbox events">
              <SecurityEventFeed runEvents={[]} sandboxEvents={sandboxStream.events} />
            </Region>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-b border-line px-0.5 pb-2.5">
              <StatusTag label={run?.status ?? 'loading'} tone={runStatusTone(run?.status)} pulse={!!run && !ctrl.isTerminal && run.status !== 'AWAITING_APPROVAL'} />
              <div className="flex items-baseline gap-1.5">
                <span className="label-caps">Run</span>
                <Hash value={active.runId} head={14} tail={6} copy label="run id" className="text-xs" />
              </div>
              <div className="flex items-baseline gap-1.5">
                <span className="label-caps">Scenario</span>
                <span className="font-mono text-xs">{run?.scenario_id ?? active.scenarioId}</span>
              </div>
              <div className="flex items-baseline gap-1.5">
                <span className="label-caps">Workflow</span>
                <span className="font-mono text-xs" title={active.workflowLabel}>
                  {run?.workflow_id ?? '—'}
                </span>
              </div>
              <div className="flex items-baseline gap-1.5">
                <span className="label-caps">Mode</span>
                <span className="font-mono text-xs">{run?.mode ?? active.mode}</span>
              </div>
              <div className="ml-auto flex items-center gap-3">
                <StreamIndicator status={ctrl.stream.status} detail={ctrl.stream.lastError} />
                <span className="font-mono text-2xs text-muted">
                  {ctrl.isTerminal ? 'final' : 'polling'} · {run?.updated_at ? formatDateTime(run.updated_at) : '—'}
                </span>
                <Button size="sm" variant="ghost" onClick={ctrl.refresh} icon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}>
                  Refresh
                </Button>
              </div>
            </div>

            {ctrl.runError ? (
              <Notice tone={run ? 'warn' : 'block'} title={run ? 'Run snapshot is stale: refresh failed' : 'Run state unavailable'}>
                {describeError(ctrl.runError)}
                {ctrl.runFetchedAt ? ` · last snapshot ${formatClock(new Date(ctrl.runFetchedAt).toISOString())}` : ''}
              </Notice>
            ) : null}
            {ctrl.stream.malformed > 0 ? <Notice tone="warn" title={`${ctrl.stream.malformed} malformed SSE frame(s) discarded`} /> : null}

            {pending ? (
              <ApprovalPanel pending={pending} approval={ctrl.approval} evidence={ctrl.evidence?.data.entries} onResolve={(ok, reason) => void ctrl.resolveApproval(ok, reason)} />
            ) : (
              <ApprovalResult approval={ctrl.approval} />
            )}

            <Region
              title="Live workflow"
              index="2.4"
              meta={spec ? `${spec.name} · ${spec.nodes.length} nodes` : 'spec not available'}
              actions={
                run?.progress_ledger.current_node_id ? (
                  <span className="font-mono text-2xs text-muted">current {run.progress_ledger.current_node_id}</span>
                ) : null
              }
            >
              {spec ? (
                <div className="bg-[#fbfcfd]">
                  <WorkflowDAG
                    spec={spec}
                    runInfo={runInfo}
                    currentNodeId={currentNode}
                    selectedNodeId={selectedDagNode}
                    onSelectNode={(id) => setSelectedDagNode((prev) => (prev === id ? null : id))}
                    showStates
                  />
                  {selectedDagNode ? <NodeDetail spec={spec} nodeId={selectedDagNode} info={runInfo.get(selectedDagNode)} events={ctrl.stream.events} /> : null}
                </div>
              ) : (
                <div className="px-3 py-2.5">
                  <p className="text-xs text-muted">
                    The backend exposes no endpoint that returns the spec for <span className="font-mono text-ink-2">{run?.workflow_id ?? 'this workflow'}</span>,
                    and it is not among the compile candidates loaded in Act 1. Showing the nodes observed in this run's events and evidence instead of
                    a graph.
                  </p>
                  {trace.length ? (
                    <ol className="mt-2 flex flex-wrap items-center gap-1.5">
                      {trace.map((t, i) => {
                        const st = runInfo.get(t.id)?.state ?? 'idle';
                        return (
                          <li key={t.id} className="flex items-center gap-1.5">
                            {i > 0 ? <span className="text-faint">→</span> : null}
                            <span className="border border-line-strong bg-surface px-2 py-1 font-mono text-2xs">
                              {t.id}
                              {t.operator ? <span className="ml-1.5 text-muted">{t.operator}</span> : null}
                              <span className="ml-1.5 uppercase">{st.replace('_', ' ')}</span>
                            </span>
                          </li>
                        );
                      })}
                    </ol>
                  ) : (
                    <p className="mt-2 text-2xs text-faint">No node activity received yet.</p>
                  )}
                </div>
              )}
            </Region>

            <div className="grid grid-cols-1 gap-3 2xl:grid-cols-2">
              <Region title="Dual ledger" index="2.5" meta="TaskLedger · ProgressLedger">
                {run ? (
                  <DualLedgerInspector task={run.task_ledger} progress={run.progress_ledger} stallThreshold={spec?.governance?.stall_reset_threshold ?? null} />
                ) : (
                  <EmptyState title="Waiting for the first run snapshot…" />
                )}
              </Region>
              <Region title="MCP firewall & MAST interceptor" index="2.6" meta="SSE · run + sandbox">
                <SecurityEventFeed runEvents={ctrl.stream.events} sandboxEvents={sandboxStream.events} />
              </Region>
            </div>

            <Region title="Evidence tape" index="2.7" meta="SHA-256 hash chain · GET /api/runs/{run_id}/evidence">
              <EvidenceTape runId={active.runId} run={run} evidence={ctrl.evidence} error={ctrl.evidenceError} loading={ctrl.evidenceLoading} onRefresh={ctrl.refreshEvidence} />
            </Region>
          </>
        )}
      </div>
    </div>
  );
}

function NodeDetail({ spec, nodeId, info, events }: { spec: WorkflowSpec; nodeId: string; info: NodeRunInfo | undefined; events: BusEvent[] }) {
  const node = spec.nodes.find((n) => n.id === nodeId);
  if (!node) return null;
  const nodeEvents = events.filter((e) => readString(e.data, 'node_id') === nodeId);
  return (
    <div className="grid grid-cols-1 gap-3 border-t border-line px-3 py-2.5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-2xs">
        <dt className="text-muted">node</dt>
        <dd className="font-mono">{node.id}</dd>
        <dt className="text-muted">operator</dt>
        <dd>{node.operator}</dd>
        <dt className="text-muted">model_tier</dt>
        <dd className="font-mono">{node.model_tier}</dd>
        <dt className="text-muted">allowed_tools</dt>
        <dd className="font-mono">{node.allowed_tools?.join(', ') || 'none'}</dd>
        <dt className="text-muted">publishes</dt>
        <dd className="font-mono">{node.published_artifact}</dd>
        <dt className="text-muted">state</dt>
        <dd className="font-mono">
          {info?.state ?? 'idle'}
          {info ? ` · ${info.attempts} step(s) · last ${info.lastOutcome ?? '—'}` : ''}
        </dd>
      </dl>
      <div>
        <span className="label-caps">Events for this node · {nodeEvents.length}</span>
        <ol className="scroll-thin mt-1 max-h-32 overflow-y-auto font-mono text-2xs">
          {nodeEvents.map((e) => (
            <li key={e.seq} className="flex gap-2 py-0.5">
              <span className="text-faint">{formatClock(e.timestamp)}</span>
              <span className="text-ink">{e.type}</span>
              <span className="truncate text-muted">{readString(e.data, 'outcome') ?? readString(e.data, 'policy_verdict') ?? (Array.isArray(e.data.flags) ? e.data.flags.join(' ') : '')}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
