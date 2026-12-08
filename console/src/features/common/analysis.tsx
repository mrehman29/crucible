import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { call, client, type Schemas } from '../../api/client';
import { analysisModes, runStudy, type Analysis } from '../../api/adapters';
import { useApi } from '../../lib/useApi';
import { useShellData } from '../../app/shellData';
import { Icon } from '../../components/Icon';
import { Segment } from '../../components/ui';

export type Mode = 'on' | 'off';

/** Shared analysis query: `run` and `thinking`, `seed` and `tag.<key>` live in the URL. */
export function useAnalysisQuery(study: string) {
  const [sp, setSp] = useSearchParams();
  const runId = sp.get('run') ?? undefined;
  const analysis = useApi<Analysis>(
    (signal) => call(client.GET('/api/analysis/{study}', { params: { path: { study }, query: runId ? { run_id: runId } : {} }, signal })),
    [study, runId],
  );
  const modes = analysis.data ? analysisModes(analysis.data) : [];
  const thinkingParam = sp.get('thinking');
  const mode: Mode | null = (thinkingParam === 'on' || thinkingParam === 'off') && (modes.length === 0 || modes.includes(thinkingParam))
    ? thinkingParam
    : ((modes[0] as Mode | undefined) ?? null);
  const seedSet = sp.get('seed') === 'private' ? 'private' : 'public';
  const tagFilters: Record<string, string> = {};
  sp.forEach((v, k) => {
    if (k.startsWith('tag.')) tagFilters[k.slice(4)] = v;
  });
  const setMany = (kv: Record<string, string | null>) => {
    setSp(
      (prev) => {
        const n = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(kv)) {
          if (v === null || v === '') n.delete(k);
          else n.set(k, v);
        }
        return n;
      },
      { replace: true },
    );
  };
  const set = (k: string, v: string | null) => setMany({ [k]: v });
  return { analysis, runId, mode, modes, seedSet, tagFilters, set, setMany, sp } as const;
}

export function useStudyRuns(study: string): Schemas['RunStateResponse'][] {
  const { runs } = useShellData();
  return useMemo(() => (runs ?? []).filter((r) => runStudy(r) === study), [runs, study]);
}

export function RunSelect({ study, value, onChange }: { study: string; value: string | undefined; onChange: (v: string | null) => void }) {
  const runs = useStudyRuns(study);
  return (
    <label className="row">
      <span className="sr-only">Run</span>
      <select className="select mono" style={{ width: 300 }} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)} aria-label="Run">
        <option value="">all runs (latest analysis)</option>
        {runs.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            run {r.run_id}
          </option>
        ))}
      </select>
    </label>
  );
}

export function ModeSegment({ modes, value, onChange }: { modes: string[]; value: Mode | null; onChange: (m: Mode) => void }) {
  const opts = (['on', 'off'] as const).filter((m) => modes.length === 0 || modes.includes(m));
  if (!opts.length || value === null) return null;
  return <Segment label="thinking" options={opts.map((m) => ({ id: m, label: m }))} value={value} onChange={onChange} />;
}

/** Tag filter chips from the union of tag keys over the given rows. Click cycles the values. */
const TAG_ORDER = ['family', 'arch', 'source', 'quant'];

export function TagFilters({
  tagRows,
  value,
  onChange,
  compact = false,
}: {
  compact?: boolean;
  tagRows: Record<string, string>[];
  value: Record<string, string>;
  onChange: (key: string, v: string | null) => void;
}) {
  const keys = useMemo(() => {
    const m = new Map<string, Set<string>>();
    for (const t of tagRows) for (const [k, v] of Object.entries(t)) (m.get(k) ?? m.set(k, new Set()).get(k)!).add(v);
    // A5.1 tag keys first in schema order, then other tag keys, then the serving backend.
    const rank = (k: string) => (TAG_ORDER.includes(k) ? TAG_ORDER.indexOf(k) : k === 'backend' ? 99 : 50);
    return [...m.entries()].sort((a, b) => rank(a[0]) - rank(b[0])).map(([k, vs]) => [k, [...vs].sort()] as const);
  }, [tagRows]);
  // Compact (analysis toolbars): the first two schema tag keys; any other key appears once filtered.
  const shownKeys = compact ? keys.filter(([k], i) => i < 2 || value[k] !== undefined) : keys;
  if (!shownKeys.length) return null;
  return (
    <div className="row tag-filters" role="group" aria-label="Filter by tag">
      <Icon name="filter" />
      {compact ? null : <span className="t-small t-secondary">Filter by tag</span>}
      {shownKeys.map(([k, vs]) => {
        const cur = value[k];
        const next = cur === undefined ? vs[0] : vs[vs.indexOf(cur) + 1] ?? null;
        return (
          <button
            key={k}
            type="button"
            className="chip"
            aria-pressed={cur !== undefined}
            onClick={() => onChange(k, next)}
          >
            <span className="chip-key">{k}</span>
            <span>{cur ?? 'any'}</span>
            <Icon name={cur ? 'x' : 'plus'} size={12} />
          </button>
        );
      })}
    </div>
  );
}

export function matchesTags(tags: Record<string, string>, filters: Record<string, string>): boolean {
  return Object.entries(filters).every(([k, v]) => tags[k] === v);
}
