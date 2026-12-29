import { useState } from 'react';
import { ArrowRight, FileCode2, Rocket } from 'lucide-react';
import { api, describeError } from '../../lib/api';
import { formatPct, formatUsd, shortNodeId } from '../../lib/format';
import type { AgentCard, MCTSNodeRecord } from '../../types/api';
import { useHealth, useNavigation, useWorkflowRegistry } from '../../state/contexts';
import { Button } from '../ui/Button';
import { Notice } from '../ui/Notice';

type DeployState =
  | { phase: 'idle' }
  | { phase: 'confirm' }
  | { phase: 'deploying' }
  | { phase: 'done'; card: AgentCard; nodeId: string; workflowId: string }
  | { phase: 'error'; error: unknown; nodeId: string };

interface DeployBarProps {
  sessionId: string;
  node: MCTSNodeRecord;
  isBest: boolean;
  onInspect: () => void;
}

/** Export / deploy actions for the selected candidate. Deployment is confirmed before the POST. */
export function DeployBar({ sessionId, node, isBest, onInspect }: DeployBarProps) {
  const [state, setState] = useState<DeployState>({ phase: 'idle' });
  const { health, refresh } = useHealth();
  const { recordDeployment } = useWorkflowRegistry();
  const { navigate } = useNavigation();
  const currentDeployed = health?.deployed_workflow_id ?? null;
  const alreadyLive = currentDeployed === node.workflow_spec.workflow_id;

  // A result belongs to the node it was produced for; switching selection resets the bar.
  const view: DeployState =
    (state.phase === 'done' || state.phase === 'error') && state.nodeId !== node.node_id ? { phase: 'idle' } : state;

  const deploy = async () => {
    setState({ phase: 'deploying' });
    try {
      const card = await api.compileDeploy(sessionId, node.node_id);
      recordDeployment({ sessionId, nodeId: node.node_id, workflowId: node.workflow_spec.workflow_id, card, at: Date.now() });
      setState({ phase: 'done', card, nodeId: node.node_id, workflowId: node.workflow_spec.workflow_id });
      refresh();
    } catch (error) {
      setState({ phase: 'error', error, nodeId: node.node_id });
    }
  };

  return (
    <div className="space-y-2 border-t border-line px-3 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 text-xs">
          <span className="label-caps mr-2">Selected</span>
          <span className="num font-semibold">R{node.round_idx}</span>
          <span className="ml-1.5 font-mono text-ink-2" title={node.node_id}>
            {shortNodeId(node.node_id)}
          </span>
          <span className="ml-2 font-mono text-2xs text-muted">
            {formatPct(node.pass_rate)} · {formatUsd(node.total_cost_usd)}
            {isBest ? ' · winner' : ''}
          </span>
        </div>
        <div className="flex gap-1.5">
          <Button size="sm" onClick={onInspect} icon={<FileCode2 className="h-3.5 w-3.5" aria-hidden="true" />}>
            Inspect code &amp; A2A card
          </Button>
          {view.phase === 'confirm' ? null : (
            <Button
              size="sm"
              variant="primary"
              loading={view.phase === 'deploying'}
              onClick={() => setState({ phase: 'confirm' })}
              icon={<Rocket className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              Deploy to live runtime
            </Button>
          )}
        </div>
      </div>

      {view.phase === 'confirm' ? (
        <Notice
          tone="warn"
          title="Replace the live deployed workflow?"
          action={
            <div className="flex gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => setState({ phase: 'idle' })}>
                Cancel
              </Button>
              <Button size="sm" variant="primary" onClick={deploy}>
                Confirm deploy
              </Button>
            </div>
          }
        >
          <span className="font-mono">POST /api/compile/…/deploy?node_id={shortNodeId(node.node_id)}</span> switches the workflow served at
          /.well-known/agent.json and used by default for governed runs from{' '}
          <span className="font-mono">{currentDeployed ?? 'unknown'}</span> to <span className="font-mono">{node.workflow_spec.workflow_id}</span>
          {alreadyLive ? ' (already the live workflow; this re-deploys it)' : ''}.
        </Notice>
      ) : null}

      {view.phase === 'done' ? (
        <Notice
          tone="pass"
          title={`Deployed ${view.workflowId}`}
          action={
            <Button size="sm" onClick={() => navigate('runtime')} icon={<ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />}>
              Open Act 2
            </Button>
          }
        >
          Backend returned AgentCard “{view.card.name}” v{view.card.version} with {view.card.skills.length} skills.
        </Notice>
      ) : null}

      {view.phase === 'error' ? (
        <Notice tone="block" role="alert" title="Deployment rejected" action={<Button size="sm" onClick={() => setState({ phase: 'confirm' })}>Retry</Button>}>
          {describeError(view.error)}
        </Notice>
      ) : null}
    </div>
  );
}
