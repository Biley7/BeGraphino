import { useMemo } from 'react';
import type { WorkflowEdge, WorkflowSpec } from '../../types/api';
import { TIER_LABEL, TIER_TEXT_CLASS, type Tone } from '../../lib/semantics';
import { Glyph } from '../ui/StatusTag';

export type NodeRunState = 'idle' | 'running' | 'passed' | 'failed' | 'blocked' | 'awaiting_approval';

export interface NodeRunInfo {
  state: NodeRunState;
  attempts: number;
  lastOutcome: string | null;
}

const STATE_TONE: Record<NodeRunState, Tone> = {
  idle: 'neutral',
  running: 'info',
  passed: 'pass',
  failed: 'block',
  blocked: 'block',
  awaiting_approval: 'warn',
};

const STATE_BORDER: Record<NodeRunState, string> = {
  idle: 'border-line-strong',
  running: 'border-info',
  passed: 'border-pass',
  failed: 'border-block',
  blocked: 'border-block',
  awaiting_approval: 'border-warn',
};

const STATE_TEXT: Record<NodeRunState, string> = {
  idle: 'text-faint',
  running: 'text-info',
  passed: 'text-pass',
  failed: 'text-block',
  blocked: 'text-block',
  awaiting_approval: 'text-warn',
};

const W = 160;
const H = 64;
const GAP_X = 56;
const GAP_Y = 22;
const PAD_X = 14;
const PAD_TOP = 14;
const BACK_LANE = 26;

interface Layout {
  pos: Map<string, { x: number; y: number }>;
  forward: WorkflowEdge[];
  back: WorkflowEdge[];
  width: number;
  height: number;
  backDepth: number;
}

function computeLayout(spec: WorkflowSpec): Layout {
  const ids = spec.nodes.map((n) => n.id);
  const known = new Set(ids);
  const edges = spec.edges.filter((e) => known.has(e.source) && known.has(e.target));
  const out = new Map<string, WorkflowEdge[]>(ids.map((id) => [id, []]));
  for (const e of edges) out.get(e.source)?.push(e);

  // DFS from the entry: an edge into a node still on the stack is a back edge (cycle).
  const back = new Set<WorkflowEdge>();
  const state = new Map<string, 0 | 1 | 2>();
  const visit = (id: string) => {
    state.set(id, 1);
    for (const e of out.get(id) ?? []) {
      const s = state.get(e.target) ?? 0;
      if (s === 1) back.add(e);
      else if (s === 0) visit(e.target);
    }
    state.set(id, 2);
  };
  if (known.has(spec.entry_node_id)) visit(spec.entry_node_id);
  for (const id of ids) if (!state.get(id)) visit(id);

  const forward = edges.filter((e) => !back.has(e) && e.source !== e.target);
  // Longest-path layering over the forward DAG.
  const layer = new Map<string, number>(ids.map((id) => [id, 0]));
  for (let pass = 0; pass < ids.length; pass += 1) {
    let changed = false;
    for (const e of forward) {
      const next = (layer.get(e.source) ?? 0) + 1;
      if (next > (layer.get(e.target) ?? 0)) {
        layer.set(e.target, next);
        changed = true;
      }
    }
    if (!changed) break;
  }
  const columns = new Map<number, string[]>();
  for (const id of ids) {
    const l = layer.get(id) ?? 0;
    columns.set(l, [...(columns.get(l) ?? []), id]);
  }
  const maxRows = Math.max(1, ...[...columns.values()].map((c) => c.length));
  const colCount = Math.max(1, ...columns.keys()) + 1;
  const contentH = maxRows * H + (maxRows - 1) * GAP_Y;
  const pos = new Map<string, { x: number; y: number }>();
  for (const [col, members] of columns) {
    const blockH = members.length * H + (members.length - 1) * GAP_Y;
    const offset = (contentH - blockH) / 2;
    members.forEach((id, row) => pos.set(id, { x: PAD_X + col * (W + GAP_X), y: PAD_TOP + offset + row * (H + GAP_Y) }));
  }
  const span = (e: WorkflowEdge) => Math.abs((layer.get(e.source) ?? 0) - (layer.get(e.target) ?? 0));
  const backEdges = edges.filter((e) => back.has(e) || e.source === e.target).sort((a, b) => span(a) - span(b));
  const backDepth = backEdges.length;
  return {
    pos,
    forward,
    back: backEdges,
    width: PAD_X * 2 + colCount * W + (colCount - 1) * GAP_X,
    height: PAD_TOP + contentH + (backDepth ? 18 + backDepth * BACK_LANE : PAD_TOP),
    backDepth,
  };
}

function conditionLabel(edge: WorkflowEdge): string | null {
  const c = edge.condition ?? 'always';
  return c === 'always' ? null : c;
}

interface WorkflowDAGProps {
  spec: WorkflowSpec;
  runInfo?: ReadonlyMap<string, NodeRunInfo>;
  currentNodeId?: string | null;
  selectedNodeId?: string | null;
  onSelectNode?: (nodeId: string) => void;
  showStates?: boolean;
}

/** Typed Workflow IR rendered left → right; cycles (retry/verify loops) run underneath. */
export function WorkflowDAG({ spec, runInfo, currentNodeId, selectedNodeId, onSelectNode, showStates = false }: WorkflowDAGProps) {
  const layout = useMemo(() => computeLayout(spec), [spec]);
  const contentBottom = Math.max(...[...layout.pos.values()].map((p) => p.y + H), PAD_TOP + H);

  return (
    <div className="scroll-thin overflow-x-auto">
      <div className="relative" style={{ width: layout.width, height: layout.height }}>
        <svg width={layout.width} height={layout.height} className="absolute inset-0" aria-hidden="true">
          <defs>
            <marker id={`arrow-${spec.workflow_id}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0.5 L7,4 L0,7.5" fill="none" stroke="var(--color-muted)" strokeWidth="1.2" />
            </marker>
          </defs>
          {layout.forward.map((e, i) => {
            const a = layout.pos.get(e.source);
            const b = layout.pos.get(e.target);
            if (!a || !b) return null;
            const x1 = a.x + W;
            const y1 = a.y + H / 2;
            const x2 = b.x - 2;
            const y2 = b.y + H / 2;
            const mid = (x1 + x2) / 2;
            const label = conditionLabel(e);
            const dashed = e.condition === 'on_fail' || e.condition === 'on_block';
            return (
              <g key={`f-${i}`}>
                <path
                  d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`}
                  fill="none"
                  stroke="var(--color-line-strong)"
                  strokeWidth={1.25}
                  strokeDasharray={dashed ? '4 3' : undefined}
                  markerEnd={`url(#arrow-${spec.workflow_id})`}
                />
                {label ? (
                  <text x={mid} y={(y1 + y2) / 2 - 5} textAnchor="middle" fontSize={10} fontFamily="var(--font-mono)" fill="var(--color-muted)" stroke="#fbfcfd" strokeWidth={4} paintOrder="stroke">
                    {label}
                  </text>
                ) : null}
              </g>
            );
          })}
          {layout.back.map((e, i) => {
            const a = layout.pos.get(e.source);
            const b = layout.pos.get(e.target);
            if (!a || !b) return null;
            const lane = contentBottom + 16 + i * BACK_LANE;
            const x1 = a.x + W / 2 + 12 + i * 10;
            const x2 = b.x + W / 2 - 12 - i * 10;
            const label = conditionLabel(e) ?? 'always';
            const self = e.source === e.target;
            const d = self
              ? `M${a.x + W - 30},${a.y + H} C${a.x + W - 30},${lane} ${a.x + 30},${lane} ${a.x + 30},${a.y + H + 2}`
              : `M${x1},${a.y + H} L${x1},${lane - 6} Q${x1},${lane} ${x1 - 6},${lane} L${x2 + 6},${lane} Q${x2},${lane} ${x2},${lane - 6} L${x2},${b.y + H + 2}`;
            return (
              <g key={`b-${i}`}>
                <path d={d} fill="none" stroke="var(--color-faint)" strokeWidth={1.25} strokeDasharray="4 3" markerEnd={`url(#arrow-${spec.workflow_id})`} />
                <text
                  x={self ? a.x + W / 2 : (x1 + x2) / 2}
                  y={lane + 3.5}
                  textAnchor="middle"
                  fontSize={10}
                  fontFamily="var(--font-mono)"
                  fill="var(--color-muted)"
                  stroke="#fbfcfd"
                  strokeWidth={4}
                  paintOrder="stroke"
                >
                  {label} ↺
                </text>
              </g>
            );
          })}
        </svg>
        {spec.nodes.map((node) => {
          const p = layout.pos.get(node.id);
          if (!p) return null;
          const info = runInfo?.get(node.id);
          const isCurrent = currentNodeId === node.id;
          const st: NodeRunState = info?.state ?? (isCurrent ? 'running' : 'idle');
          const selected = selectedNodeId === node.id;
          const entry = node.id === spec.entry_node_id;
          const Tag = onSelectNode ? 'button' : 'div';
          return (
            <Tag
              key={node.id}
              {...(onSelectNode ? { type: 'button' as const, onClick: () => onSelectNode(node.id), 'aria-pressed': selected } : {})}
              title={`${node.id} · ${node.operator} · ${node.model_tier}\npublishes ${node.published_artifact}`}
              className={`absolute flex flex-col border bg-surface px-2 py-1.5 text-left ${showStates ? STATE_BORDER[st] : 'border-line-strong'} ${
                selected ? 'shadow-[0_0_0_1px_var(--color-ink)]' : ''
              } ${onSelectNode ? 'hover:bg-[#fafbfc]' : ''}`}
              style={{ left: p.x, top: p.y, width: W, height: H }}
            >
              <span className="flex items-center justify-between gap-1">
                <span className="truncate font-mono text-xs font-semibold text-ink">{node.id}</span>
                {entry ? <span className="font-mono text-[9.5px] tracking-wide text-muted uppercase">entry</span> : null}
              </span>
              <span className="truncate text-2xs text-ink-2">{node.operator}</span>
              <span className="mt-auto flex items-center justify-between gap-1">
                <span className={`font-mono text-[10px] font-semibold tracking-wide ${TIER_TEXT_CLASS[node.model_tier]}`}>{TIER_LABEL[node.model_tier]}</span>
                {showStates ? (
                  <span className={`inline-flex items-center gap-1 font-mono text-[10px] tracking-wide whitespace-nowrap uppercase ${STATE_TEXT[st]}`} title={st}>
                    <Glyph tone={STATE_TONE[st]} pulse={st === 'running'} />
                    {st === 'awaiting_approval' ? 'awaiting' : st}
                    {info && info.attempts > 1 ? <span className="text-muted">×{info.attempts}</span> : null}
                  </span>
                ) : (
                  <span className="truncate font-mono text-[10px] text-muted">{node.published_artifact}</span>
                )}
              </span>
            </Tag>
          );
        })}
      </div>
      {spec.edges.length !== layout.forward.length + layout.back.length ? (
        <p className="px-3 pb-2 text-2xs text-warn">Some edges reference unknown node ids and are not drawn.</p>
      ) : null}
    </div>
  );
}
