/**
 * Canonical TypeScript mirrors of documented Pydantic v2 models in
 * `docs/02-data-and-api-contracts.md`.
 *
 * IMPORTANT: Do not add speculative backend fields here. Models truncated from
 * `docs/02-data-and-api-contracts.md` (Section 3) will be added after Kiro
 * freezes `backend/core/contracts.py` and `backend/openapi.json`.
 */

export type ModelTier = 'mimas' | 'titan' | 'deterministic';

export type OperatorType =
  | 'PlanLedger'
  | 'ToolSpecialist'
  | 'DehallucinateClarifier'
  | 'ReviewRevise'
  | 'AdversarialSafeguard'
  | 'EnsembleVote'
  | 'DeterministicVerifier';

export type ReversibilityTier =
  | 'READ_ONLY'
  | 'REVERSIBLE_WRITE'
  | 'IRREVERSIBLE_WRITE';

export type PolicyVerdict =
  | 'ALLOW'
  | 'BLOCK_RUG_PULL'
  | 'BLOCK_POISONING'
  | 'BLOCK_SHADOWING'
  | 'REQUIRE_APPROVAL'
  | 'DENIED_BY_HUMAN';

export type MASTCode =
  | 'FM-1.3'
  | 'FM-1.5'
  | 'FM-2.4'
  | 'FM-2.6'
  | 'FM-3.1'
  | 'FM-3.2';

export type RunStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'AWAITING_APPROVAL'
  | 'COMPLETED'
  | 'FAILED'
  | 'BLOCKED';

export type WorkflowEdgeCondition =
  | 'always'
  | 'on_pass'
  | 'on_fail'
  | 'on_block';

export interface WorkflowNode {
  id: string;
  operator: OperatorType;
  model_tier: ModelTier;
  role_prompt: string;
  subscribed_artifacts: string[];
  published_artifact: string;
  allowed_tools: string[];
  max_retries: number;
}

export interface WorkflowEdge {
  source: string;
  target: string;
  condition: WorkflowEdgeCondition;
}

export interface WorkflowGovernanceConfig {
  enable_mcp_firewall: boolean;
  enable_mast_interceptor: boolean;
  enable_dual_ledger: boolean;
  stall_reset_threshold: number;
  max_steps: number;
  byzantine_consensus_threshold: number;
}

export interface WorkflowSpec {
  workflow_id: string;
  name: string;
  version: string;
  description: string;
  entry_node_id: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  governance: WorkflowGovernanceConfig;
}
