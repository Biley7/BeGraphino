import { useEffect, useMemo, useState } from 'react';
import { RefreshCw, Send } from 'lucide-react';
import { API_BASE_URL, ApiError, api, describeError, isAbortError } from '../../lib/api';
import { isObject, readBoolean, readNumber, readObject, readString } from '../../lib/guards';
import { prettyJson } from '../../lib/format';
import { SCENARIO_IDS, runStatusTone } from '../../lib/semantics';
import type { A2ATaskRequest, A2ATaskResponse, AgentCard, JsonObject } from '../../types/api';
import { useWorkflowRegistry } from '../../state/contexts';
import { Button } from '../ui/Button';
import { CodeView } from '../ui/CodeView';
import { CopyButton } from '../ui/CopyButton';
import { Drawer } from '../ui/Drawer';
import { Hash, KeyValueGrid } from '../ui/Hash';
import { EmptyState, Notice } from '../ui/Notice';
import { StatusTag } from '../ui/StatusTag';
import { Tabs } from '../ui/Tabs';

type Tab = 'card' | 'invoke';

type CardState =
  | { phase: 'loading' }
  | { phase: 'ready'; card: AgentCard; json: string; fetchedAt: number }
  | { phase: 'error'; error: unknown };

function CardView({ card, json }: { card: AgentCard; json: string }) {
  const [workflowSkill, ...nodeSkills] = card.skills;
  return (
    <div className="space-y-4 p-4">
      <KeyValueGrid
        rows={[
          ['Name', <span className="font-medium">{card.name}</span>],
          ['Version', <span className="font-mono">{card.version}</span>],
          ['URL', <span className="font-mono break-all">{card.url}</span>],
          ['Description', card.description || <span className="text-faint">—</span>],
          [
            'Capabilities',
            <span className="flex flex-wrap gap-x-3 font-mono">
              {Object.entries(card.capabilities).map(([k, v]) => (
                <span key={k}>
                  {k}=<span className={v === true ? 'text-pass' : 'text-muted'}>{JSON.stringify(v)}</span>
                </span>
              ))}
            </span>,
          ],
          ['Authentication', <span className="font-mono">{JSON.stringify(card.authentication)}</span>],
        ]}
      />
      <div>
        <h3 className="label-caps pb-1.5">Skills · {card.skills.length}</h3>
        {card.skills.length === 0 ? (
          <p className="text-xs text-muted">The card advertises no skills.</p>
        ) : (
          <div className="border border-line">
            <table className="data-table">
              <thead>
                <tr>
                  <th>id</th>
                  <th>name</th>
                  <th>description</th>
                </tr>
              </thead>
              <tbody>
                {[workflowSkill, ...nodeSkills].map((s) => (
                  <tr key={s.id}>
                    <td className="font-mono whitespace-nowrap">{s.id}</td>
                    <td className="whitespace-nowrap">{s.name}</td>
                    <td className="text-ink-2">{s.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div>
        <div className="flex items-center justify-between pb-1.5">
          <h3 className="label-caps">agent.json</h3>
          <CopyButton text={json} label="Copy JSON" />
        </div>
        <CodeView code={json} language="json" label="Agent Card JSON" maxHeight="360px" />
      </div>
    </div>
  );
}

function A2AResult({ response }: { response: A2ATaskResponse }) {
  const error = response.error ?? null;
  const result = response.result ?? null;
  if (error) {
    return (
      <Notice tone="block" title={`JSON-RPC error ${readNumber(error, 'code') ?? ''}`.trim()}>
        {readString(error, 'message') ?? prettyJson(error)}
      </Notice>
    );
  }
  if (!result) return <Notice title="Response carried neither result nor error." />;
  const status = readObject(result, 'status');
  const state = readString(status, 'state');
  const metadata = readObject(result, 'metadata');
  const evidence = readObject(metadata, 'evidence');
  const runStatus = readString(metadata, 'run_status');
  const chainValid = readBoolean(evidence, 'chain_valid');
  const message = readObject(status, 'message');
  const parts = message?.parts;
  const text = Array.isArray(parts) ? parts.map((p) => (isObject(p) ? readString(p, 'text') : null)).filter(Boolean).join(' ') : null;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {state ? <StatusTag label={`task ${state}`} tone={state === 'completed' ? 'pass' : state === 'input-required' ? 'warn' : 'block'} /> : null}
        {runStatus ? <StatusTag label={runStatus} tone={runStatusTone(runStatus)} /> : null}
        {chainValid !== null ? <StatusTag label={chainValid ? 'Chain valid' : 'Tamper detected'} tone={chainValid ? 'pass' : 'block'} /> : null}
      </div>
      <KeyValueGrid
        rows={[
          ['Message', text || <span className="text-faint">—</span>],
          ['run_id', <Hash value={readString(metadata, 'run_id')} head={16} tail={6} copy label="run id" />],
          ['workflow_id', <span className="font-mono">{readString(metadata, 'workflow_id') ?? '—'}</span>],
          ['Evidence head', <Hash value={readString(evidence, 'head_hash')} copy label="head hash" />],
          ['Evidence entries', <span className="num">{readNumber(evidence, 'entry_count') ?? '—'}</span>],
        ]}
      />
    </div>
  );
}

function InvokePanel() {
  const [scenario, setScenario] = useState<string>(SCENARIO_IDS[0]);
  const [taskId, setTaskId] = useState('');
  const [contextText, setContextText] = useState('{}');
  const [requestId] = useState(() => `ui-${crypto.randomUUID()}`);
  const [phase, setPhase] = useState<'idle' | 'sending' | 'done' | 'error'>('idle');
  const [response, setResponse] = useState<{ data: A2ATaskResponse; raw: string } | null>(null);
  const [error, setError] = useState<unknown>(null);

  const parsedContext = useMemo<{ ok: true; value: JsonObject } | { ok: false; message: string }>(() => {
    try {
      const value: unknown = JSON.parse(contextText || '{}');
      return isObject(value) ? { ok: true, value } : { ok: false, message: 'task_context must be a JSON object' };
    } catch {
      return { ok: false, message: 'task_context is not valid JSON' };
    }
  }, [contextText]);

  const body = useMemo<A2ATaskRequest | null>(() => {
    if (!parsedContext.ok) return null;
    const params: JsonObject = { scenario_id: scenario, task_context: parsedContext.value };
    if (taskId.trim()) params.id = taskId.trim();
    return { jsonrpc: '2.0', id: requestId, method: 'tasks/send', params };
  }, [parsedContext, scenario, taskId, requestId]);

  const send = async () => {
    if (!body || phase === 'sending') return;
    setPhase('sending');
    setError(null);
    setResponse(null);
    try {
      const result = await api.a2aSend(body);
      setResponse(result);
      setPhase('done');
    } catch (e) {
      setError(e);
      setPhase('error');
    }
  };

  return (
    <div className="space-y-4 p-4">
      <p className="text-xs text-ink-2">
        <span className="font-mono">POST {API_BASE_URL}/a2a/tasks/send</span> runs the currently deployed workflow on an isolated clone of the
        live sandbox and returns when the governed run settles. With a live Gemini backend this consumes model quota.
      </p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="label-caps">params.scenario_id</span>
          <select value={scenario} onChange={(e) => setScenario(e.target.value)} className="field mt-1 font-mono">
            {SCENARIO_IDS.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="label-caps">params.id (optional)</span>
          <input value={taskId} onChange={(e) => setTaskId(e.target.value)} maxLength={128} placeholder="server generates task-…" className="field mt-1 font-mono" />
        </label>
      </div>
      <label className="block">
        <span className="label-caps">params.task_context</span>
        <textarea
          value={contextText}
          onChange={(e) => setContextText(e.target.value)}
          rows={3}
          spellCheck={false}
          aria-invalid={!parsedContext.ok}
          className="field mt-1 h-auto py-1.5 font-mono"
        />
        {!parsedContext.ok ? <span className="mt-1 block text-2xs text-block">{parsedContext.message}</span> : null}
      </label>
      <div>
        <h3 className="label-caps pb-1.5">Request body</h3>
        <CodeView code={body ? prettyJson(body) : '—'} language="json" label="A2A request" maxHeight="200px" />
      </div>
      <div className="flex items-center gap-2">
        <Button variant="primary" onClick={send} disabled={!body} loading={phase === 'sending'} icon={<Send className="h-3.5 w-3.5" aria-hidden="true" />}>
          {phase === 'sending' ? 'Waiting for run to settle' : 'Send tasks/send'}
        </Button>
        <span className="font-mono text-2xs text-muted">id {requestId.slice(0, 15)}…</span>
      </div>
      {phase === 'error' ? (
        <Notice tone="block" title="A2A request failed" role="alert">
          {describeError(error)}
        </Notice>
      ) : null}
      {response ? (
        <div className="space-y-3 border-t border-line pt-3">
          <h3 className="label-caps">Response</h3>
          <A2AResult response={response.data} />
          <CodeView code={prettyJson(response.data)} language="json" label="A2A response" maxHeight="320px" />
        </div>
      ) : null}
    </div>
  );
}

export default function AgentCardDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>('card');
  const [state, setState] = useState<CardState>({ phase: 'loading' });
  const [nonce, setNonce] = useState(0);
  const { lastDeployment } = useWorkflowRegistry();
  const deploymentAt = lastDeployment?.at ?? 0;

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    api
      .agentCard(controller.signal)
      .then(({ data }) => setState({ phase: 'ready', card: data, json: prettyJson(data), fetchedAt: Date.now() }))
      .catch((error: unknown) => {
        if (!isAbortError(error)) setState({ phase: 'error', error });
      });
    return () => controller.abort();
  }, [open, nonce, deploymentAt]);

  const reload = () => {
    setState({ phase: 'loading' });
    setNonce((n) => n + 1);
  };

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="A2A Agent Card"
      subtitle={<span className="font-mono">GET {API_BASE_URL}/.well-known/agent.json · live deployed workflow</span>}
    >
      <div className="flex items-center justify-between border-b border-line px-4">
        <Tabs<Tab>
          idPrefix="a2a"
          label="Agent card views"
          value={tab}
          onChange={setTab}
          items={[
            { id: 'card', label: 'Agent Card' },
            { id: 'invoke', label: 'Invoke tasks/send' },
          ]}
        />
        {tab === 'card' ? (
          <Button size="sm" variant="ghost" onClick={reload} loading={state.phase === 'loading'} icon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}>
            Reload
          </Button>
        ) : null}
      </div>
      <div role="tabpanel" id={`a2a-panel-${tab}`} aria-labelledby={`a2a-tab-${tab}`}>
        {tab === 'card' ? (
          state.phase === 'loading' ? (
            <EmptyState title="Fetching agent card…" />
          ) : state.phase === 'error' ? (
            <div className="p-4">
              <Notice
                tone="block"
                title={state.error instanceof ApiError && state.error.kind === 'network' ? 'Backend unreachable' : 'Agent card unavailable'}
                action={
                  <Button size="sm" onClick={reload}>
                    Retry
                  </Button>
                }
              >
                {describeError(state.error)}
              </Notice>
            </div>
          ) : (
            <CardView card={state.card} json={state.json} />
          )
        ) : (
          <InvokePanel />
        )}
      </div>
    </Drawer>
  );
}
