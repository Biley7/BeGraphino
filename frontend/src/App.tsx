import { lazy, Suspense, useCallback, useMemo, useState } from 'react';
import { ControlBar } from './components/shell/ControlBar';
import { Spinner } from './components/ui/Button';
import { ConfigProvider, HealthProvider, WorkflowRegistryProvider } from './state/Providers';
import { NavigationContext, type NavigationState, type WorkspaceId } from './state/contexts';

const CompilerParetoLab = lazy(() => import('./components/CompilerParetoLab'));
const RuntimeChaosPlane = lazy(() => import('./components/RuntimeChaosPlane'));

function WorkspaceFallback({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-2 px-1 py-10 text-sm text-muted">
      <Spinner /> Loading {label}…
    </div>
  );
}

/**
 * Workspaces are lazy-loaded on first visit and then kept mounted (hidden when inactive) so a
 * running compile stream or run poll is not torn down by switching tabs.
 */
export function App() {
  const [active, setActive] = useState<WorkspaceId>('compiler');
  const [visited, setVisited] = useState<Record<WorkspaceId, boolean>>({ compiler: true, runtime: false });

  const navigate = useCallback((id: WorkspaceId) => {
    setActive(id);
    setVisited((prev) => (prev[id] ? prev : { ...prev, [id]: true }));
    window.scrollTo({ top: 0 });
  }, []);
  const nav = useMemo<NavigationState>(() => ({ active, navigate }), [active, navigate]);

  return (
    <ConfigProvider>
      <HealthProvider>
        <WorkflowRegistryProvider>
          <NavigationContext.Provider value={nav}>
            <div className="flex min-h-screen flex-col">
              <ControlBar />
              <main className="mx-auto w-full max-w-[1680px] flex-1 px-4 py-4 lg:px-6">
                {(['compiler', 'runtime'] as const).map((id) =>
                  visited[id] ? (
                    <div key={id} role="tabpanel" id={`ws-panel-${id}`} aria-labelledby={`ws-tab-${id}`} hidden={active !== id}>
                      <Suspense fallback={<WorkspaceFallback label={id === 'compiler' ? 'Compiler & Pareto Lab' : 'Governed Runtime'} />}>
                        {id === 'compiler' ? <CompilerParetoLab /> : <RuntimeChaosPlane />}
                      </Suspense>
                    </div>
                  ) : null,
                )}
              </main>
            </div>
          </NavigationContext.Provider>
        </WorkflowRegistryProvider>
      </HealthProvider>
    </ConfigProvider>
  );
}

export default App;
