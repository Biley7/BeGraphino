import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, api, isAbortError } from '../lib/api';
import type { HealthResponse, SandboxHealth, WorkflowSpec } from '../types/api';
import {
  ConfigContext,
  HealthContext,
  WorkflowRegistryContext,
  type CompileCandidate,
  type ConfigState,
  type Deployment,
  type HealthState,
  type HealthStatus,
  type WorkflowRegistryState,
} from './contexts';

const HEALTH_INTERVAL_MS = 10_000;

export function ConfigProvider({ children }: { children: ReactNode }) {
  const [apiKey, setApiKey] = useState('');
  const [bypassCache, setBypassCache] = useState(false);
  const clearApiKey = useCallback(() => setApiKey(''), []);
  const value = useMemo<ConfigState>(
    () => ({ apiKey, setApiKey, clearApiKey, bypassCache, setBypassCache }),
    [apiKey, bypassCache, clearApiKey],
  );
  return <ConfigContext.Provider value={value}>{children}</ConfigContext.Provider>;
}

interface HealthSnapshot {
  status: HealthStatus;
  health: HealthResponse | null;
  error: ApiError | null;
  lastSuccessAt: number | null;
}

export function HealthProvider({ children }: { children: ReactNode }) {
  const [snapshot, setSnapshot] = useState<HealthSnapshot>({ status: 'connecting', health: null, error: null, lastSuccessAt: null });
  const [sandboxOverride, setSandboxOverride] = useState<{ sandbox: SandboxHealth; at: number } | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let stopped = false;
    const tick = async () => {
      try {
        const health = await api.health(controller.signal);
        if (stopped) return;
        const ok = health.status === 'ok' && health.storage.ok === true;
        setSnapshot({ status: ok ? 'ok' : 'degraded', health, error: null, lastSuccessAt: Date.now() });
        setSandboxOverride(null);
      } catch (error) {
        if (stopped || isAbortError(error)) return;
        const apiError = error instanceof ApiError ? error : null;
        setSnapshot((prev) => ({ ...prev, status: 'offline', error: apiError }));
      } finally {
        if (!stopped) timer = window.setTimeout(tick, HEALTH_INTERVAL_MS);
      }
    };
    void tick();
    return () => {
      stopped = true;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [nonce]);

  const refresh = useCallback(() => setNonce((n) => n + 1), []);
  const applySandbox = useCallback((sandbox: SandboxHealth) => setSandboxOverride({ sandbox, at: Date.now() }), []);

  const value = useMemo<HealthState>(() => {
    const polled = snapshot.health?.sandbox ?? null;
    const useOverride = sandboxOverride && (!snapshot.lastSuccessAt || sandboxOverride.at >= snapshot.lastSuccessAt);
    return {
      ...snapshot,
      sandbox: useOverride ? sandboxOverride.sandbox : polled,
      sandboxAt: useOverride ? sandboxOverride.at : snapshot.lastSuccessAt,
      refresh,
      applySandbox,
    };
  }, [snapshot, sandboxOverride, refresh, applySandbox]);

  return <HealthContext.Provider value={value}>{children}</HealthContext.Provider>;
}

export function WorkflowRegistryProvider({ children }: { children: ReactNode }) {
  const [candidates, setCandidates] = useState<CompileCandidate[]>([]);
  const [extraSpecs, setExtraSpecs] = useState<Record<string, WorkflowSpec>>({});
  const [lastDeployment, setLastDeployment] = useState<Deployment | null>(null);

  const registerSpec = useCallback((spec: WorkflowSpec) => {
    setExtraSpecs((prev) => (prev[spec.workflow_id] ? prev : { ...prev, [spec.workflow_id]: spec }));
  }, []);

  const specFor = useCallback(
    (workflowId: string | null | undefined) => {
      if (!workflowId) return null;
      return candidates.find((c) => c.workflowId === workflowId)?.spec ?? extraSpecs[workflowId] ?? null;
    },
    [candidates, extraSpecs],
  );

  const value = useMemo<WorkflowRegistryState>(
    () => ({ candidates, setCandidates, specFor, registerSpec, lastDeployment, recordDeployment: setLastDeployment }),
    [candidates, specFor, registerSpec, lastDeployment],
  );
  return <WorkflowRegistryContext.Provider value={value}>{children}</WorkflowRegistryContext.Provider>;
}
