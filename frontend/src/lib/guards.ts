import type { BusEvent, JsonObject, JsonValue } from '../types/api';

/** Narrow readers for untrusted JSON (free-form schema objects, SSE payloads). */

export function isObject(value: unknown): value is JsonObject {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function readString(obj: JsonObject | null | undefined, key: string): string | null {
  const value = obj?.[key];
  return typeof value === 'string' ? value : null;
}

export function readNumber(obj: JsonObject | null | undefined, key: string): number | null {
  const value = obj?.[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

export function readBoolean(obj: JsonObject | null | undefined, key: string): boolean | null {
  const value = obj?.[key];
  return typeof value === 'boolean' ? value : null;
}

export function readStringArray(obj: JsonObject | null | undefined, key: string): string[] | null {
  const value = obj?.[key];
  if (!Array.isArray(value)) return null;
  return value.every((v) => typeof v === 'string') ? (value as string[]) : null;
}

export function readObject(obj: JsonObject | null | undefined, key: string): JsonObject | null {
  const value = obj?.[key];
  return isObject(value) ? value : null;
}

export function readValue(obj: JsonObject | null | undefined, key: string): JsonValue | undefined {
  return obj?.[key];
}

/** Checks that `value` is an object carrying every listed key with the expected primitive type. */
export function hasShape(
  value: unknown,
  shape: Record<string, 'string' | 'number' | 'boolean' | 'object' | 'array' | 'string|number'>,
): value is JsonObject {
  if (!isObject(value)) return false;
  return Object.entries(shape).every(([key, kind]) => {
    const v = value[key];
    switch (kind) {
      case 'array':
        return Array.isArray(v);
      case 'object':
        return isObject(v);
      case 'string|number':
        return typeof v === 'string' || typeof v === 'number';
      default:
        return typeof v === kind;
    }
  });
}

export function parseBusEvent(raw: string): BusEvent | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!hasShape(parsed, { seq: 'number', type: 'string', session_id: 'string', timestamp: 'string' })) {
    return null;
  }
  const runId = parsed.run_id;
  if (runId !== null && runId !== undefined && typeof runId !== 'string') return null;
  const data = parsed.data;
  return {
    seq: parsed.seq as number,
    type: parsed.type as string,
    session_id: parsed.session_id as string,
    run_id: typeof runId === 'string' ? runId : null,
    data: isObject(data) ? data : {},
    timestamp: parsed.timestamp as string,
  };
}
