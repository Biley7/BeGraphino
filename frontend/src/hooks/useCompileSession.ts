import { useCallback, useEffect, useReducer, useRef } from 'react';
import { ApiError, api, isAbortError } from '../lib/api';
import { TERMINAL_COMPILE_STATUSES, type BusEvent, type CompileSessionResponse, type CompileStartRequest } from '../types/api';
import { useEventStream, type EventStreamState } from './useEventStream';

const POLL_MS = 3000;
const REFRESH_DEBOUNCE_MS = 250;
const REFRESH_EVENTS = new Set(['compile_started', 'mcts_node_expanded', 'compile_completed', 'compile_failed']);

export type PrewarmPhase = 'loading' | 'loaded' | 'missing' | 'error' | 'idle';

interface LabState {
  session: CompileSessionResponse | null;
  source: 'prewarmed' | 'live' | null;
  liveSessionId: string | null;
  prewarm: PrewarmPhase;
  prewarmError: unknown;
  starting: boolean;
  startError: unknown;
  refreshError: unknown;
  lastRefreshAt: number | null;
}

type Action =
  | { type: 'prewarm_loading' }
  | { type: 'prewarm_result'; session: CompileSessionResponse; explicit: boolean }
  | { type: 'prewarm_missing' }
  | { type: 'prewarm_error'; error: unknown }
  | { type: 'start_begin' }
  | { type: 'start_ok'; sessionId: string; status: string }
  | { type: 'start_error'; error: unknown }
  | { type: 'session_update'; session: CompileSessionResponse }
  | { type: 'refresh_error'; sessionId: string; error: unknown };

const INITIAL: LabState = {
  session: null,
  source: null,
  liveSessionId: null,
  prewarm: 'loading',
  prewarmError: null,
  starting: false,
  startError: null,
  refreshError: null,
  lastRefreshAt: null,
};

function reducer(state: LabState, action: Action): LabState {
  switch (action.type) {
    case 'prewarm_loading':
      return { ...state, prewarm: 'loading', prewarmError: null };
    case 'prewarm_result':
      // The automatic load never replaces a live session the operator already started.
      if (!action.explicit && state.source === 'live') return { ...state, prewarm: 'loaded' };
      return {
        ...state,
        prewarm: 'loaded',
        session: action.session,
        source: 'prewarmed',
        liveSessionId: null,
        refreshError: null,
        lastRefreshAt: Date.now(),
      };
    case 'prewarm_missing':
      return { ...state, prewarm: 'missing' };
    case 'prewarm_error':
      return { ...state, prewarm: 'error', prewarmError: action.error };
    case 'start_begin':
      return { ...state, starting: true, startError: null };
    case 'start_ok':
      return {
        ...state,
        starting: false,
        source: 'live',
        liveSessionId: action.sessionId,
        session: { session_id: action.sessionId, status: action.status, nodes: [] },
        refreshError: null,
        lastRefreshAt: null,
      };
    case 'start_error':
      return { ...state, starting: false, startError: action.error };
    case 'session_update':
      if (action.session.session_id !== state.liveSessionId) return state;
      return { ...state, session: action.session, refreshError: null, lastRefreshAt: Date.now() };
    case 'refresh_error':
      if (action.sessionId !== state.liveSessionId) return state;
      return { ...state, refreshError: action.error };
  }
}

export interface CompileSessionController extends LabState {
  stream: EventStreamState;
  isTerminal: boolean;
  loadPrewarmed: () => void;
  startLive: (request: CompileStartRequest, apiKey: string | null) => Promise<void>;
  refresh: () => void;
}

/**
 * Compile session lifecycle: automatic pre-warmed load, live start, SSE-triggered refetch of
 * `GET /api/compile/{id}` and a slow poll as a backstop until the session is terminal.
 * Nodes are only ever taken from backend responses; SSE events only trigger refetches.
 */
export function useCompileSession(): CompileSessionController {
  const [state, dispatch] = useReducer(reducer, INITIAL);
  const prewarmCtrl = useRef<AbortController | null>(null);
  const liveId = state.liveSessionId;
  const status = state.session?.status ?? null;
  const isTerminal = status !== null && TERMINAL_COMPILE_STATUSES.includes(status);

  const fetchPrewarmed = useCallback(async (explicit: boolean) => {
    prewarmCtrl.current?.abort();
    const controller = new AbortController();
    prewarmCtrl.current = controller;
    try {
      const session = await api.compilePrewarmed(controller.signal);
      dispatch({ type: 'prewarm_result', session, explicit });
    } catch (error) {
      if (isAbortError(error)) return;
      if (error instanceof ApiError && error.status === 404) dispatch({ type: 'prewarm_missing' });
      else dispatch({ type: 'prewarm_error', error });
    }
  }, []);

  useEffect(() => {
    void fetchPrewarmed(false);
    return () => prewarmCtrl.current?.abort();
  }, [fetchPrewarmed]);

  const loadPrewarmed = useCallback(() => {
    dispatch({ type: 'prewarm_loading' });
    void fetchPrewarmed(true);
  }, [fetchPrewarmed]);

  const startLive = useCallback(async (request: CompileStartRequest, apiKey: string | null) => {
    dispatch({ type: 'start_begin' });
    try {
      const response = await api.compileStart(request, apiKey);
      dispatch({ type: 'start_ok', sessionId: response.session_id, status: response.status });
    } catch (error) {
      dispatch({ type: 'start_error', error });
    }
  }, []);

  // ------------------------------------------------------------------ refetch
  const refetchCtrl = useRef<AbortController | null>(null);
  const debounce = useRef<number | undefined>(undefined);

  const refetch = useCallback((sessionId: string) => {
    refetchCtrl.current?.abort();
    const controller = new AbortController();
    refetchCtrl.current = controller;
    api
      .compileGet(sessionId, controller.signal)
      .then((session) => dispatch({ type: 'session_update', session }))
      .catch((error: unknown) => {
        if (!isAbortError(error)) dispatch({ type: 'refresh_error', sessionId, error });
      });
  }, []);

  const scheduleRefetch = useCallback(
    (sessionId: string) => {
      window.clearTimeout(debounce.current);
      debounce.current = window.setTimeout(() => refetch(sessionId), REFRESH_DEBOUNCE_MS);
    },
    [refetch],
  );

  useEffect(
    () => () => {
      window.clearTimeout(debounce.current);
      refetchCtrl.current?.abort();
    },
    [],
  );

  const onEvent = useCallback(
    (event: BusEvent) => {
      if (REFRESH_EVENTS.has(event.type)) scheduleRefetch(event.session_id);
    },
    [scheduleRefetch],
  );

  const stream = useEventStream(liveId, { replay: 200, onEvent });

  // Backstop poll while the live session is not terminal (SSE may be interrupted).
  useEffect(() => {
    if (!liveId || isTerminal) return;
    const timer = window.setInterval(() => refetch(liveId), POLL_MS);
    return () => window.clearInterval(timer);
  }, [liveId, isTerminal, refetch]);

  const refresh = useCallback(() => {
    if (liveId) refetch(liveId);
  }, [liveId, refetch]);

  return { ...state, stream, isTerminal, loadPrewarmed, startLive, refresh };
}
