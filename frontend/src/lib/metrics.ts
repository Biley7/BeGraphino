import type { MCTSNodeRecord } from '../types/api';

/** Cost reduction vs. Round 0, only when a single Round-0 node with a positive cost exists. */
export function baselineCost(nodes: MCTSNodeRecord[]): number | null {
  const roots = nodes.filter((n) => n.round_idx === 0);
  if (roots.length !== 1) return null;
  const cost = roots[0].total_cost_usd;
  return Number.isFinite(cost) && cost > 0 ? cost : null;
}

export function costReduction(node: MCTSNodeRecord, base: number | null): number | null {
  if (base === null || node.round_idx === 0 || !Number.isFinite(node.total_cost_usd)) return null;
  return 1 - node.total_cost_usd / base;
}
