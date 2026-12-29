import { useId, useState } from 'react';
import { Play } from 'lucide-react';
import { api, describeError } from '../../lib/api';
import { formatClock } from '../../lib/format';
import { SCENARIO_IDS } from '../../lib/semantics';
import type { RunExecuteRequest, WorkflowSpec } from '../../types/api';
import type { ScenarioMeta } from '../../hooks/useScenarios';
import { useConfig, useWorkflowRegistry } from '../../state/contexts';
import { Button } from '../ui/Button';
import { Notice } from '../ui/Notice';

export interface LaunchedRun {
  runId: string;
  sessionId: string;
  scenarioId: string;
  workflowLabel: string;
  /** Spec sent with the request, when the launcher knew it. */
  spec: WorkflowSpec | null;
  mode: 'governed' | 'baseline';
  startedAt: number;
}

interface ExecutionLauncherProps {
  scenarios: ScenarioMeta[];
  deployedWorkflowId: string | null;
  offline: boolean;
  onLaunched: (run: LaunchedRun) => void;
}

/** `POST /api/runs/execute?background=true` with a RunExecuteRequest built from the selection. */
export function ExecutionLauncher({ scenarios, deployedWorkflowId, offline, onLaunched }: ExecutionLauncherProps) {
  const { candidates, specFor } = useWorkflowRegistry();
  const { apiKey, bypassCache } = useConfig();
  const [scenarioId, setScenarioId] = useState<string>(SCENARIO_IDS[0]);
  const [workflow, setWorkflow] = useState<string>('deployed');
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const scenarioSel = useId();
  const workflowSel = useId();

  const scenarioIds = scenarios.length ? scenarios.map((s) => s.scenario_id) : [...SCENARIO_IDS];
  const scenarioMeta = scenarios.find((s) => s.scenario_id === scenarioId);
  const candidate = workflow.startsWith('node:') ? candidates.find((c) => `node:${c.nodeId}` === workflow) ?? null : null;
  const effectiveWorkflow = workflow.startsWith('node:') && !candidate ? 'deployed' : workflow;

  const execute = async () => {
    if (starting) return;
    let body: RunExecuteRequest;
    let label: string;
    let spec: WorkflowSpec | null = null;
    let mode: 'governed' | 'baseline' = 'governed';
    if (effectiveWorkflow === 'baseline') {
      body = { scenario_id: scenarioId, mode: 'baseline', bypass_cache: bypassCache };
      label = 'Round-0 baseline';
      mode = 'baseline';
    } else if (candidate) {
      body = { scenario_id: scenarioId, workflow_spec: candidate.spec, mode: 'governed', bypass_cache: bypassCache };
      label = `R${candidate.roundIdx} ${candidate.mutation}`;
      spec = candidate.spec;
    } else {
      body = { scenario_id: scenarioId, mode: 'governed', bypass_cache: bypassCache };
      label = 'Deployed workflow';
      spec = specFor(deployedWorkflowId);
    }
    setStarting(true);
    setError(null);
    try {
      const response = await api.runsExecute(body, apiKey || null);
      onLaunched({ runId: response.run_id, sessionId: response.session_id, scenarioId, workflowLabel: label, spec, mode, startedAt: Date.now() });
    } catch (e) {
      setError(e);
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="space-y-2.5 px-3 py-2.5">
      <label htmlFor={scenarioSel} className="block">
        <span className="label-caps">Scenario</span>
        <select id={scenarioSel} value={scenarioId} onChange={(e) => setScenarioId(e.target.value)} className="field mt-1 font-mono">
          {scenarioIds.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
        {scenarioMeta?.description ? <span className="mt-1 block text-2xs text-muted">{scenarioMeta.description}</span> : null}
      </label>
      <label htmlFor={workflowSel} className="block">
        <span className="label-caps">Workflow</span>
        <select id={workflowSel} value={effectiveWorkflow} onChange={(e) => setWorkflow(e.target.value)} className="field mt-1 font-mono">
          <option value="deployed">deployed · {deployedWorkflowId ?? 'unknown'}</option>
          {candidates.length ? (
            <optgroup label="Candidates from the loaded compile session (sent as workflow_spec)">
              {[...candidates]
                .sort((a, b) => a.roundIdx - b.roundIdx)
                .map((c) => (
                  <option key={c.nodeId} value={`node:${c.nodeId}`}>
                    R{c.roundIdx} · {c.mutation} · {c.workflowId}
                    {c.isBest ? ' · winner' : c.isPareto ? ' · pareto' : ''}
                  </option>
                ))}
            </optgroup>
          ) : null}
          <option value="baseline">baseline · mode=baseline (Round-0 monolithic Titan)</option>
        </select>
      </label>
      <div className="flex items-center justify-between gap-2 pt-0.5">
        <span className="font-mono text-2xs text-muted">
          POST /api/runs/execute?background=true{apiKey ? ' · BYOK' : ''}
          {bypassCache ? ' · bypass_cache' : ''}
        </span>
        <Button variant="primary" onClick={execute} loading={starting} disabled={offline} icon={<Play className="h-3.5 w-3.5" aria-hidden="true" />}>
          Execute governed run
        </Button>
      </div>
      {error ? (
        <Notice tone="block" role="alert" title="Run was not started">
          {describeError(error)}
        </Notice>
      ) : null}
    </div>
  );
}

export function RunHistory({ runs, activeId, onSelect }: { runs: LaunchedRun[]; activeId: string | null; onSelect: (runId: string) => void }) {
  if (runs.length === 0) return null;
  return (
    <div className="border-t border-line">
      <div className="label-caps px-3 pt-2 pb-1">Runs this session · {runs.length}</div>
      <ul className="scroll-thin max-h-40 overflow-y-auto pb-1.5">
        {[...runs].reverse().map((r) => (
          <li key={r.runId}>
            <button
              type="button"
              onClick={() => onSelect(r.runId)}
              aria-current={r.runId === activeId || undefined}
              className={`flex w-full items-baseline gap-2 px-3 py-1 text-left font-mono text-2xs hover:bg-subtle ${r.runId === activeId ? 'bg-info-bg text-ink' : 'text-ink-2'}`}
            >
              <span className="text-faint">{formatClock(new Date(r.startedAt).toISOString()).slice(0, 8)}</span>
              <span>{r.scenarioId}</span>
              <span className="truncate text-muted">{r.workflowLabel}</span>
              <span className="ml-auto text-faint">{r.runId.slice(4, 12)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
