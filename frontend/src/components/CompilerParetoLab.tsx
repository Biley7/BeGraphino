import { lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from 'react';
import { RefreshCw } from 'lucide-react';
import { useCompileSession } from '../hooks/useCompileSession';
import { useScenarios } from '../hooks/useScenarios';
import { describeError } from '../lib/api';
import { readNumber, readString } from '../lib/guards';
import { formatClock, formatDateTime, mutationName } from '../lib/format';
import { runStatusTone } from '../lib/semantics';
import type { BusEvent, CompileStartRequest, MCTSNodeRecord } from '../types/api';
import { useConfig, useHealth, useNavigation, useWorkflowRegistry } from '../state/contexts';
import { CompileLaunchPanel } from './compiler/CompileLaunchPanel';
import { DeployBar } from './compiler/DeployBar';
import { MCTSEvolutionTree, MutationTimeline } from './compiler/MCTSEvolutionTree';
import { ParetoChart } from './compiler/ParetoChart';
import { baselineCost, costReduction } from '../lib/metrics';
import { WorkflowNodeInspector } from './compiler/WorkflowNodeInspector';
import { StreamIndicator } from './runtime/StreamIndicator';
import { Button } from './ui/Button';
import { Hash } from './ui/Hash';
import { EmptyState, Notice } from './ui/Notice';
import { Region } from './ui/Region';
import { StatusTag } from './ui/StatusTag';

const ExportInspector = lazy(() => import('./compiler/ExportInspector'));

const COMPILE_EVENT_TYPES = new Set(['compile_started', 'mcts_node_expanded', 'compile_completed', 'compile_failed']);

function describeCompileEvent(e: BusEvent): string {
  switch (e.type) {
    case 'compile_started': {
      const scen = e.data.eval_scenarios;
      return `max_rounds=${readNumber(e.data, 'max_rounds') ?? '—'} · scenarios=${Array.isArray(scen) ? scen.length : '—'} · task_type=${readString(e.data, 'task_type') ?? '—'}`;
    }
    case 'mcts_node_expanded':
      return `R${readNumber(e.data, 'round_idx') ?? '?'} ${mutationName(readString(e.data, 'mutation_summary') ?? '')}`;
    case 'compile_completed':
      return `rounds=${readNumber(e.data, 'rounds_completed') ?? '—'} · stop=${readString(e.data, 'stop_reason') ?? '—'} · nodes=${readNumber(e.data, 'nodes_evaluated') ?? '—'}`;
    case 'compile_failed':
      return readString(e.data, 'error') ?? 'compile failed';
    default:
      return '';
  }
}

function MetaItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline gap-1.5 whitespace-nowrap">
      <span className="label-caps">{label}</span>
      <span className="font-mono text-xs text-ink">{children}</span>
    </div>
  );
}

export default function CompilerParetoLab() {
  const lab = useCompileSession();
  const { apiKey, bypassCache } = useConfig();
  const { health } = useHealth();
  const { scenarios } = useScenarios();
  const { setCandidates } = useWorkflowRegistry();
  // Recharts cannot measure a hidden container; render the chart only while Act 1 is shown.
  const visible = useNavigation().active === 'compiler';
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportRequested, setExportRequested] = useState(false);

  const session = lab.session;
  const nodes = useMemo<MCTSNodeRecord[]>(() => session?.nodes ?? [], [session]);
  const paretoIds = useMemo<ReadonlySet<string>>(
    () => new Set(session?.pareto_node_ids ?? nodes.filter((n) => n.is_pareto_optimal === true).map((n) => n.node_id)),
    [session, nodes],
  );
  const bestId = session?.best_node_id ?? null;

  const selected = useMemo(() => {
    const byId = new Map(nodes.map((n) => [n.node_id, n]));
    if (selectedId && byId.has(selectedId)) return byId.get(selectedId) ?? null;
    if (bestId && byId.has(bestId)) return byId.get(bestId) ?? null;
    return [...nodes].sort((a, b) => b.round_idx - a.round_idx)[0] ?? null;
  }, [nodes, selectedId, bestId]);

  const baseline = useMemo(() => baselineCost(nodes), [nodes]);

  useEffect(() => {
    if (!session) return;
    setCandidates(
      nodes.map((n) => ({
        sessionId: session.session_id,
        nodeId: n.node_id,
        roundIdx: n.round_idx,
        workflowId: n.workflow_spec.workflow_id,
        spec: n.workflow_spec,
        isPareto: paretoIds.has(n.node_id),
        isBest: n.node_id === bestId,
        mutation: n.round_idx === 0 ? 'baseline' : mutationName(n.mutation_summary),
      })),
    );
  }, [session, nodes, paretoIds, bestId, setCandidates]);

  const start = (request: CompileStartRequest) => {
    setSelectedId(null);
    void lab.startLive(request, apiKey || null);
  };

  const compiling = lab.source === 'live' && !!session && !lab.isTerminal;
  const keyHint = health && !health.api_key_configured && !apiKey ? 'The backend reports no server GEMINI_API_KEY. Add a key under Config, or the live compile may fail.' : null;
  const pareto = session?.pareto ?? null;
  const fallbacks = readNumber(pareto, 'expansion_fallbacks');
  const compileEvents = lab.stream.events.filter((e) => COMPILE_EVENT_TYPES.has(e.type));
  const runEventCount = lab.stream.events.length - compileEvents.length;

  return (
    <div className="space-y-3">
      <CompileLaunchPanel
        scenarios={scenarios}
        starting={lab.starting}
        compiling={compiling}
        prewarmLoading={lab.prewarm === 'loading'}
        bypassCache={bypassCache}
        onStart={start}
        onLoadPrewarmed={() => {
          setSelectedId(null);
          lab.loadPrewarmed();
        }}
        keyHint={keyHint}
      />

      {lab.startError ? (
        <Notice tone="block" role="alert" title="Compile could not start">
          {describeError(lab.startError)}
        </Notice>
      ) : null}
      {lab.prewarm === 'error' ? (
        <Notice tone="block" title="Pre-warmed snapshot failed to load" action={<Button size="sm" onClick={lab.loadPrewarmed}>Retry</Button>}>
          {describeError(lab.prewarmError)}
        </Notice>
      ) : null}
      {lab.prewarm === 'missing' && lab.source !== 'live' ? (
        <Notice
          title="No pre-warmed snapshot on this backend"
          action={
            <Button size="sm" onClick={lab.loadPrewarmed}>
              Retry
            </Button>
          }
        >
          <span className="font-mono">GET /api/compile/prewarmed</span> returned 404: the fixture has not been generated. Start a live MCTS
          compile instead.
        </Notice>
      ) : null}

      {session ? (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-b border-line px-0.5 pb-2.5">
          <div className="flex items-center gap-2">
            <StatusTag label={session.status} tone={runStatusTone(session.status)} pulse={compiling} />
            <StatusTag label={lab.source === 'prewarmed' ? 'Pre-warmed snapshot' : 'Live session'} tone="neutral" plain />
          </div>
          <MetaItem label="Session">
            <Hash value={session.session_id} head={20} tail={6} copy label="session id" />
          </MetaItem>
          <MetaItem label="Nodes">{nodes.length}</MetaItem>
          {readNumber(pareto, 'rounds_completed') !== null ? <MetaItem label="Rounds">{readNumber(pareto, 'rounds_completed')}</MetaItem> : null}
          {readString(pareto, 'stop_reason') ? <MetaItem label="Stop">{readString(pareto, 'stop_reason')}</MetaItem> : null}
          {fallbacks !== null ? (
            <MetaItem label="Expansion fallbacks">
              <span className={fallbacks > 0 ? 'text-warn' : ''}>{fallbacks > 0 ? `${fallbacks} FALLBACK` : '0'}</span>
            </MetaItem>
          ) : null}
          {session.task_spec ? <MetaItem label="task_type">{session.task_spec.task_type}</MetaItem> : null}
          <div className="ml-auto flex items-center gap-3">
            {lab.source === 'live' ? (
              <>
                <StreamIndicator status={lab.stream.status} detail={lab.stream.lastError} />
                <span className="num text-2xs text-muted" title="Evaluation-run events (step_executed, policy_blocked, …) on this session stream">
                  {compileEvents.length} compile · {runEventCount} eval events
                </span>
                <Button size="sm" variant="ghost" onClick={lab.refresh} icon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}>
                  Refresh
                </Button>
              </>
            ) : (
              <span className="font-mono text-2xs text-muted">updated {formatDateTime(session.updated_at)}</span>
            )}
          </div>
        </div>
      ) : null}

      {session?.error ? (
        <Notice tone="block" role="alert" title={`Compile ${session.status.toLowerCase()}`}>
          {session.error}
        </Notice>
      ) : null}
      {lab.refreshError ? (
        <Notice tone="warn" title="Session refresh failed; showing the last snapshot">
          {describeError(lab.refreshError)}
          {lab.lastRefreshAt ? ` · last update ${formatClock(new Date(lab.lastRefreshAt).toISOString())}` : ''}
        </Notice>
      ) : null}

      {!session ? (
        <Region title="MCTS evolution" index="1.1">
          <EmptyState title={lab.prewarm === 'loading' ? 'Checking for a pre-warmed compile snapshot…' : 'No compile session loaded'}>
            Load the pre-warmed Gemini run or start a live MCTS compile. Rounds, Pareto candidates and the winning workflow appear here as the
            backend reports them.
          </EmptyState>
        </Region>
      ) : (
        <>
          <Region
            title="MCTS evolution"
            index="1.1"
            meta={nodes.length ? `${nodes.length} candidates · ${paretoIds.size} on Pareto front` : undefined}
          >
            {nodes.length === 0 ? (
              <EmptyState title={compiling ? 'Parsing the task and evaluating the Round-0 baseline…' : 'This session has no evaluated nodes.'}>
                {compiling ? 'Nodes appear as mcts_node_expanded events arrive.' : null}
              </EmptyState>
            ) : (
              <div className="bg-[#fbfcfd]">
                <MCTSEvolutionTree nodes={nodes} paretoIds={paretoIds} bestId={bestId} selectedId={selected?.node_id ?? null} onSelect={setSelectedId} />
              </div>
            )}
          </Region>

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
            <Region title="Mutation timeline" index="1.2" className="xl:col-span-7" meta="round-by-round MAST-targeted mutations">
              {nodes.length === 0 ? (
                <EmptyState title="No rounds evaluated yet." />
              ) : (
                <MutationTimeline nodes={nodes} paretoIds={paretoIds} bestId={bestId} selectedId={selected?.node_id ?? null} onSelect={setSelectedId} />
              )}
            </Region>

            <Region title="Pareto front" index="1.3" className="xl:col-span-5" meta="cost per run × pass rate">
              {nodes.length === 0 ? (
                <EmptyState title="No candidates to plot yet." />
              ) : !visible ? (
                <div className="h-[300px]" />
              ) : (
                <ParetoChart nodes={nodes} paretoIds={paretoIds} bestId={bestId} selectedId={selected?.node_id ?? null} onSelect={setSelectedId} />
              )}
              {selected ? (
                <DeployBar
                  sessionId={session.session_id}
                  node={selected}
                  isBest={selected.node_id === bestId}
                  onInspect={() => {
                    setExportRequested(true);
                    setExportOpen(true);
                  }}
                />
              ) : null}
              {lab.source === 'live' && compileEvents.length > 0 ? (
                <details className="border-t border-line">
                  <summary className="cursor-pointer px-3 py-2 text-xs text-ink-2 hover:text-ink">Compile event log · {compileEvents.length}</summary>
                  <ol className="scroll-thin max-h-48 overflow-y-auto border-t border-line px-3 py-1.5">
                    {compileEvents.map((e) => (
                      <li key={e.seq} className="flex gap-3 py-0.5 font-mono text-2xs">
                        <span className="text-faint">{formatClock(e.timestamp)}</span>
                        <span className={e.type === 'compile_failed' ? 'text-block' : e.type === 'compile_completed' ? 'text-pass' : 'text-ink'}>{e.type}</span>
                        <span className="truncate text-muted">{describeCompileEvent(e)}</span>
                      </li>
                    ))}
                  </ol>
                </details>
              ) : null}
            </Region>
          </div>

          {selected ? (
            <Region title="Candidate inspector" index="1.4" meta={selected.workflow_spec.workflow_id}>
              <WorkflowNodeInspector
                node={selected}
                isPareto={paretoIds.has(selected.node_id)}
                isBest={selected.node_id === bestId}
                costVsBaseline={costReduction(selected, baseline)}
              />
            </Region>
          ) : null}
        </>
      )}

      {exportRequested && session && selected ? (
        <Suspense fallback={null}>
          <ExportInspector open={exportOpen} onClose={() => setExportOpen(false)} sessionId={session.session_id} nodeId={selected.node_id} />
        </Suspense>
      ) : null}
    </div>
  );
}
