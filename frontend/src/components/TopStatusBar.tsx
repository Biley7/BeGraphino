import { BeGraphinoLogo } from '../assets/BeGraphinoLogo';
import { API_CONFIG } from '../lib/apiConfig';
import type { TopStatusItem } from '../types/ui';
import { StatusBadge } from './StatusBadge';

const INITIAL_STATUS_ITEMS: TopStatusItem[] = [
  {
    key: 'compiler',
    label: 'Compiler',
    value: 'PENDING BACKEND',
    tone: 'neutral',
  },
  {
    key: 'runtime',
    label: 'Runtime',
    value: 'PENDING BACKEND',
    tone: 'neutral',
  },
  {
    key: 'governance',
    label: 'Governance',
    value: 'NOT CONNECTED',
    tone: 'neutral',
  },
  {
    key: 'api',
    label: 'API',
    value: 'NOT CONNECTED',
    tone: 'neutral',
    detail: API_CONFIG.baseUrl,
  },
];

export function TopStatusBar() {
  return (
    <header className="border-b border-slate-300 bg-white">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-3 px-4 py-3 lg:flex-row lg:items-center lg:justify-between lg:px-6">
        <div className="flex items-center gap-3">
          <BeGraphinoLogo className="h-7 w-7 shrink-0 text-slate-900" />
          <div className="border-l border-slate-300 pl-3">
            <div className="flex items-center gap-2.5">
              <span className="text-sm font-semibold tracking-tight text-slate-950">
                BeGraphino
              </span>
              <span className="font-mono text-[11px] tracking-wider text-slate-500 uppercase">
                Control Tower // Phase A Shell
              </span>
            </div>
            <p className="text-xs text-slate-600">
              MAST-Guided Agentic Workflow Compiler &amp; Governed Runtime
            </p>
          </div>
        </div>

        <div
          className="grid grid-cols-2 gap-px border border-slate-300 bg-slate-300 sm:grid-cols-4"
          role="status"
          aria-label="Subsystem connection status"
        >
          {INITIAL_STATUS_ITEMS.map((item) => (
            <div
              key={item.key}
              className="flex flex-col justify-between gap-1 bg-white px-3 py-1.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[10px] font-medium tracking-widest text-slate-500 uppercase">
                  {item.label}
                </span>
                {item.detail ? (
                  <span
                    className="max-w-[130px] truncate font-mono text-[10px] text-slate-500"
                    title={item.detail}
                  >
                    {item.detail}
                  </span>
                ) : null}
              </div>
              <div>
                <StatusBadge label={item.value} tone={item.tone} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </header>
  );
}
