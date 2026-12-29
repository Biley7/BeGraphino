import { useCallback, useEffect, useState } from 'react';
import { api, isAbortError } from '../lib/api';
import { readNumber, readString } from '../lib/guards';
import type { JsonObject, ScenariosResponse } from '../types/api';

export interface ScenarioMeta {
  scenario_id: string;
  name: string | null;
  description: string | null;
  failure_category: string | null;
  target_handler: string | null;
  broken_behaviour: string | null;
  expected_remediation: string | null;
  assertion_count: number | null;
  raw: JsonObject;
}

function toMeta(raw: JsonObject): ScenarioMeta | null {
  const id = readString(raw, 'scenario_id');
  if (!id) return null;
  return {
    scenario_id: id,
    name: readString(raw, 'name'),
    description: readString(raw, 'description'),
    failure_category: readString(raw, 'failure_category'),
    target_handler: readString(raw, 'target_handler'),
    broken_behaviour: readString(raw, 'broken_behaviour'),
    expected_remediation: readString(raw, 'expected_remediation'),
    assertion_count: readNumber(raw, 'assertion_count'),
    raw,
  };
}

export interface ScenariosState {
  data: ScenariosResponse | null;
  scenarios: ScenarioMeta[];
  error: unknown;
  loading: boolean;
  reload: () => void;
}

/** `GET /api/scenarios` (scenario metadata + live sandbox health). */
export function useScenarios(): ScenariosState {
  const [nonce, setNonce] = useState(0);
  const [result, setResult] = useState<{ data: ScenariosResponse | null; error: unknown; nonce: number }>({ data: null, error: null, nonce: -1 });

  useEffect(() => {
    const controller = new AbortController();
    api
      .scenarios(controller.signal)
      .then((data) => setResult({ data, error: null, nonce }))
      .catch((error: unknown) => {
        if (!isAbortError(error)) setResult((prev) => ({ data: prev.data, error, nonce }));
      });
    return () => controller.abort();
  }, [nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const scenarios = (result.data?.scenarios ?? []).map(toMeta).filter((s): s is ScenarioMeta => s !== null);
  return { data: result.data, scenarios, error: result.error, loading: result.nonce !== nonce, reload };
}
