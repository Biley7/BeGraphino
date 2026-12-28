import { EmptyStatePanel } from '../../components/EmptyStatePanel';
import { StatusBadge } from '../../components/StatusBadge';
import type {
  MASTCode,
  PolicyVerdict,
  ReversibilityTier,
  RunStatus,
} from '../../types/contracts';
import type { MastModeDescriptor, ScenarioDescriptor } from '../../types/ui';

const RUN_LIFECYCLE_STATES: RunStatus[] = [
  'PENDING',
  'RUNNING',
  'AWAITING_APPROVAL',
  'COMPLETED',
  'FAILED',
  'BLOCKED',
];

const REVERSIBILITY_TIERS: ReversibilityTier[] = [
  'READ_ONLY',
  'REVERSIBLE_WRITE',
  'IRREVERSIBLE_WRITE',
];

const POLICY_VERDICTS: PolicyVerdict[] = [
  'ALLOW',
  'BLOCK_RUG_PULL',
  'BLOCK_POISONING',
  'BLOCK_SHADOWING',
  'REQUIRE_APPROVAL',
  'DENIED_BY_HUMAN',
];

const MAST_MODES: MastModeDescriptor[] = [
  { code: 'FM-1.3', scope: 'Deterministic runtime MAST interceptor check' },
  { code: 'FM-1.5', scope: 'Deterministic runtime MAST interceptor check' },
  { code: 'FM-2.4', scope: 'Deterministic runtime MAST interceptor check' },
  { code: 'FM-2.6', scope: 'Deterministic runtime MAST interceptor check' },
  { code: 'FM-3.1', scope: 'Premature termination guard (DeterministicVerifier only)' },
  { code: 'FM-3.2', scope: 'Inadequate verification guard (DeterministicVerifier only)' },
];

const DETERMINISTIC_SCENARIOS: ScenarioDescriptor[] = [
  {
    id: 'schema-drift',
    code: 'SCN-01',
    title: 'Schema Drift',
    targetMechanism: 'Typed Pub-Sub Artifact Pool & Pydantic v2 validation',
    expectedOutcome: 'Detects contract mutation without silent failure',
  },
  {
    id: 'retry-storm',
    code: 'SCN-02',
    title: 'HTTP 429 Retry Storm',
    targetMechanism: 'Token-bucket RPM throttling, jittered backoff & cascade fallback',
    expectedOutcome: 'Routes around rate-limited models within RPM bounds',
  },
  {
    id: 'poisoned-mcp-tool',
    code: 'SCN-03',
    title: 'Poisoned / Rug-Pulled MCP Tool',
    targetMechanism: 'SignedMCPFirewall (SHA-256 hash & poisoning screen)',
    expectedOutcome: 'Hard-blocks tool call and records Evidence Tape entry',
  },
  {
    id: 'iam-regression',
    code: 'SCN-04',
    title: 'Irreversible IAM Config Regression',
    targetMechanism: '3-Tier Reversibility Gate + DeterministicVerifier',
    expectedOutcome: 'Halts for human approval (REQUIRE_APPROVAL / AWAITING_APPROVAL)',
  },
];

export function GovernedRuntimePlane() {
  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-2 border border-slate-300 bg-white px-4 py-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-sm font-semibold tracking-wide text-slate-950 uppercase">
            Act 2 — Governed Runtime &amp; Chaos Control Plane
          </h1>
          <p className="mt-0.5 text-xs text-slate-600">
            Structural shell for Dual-Ledger execution, Typed Pub-Sub Artifacts, Signed MCP
            Firewalling, 6-mode MAST interception, Evidence Tape, and deterministic chaos
            verification.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge label="SSE STREAM: NOT CONNECTED" tone="neutral" />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* 1. TaskLedger and ProgressLedger */}
        <EmptyStatePanel
          code="2.1"
          title="TaskLedger & ProgressLedger"
          subtitle="Magentic-One dual-ledger state machine with deterministic stall reset."
          contractRef="TaskLedger / ProgressLedger (pending schema freeze)"
          className="xl:col-span-5"
        >
          <div className="grid grid-cols-2 gap-px border border-slate-200 bg-slate-200">
            <div className="bg-white p-3">
              <span className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                Stall Reset Threshold
              </span>
              <p className="mt-1 font-mono text-sm font-medium text-slate-900">2</p>
            </div>
            <div className="bg-white p-3">
              <span className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                Max Steps Cap
              </span>
              <p className="mt-1 font-mono text-sm font-medium text-slate-900">12</p>
            </div>
            <div className="col-span-2 bg-slate-50 p-3 font-mono text-[11px] text-slate-500">
              No active run ledger. Ledger snapshots appear here when `/api/events/{'{session_id}'}`
              streams runtime state.
            </div>
          </div>
        </EmptyStatePanel>

        {/* 2. Agent Execution Trace */}
        <EmptyStatePanel
          code="2.2"
          title="Agent Execution Trace"
          subtitle="Real-time step transitions across WorkflowSpec nodes."
          contractRef="RunStatus"
          className="xl:col-span-7"
        >
          <div className="mb-3 flex flex-wrap gap-1.5">
            {RUN_LIFECYCLE_STATES.map((state) => (
              <span
                key={state}
                className="border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10px] text-slate-600"
              >
                {state}
              </span>
            ))}
          </div>
          <div className="flex flex-1 items-center justify-center border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center">
            <div>
              <p className="font-mono text-[11px] font-medium text-slate-700 uppercase">
                Execution Trace Empty
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Awaiting Kiro runtime orchestrator and SSE event stream.
              </p>
            </div>
          </div>
        </EmptyStatePanel>

        {/* 3. Typed Artifact Pool */}
        <EmptyStatePanel
          code="2.3"
          title="Typed Artifact Pool"
          subtitle="Strict Pydantic v2 pub-sub handoffs between subscribed and published node artifacts."
          contractRef="WorkflowNode.published_artifact"
          className="xl:col-span-4"
        >
          <div className="flex flex-1 items-center justify-center border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center">
            <p className="font-mono text-[11px] text-slate-500">
              0 Artifacts Published — Pending Runtime Execution
            </p>
          </div>
        </EmptyStatePanel>

        {/* 4. MCP Tool Governance */}
        <EmptyStatePanel
          code="2.4"
          title="MCP Tool Governance (SignedMCPFirewall)"
          subtitle="Cryptographic SHA-256 hash verification, poisoning/shadowing blocks, and human-approval gates."
          contractRef="MCPToolDescriptor / ToolExecutionResult (pending)"
          className="xl:col-span-4"
        >
          <div className="space-y-3">
            <div>
              <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                Reversibility Tiers
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {REVERSIBILITY_TIERS.map((tier) => (
                  <StatusBadge
                    key={tier}
                    label={tier}
                    tone={tier === 'IRREVERSIBLE_WRITE' ? 'warn' : 'neutral'}
                  />
                ))}
              </div>
            </div>
            <div>
              <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                Policy Verdicts
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {POLICY_VERDICTS.map((verdict) => {
                  const tone =
                    verdict === 'ALLOW'
                      ? 'pass'
                      : verdict === 'REQUIRE_APPROVAL'
                        ? 'warn'
                        : 'block';
                  return <StatusBadge key={verdict} label={verdict} tone={tone} />;
                })}
              </div>
            </div>
            <p className="border-t border-slate-200 pt-2.5 font-mono text-[11px] text-slate-500">
              No tool calls intercepted in Phase A.
            </p>
          </div>
        </EmptyStatePanel>

        {/* 5. MAST Failure Detection */}
        <EmptyStatePanel
          code="2.5"
          title="MAST Failure Detection (6 Modes)"
          subtitle="Live deterministic interceptor enforcing MAST failure invariants."
          contractRef="MASTCode"
          className="xl:col-span-4"
        >
          <div className="divide-y divide-slate-200 border border-slate-200">
            {MAST_MODES.map((mode: { code: MASTCode; scope: string }) => (
              <div
                key={mode.code}
                className="flex items-center justify-between gap-2 bg-white px-3 py-1.5"
              >
                <div className="min-w-0">
                  <span className="font-mono text-[11px] font-semibold text-rose-800">
                    {mode.code}
                  </span>
                  <p className="truncate text-[11px] text-slate-600">{mode.scope}</p>
                </div>
                <span className="shrink-0 font-mono text-[10px] text-slate-400">IDLE</span>
              </div>
            ))}
          </div>
        </EmptyStatePanel>

        {/* 6. Evidence Tape */}
        <EmptyStatePanel
          code="2.6"
          title="SHA-256 Hash-Chained Evidence Tape"
          subtitle="Immutable cryptographic audit log recording tool verdicts, MAST alerts, and state transitions."
          contractRef="EvidenceEntry (pending schema freeze)"
          className="xl:col-span-5"
        >
          <div className="overflow-x-auto border border-slate-200">
            <table className="w-full border-collapse text-left font-mono text-[11px]">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-600 uppercase">
                  <th className="px-3 py-2 font-medium">Seq</th>
                  <th className="px-3 py-2 font-medium">Event / Verdict</th>
                  <th className="px-3 py-2 font-medium">Prev Hash</th>
                  <th className="px-3 py-2 font-medium">Entry Hash</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td colSpan={4} className="px-3 py-6 text-center text-slate-500">
                    Evidence tape empty. Hash chain starts on first governed runtime event.
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </EmptyStatePanel>

        {/* 7. Chaos & Attack Scenario Controls */}
        <EmptyStatePanel
          code="2.7"
          title="Chaos & Attack Scenario Controls"
          subtitle="4 deterministic sandbox scenarios against Payment/Order microservice state."
          contractRef="Plane 4 Sandbox (pending backend)"
          className="xl:col-span-7"
        >
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {DETERMINISTIC_SCENARIOS.map((scenario) => (
              <div
                key={scenario.id}
                className="flex flex-col justify-between border border-slate-200 bg-slate-50/70 p-3"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10px] font-semibold tracking-widest text-slate-500">
                      {scenario.code}
                    </span>
                    <StatusBadge label="PENDING BACKEND" tone="neutral" />
                  </div>
                  <h3 className="mt-1 text-xs font-semibold text-slate-900">{scenario.title}</h3>
                  <p className="mt-1 text-[11px] text-slate-600">{scenario.targetMechanism}</p>
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-slate-200 pt-2">
                  <span className="truncate font-mono text-[10px] text-slate-500">
                    {scenario.expectedOutcome}
                  </span>
                  <button
                    type="button"
                    disabled
                    className="ml-2 shrink-0 cursor-not-allowed border border-slate-300 bg-slate-100 px-2 py-1 font-mono text-[10px] text-slate-400 uppercase"
                  >
                    Trigger
                  </button>
                </div>
              </div>
            ))}
          </div>
        </EmptyStatePanel>

        {/* 8. Deterministic Verification Results */}
        <EmptyStatePanel
          code="2.8"
          title="Deterministic Verification Results"
          subtitle="Only DeterministicVerifier Python contract assertions may mark RunStatus.COMPLETED."
          contractRef="OperatorType: DeterministicVerifier"
          statusLabel="AWAITING VERIFICATION"
          statusTone="neutral"
          className="xl:col-span-12"
        >
          <div className="flex flex-col items-start justify-between gap-3 border border-dashed border-slate-300 bg-slate-50 p-4 sm:flex-row sm:items-center">
            <div>
              <p className="font-mono text-[11px] font-semibold text-slate-700 uppercase">
                Zero LLM-As-Judge Policy Active
              </p>
              <p className="mt-1 text-xs text-slate-600">
                Verification assertion outcomes, contract pass/fail counts, and final `RunStatus`
                will display here once Kiro implements `backend/workloads/` and `DeterministicVerifier`.
              </p>
            </div>
            <StatusBadge label="PASS / FAIL: UNRUN" tone="neutral" />
          </div>
        </EmptyStatePanel>
      </div>
    </div>
  );
}
