/**
 * Wire types mirrored 1:1 from `backend/openapi.json` (components.schemas).
 *
 * Rules:
 * - Property names, optionality (`?`) and nullability (`| null`) follow the OpenAPI schema.
 *   Optional properties with a server default are always serialized by FastAPI, but they stay
 *   optional here because the schema does not list them as required.
 * - Schema fields typed as a free-form object (`additionalProperties: true`) are typed as
 *   `JsonObject` and read through the guards in `lib/guards.ts`; they are never cast to an
 *   invented shape.
 */

export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };
export type JsonObject = { [key: string]: JsonValue };

// --------------------------------------------------------------------------- enums
export type ModelTier = 'mimas' | 'titan' | 'deterministic';

export type OperatorType =
  | 'PlanLedger'
  | 'ToolSpecialist'
  | 'DehallucinateClarifier'
  | 'ReviewRevise'
  | 'AdversarialSafeguard'
  | 'EnsembleVote'
  | 'DeterministicVerifier';

export type PolicyVerdict =
  | 'ALLOW'
  | 'BLOCK_RUG_PULL'
  | 'BLOCK_POISONING'
  | 'BLOCK_SHADOWING'
  | 'REQUIRE_APPROVAL'
  | 'DENIED_BY_HUMAN';

export type MASTCode = 'FM-1.3' | 'FM-1.5' | 'FM-2.4' | 'FM-2.6' | 'FM-3.1' | 'FM-3.2';

export type RunStatus = 'PENDING' | 'RUNNING' | 'AWAITING_APPROVAL' | 'COMPLETED' | 'FAILED' | 'BLOCKED';

export type WorkflowEdgeCondition = 'always' | 'on_pass' | 'on_fail' | 'on_block';

export type RunMode = 'governed' | 'baseline';

// --------------------------------------------------------------------------- workflow IR
export interface WorkflowNode {
  id: string;
  operator: OperatorType;
  model_tier: ModelTier;
  role_prompt: string;
  published_artifact: string;
  subscribed_artifacts?: string[];
  allowed_tools?: string[];
  max_retries?: number;
}

export interface WorkflowEdge {
  source: string;
  target: string;
  condition?: WorkflowEdgeCondition;
}

export interface WorkflowGovernanceConfig {
  byzantine_consensus_threshold?: number;
  enable_dual_ledger?: boolean;
  enable_mast_interceptor?: boolean;
  enable_mcp_firewall?: boolean;
  max_steps?: number;
  stall_reset_threshold?: number;
}

export interface WorkflowSpec {
  workflow_id: string;
  name: string;
  description: string;
  entry_node_id: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  governance?: WorkflowGovernanceConfig;
  version?: string;
}

// --------------------------------------------------------------------------- compiler
export interface TaskSpec {
  raw_query: string;
  task_type: string;
  core_intent: string;
  constraints: string[];
  eval_scenarios: string[];
  lambda_cost?: number;
  lambda_mast?: number;
}

export interface ScenarioEvalResult {
  scenario_id: string;
  run_id: string;
  passed: boolean;
  assertions_passed: number;
  assertions_total: number;
  cost_usd: number;
  total_tokens: number;
  latency_ms: number;
  mast_flags: MASTCode[];
  policy_blocks: PolicyVerdict[];
}

export interface MCTSNodeRecord {
  node_id: string;
  session_id: string;
  parent_id?: string | null;
  round_idx: number;
  mutation_summary: string;
  workflow_spec: WorkflowSpec;
  pass_rate: number;
  total_cost_usd: number;
  mast_violation_rate: number;
  composite_score: number;
  is_pareto_optimal?: boolean;
  scenario_results?: ScenarioEvalResult[];
  targeted_mast_codes?: string[];
}

export interface CompileStartRequest {
  raw_query: string;
  eval_scenarios?: string[];
  rounds?: number;
  lambda_cost?: number;
  lambda_mast?: number;
  bypass_cache?: boolean;
}

export interface CompileStartResponse {
  session_id: string;
  status: string;
}

export interface CompileSessionResponse {
  session_id: string;
  status: string;
  task_spec?: TaskSpec | null;
  best_node_id?: string | null;
  pareto_node_ids?: string[];
  pareto?: JsonObject | null;
  nodes?: MCTSNodeRecord[];
  winning_workflow?: WorkflowSpec | null;
  error?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

// --------------------------------------------------------------------------- A2A / export
export interface AgentSkill {
  id: string;
  name: string;
  description: string;
  input_modes?: string[];
  output_modes?: string[];
}

export interface AgentCard {
  name: string;
  description: string;
  url: string;
  version: string;
  capabilities: JsonObject;
  authentication: JsonObject;
  skills: AgentSkill[];
}

export interface ExportBundleResponse {
  session_id: string;
  node_id: string;
  workflow_spec: WorkflowSpec;
  python_source: string;
  agent_card: AgentCard;
}

export interface A2ATaskRequest {
  id: string | number;
  jsonrpc?: '2.0';
  method?: string;
  params?: JsonObject;
}

export interface A2ATaskResponse {
  id: string | number;
  jsonrpc?: '2.0';
  result?: JsonObject | null;
  error?: JsonObject | null;
}

// --------------------------------------------------------------------------- sandbox / health
export interface ChaosConfig {
  webhook_drift?: boolean;
  retry_storm_429?: boolean;
  mcp_poisoning?: boolean;
  mcp_rug_pull?: boolean;
  iam_regression?: boolean;
}

export type ChaosSwitch = keyof ChaosConfig;

export interface SandboxHealth {
  healthy: boolean;
  http_status: number;
  failing_scenarios: string[];
  active_chaos: ChaosConfig;
  details: JsonObject;
}

export interface HealthResponse {
  status: string;
  storage: JsonObject;
  models: Record<string, string[]>;
  rpm: Record<string, number>;
  cache_enabled: boolean;
  api_key_configured: boolean;
  deployed_workflow_id: string;
  sandbox: SandboxHealth;
}

export interface ScenariosResponse {
  scenarios: JsonObject[];
  chaos: ChaosConfig;
  health: SandboxHealth;
}

export interface ChaosUpdateResponse {
  chaos: ChaosConfig;
  health: SandboxHealth;
  http_status: number;
}

// --------------------------------------------------------------------------- runtime
export interface TaskLedger {
  verified_facts?: string[];
  unknowns_to_check?: string[];
  plan_steps?: string[];
  replan_count?: number;
}

export interface ProgressLedger {
  step_count?: number;
  stall_count?: number;
  verifier_passed?: boolean;
  active_grounding_hints?: string[];
  current_node_id?: string | null;
  last_error?: string | null;
}

export interface RunExecuteRequest {
  scenario_id: string;
  workflow_id?: string | null;
  workflow_spec?: WorkflowSpec | null;
  mode?: RunMode;
  bypass_cache?: boolean;
}

export interface RunOutcome {
  run_id: string;
  session_id: string;
  workflow_id: string;
  status: RunStatus;
  artifacts: Record<string, JsonObject>;
  evidence_count: number;
  evidence_head_hash: string;
  latency_ms: number;
  mast_flags: MASTCode[];
  policy_blocks: PolicyVerdict[];
  progress_ledger: ProgressLedger;
  task_ledger: TaskLedger;
  total_cost_usd: number;
  total_tokens: number;
  event_publish_failures?: number;
  pending_approval?: JsonObject | null;
  stop_reason?: string | null;
  transitions?: Record<string, string>[];
  verification?: JsonObject | null;
}

export interface RunExecuteResponse {
  run_id: string;
  session_id: string;
  status: RunStatus;
  outcome?: RunOutcome | null;
}

export interface RunStateResponse {
  run_id: string;
  workflow_id: string | null;
  scenario_id: string;
  mode: string;
  status: string;
  task_ledger: TaskLedger;
  progress_ledger: ProgressLedger;
  artifacts: JsonObject;
  total_tokens: number;
  total_cost_usd: number;
  latency_ms: number;
  mast_flags: string[];
  policy_blocks: PolicyVerdict[];
  pending_approval?: JsonObject | null;
  evidence_count?: number;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ApprovalRequest {
  approved: boolean;
  reason?: string | null;
  reviewer?: string;
}

export interface EvidenceEntry {
  step_idx: number;
  timestamp: string;
  node_id: string;
  operator_type: string;
  model_used: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  payload_summary: string;
  prev_hash: string;
  entry_hash: string;
  tool_name?: string | null;
  tool_hash?: string | null;
  policy_verdict?: PolicyVerdict | null;
  mast_flags?: MASTCode[];
}

export interface EvidenceChainResponse {
  run_id: string;
  chain_valid: boolean;
  entry_count: number;
  entries?: EvidenceEntry[];
}

// --------------------------------------------------------------------------- errors
export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input?: JsonValue;
  ctx?: JsonObject;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

// --------------------------------------------------------------------------- SSE
/**
 * One frame of `GET /api/events/{session_id}`. The OpenAPI document types the stream only as
 * `text/event-stream`; the frame body is the backend `BusEvent` model serialized to JSON, and
 * the SSE `event:` field equals `type`. Validated at runtime by `parseBusEvent`.
 */
export interface BusEvent {
  seq: number;
  type: string;
  session_id: string;
  run_id: string | null;
  data: JsonObject;
  timestamp: string;
}

export const TERMINAL_RUN_STATUSES: readonly string[] = ['COMPLETED', 'FAILED', 'BLOCKED'];
export const TERMINAL_COMPILE_STATUSES: readonly string[] = ['COMPLETED', 'FAILED'];
