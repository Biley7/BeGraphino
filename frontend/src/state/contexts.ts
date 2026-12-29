import { createContext, useContext } from 'react';
import type { AgentCard, HealthResponse, SandboxHealth, WorkflowSpec } from '../types/api';
import type { ApiError } from '../lib/api';

// --------------------------------------------------------------------------- config (BYOK)
export interface ConfigState {
  /** Gemini key held only in React memory; never persisted, logged or put in URLs. */
  apiKey: string;
  setApiKey: (value: string) => void;
  clearApiKey: () => void;
  /** Sent as `bypass_cache` in CompileStartRequest / RunExecuteRequest bodies. */
  bypassCache: boolean;
  setBypassCache: (value: boolean) => void;
}

export const ConfigContext = createContext<ConfigState | null>(null);

export function useConfig(): ConfigState {
  const ctx = useContext(ConfigContext);
  if (!ctx) throw new Error('useConfig must be used inside ConfigProvider');
  return ctx;
}

// --------------------------------------------------------------------------- health
export type HealthStatus = 'connecting' | 'ok' | 'degraded' | 'offline';

export interface HealthState {
  status: HealthStatus;
  /** Last successful response (kept while offline so it can be shown as stale). */
  health: HealthResponse | null;
  /** Most recent sandbox view (health poll, /api/scenarios or a confirmed chaos update). */
  sandbox: SandboxHealth | null;
  sandboxAt: number | null;
  error: ApiError | null;
  lastSuccessAt: number | null;
  refresh: () => void;
  applySandbox: (sandbox: SandboxHealth) => void;
}

export const HealthContext = createContext<HealthState | null>(null);

export function useHealth(): HealthState {
  const ctx = useContext(HealthContext);
  if (!ctx) throw new Error('useHealth must be used inside HealthProvider');
  return ctx;
}

// --------------------------------------------------------------------------- workflow registry
/** A workflow candidate produced by a compile session that is loaded in this browser tab. */
export interface CompileCandidate {
  sessionId: string;
  nodeId: string;
  roundIdx: number;
  workflowId: string;
  spec: WorkflowSpec;
  isPareto: boolean;
  isBest: boolean;
  mutation: string;
}

export interface Deployment {
  sessionId: string;
  nodeId: string;
  workflowId: string;
  card: AgentCard;
  at: number;
}

export interface WorkflowRegistryState {
  candidates: CompileCandidate[];
  setCandidates: (candidates: CompileCandidate[]) => void;
  /** Known specs by workflow_id (compile candidates + export bundles). */
  specFor: (workflowId: string | null | undefined) => WorkflowSpec | null;
  registerSpec: (spec: WorkflowSpec) => void;
  lastDeployment: Deployment | null;
  recordDeployment: (deployment: Deployment) => void;
}

export const WorkflowRegistryContext = createContext<WorkflowRegistryState | null>(null);

export function useWorkflowRegistry(): WorkflowRegistryState {
  const ctx = useContext(WorkflowRegistryContext);
  if (!ctx) throw new Error('useWorkflowRegistry must be used inside WorkflowRegistryProvider');
  return ctx;
}

// --------------------------------------------------------------------------- navigation
export type WorkspaceId = 'compiler' | 'runtime';

export interface NavigationState {
  active: WorkspaceId;
  navigate: (id: WorkspaceId) => void;
}

export const NavigationContext = createContext<NavigationState | null>(null);

export function useNavigation(): NavigationState {
  const ctx = useContext(NavigationContext);
  if (!ctx) throw new Error('useNavigation must be used inside the app shell');
  return ctx;
}
