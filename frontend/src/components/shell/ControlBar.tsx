import { lazy, Suspense, useState } from 'react';
import { FileJson } from 'lucide-react';
import { BeGraphinoLogo } from '../../assets/BeGraphinoLogo';
import { API_BASE_URL } from '../../lib/api';
import { useHealth, useNavigation, type WorkspaceId } from '../../state/contexts';
import { Button } from '../ui/Button';
import { Tabs } from '../ui/Tabs';
import { ApiConfigPopover } from './ApiConfigPopover';
import { BackendHealth } from './BackendHealth';

const AgentCardDrawer = lazy(() => import('./AgentCardDrawer'));

const WORKSPACE_TABS: Array<{ id: WorkspaceId; act: string; title: string }> = [
  { id: 'compiler', act: 'Act 1', title: 'Compiler & Pareto Lab' },
  { id: 'runtime', act: 'Act 2', title: 'Governed Runtime & Chaos Plane' },
];

/** Always-visible header: brand, live backend health, workspace tabs, A2A card and config. */
export function ControlBar() {
  const { active, navigate } = useNavigation();
  const { health, status } = useHealth();
  const [cardOpen, setCardOpen] = useState(false);
  const [cardRequested, setCardRequested] = useState(false);

  const openCard = () => {
    setCardRequested(true);
    setCardOpen(true);
  };

  return (
    <header className="sticky top-0 z-30 border-b border-line-strong bg-surface/95 backdrop-blur-[2px]">
      <div className="mx-auto flex h-12 max-w-[1680px] items-center justify-between gap-4 px-4 lg:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <BeGraphinoLogo className="h-6 w-6 shrink-0 text-ink" />
          <div className="flex min-w-0 items-baseline gap-2.5">
            <span className="text-[15px] font-semibold tracking-[-0.01em] text-ink">BeGraphino</span>
            <span className="hidden truncate text-xs text-muted md:inline">MAST-Guided Workflow Compiler &amp; Governed Runtime</span>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="hidden sm:block">
            <BackendHealth />
          </div>
          <div className="h-5 w-px bg-line" aria-hidden="true" />
          <Button size="sm" variant="ghost" onClick={openCard} icon={<FileJson className="h-3.5 w-3.5" aria-hidden="true" />}>
            A2A Card
          </Button>
          <ApiConfigPopover />
        </div>
      </div>
      <div className="mx-auto flex max-w-[1680px] items-end justify-between gap-4 px-4 lg:px-6">
        <Tabs<WorkspaceId>
          idPrefix="ws"
          label="Workspaces"
          value={active}
          onChange={navigate}
          size="md"
          className="-ml-3"
          items={WORKSPACE_TABS.map((t) => ({
            id: t.id,
            label: (
              <span className="flex items-baseline gap-2">
                <span className="num text-2xs font-normal text-faint">{t.act}</span>
                <span>{t.title}</span>
              </span>
            ),
          }))}
        />
        <div className="hidden h-10 items-center gap-4 font-mono text-2xs text-muted lg:flex">
          {status !== 'offline' && health ? (
            <span title="Workflow currently served by /.well-known/agent.json and used by default for runs">
              deployed <span className="text-ink-2">{health.deployed_workflow_id}</span>
            </span>
          ) : null}
          <span title="VITE_API_BASE_URL">{API_BASE_URL}</span>
        </div>
      </div>
      {cardRequested ? (
        <Suspense fallback={null}>
          <AgentCardDrawer open={cardOpen} onClose={() => setCardOpen(false)} />
        </Suspense>
      ) : null}
    </header>
  );
}
