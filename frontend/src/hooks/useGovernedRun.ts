import { useCallback, useEffect, useRef, useState } from 'react';
import { api, isAbortError } from '../lib/api';
import { TERMINAL_RUN_STATUSES, type BusEvent, type EvidenceChainResponse, type RunOutcome, type RunStateResponse } from '../types/api';
import { useEventStream, type EventStreamState } from './useEventStream';

const POLL_ACTIVE_MS = 1500;
const POLL_PAUSED_MS = 5000;
const EVIDENCE_EVENTS = new Set(['run_completed', 'approval_required', 'approval_resolved', 'policy_blocked', 'run_error']);

export interface EvidenceState {
  data: EvidenceChainResponse;
  raw: string;
  fetchedAt: number;
}

interface RunData {
  runId: string;
  run: RunStateResponse | null;
  runError: unknown;
  runFetchedAt: number | null;
  evidence: EvidenceState | null;
  evidenceError: unknown;
  /** Manual re-verify in flight. */
  evidenceManual: boolean;
  /** Resting-status key the last evidence response (or error) belongs to. */
  evidenceSettledKey: string | null;
}

export type ApprovalPhase =
  | { phase: 'idle' }
  | { phase: 'submitting'; approved: boolean }
  | { phase: 'resolved'; approved: boolean; outcome: RunOutcome }
  | { phase: 'error'; approved: boolean; error: unknown };

export interface GovernedRunController {
  run: RunStateResponse | null;
  runError: unknown;
  runFetchedAt: number | null;
  evidence: EvidenceState | null;
  evidenceError: unknown;
  evidenceLoading: boolean;
  stream: EventStreamState;
  isTerminal: boolean;
  approval: ApprovalPhase;
  refresh: () => void;
  refreshEvidence: () => void;
  resolveApproval: (approved: boolean, reason: string) => Promise<void>;
}

const empty = (runId: string): RunData => ({
  runId,
  run: null,
  runError: null,
  runFetchedAt: null,
  evidence: null,
  evidenceError: null,
  evidenceManual: false,
  evidenceSettledKey: null,
});

/**
 * Live view of one governed run: SSE (`/api/events/{session_id}?run_id=`) for timely updates,
 * `GET /api/runs/{run_id}` polling for full ledger snapshots until a terminal status, and
 * `GET /api/runs/{run_id}/evidence` whenever the tape can have grown. All state is keyed by
 * run id, so switching runs never shows the previous run's data.
 */
export function useGovernedRun(runId: string | null, sessionId: string | null): GovernedRunController {
  const [data, setData] = useState<RunData | null>(null);
  const [approvalState, setApprovalState] = useState<{ runId: string; value: ApprovalPhase } | null>(null);
  const current = data && runId && data.runId === runId ? data : runId ? empty(runId) : null;
  const status = current?.run?.status ?? null;
  const isTerminal = status !== null && TERMINAL_RUN_STATUSES.includes(status);
  const paused = status === 'AWAITING_APPROVAL';

  const patch = useCallback((id: string, fn: (prev: RunData) => RunData) => {
    setData((prev) => fn(prev && prev.runId === id ? prev : empty(id)));
  }, []);

  const runCtrl = useRef<AbortController | null>(null);
  const evCtrl = useRef<AbortController | null>(null);
  const debounce = useRef<number | undefined>(undefined);

  const fetchRun = useCallback(
    (id: string) => {
      runCtrl.current?.abort();
      const controller = new AbortController();
      runCtrl.current = controller;
      api
        .runGet(id, controller.signal)
        .then((run) => patch(id, (prev) => ({ ...prev, run, runError: null, runFetchedAt: Date.now() })))
        .catch((error: unknown) => {
          if (!isAbortError(error)) patch(id, (prev) => ({ ...prev, runError: error }));
        });
    },
    [patch],
  );

  // No synchronous state update here: this runs from effects as well as event handlers.
  const fetchEvidence = useCallback(
    (id: string, settleKey: string | null) => {
      evCtrl.current?.abort();
      const controller = new AbortController();
      evCtrl.current = controller;
      api
        .runEvidence(id, controller.signal)
        .then(({ data: chain, raw }) =>
          patch(id, (prev) => ({
            ...prev,
            evidence: { data: chain, raw, fetchedAt: Date.now() },
            evidenceError: null,
            evidenceManual: false,
            evidenceSettledKey: settleKey ?? prev.evidenceSettledKey,
          })),
        )
        .catch((error: unknown) => {
          if (!isAbortError(error))
            patch(id, (prev) => ({ ...prev, evidenceError: error, evidenceManual: false, evidenceSettledKey: settleKey ?? prev.evidenceSettledKey }));
        });
    },
    [patch],
  );

  // Initial snapshot + cleanup on run change.
  useEffect(() => {
    if (!runId) return;
    fetchRun(runId);
    return () => {
      runCtrl.current?.abort();
      evCtrl.current?.abort();
      window.clearTimeout(debounce.current);
    };
  }, [runId, fetchRun]);

  // Poll until terminal (slower while paused for approval).
  useEffect(() => {
    if (!runId || isTerminal) return;
    const timer = window.setInterval(() => fetchRun(runId), paused ? POLL_PAUSED_MS : POLL_ACTIVE_MS);
    return () => window.clearInterval(timer);
  }, [runId, isTerminal, paused, fetchRun]);

  // Evidence whenever the run reaches a resting status.
  const evidenceKey = runId && (isTerminal || paused) ? `${runId}|${status}|${current?.run?.evidence_count ?? ''}` : null;
  useEffect(() => {
    if (evidenceKey && runId) fetchEvidence(runId, evidenceKey);
  }, [evidenceKey, runId, fetchEvidence]);
  const evidenceLoading = !!current && (current.evidenceManual || (evidenceKey !== null && current.evidenceSettledKey !== evidenceKey));

  const onEvent = useCallback(
    (event: BusEvent) => {
      if (!runId) return;
      window.clearTimeout(debounce.current);
      debounce.current = window.setTimeout(() => {
        fetchRun(runId);
        if (EVIDENCE_EVENTS.has(event.type)) fetchEvidence(runId, null);
      }, 200);
    },
    [runId, fetchRun, fetchEvidence],
  );

  const stream = useEventStream(sessionId && runId ? sessionId : null, { runId, replay: 200, onEvent });

  const approval: ApprovalPhase = approvalState && approvalState.runId === runId ? approvalState.value : { phase: 'idle' };

  const resolveApproval = useCallback(
    async (approved: boolean, reason: string) => {
      if (!runId) return;
      setApprovalState({ runId, value: { phase: 'submitting', approved } });
      try {
        const outcome = await api.runApprove(runId, { approved, reason: reason.trim() || null, reviewer: 'operator' });
        setApprovalState({ runId, value: { phase: 'resolved', approved, outcome } });
      } catch (error) {
        setApprovalState({ runId, value: { phase: 'error', approved, error } });
      } finally {
        fetchRun(runId);
        fetchEvidence(runId, null);
      }
    },
    [runId, fetchRun, fetchEvidence],
  );

  return {
    run: current?.run ?? null,
    runError: current?.runError ?? null,
    runFetchedAt: current?.runFetchedAt ?? null,
    evidence: current?.evidence ?? null,
    evidenceError: current?.evidenceError ?? null,
    evidenceLoading,
    stream,
    isTerminal,
    approval,
    refresh: () => runId && fetchRun(runId),
    refreshEvidence: () => {
      if (!runId) return;
      patch(runId, (prev) => ({ ...prev, evidenceManual: true }));
      fetchEvidence(runId, null);
    },
    resolveApproval,
  };
}
