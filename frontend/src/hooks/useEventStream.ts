import { useEffect, useRef, useState } from 'react';
import { subscribeToSessionEvents, type StreamStatus } from '../lib/api';
import type { BusEvent } from '../types/api';

const MAX_EVENTS = 1500;

interface StreamOptions {
  runId?: string | null;
  replay?: number;
  /** Called once per new (de-duplicated) event; the latest callback is always used. */
  onEvent?: (event: BusEvent) => void;
}

export interface EventStreamState {
  events: BusEvent[];
  status: StreamStatus | 'idle';
  malformed: number;
  lastError: string | null;
}

const IDLE: EventStreamState = { events: [], status: 'idle', malformed: 0, lastError: null };

/**
 * One SSE subscription per (sessionId, runId). `sessionId = null` disconnects. Events are
 * de-duplicated by `seq` (the backend replays recent events after a reconnect) and kept in
 * `seq` order. State is reset whenever the subscription key changes.
 */
export function useEventStream(sessionId: string | null, options: StreamOptions = {}): EventStreamState {
  const { runId = null, replay = 50 } = options;
  const onEventRef = useRef(options.onEvent);
  const [state, setState] = useState<{ key: string | null; value: EventStreamState }>({ key: null, value: IDLE });
  const key = sessionId ? `${sessionId}|${runId ?? ''}` : null;

  useEffect(() => {
    onEventRef.current = options.onEvent;
  });

  useEffect(() => {
    if (!sessionId || !key) return;
    const seen = new Set<number>();
    const update = (fn: (prev: EventStreamState) => EventStreamState) =>
      setState((prev) => ({ key, value: fn(prev.key === key ? prev.value : IDLE) }));

    const unsubscribe = subscribeToSessionEvents(
      sessionId,
      (event) => {
        if (seen.has(event.seq)) return;
        seen.add(event.seq);
        update((prev) => {
          const events = [...prev.events, event];
          if (events.length > 1 && events[events.length - 2].seq > event.seq) events.sort((a, b) => a.seq - b.seq);
          return { ...prev, events: events.length > MAX_EVENTS ? events.slice(-MAX_EVENTS) : events };
        });
        onEventRef.current?.(event);
      },
      (error) =>
        update((prev) => ({
          ...prev,
          malformed: error.kind === 'malformed' ? prev.malformed + 1 : prev.malformed,
          lastError: error.message,
        })),
      {
        runId,
        replay,
        onStatus: (status) => update((prev) => ({ ...prev, status, lastError: status === 'open' ? null : prev.lastError })),
      },
    );
    return unsubscribe;
  }, [sessionId, runId, replay, key]);

  return state.key === key && key ? state.value : IDLE;
}
