# Pre-Thread-3 Technical Audit Report (Threads 1 & 2)

**Audit Scope:** Strictly read-only verification of `backend/core/`, `backend/runtime/`, and `backend/tests/` prior to Thread 3 (`backend/compiler/`). Zero existing files were modified.

---

## 1. Executive Verdict & Verification Status

- **Verdict:** **`READY FOR THREAD 3`** (0 blockers; 6 minor integration warnings for Thread 3 compiler design)
- **Pytest (Python 3.12.14):** `/tmp/bgvenv312/bin/pytest backend/tests/ -v` -> **`337 passed` in `0.81s`, `0 warnings`**
- **Ruff Lint:** `/tmp/bgvenv312/bin/ruff check backend` -> **`All checks passed!`**
- **Offline / Zero-Network Isolation:** Verified `337 passed` with `socket.socket.connect`, `socket.create_connection`, and `google.genai.Client` monkeypatched to raise (`MockLLMClient` / `FakeTransport` only).
- **Python 3.12 Compatibility:** `ast.parse` succeeded across all `backend/**/*.py` on Python 3.12.14; no Python 3.13/3.14-only imports or syntax (`datetime.UTC` is 3.11+).

---

## 2. Invariants & Security Matrix

| Invariant | Status | Verified Implementation Evidence (`file:line`) |
|---|---|---|
| **Firewall Never Runs Handler on Block / Approval** | **PASS** | `SignedMCPFirewall.invoke_audited` (`backend/runtime/mcp_firewall.py:524-671`) executes Gates 1-4 (`BLOCK_SHADOWING` `:525-540`, `BLOCK_RUG_PULL` `:552-561`, metadata/input/schema `BLOCK_POISONING` `:564-595`, `REQUIRE_APPROVAL` `:598-605`) before `tool.handler` at `:611`. `_approve` re-checks `manifest_sha256` before invocation (`backend/runtime/executor.py:935-963`). |
| **Sole `DeterministicVerifier` Completion Authority** | **PASS** | `VerifierAttestation` checks private sentinel `_ATTESTATION_SEAL` (`backend/runtime/operators.py:130-169`), minted only by `DeterministicVerifier._attest` (`:821-829`). Executor strips non-verifier attestations (`backend/runtime/executor.py:476-492`) and allows `COMPLETED` only when attested, `assertions_total > 0`, `verifier_passed`, and not terminal-flagged (`:995-1012`). |
| **`AdversarialSafeguard` Memory Isolation** | **PASS** | `build_isolated_input` (`backend/runtime/operators.py:639-644`) selects only `ACTION_ARTIFACT_TYPES` (`PatchProposal`) from `subscribed_artifacts`; `run` sends only `{proposed_action, policy_rules, action_schema}` with static `_SAFEGUARD_SYSTEM` after deterministic `_SCANNER.scan_obj` (`:672-686`) and fails closed (`:687-696`). |
| **Append-Only `EvidenceTape` & Tamper Detection** | **PASS** | `Storage` exposes only `append_evidence`, `list_evidence`, `count_evidence` (`backend/core/storage.py:564-617`; no delete/update). `EvidenceTape.verify_chain` (`backend/runtime/evidence_tape.py:111-148`) verifies schema, contiguous `step_idx`, `GENESIS` + `prev_hash` links, SHA-256 `entry_hash`, and optional tail anchors (`expected_count`, `expected_head_hash`). |
| **BYOK Key Isolation & Redaction** | **PASS** | `GeminiLLMClient` disables `llm_cache` reads/writes when `api_key_override` is set (`backend/core/llm_client.py:479-486,545-559`). `_redact` masks active `api_key` in transport/cascade errors (`:184-185,278,389,404`), `GeminiTransport` builds/closes a per-call `genai.Client` (`:266,281`), and `Settings.gemini_api_key` sets `repr=False` (`backend/core/config.py:92`). |

---

## 3. Exact Thread 3 (`backend/compiler/`) Integration Signatures

- **`BaseLLMClient.generate`** (`backend/core/llm_client.py:141-158`) -> `LLMCallResult` (`backend/core/contracts.py:196-212`):
  - Call: `await llm.generate(*, tier: ModelTier, system_prompt: str, user_prompt: str, response_schema: type[BaseModel], model: str | None = None, api_key_override: str | None = None, bypass_cache: bool = False)` (`tier="deterministic"` raises `ValueError`).
  - Returns `LLMCallResult`: `model_used, tier, parsed_output, raw_text, tokens_in, tokens_out, cost_usd, latency_ms, cache_hit, fallback_used`.
  - Cascade/pricing helpers (`backend/core/llm_client.py:164`, `backend/core/config.py:55`): `build_cascades(settings)`, `calculate_cost_usd(model, tokens_in, tokens_out, *, on_date=None)`.

- **`GovernedExecutor`** (`backend/runtime/executor.py:246-305`) -> `RunOutcome` (`:172-191`):
  - Init: `GovernedExecutor(*, storage: Storage, event_bus: EventBus, llm: BaseLLMClient | None, firewall: SignedMCPFirewall, verification_callback: VerificationCallback | None = None, artifact_registry: ArtifactRegistry | None = None, operators: Mapping[OperatorType, Operator] | None = None, evidence_tape: EvidenceTape | None = None)`
  - Execute: `await executor.execute(spec: WorkflowSpec, *, scenario_id: str, task_context: Mapping[str, Any] | None = None, session_id: str | None = None, run_id: str | None = None, task_ledger: TaskLedger | None = None) -> RunOutcome`
  - `RunOutcome` fields: `run_id, session_id, workflow_id, status, task_ledger, progress_ledger, artifacts, mast_flags, policy_blocks, total_tokens, total_cost_usd, latency_ms, evidence_count, evidence_head_hash, pending_approval, verification, stop_reason, event_publish_failures, transitions`.

- **`Storage` Compiler & MCTS Methods** (`backend/core/storage.py:287-455`):
  - Sessions: `create_compile_session(session_id, *, task_spec=None, status="PENDING", best_node_id=None, pareto=None)`, `get_compile_session(session_id)`, `list_compile_sessions(limit=100)`, `update_compile_session(session_id, *, task_spec=_UNSET, status=_UNSET, best_node_id=_UNSET, pareto=_UNSET) -> bool`, `delete_compile_session(session_id) -> bool`.
  - MCTS nodes: `save_mcts_node(node: MCTSNodeRecord)`, `get_mcts_node(node_id) -> MCTSNodeRecord | None`, `list_mcts_nodes(session_id) -> list[MCTSNodeRecord]`, `set_pareto_optimal(session_id, node_ids: list[str])`, `delete_mcts_node(node_id) -> bool`.

- **`EventBus.publish`** (`backend/core/event_bus.py:184-191`):
  - `await event_bus.publish(session_id: str, type: str, data: dict[str, Any] | None = None, *, run_id: str | None = None) -> BusEvent`

- **Registered Operators, Tiers & Artifacts** (`backend/runtime/artifacts.py:147-191`, `operators.py:266,892`, `executor.py:111-116,278-293`):
  - Operators (`OperatorType`): `PlanLedger`, `ToolSpecialist`, `DehallucinateClarifier`, `ReviewRevise`, `AdversarialSafeguard`, `EnsembleVote`, `DeterministicVerifier`.
  - LLM operators (all except `DeterministicVerifier`) require `model_tier in ("mimas", "titan")`; `DeterministicVerifier` uses `"deterministic"`.
  - Registered artifacts (`default_artifact_registry()`): `TaskPlan`, `IncidentDiff`, `PatchProposal`, `ClarificationReport`, `ToolReceipt`, `SafeguardVerdict`, `VerificationReport`.
  - Fixed `published_artifact` bindings: `PlanLedger -> TaskPlan`, `DehallucinateClarifier -> ClarificationReport`, `AdversarialSafeguard -> SafeguardVerdict`, `DeterministicVerifier -> VerificationReport`.

---

## 4. Actionable Findings

### Blockers
- **None.** All Threads 1 & 2 contracts, invariants, and tests pass cleanly.

### Minor Warnings & Thread 3 Integration Friction Points
1. **Global `mcts_nodes.node_id` Primary Key (`backend/core/storage.py:54,388`):** `save_mcts_node` executes `INSERT OR REPLACE` keyed solely on `node_id` (not `(session_id, node_id)`). Thread 3 must mint globally unique `node_id`s (e.g., `f"{session_id}:{round_idx}:{idx}"` or UUIDs) so later sessions never overwrite earlier nodes.
2. **Baseline Flag Behavior (`backend/runtime/executor.py:378-387,430,528-550,587,595-598,666`):**
   - `enable_mcp_firewall=False` is intentionally ignored (fail-closed).
   - `enable_dual_ledger=False` disables `stall_reset` only.
   - `enable_mast_interceptor=False` suppresses `GroundingHint` injection (`:430,666`), **but** `MASTDetector` still records `mast_flags` and `FM-3.1` still sets `force_verify=True` and redirects `nxt is None` to any `DeterministicVerifier` node (`:549-550,595-598`). Round-0 baseline specs must omit `DeterministicVerifier` from `nodes` to exhibit unverified `FM-3.1`/`FM-3.2` failure.
3. **`AdversarialSafeguard` Scope (`backend/runtime/artifacts.py:147`, `operators.py:641-644`):** `ACTION_ARTIFACT_TYPES` contains only `{"PatchProposal"}`. Any MCTS-inserted `AdversarialSafeguard` node must subscribe to `PatchProposal` downstream of a node producing it, or it immediately returns `outcome="block"` (`"no proposed action to review"`).
4. **Strict `WorkflowSpec` Mutation Rules (`backend/core/contracts.py:42,56,85-96`):** `max_retries` must remain an integer in `1..3` (`0` fails validation), and graph mutations must atomically update `entry_node_id`, prune dangling edges, and preserve fixed publications (`_FIXED_PUBLICATIONS`).
5. **Nullable `verification` & Approval Pauses (`backend/runtime/executor.py:188,705-753,1053`):** `RunOutcome.verification` is `None` if no verifier ran; MCTS scoring must guard `outcome.verification or {}`. Scenarios invoking `IRREVERSIBLE_WRITE` tools return `status="AWAITING_APPROVAL"` unless resolved via `resume_after_approval` (relevant to Scenario 4 / IAM regression).
6. **Node Tier & Multi-Call Cost Mechanics (`backend/runtime/operators.py:488-507,740`):** `ToolSpecialist` triggers 2 LLM calls when `published_artifact != "ToolReceipt"`; `EnsembleVote` always dispatches 3 parallel calls on `tier="mimas"` regardless of `node.model_tier`.
