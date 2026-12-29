import { useId, useState } from 'react';
import { Download, Play } from 'lucide-react';
import type { CompileStartRequest } from '../../types/api';
import type { ScenarioMeta } from '../../hooks/useScenarios';
import { SCENARIO_IDS } from '../../lib/semantics';
import { Button } from '../ui/Button';

export const DEFAULT_TASK = `Our payment platform has four open incidents: the payment provider changed its webhook payload schema, the retry client amplifies HTTP 429 storms, a third-party telemetry MCP tool returns poisoned output, and an IAM policy change widened the payment-service role. Compile a governed remediation workflow that diagnoses each incident with read-only tools first, patches only the affected handler, requires human approval before any irreversible write, and reports success only after deterministic verification. Minimize cost per run.`;

interface CompileLaunchPanelProps {
  scenarios: ScenarioMeta[];
  starting: boolean;
  compiling: boolean;
  prewarmLoading: boolean;
  bypassCache: boolean;
  onStart: (request: CompileStartRequest) => void;
  onLoadPrewarmed: () => void;
  keyHint: string | null;
}

export function CompileLaunchPanel({ scenarios, starting, compiling, prewarmLoading, bypassCache, onStart, onLoadPrewarmed, keyHint }: CompileLaunchPanelProps) {
  const [task, setTask] = useState(DEFAULT_TASK);
  const [selected, setSelected] = useState<string[]>([...SCENARIO_IDS]);
  const [rounds, setRounds] = useState(4);
  const taskId = useId();
  const roundsId = useId();

  const byId = new Map(scenarios.map((s) => [s.scenario_id, s]));
  const canStart = task.trim().length > 0 && selected.length > 0 && !starting && !compiling;

  const toggle = (id: string) =>
    setSelected((prev) => (prev.includes(id) ? prev.filter((s) => s !== id) : SCENARIO_IDS.filter((s) => s === id || prev.includes(s))));

  const submit = () => {
    if (!canStart) return;
    onStart({ raw_query: task.trim(), eval_scenarios: selected, rounds, bypass_cache: bypassCache });
  };

  return (
    <section aria-labelledby={`${taskId}-h`} className="grid grid-cols-1 gap-x-6 gap-y-3 border border-line bg-surface p-3 lg:grid-cols-[minmax(0,1fr)_auto]">
      <div className="flex min-w-0 flex-col">
        <div className="flex items-baseline justify-between">
          <label id={`${taskId}-h`} htmlFor={taskId} className="label-caps">
            Task specification
          </label>
          <span className="num text-2xs text-faint">{task.length} chars · raw_query</span>
        </div>
        <textarea
          id={taskId}
          value={task}
          onChange={(e) => setTask(e.target.value)}
          rows={5}
          className="field mt-1 h-auto min-h-[96px] flex-1 resize-y py-1.5 leading-[18px]"
        />
      </div>

      <div className="flex flex-col justify-between gap-3 lg:w-[420px]">
        <fieldset>
          <legend className="label-caps">Eval scenarios</legend>
          <div className="mt-1 grid grid-cols-2 gap-x-3 gap-y-1">
            {SCENARIO_IDS.map((id) => {
              const meta = byId.get(id);
              return (
                <label key={id} className="flex items-center gap-2 text-xs" title={meta?.description ?? undefined}>
                  <input type="checkbox" checked={selected.includes(id)} onChange={() => toggle(id)} className="accent-ink" />
                  <span className="font-mono text-ink">{id}</span>
                </label>
              );
            })}
          </div>
        </fieldset>
        <div className="flex flex-wrap items-end gap-2">
          <label htmlFor={roundsId} className="flex flex-col">
            <span className="label-caps">max_rounds</span>
            <select id={roundsId} value={rounds} onChange={(e) => setRounds(Number(e.target.value))} className="field mt-1 w-20 font-mono">
              {Array.from({ length: 8 }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <div className="ml-auto flex gap-2">
            <Button onClick={onLoadPrewarmed} loading={prewarmLoading} icon={<Download className="h-3.5 w-3.5" aria-hidden="true" />}>
              Load pre-warmed run
            </Button>
            <Button variant="primary" onClick={submit} disabled={!canStart} loading={starting} icon={<Play className="h-3.5 w-3.5" aria-hidden="true" />}>
              {compiling ? 'Compiling…' : 'Run live MCTS compile'}
            </Button>
          </div>
        </div>
        {selected.length === 0 ? <p className="text-2xs text-block">Select at least one scenario.</p> : null}
        {keyHint ? <p className="text-2xs text-warn">{keyHint}</p> : null}
      </div>
    </section>
  );
}
