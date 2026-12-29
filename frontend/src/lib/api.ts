import type {
  A2ATaskRequest,
  A2ATaskResponse,
  AgentCard,
  ApprovalRequest,
  BusEvent,
  ChaosConfig,
  ChaosUpdateResponse,
  CompileSessionResponse,
  CompileStartRequest,
  CompileStartResponse,
  EvidenceChainResponse,
  ExportBundleResponse,
  HealthResponse,
  RunExecuteRequest,
  RunExecuteResponse,
  RunOutcome,
  RunStateResponse,
  ScenariosResponse,
  ValidationError,
} from '../types/api';
import { hasShape, isObject, parseBusEvent } from './guards';

const RAW_BASE = import.meta.env.VITE_API_BASE_URL;
export const API_BASE_URL = (
  typeof RAW_BASE === 'string' && RAW_BASE.trim() ? RAW_BASE.trim() : 'http://localhost:8000'
).replace(/\/+$/, '');

// --------------------------------------------------------------------------- errors
export type ApiErrorKind = 'http' | 'network' | 'parse' | 'contract' | 'aborted';

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly detail: string;
  readonly validation: ValidationError[] | null;
  readonly endpoint: string;

  constructor(init: {
    kind: ApiErrorKind;
    status: number | null;
    detail: string;
    endpoint: string;
    validation?: ValidationError[] | null;
  }) {
    super(`${init.endpoint}: ${init.detail}`);
    this.name = 'ApiError';
    this.kind = init.kind;
    this.status = init.status;
    this.detail = init.detail;
    this.endpoint = init.endpoint;
    this.validation = init.validation ?? null;
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof ApiError && error.kind === 'aborted';
}

/** Short operator-facing description of a failure (never includes request headers). */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.kind) {
      case 'network':
        return `Backend unreachable at ${API_BASE_URL}. ${error.detail}`;
      case 'http':
        return error.status ? `HTTP ${error.status} · ${error.detail}` : error.detail;
      default:
        return error.detail;
    }
  }
  if (error instanceof Error) return error.message;
  return 'Unexpected client error';
}

function isValidationList(value: unknown): value is ValidationError[] {
  return Array.isArray(value) && value.every((v) => hasShape(v, { msg: 'string', type: 'string', loc: 'array' }));
}

function errorDetail(status: number, statusText: string, body: unknown): { detail: string; validation: ValidationError[] | null } {
  if (isObject(body)) {
    const detail = body.detail;
    if (typeof detail === 'string' && detail) return { detail, validation: null };
    if (isValidationList(detail)) {
      const text = detail
        .map((d) => `${d.loc.filter((p) => p !== 'body').join('.') || 'request'}: ${d.msg}`)
        .join('; ');
      return { detail: text || 'request validation failed', validation: detail };
    }
  }
  return { detail: statusText || `request failed with status ${status}`, validation: null };
}

// --------------------------------------------------------------------------- transport
type QueryValue = string | number | boolean | null | undefined;

interface RequestOptions {
  method: 'GET' | 'POST';
  path: string;
  query?: Record<string, QueryValue>;
  body?: unknown;
  apiKey?: string | null;
  signal?: AbortSignal;
  guard: (value: unknown) => boolean;
}

export function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const url = new URL(path, `${API_BASE_URL}/`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null) url.searchParams.set(key, String(value));
  }
  return url.toString();
}

async function requestRaw<T>(opts: RequestOptions): Promise<{ data: T; raw: string }> {
  const endpoint = `${opts.method} ${opts.path}`;
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.apiKey) headers['X-Gemini-Api-Key'] = opts.apiKey;

  let response: Response;
  try {
    response = await fetch(buildUrl(opts.path, opts.query), {
      method: opts.method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    });
  } catch (error) {
    if (opts.signal?.aborted || (error instanceof DOMException && error.name === 'AbortError')) {
      throw new ApiError({ kind: 'aborted', status: null, detail: 'request cancelled', endpoint });
    }
    throw new ApiError({ kind: 'network', status: null, detail: 'Network request failed (CORS or connection refused).', endpoint });
  }

  let raw: string;
  try {
    raw = await response.text();
  } catch {
    if (opts.signal?.aborted) {
      throw new ApiError({ kind: 'aborted', status: response.status, detail: 'request cancelled', endpoint });
    }
    throw new ApiError({ kind: 'network', status: response.status, detail: 'Response body could not be read.', endpoint });
  }

  let parsed: unknown = undefined;
  if (raw.trim()) {
    try {
      parsed = JSON.parse(raw);
    } catch {
      parsed = undefined;
    }
  }

  if (!response.ok) {
    const { detail, validation } = errorDetail(response.status, response.statusText, parsed);
    throw new ApiError({ kind: 'http', status: response.status, detail, validation, endpoint });
  }
  if (parsed === undefined) {
    throw new ApiError({
      kind: 'parse',
      status: response.status,
      detail: raw.trim() ? 'Response is not valid JSON.' : 'Response body is empty.',
      endpoint,
    });
  }
  if (!opts.guard(parsed)) {
    throw new ApiError({
      kind: 'contract',
      status: response.status,
      detail: 'Response does not match the OpenAPI schema.',
      endpoint,
    });
  }
  return { data: parsed as T, raw };
}

async function request<T>(opts: RequestOptions): Promise<T> {
  return (await requestRaw<T>(opts)).data;
}

// --------------------------------------------------------------------------- response guards
const isSandboxHealth = (v: unknown) =>
  hasShape(v, { healthy: 'boolean', http_status: 'number', failing_scenarios: 'array', active_chaos: 'object', details: 'object' });

const guards = {
  health: (v: unknown) =>
    hasShape(v, {
      status: 'string',
      storage: 'object',
      models: 'object',
      rpm: 'object',
      cache_enabled: 'boolean',
      api_key_configured: 'boolean',
      deployed_workflow_id: 'string',
      sandbox: 'object',
    }) && isSandboxHealth(v.sandbox),
  scenarios: (v: unknown) =>
    hasShape(v, { scenarios: 'array', chaos: 'object', health: 'object' }) && isSandboxHealth(v.health),
  chaos: (v: unknown) =>
    hasShape(v, { chaos: 'object', health: 'object', http_status: 'number' }) && isSandboxHealth(v.health),
  compileStart: (v: unknown) => hasShape(v, { session_id: 'string', status: 'string' }),
  compileSession: (v: unknown) =>
    hasShape(v, { session_id: 'string', status: 'string' }) &&
    (v.nodes === undefined || Array.isArray(v.nodes)),
  exportBundle: (v: unknown) =>
    hasShape(v, { session_id: 'string', node_id: 'string', workflow_spec: 'object', python_source: 'string', agent_card: 'object' }),
  agentCard: (v: unknown) =>
    hasShape(v, { name: 'string', description: 'string', url: 'string', version: 'string', capabilities: 'object', authentication: 'object', skills: 'array' }),
  a2a: (v: unknown) => hasShape(v, { id: 'string|number' }),
  runExecute: (v: unknown) => hasShape(v, { run_id: 'string', session_id: 'string', status: 'string' }),
  runState: (v: unknown) =>
    hasShape(v, {
      run_id: 'string',
      scenario_id: 'string',
      mode: 'string',
      status: 'string',
      task_ledger: 'object',
      progress_ledger: 'object',
      artifacts: 'object',
      total_tokens: 'number',
      total_cost_usd: 'number',
      latency_ms: 'number',
      mast_flags: 'array',
      policy_blocks: 'array',
    }),
  runOutcome: (v: unknown) => hasShape(v, { run_id: 'string', status: 'string', progress_ledger: 'object', task_ledger: 'object' }),
  evidence: (v: unknown) =>
    hasShape(v, { run_id: 'string', chain_valid: 'boolean', entry_count: 'number' }) &&
    (v.entries === undefined || Array.isArray(v.entries)),
};

// --------------------------------------------------------------------------- endpoints
const enc = encodeURIComponent;

export const api = {
  health: (signal?: AbortSignal) =>
    request<HealthResponse>({ method: 'GET', path: '/api/health', signal, guard: guards.health }),

  scenarios: (signal?: AbortSignal) =>
    request<ScenariosResponse>({ method: 'GET', path: '/api/scenarios', signal, guard: guards.scenarios }),

  compilePrewarmed: (signal?: AbortSignal) =>
    request<CompileSessionResponse>({ method: 'GET', path: '/api/compile/prewarmed', signal, guard: guards.compileSession }),

  compileStart: (body: CompileStartRequest, apiKey: string | null, signal?: AbortSignal) =>
    request<CompileStartResponse>({ method: 'POST', path: '/api/compile/start', body, apiKey, signal, guard: guards.compileStart }),

  compileGet: (sessionId: string, signal?: AbortSignal) =>
    request<CompileSessionResponse>({ method: 'GET', path: `/api/compile/${enc(sessionId)}`, signal, guard: guards.compileSession }),

  compileExport: (sessionId: string, nodeId: string | null, signal?: AbortSignal) =>
    request<ExportBundleResponse>({
      method: 'GET',
      path: `/api/compile/${enc(sessionId)}/export`,
      query: { node_id: nodeId },
      signal,
      guard: guards.exportBundle,
    }),

  compileDeploy: (sessionId: string, nodeId: string | null, signal?: AbortSignal) =>
    request<AgentCard>({
      method: 'POST',
      path: `/api/compile/${enc(sessionId)}/deploy`,
      query: { node_id: nodeId },
      signal,
      guard: guards.agentCard,
    }),

  agentCard: (signal?: AbortSignal) =>
    requestRaw<AgentCard>({ method: 'GET', path: '/.well-known/agent.json', signal, guard: guards.agentCard }),

  a2aSend: (body: A2ATaskRequest, signal?: AbortSignal) =>
    requestRaw<A2ATaskResponse>({ method: 'POST', path: '/a2a/tasks/send', body, signal, guard: guards.a2a }),

  sandboxChaos: (config: ChaosConfig, resetHandlers: boolean, signal?: AbortSignal) =>
    request<ChaosUpdateResponse>({
      method: 'POST',
      path: '/api/sandbox/chaos',
      query: { reset_handlers: resetHandlers },
      body: config,
      signal,
      guard: guards.chaos,
    }),

  runsExecute: (body: RunExecuteRequest, apiKey: string | null, signal?: AbortSignal) =>
    request<RunExecuteResponse>({
      method: 'POST',
      path: '/api/runs/execute',
      query: { background: true },
      body,
      apiKey,
      signal,
      guard: guards.runExecute,
    }),

  runGet: (runId: string, signal?: AbortSignal) =>
    request<RunStateResponse>({ method: 'GET', path: `/api/runs/${enc(runId)}`, signal, guard: guards.runState }),

  runApprove: (runId: string, body: ApprovalRequest, signal?: AbortSignal) =>
    request<RunOutcome>({ method: 'POST', path: `/api/runs/${enc(runId)}/approve`, body, signal, guard: guards.runOutcome }),

  /** Returns the parsed chain and the exact response text (used verbatim for downloads). */
  runEvidence: (runId: string, signal?: AbortSignal) =>
    requestRaw<EvidenceChainResponse>({ method: 'GET', path: `/api/runs/${enc(runId)}/evidence`, signal, guard: guards.evidence }),
};

// --------------------------------------------------------------------------- SSE
/**
 * Event names published on the backend EventBus. The backend sets the SSE `event:` field to the
 * event type, and named events never reach `onmessage`, so each is registered explicitly.
 */
export const KNOWN_EVENT_TYPES = [
  'compile_started',
  'mcts_node_expanded',
  'compile_completed',
  'compile_failed',
  'run_started',
  'step_executed',
  'policy_blocked',
  'mast_detected',
  'approval_required',
  'approval_resolved',
  'stall_reset',
  'run_completed',
  'run_error',
  'chaos_updated',
  'workflow_deployed',
  'sandbox_patch_promoted',
] as const;

export type StreamStatus = 'connecting' | 'open' | 'reconnecting' | 'closed';

export interface StreamError {
  kind: 'malformed' | 'connection';
  message: string;
}

export interface SubscribeOptions {
  runId?: string | null;
  replay?: number;
  onStatus?: (status: StreamStatus) => void;
}

/**
 * Subscribe to `GET /api/events/{session_id}`. EventSource cannot send custom headers; the
 * endpoint requires none (no auth, no BYOK). Native reconnection is kept; on reconnect the
 * backend replays recent events, so consumers de-duplicate by `seq`.
 * Returns an idempotent unsubscribe function.
 */
export function subscribeToSessionEvents(
  sessionId: string,
  onEvent: (event: BusEvent) => void,
  onError?: (error: StreamError) => void,
  options: SubscribeOptions = {},
): () => void {
  const url = buildUrl(`/api/events/${enc(sessionId)}`, {
    run_id: options.runId ?? undefined,
    replay: options.replay ?? 50,
  });
  const source = new EventSource(url);
  let closed = false;
  options.onStatus?.('connecting');

  const handle = (message: MessageEvent<string>) => {
    if (closed) return;
    const event = parseBusEvent(message.data);
    if (!event) {
      onError?.({ kind: 'malformed', message: `Discarded malformed ${message.type || 'message'} frame` });
      return;
    }
    onEvent(event);
  };

  source.onopen = () => {
    if (!closed) options.onStatus?.('open');
  };
  source.onerror = () => {
    if (closed) return;
    if (source.readyState === EventSource.CLOSED) {
      options.onStatus?.('closed');
      onError?.({ kind: 'connection', message: 'Event stream closed by the server or rejected.' });
    } else {
      options.onStatus?.('reconnecting');
      onError?.({ kind: 'connection', message: 'Event stream interrupted; reconnecting.' });
    }
  };
  source.onmessage = handle;
  for (const type of KNOWN_EVENT_TYPES) source.addEventListener(type, handle);

  return () => {
    if (closed) return;
    closed = true;
    for (const type of KNOWN_EVENT_TYPES) source.removeEventListener(type, handle);
    source.close();
    options.onStatus?.('closed');
  };
}
