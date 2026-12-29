import { useMemo } from 'react';
import type { MCTSNodeRecord } from '../../types/api';
import { formatPct, formatScore, formatUsd, mutationName, shortNodeId } from '../../lib/format';
import { Glyph } from '../ui/StatusTag';

const W = 176;
const H = 92;
const GAP_X = 36;
const GAP_Y = 14;
const PAD = 12;

interface TreeProps {
  nodes: MCTSNodeRecord[];
  paretoIds: ReadonlySet<string>;
  bestId: string | null;
  selectedId: string | null;
  onSelect: (nodeId: string) => void;
}

interface Placed {
  node: MCTSNodeRecord;
  x: number;
  y: number;
}

function layout(nodes: MCTSNodeRecord[]): { placed: Placed[]; width: number; height: number } {
  const rounds = [...new Set(nodes.map((n) => n.round_idx))].sort((a, b) => a - b);
  const column = new Map(rounds.map((r, i) => [r, i]));
  const rowsPerColumn = new Map<number, number>();
  const placed: Placed[] = [];
  const ordered = [...nodes].sort((a, b) => a.round_idx - b.round_idx || a.node_id.localeCompare(b.node_id));
  for (const node of ordered) {
    const col = column.get(node.round_idx) ?? 0;
    const row = rowsPerColumn.get(col) ?? 0;
    rowsPerColumn.set(col, row + 1);
    placed.push({ node, x: PAD + col * (W + GAP_X), y: PAD + row * (H + GAP_Y) });
  }
  const maxRows = Math.max(1, ...rowsPerColumn.values());
  return {
    placed,
    width: PAD * 2 + rounds.length * W + Math.max(0, rounds.length - 1) * GAP_X,
    height: PAD * 2 + maxRows * H + (maxRows - 1) * GAP_Y,
  };
}

/** MCTS search tree laid out by round (x) with parent → child mutation edges. */
export function MCTSEvolutionTree({ nodes, paretoIds, bestId, selectedId, onSelect }: TreeProps) {
  const { placed, width, height } = useMemo(() => layout(nodes), [nodes]);
  const byId = useMemo(() => new Map(placed.map((p) => [p.node.node_id, p])), [placed]);

  return (
    <div className="scroll-thin overflow-x-auto">
      <div className="relative" style={{ width, height }}>
        <svg width={width} height={height} className="absolute inset-0" aria-hidden="true">
          {placed.map(({ node, x, y }) => {
            const parent = node.parent_id ? byId.get(node.parent_id) : undefined;
            if (!parent) return null;
            const x1 = parent.x + W;
            const y1 = parent.y + H / 2;
            const x2 = x;
            const y2 = y + H / 2;
            const mid = (x1 + x2) / 2;
            return (
              <g key={node.node_id}>
                <path d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2 - 5},${y2}`} fill="none" stroke="var(--color-line-strong)" strokeWidth={1.25} />
                <path d={`M${x2 - 6},${y2 - 3.5} L${x2},${y2} L${x2 - 6},${y2 + 3.5}`} fill="none" stroke="var(--color-faint)" strokeWidth={1.25} />
              </g>
            );
          })}
        </svg>
        {placed.map(({ node, x, y }) => {
          const pareto = paretoIds.has(node.node_id);
          const best = node.node_id === bestId;
          const selected = node.node_id === selectedId;
          const codes = node.targeted_mast_codes ?? [];
          const name = node.round_idx === 0 ? 'BASELINE_MONOLITHIC_TITAN' : mutationName(node.mutation_summary);
          return (
            <button
              key={node.node_id}
              type="button"
              onClick={() => onSelect(node.node_id)}
              aria-pressed={selected}
              aria-label={`Round ${node.round_idx}, ${name}, pass rate ${formatPct(node.pass_rate)}, cost ${formatUsd(node.total_cost_usd)}${pareto ? ', Pareto-optimal' : ''}${best ? ', winner' : ''}`}
              title={`${node.node_id}\n${node.mutation_summary}`}
              className={`absolute flex flex-col items-stretch border bg-surface px-2.5 py-2 text-left transition-[border-color,box-shadow] duration-100 hover:border-ink-2 ${
                selected ? 'border-ink shadow-[0_0_0_1px_var(--color-ink)]' : 'border-line-strong'
              }`}
              style={{ left: x, top: y, width: W, height: H }}
            >
              {pareto ? <span aria-hidden="true" className="absolute inset-x-[-1px] top-[-1px] h-[3px] bg-pass" /> : null}
              <span className="flex items-baseline justify-between gap-2">
                <span className="flex min-w-0 items-baseline gap-1.5">
                  <span className="num text-xs font-semibold text-ink">R{node.round_idx}</span>
                  <span className="truncate font-mono text-2xs text-ink-2">{name}</span>
                </span>
              </span>
              <span className="mt-1.5 grid grid-cols-2 gap-x-2 font-mono text-2xs leading-[15px]">
                <span className={node.pass_rate >= 1 ? 'text-pass' : 'text-ink'}>pass {formatPct(node.pass_rate)}</span>
                <span className="text-ink">{formatUsd(node.total_cost_usd)}</span>
                <span className={node.mast_violation_rate > 0 ? 'text-block' : 'text-pass'}>MAST {formatPct(node.mast_violation_rate)}</span>
                <span className="text-ink">J {formatScore(node.composite_score)}</span>
              </span>
              <span className="mt-auto flex items-center justify-between gap-1 pt-1">
                <span className="truncate font-mono text-[10px] text-muted" title={codes.join(', ')}>
                  {codes.length ? codes.join(' ') : node.round_idx === 0 ? 'root' : 'no targets'}
                </span>
                <span className="flex shrink-0 items-center gap-1.5 font-mono text-[10px] font-semibold tracking-wide">
                  {pareto ? (
                    <span className="inline-flex items-center gap-1 text-pass">
                      <Glyph tone="pass" />
                      PARETO
                    </span>
                  ) : null}
                  {best ? <span className="bg-ink px-1 text-white">WIN</span> : null}
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Round-by-round mutation log of the same nodes (keyboard-friendly table view). */
export function MutationTimeline({ nodes, paretoIds, bestId, selectedId, onSelect }: TreeProps) {
  const ordered = useMemo(() => [...nodes].sort((a, b) => a.round_idx - b.round_idx || a.node_id.localeCompare(b.node_id)), [nodes]);
  return (
    <div className="scroll-thin max-h-[280px] overflow-auto">
      <table className="data-table">
        <thead>
          <tr>
            <th>Rnd</th>
            <th>Mutation</th>
            <th>Targets</th>
            <th className="text-right">Pass</th>
            <th className="text-right">Cost</th>
            <th className="text-right">MAST</th>
            <th className="text-right">J(W)</th>
            <th>Front</th>
          </tr>
        </thead>
        <tbody>
          {ordered.map((n) => {
            const selected = n.node_id === selectedId;
            return (
              <tr
                key={n.node_id}
                className={`is-interactive ${selected ? 'is-selected' : ''}`}
                onClick={() => onSelect(n.node_id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelect(n.node_id);
                  }
                }}
                tabIndex={0}
                aria-selected={selected}
              >
                <td className="num">R{n.round_idx}</td>
                <td className="max-w-[240px]">
                  <span className="font-mono text-ink">{n.round_idx === 0 ? 'baseline' : mutationName(n.mutation_summary)}</span>
                  <span className="block truncate text-2xs text-muted" title={n.mutation_summary}>
                    {n.mutation_summary}
                  </span>
                </td>
                <td className="max-w-[150px] font-mono text-2xs break-words text-ink-2">{(n.targeted_mast_codes ?? []).join(' ') || '—'}</td>
                <td className={`num text-right ${n.pass_rate >= 1 ? 'text-pass' : ''}`}>{formatPct(n.pass_rate)}</td>
                <td className="num text-right">{formatUsd(n.total_cost_usd)}</td>
                <td className={`num text-right ${n.mast_violation_rate > 0 ? 'text-block' : ''}`}>{formatPct(n.mast_violation_rate)}</td>
                <td className="num text-right">{formatScore(n.composite_score)}</td>
                <td className="font-mono text-2xs whitespace-nowrap">
                  {paretoIds.has(n.node_id) ? <span className="text-pass">pareto</span> : <span className="text-faint">dominated</span>}
                  {n.node_id === bestId ? <span className="ml-1.5 font-semibold text-ink">win</span> : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <span className="sr-only">Node ids: {ordered.map((n) => shortNodeId(n.node_id)).join(', ')}</span>
    </div>
  );
}
