import '@xyflow/react/dist/style.css';

import { Background, BackgroundVariant, ReactFlow } from '@xyflow/react';
import {
  CartesianGrid,
  ResponsiveContainer,
  ScatterChart,
  XAxis,
  YAxis,
} from 'recharts';
import { EmptyStatePanel } from '../../components/EmptyStatePanel';
import { StatusBadge } from '../../components/StatusBadge';
import type { OperatorType, WorkflowEdgeCondition } from '../../types/contracts';
import type { CascadeSlotDescriptor } from '../../types/ui';

const DOCUMENTED_OPERATORS: OperatorType[] = [
  'PlanLedger',
  'ToolSpecialist',
  'DehallucinateClarifier',
  'ReviewRevise',
  'AdversarialSafeguard',
  'EnsembleVote',
  'DeterministicVerifier',
];

const DOCUMENTED_EDGE_CONDITIONS: WorkflowEdgeCondition[] = [
  'always',
  'on_pass',
  'on_fail',
  'on_block',
];

const CASCADE_SLOTS: CascadeSlotDescriptor[] = [
  {
    tier: 'titan',
    roleLabel: 'Titan Primary',
    envVar: 'TITAN_PRIMARY_MODEL',
    configuredModel: 'gemini-helium',
    rpmTarget: 4,
  },
  {
    tier: 'titan',
    roleLabel: 'Titan Fallback',
    envVar: 'TITAN_FALLBACK_MODEL',
    configuredModel: 'gemini-4-hydrogen',
    rpmTarget: 4,
  },
  {
    tier: 'titan',
    roleLabel: 'Titan Tertiary',
    envVar: 'TITAN_TERTIARY_MODEL',
    configuredModel: 'gemini-3.8-flash',
    rpmTarget: 4,
  },
  {
    tier: 'mimas',
    roleLabel: 'Mimas Primary',
    envVar: 'MIMAS_PRIMARY_MODEL',
    configuredModel: 'gemini-3.1-flash-lite',
    rpmTarget: 12,
  },
  {
    tier: 'mimas',
    roleLabel: 'Mimas Fallback',
    envVar: 'MIMAS_FALLBACK_MODEL',
    configuredModel: 'gemini-3.5-flash-lite',
    rpmTarget: 12,
  },
];

const WORKFLOW_IR_CONTRACT_SKELETON = `WorkflowSpec {
  workflow_id: string
  name: string
  version: "1.0.0"
  description: string
  entry_node_id: string
  nodes: WorkflowNode[]
  edges: WorkflowEdge[]
  governance: {
    enable_mcp_firewall: true
    enable_mast_interceptor: true
    enable_dual_ledger: true
    stall_reset_threshold: 2
    max_steps: 12
    byzantine_consensus_threshold: 0.66
  }
}`;

export function CompilerParetoLab() {
  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-2 border border-slate-300 bg-white px-4 py-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-sm font-semibold tracking-wide text-slate-950 uppercase">
            Act 1 — Compiler &amp; Pareto Lab
          </h1>
          <p className="mt-0.5 text-xs text-slate-600">
            Structural shell for HALO spec parsing, Soft Mixed-Probability MCTS compilation,
            Typed Workflow IR inspection, and heterogeneous tier routing.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge label="NO ACTIVE COMPILE" tone="neutral" />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* 1. Task Specification */}
        <EmptyStatePanel
          code="1.1"
          title="Task Specification (HALO 1-Pass Parser)"
          subtitle="Natural-language prompt intake compiled into a typed TaskSpec."
          contractRef="TaskSpec (pending schema freeze)"
          className="xl:col-span-4"
        >
          <div className="flex flex-1 flex-col justify-between gap-3">
            <div className="border border-dashed border-slate-300 bg-slate-50 p-3">
              <p className="font-mono text-[11px] font-medium text-slate-700 uppercase">
                Awaiting Compiler Endpoint
              </p>
              <p className="mt-1 text-xs text-slate-600">
                `TaskSpec` fields and compile request routes are pending Kiro implementation and
                contract freeze in `docs/02-data-and-api-contracts.md`.
              </p>
            </div>
            <div className="flex items-center justify-between border-t border-slate-200 pt-3">
              <span className="font-mono text-[11px] text-slate-500">
                STATUS: INPUT LOCKED
              </span>
              <button
                type="button"
                disabled
                className="cursor-not-allowed border border-slate-300 bg-slate-100 px-3 py-1.5 font-mono text-[11px] font-medium text-slate-400 uppercase"
              >
                Compile Workflow (Pending)
              </button>
            </div>
          </div>
        </EmptyStatePanel>

        {/* 2. Workflow Topology */}
        <EmptyStatePanel
          code="1.2"
          title="Workflow Topology (DAG)"
          subtitle="Directed graph rendered from compiled WorkflowNode and WorkflowEdge definitions."
          contractRef="WorkflowSpec.nodes / edges"
          className="xl:col-span-8"
        >
          <div className="relative h-64 w-full border border-slate-200 bg-[#F8FAFC]">
            <ReactFlow
              nodes={[]}
              edges={[]}
              fitView
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable={false}
              proOptions={{ hideAttribution: true }}
            >
              <Background
                variant={BackgroundVariant.Dots}
                gap={20}
                size={1}
                color="#CBD5E1"
              />
            </ReactFlow>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center p-4 text-center">
              <div className="border border-slate-300 bg-white/95 px-4 py-3">
                <p className="font-mono text-[11px] font-semibold tracking-wider text-slate-700 uppercase">
                  Topology Canvas Empty — Awaiting Compiled WorkflowSpec
                </p>
                <p className="mt-1 font-mono text-[11px] text-slate-500">
                  Edge conditions: {DOCUMENTED_EDGE_CONDITIONS.join(' | ')}
                </p>
              </div>
            </div>
          </div>
        </EmptyStatePanel>

        {/* 3. Typed Workflow IR */}
        <EmptyStatePanel
          code="1.3"
          title="Typed Workflow IR (WorkflowSpec)"
          subtitle="Canonical Pydantic v2 IR schema replacing arbitrary exec() code execution."
          contractRef="docs/02-data-and-api-contracts.md"
          className="xl:col-span-5"
        >
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              {DOCUMENTED_OPERATORS.map((op) => (
                <span
                  key={op}
                  className="border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10px] text-slate-700"
                >
                  {op}
                </span>
              ))}
            </div>
            <pre className="overflow-x-auto border border-slate-200 bg-slate-950 p-3 font-mono text-[11px] leading-relaxed text-slate-200">
              {WORKFLOW_IR_CONTRACT_SKELETON}
            </pre>
            <p className="font-mono text-[11px] text-slate-500">
              Contract preview only. Live IR JSON renders here after compilation.
            </p>
          </div>
        </EmptyStatePanel>

        {/* 4. MCTS Search Progress & 5. Candidate Workflow Comparison */}
        <div className="flex flex-col gap-4 xl:col-span-7">
          <EmptyStatePanel
            code="1.4"
            title="MCTS Search Progress"
            subtitle="Soft Mixed-Probability MCTS rollouts guided by MAST failure telemetry."
            contractRef="MCTSNodeRecord (pending schema freeze)"
          >
            <div className="grid grid-cols-1 gap-px border border-slate-200 bg-slate-200 sm:grid-cols-3">
              <div className="bg-white p-3">
                <span className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                  Search Iterations
                </span>
                <p className="mt-1 font-mono text-sm font-medium text-slate-400">
                  — / — (Not Started)
                </p>
              </div>
              <div className="bg-white p-3">
                <span className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                  Experience Buffer
                </span>
                <p className="mt-1 font-mono text-sm font-medium text-slate-400">
                  0 Records
                </p>
              </div>
              <div className="bg-white p-3">
                <span className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">
                  MAST Feedback Loop
                </span>
                <p className="mt-1 font-mono text-sm font-medium text-slate-400">
                  Awaiting Telemetry
                </p>
              </div>
            </div>
          </EmptyStatePanel>

          <EmptyStatePanel
            code="1.5"
            title="Candidate Workflow Comparison"
            subtitle="Side-by-side operator structure, tier allocation, MAST penalties, and deterministic scores."
          >
            <div className="overflow-x-auto border border-slate-200">
              <table className="w-full border-collapse text-left font-mono text-[11px]">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-slate-600 uppercase">
                    <th className="px-3 py-2 font-medium">Candidate</th>
                    <th className="px-3 py-2 font-medium">Operators</th>
                    <th className="px-3 py-2 font-medium">Tier Mix</th>
                    <th className="px-3 py-2 font-medium">MAST Flags</th>
                    <th className="px-3 py-2 font-medium">Score</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                      No compiled candidate graphs available. Connect backend compiler to populate.
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </EmptyStatePanel>
        </div>

        {/* 6. Accuracy-Cost-Safety Pareto Frontier */}
        <EmptyStatePanel
          code="1.6"
          title="Accuracy–Cost–Safety Pareto Frontier"
          subtitle="Commercial USD shadow cost vs. deterministic pass rate across candidate topologies."
          className="xl:col-span-7"
        >
          <div className="relative h-60 w-full min-w-0 border border-slate-200 bg-white p-2">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ top: 12, right: 16, bottom: 20, left: 8 }}>
                <CartesianGrid stroke="#E2E8F0" strokeDasharray="2 2" />
                <XAxis
                  type="number"
                  dataKey="costUsd"
                  name="Shadow Cost (USD)"
                  domain={[0, 1]}
                  tick={{ fontSize: 10, fill: '#64748B', fontFamily: 'JetBrains Mono' }}
                  label={{
                    value: 'Commercial Shadow Cost (USD)',
                    position: 'insideBottom',
                    offset: -10,
                    fontSize: 10,
                    fill: '#475569',
                  }}
                />
                <YAxis
                  type="number"
                  dataKey="accuracy"
                  name="Verification Accuracy"
                  domain={[0, 1]}
                  tick={{ fontSize: 10, fill: '#64748B', fontFamily: 'JetBrains Mono' }}
                  label={{
                    value: 'Deterministic Score',
                    angle: -90,
                    position: 'insideLeft',
                    fontSize: 10,
                    fill: '#475569',
                  }}
                />
              </ScatterChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div className="border border-slate-300 bg-white/95 px-3 py-2 text-center">
                <p className="font-mono text-[11px] font-medium text-slate-700 uppercase">
                  Pareto Frontier Empty — 0 Candidates
                </p>
              </div>
            </div>
          </div>
        </EmptyStatePanel>

        {/* 7. Titan / Mimas Model Routing */}
        <EmptyStatePanel
          code="1.7"
          title="Titan / Mimas Model Routing"
          subtitle="Configured Gemini fallback cascade and local RPM targets from backend/.env.example."
          contractRef="ModelTier: titan | mimas | deterministic"
          className="xl:col-span-5"
        >
          <div className="overflow-x-auto border border-slate-200">
            <table className="w-full border-collapse text-left font-mono text-[11px]">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-600 uppercase">
                  <th className="px-3 py-2 font-medium">Tier</th>
                  <th className="px-3 py-2 font-medium">Env Binding</th>
                  <th className="px-3 py-2 font-medium">Configured Model</th>
                  <th className="px-3 py-2 font-medium">RPM Cap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {CASCADE_SLOTS.map((slot) => (
                  <tr key={slot.envVar} className="bg-white">
                    <td className="px-3 py-2 uppercase text-slate-800">{slot.tier}</td>
                    <td className="px-3 py-2 text-slate-500">{slot.envVar}</td>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      {slot.configuredModel}
                    </td>
                    <td className="px-3 py-2 text-slate-700">{slot.rpmTarget}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2.5 font-mono text-[10px] text-slate-500">
            Static environment template only. Live token/USD telemetry activates after Kiro
            implements `backend/core/llm_client.py`.
          </p>
        </EmptyStatePanel>
      </div>
    </div>
  );
}
