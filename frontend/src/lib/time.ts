/** Wall-clock milliseconds for event-handler timestamps (kept out of render paths). */
export function nowMs(): number {
  return Date.now();
}
