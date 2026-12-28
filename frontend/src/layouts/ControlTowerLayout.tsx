import type { ReactNode } from 'react';
import { GitBranch, ShieldAlert } from 'lucide-react';
import { API_CONFIG } from '../lib/apiConfig';
import type { WorkspaceAct } from '../types/ui';
import { TopStatusBar } from '../components/TopStatusBar';

interface ControlTowerLayoutProps {
  activeAct: WorkspaceAct;
  onSelectAct: (act: WorkspaceAct) => void;
  children: ReactNode;
}

const TABS: Array<{
  id: WorkspaceAct;
  code: string;
  title: string;
  subtitle: string;
}> = [
  {
    id: 'act1',
    code: 'ACT 1',
    title: 'Compiler & Pareto Lab',
    subtitle: 'TaskSpec • Typed Workflow IR • MCTS Search • Pareto Frontier • Tier Routing',
  },
  {
    id: 'act2',
    code: 'ACT 2',
    title: 'Governed Runtime & Chaos Control Plane',
    subtitle: 'Dual-Ledger • Artifact Pool • Signed MCP Firewall • MAST • Evidence Tape • Sandbox',
  },
];

export function ControlTowerLayout({
  activeAct,
  onSelectAct,
  children,
}: ControlTowerLayoutProps) {
  return (
    <div className="flex min-h-screen flex-col bg-[#F8FAFC] text-slate-900">
      <TopStatusBar />

      <nav className="border-b border-slate-300 bg-slate-100/80" aria-label="Primary Workspace Acts">
        <div className="mx-auto grid max-w-[1600px] grid-cols-1 divide-y divide-slate-300 px-0 sm:grid-cols-2 sm:divide-x sm:divide-y-0 lg:px-6">
          {TABS.map((tab) => {
            const selected = activeAct === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onSelectAct(tab.id)}
                aria-current={selected ? 'page' : undefined}
                className={`flex items-start gap-3 px-4 py-3 text-left transition-colors ${
                  selected
                    ? 'border-b-2 border-b-slate-950 bg-white text-slate-950'
                    : 'bg-slate-100/60 text-slate-600 hover:bg-white/70 hover:text-slate-900'
                }`}
              >
                {tab.id === 'act1' ? (
                  <GitBranch className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                ) : (
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                )}
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] font-semibold tracking-widest text-slate-500">
                      {tab.code}
                    </span>
                    <span className="text-xs font-semibold tracking-wide uppercase">
                      {tab.title}
                    </span>
                  </div>
                  <p className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
                    {tab.subtitle}
                  </p>
                </div>
              </button>
            );
          })}
        </div>
      </nav>

      <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-5 lg:px-6">{children}</main>

      <footer className="border-t border-slate-300 bg-white">
        <div className="mx-auto flex max-w-[1600px] flex-col gap-1 px-4 py-2.5 font-mono text-[11px] text-slate-500 sm:flex-row sm:items-center sm:justify-between lg:px-6">
          <span>
            PHASE A UI FOUNDATION • CONTRACT ISOLATION ACTIVE (NO SYNTHETIC TELEMETRY)
          </span>
          <span>
            API BASE: {API_CONFIG.baseUrl} • SSE: {API_CONFIG.documentedSsePattern} • A2A:{' '}
            {API_CONFIG.documentedA2aDiscovery}
          </span>
        </div>
      </footer>
    </div>
  );
}
