import { useMemo } from 'react';
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts';
import type { MCTSNodeRecord } from '../../types/api';
import { formatPct, formatUsd, mutationName } from '../../lib/format';
import { baselineCost, costReduction } from '../../lib/metrics';

interface Point {
  id: string;
  round: number;
  cost: number;
  pass: number;
  mast: number;
  label: string;
  pareto: boolean;
  best: boolean;
  reduction: number | null;
}

interface ParetoChartProps {
  nodes: MCTSNodeRecord[];
  paretoIds: ReadonlySet<string>;
  bestId: string | null;
  selectedId: string | null;
  onSelect: (nodeId: string) => void;
}

function TooltipBody({ active, payload }: { active?: boolean; payload?: Array<{ payload?: Point }> }) {
  const point = active ? payload?.[0]?.payload : undefined;
  if (!point) return null;
  return (
    <div className="border border-line-strong bg-surface px-2.5 py-2 text-xs shadow-[0_8px_24px_-12px_rgba(14,23,38,0.3)]">
      <div className="flex items-baseline gap-2">
        <span className="num font-semibold">R{point.round}</span>
        <span className="font-mono text-2xs text-ink-2">{point.label}</span>
      </div>
      <dl className="mt-1 grid grid-cols-[auto_auto] gap-x-3 font-mono text-2xs">
        <dt className="text-muted">cost/run</dt>
        <dd>{formatUsd(point.cost)}</dd>
        <dt className="text-muted">pass rate</dt>
        <dd>{point.pass.toFixed(0)}%</dd>
        <dt className="text-muted">MAST rate</dt>
        <dd>{formatPct(point.mast)}</dd>
        {point.reduction !== null ? (
          <>
            <dt className="text-muted">vs R0</dt>
            <dd className={point.reduction > 0 ? 'text-pass' : 'text-block'}>
              {point.reduction > 0 ? '−' : '+'}
              {Math.abs(point.reduction * 100).toFixed(1)}% cost
            </dd>
          </>
        ) : null}
      </dl>
      <p className="mt-1 font-mono text-[10px] text-muted">{point.pareto ? 'Pareto-optimal (backend)' : 'Dominated'}{point.best ? ' · winner' : ''}</p>
    </div>
  );
}

export function ParetoChart({ nodes, paretoIds, bestId, selectedId, onSelect }: ParetoChartProps) {
  const base = baselineCost(nodes);
  const points = useMemo<Point[]>(
    () =>
      nodes
        .filter((n) => Number.isFinite(n.total_cost_usd) && Number.isFinite(n.pass_rate))
        .map((n) => ({
          id: n.node_id,
          round: n.round_idx,
          cost: n.total_cost_usd,
          pass: n.pass_rate * 100,
          mast: n.mast_violation_rate,
          label: n.round_idx === 0 ? 'baseline' : mutationName(n.mutation_summary),
          pareto: paretoIds.has(n.node_id),
          best: n.node_id === bestId,
          reduction: costReduction(n, base),
        })),
    [nodes, paretoIds, bestId, base],
  );
  const frontier = points.filter((p) => p.pareto);
  const dominated = points.filter((p) => !p.pareto);
  const maxCost = Math.max(...points.map((p) => p.cost), 0);

  const renderShape = (tone: 'pass' | 'dominated') =>
    function Shape(props: unknown) {
      const { cx, cy, payload } = props as { cx?: number; cy?: number; payload?: Point };
      if (cx === undefined || cy === undefined || !payload) return <g />;
      const selected = payload.id === selectedId;
      return (
        <g onClick={() => onSelect(payload.id)} style={{ cursor: 'pointer' }}>
          {selected ? <circle cx={cx} cy={cy} r={10} fill="none" stroke="var(--color-ink)" strokeWidth={1.5} /> : null}
          {tone === 'pass' ? (
            <circle cx={cx} cy={cy} r={6} fill="var(--color-pass)" stroke="#fff" strokeWidth={1.5} />
          ) : (
            <circle cx={cx} cy={cy} r={5} fill="#fff" stroke="var(--color-mimas)" strokeWidth={1.5} />
          )}
          <text x={cx + 9} y={cy - 8} fontSize={10.5} fontFamily="var(--font-mono)" fill="var(--color-ink-2)">
            R{payload.round}
          </text>
        </g>
      );
    };

  const summary =
    points.length === 0
      ? 'No candidates evaluated yet.'
      : `${points.length} candidates; ${frontier.length} Pareto-optimal: ${frontier
          .map((p) => `R${p.round} ${formatUsd(p.cost)} at ${p.pass.toFixed(0)}% pass`)
          .join('; ')}.`;

  return (
    <figure className="m-0">
      <div className="h-[300px] w-full" aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 16, right: 28, bottom: 30, left: 8 }}>
            <CartesianGrid stroke="var(--color-line)" strokeDasharray="0" />
            <XAxis
              type="number"
              dataKey="cost"
              name="Cost per run"
              domain={[0, maxCost > 0 ? maxCost * 1.15 : 1]}
              tickFormatter={(v: number) => formatUsd(v, maxCost < 0.01 ? 4 : 3)}
              tick={{ fontSize: 10.5, fontFamily: 'var(--font-mono)', fill: 'var(--color-muted)' }}
              stroke="var(--color-line-strong)"
              label={{ value: 'Cost per run (USD)', position: 'insideBottom', offset: -18, fontSize: 11, fill: 'var(--color-muted)' }}
            />
            <YAxis
              type="number"
              dataKey="pass"
              name="Pass rate"
              domain={[0, 100]}
              ticks={[0, 25, 50, 75, 100]}
              tickFormatter={(v: number) => `${v}%`}
              tick={{ fontSize: 10.5, fontFamily: 'var(--font-mono)', fill: 'var(--color-muted)' }}
              stroke="var(--color-line-strong)"
              width={44}
              label={{ value: 'Pass rate', angle: -90, position: 'insideLeft', offset: 10, fontSize: 11, fill: 'var(--color-muted)' }}
            />
            <Tooltip content={<TooltipBody />} cursor={{ stroke: 'var(--color-line-strong)', strokeDasharray: '3 3' }} isAnimationActive={false} />
            <Scatter name="Dominated" data={dominated} shape={renderShape('dominated')} isAnimationActive={false} />
            <Scatter name="Pareto-optimal" data={frontier} shape={renderShape('pass')} isAnimationActive={false} />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-3 py-1.5 text-2xs text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-pass" aria-hidden="true" /> Pareto-optimal (backend pareto_node_ids)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-full border-[1.5px] border-mimas bg-white" aria-hidden="true" /> Dominated
        </span>
        <span className="sr-only">{summary}</span>
      </figcaption>
    </figure>
  );
}
