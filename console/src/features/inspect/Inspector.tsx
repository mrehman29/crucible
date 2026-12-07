import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, type Schemas } from '../../api/client';
import { isObj, needles, overflow, traceTurns, type OutputDoc } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, Dialog, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, TabPanel, Tabs } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtFixed, fmtInt, fmtSeed, fmtScore } from '../../lib/format';
import { toStudy } from '../../api/adapters';

type Result = Schemas['Result'];
const ERROR_TYPES = ['timeout', 'parse_error', 'api_error', 'context_overflow', 'tool_loop_limit'];
const PAGE = 100;

export function Inspector() {
  const { ref } = useParams();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const shell = useShellData();
  const study = sp.get('study') ?? '';
  usePageMeta([...(study ? [{ label: study, to: `/results/${encodeURIComponent(study)}` }] : []), { label: 'Output inspector' }, ...(ref ? [{ label: ref.split('/').pop() ?? ref }] : [])]);

  const q = {
    study: study || undefined,
    run_id: sp.get('run') ?? undefined,
    suite: sp.get('suite') ?? undefined,
    model: sp.get('model') ?? undefined,
    thinking: sp.get('thinking') === 'on' ? true : sp.get('thinking') === 'off' ? false : undefined,
    seed_set: sp.get('seed_set') ?? undefined,
    passed: sp.get('passed') === 'true' ? true : sp.get('passed') === 'false' ? false : undefined,
    error: sp.get('error') ?? undefined,
  };
  const qKey = JSON.stringify(q);
  const [pages, setPages] = useState<Result[]>([]);
  const [cursor, setCursor] = useState<number | null>(null);
  const list = useApi(
    (signal) => call(client.GET('/api/results', { params: { query: { ...q, cursor: 0, limit: PAGE } }, signal })),
    [qKey],
  );
  useEffect(() => {
    if (list.data) {
      setPages(list.data.items ?? []);
      setCursor(list.data.next_cursor ?? null);
    }
  }, [list.data]);
  const [moreErr, setMoreErr] = useState<ApiError | null>(null);
  const loadMore = async () => {
    if (cursor === null) return;
    try {
      const r = await call(client.GET('/api/results', { params: { query: { ...q, cursor, limit: PAGE } } }));
      setPages((p) => [...p, ...(r.items ?? [])]);
      setCursor(r.next_cursor ?? null);
    } catch (e) {
      setMoreErr(e as ApiError);
    }
  };

  const records = pages;
  const idx = ref ? records.findIndex((r) => r.output_ref === ref) : -1;
  const record = idx >= 0 ? records[idx] : null;
  const listRef = useRef<HTMLUListElement>(null);
  const [focusIdx, setFocusIdx] = useState(0);
  const open = (r: Result) => nav({ pathname: `/inspect/${encodeURIComponent(r.output_ref)}`, search: sp.toString() });

  const setFilter = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    setSp(n, { replace: true });
  };
  const studies = (shell.studies ?? []).map(toStudy);
  const suites = [...new Set(records.map((r) => r.suite))];
  const labels = [...new Set(records.map((r) => r.model_label))];

  return (
    <>
      <h1 className="sr-only">Output inspector</h1>
      <div className="row" role="group" aria-label="Record filters">
        <Icon name="filter" />
        <FilterSelect label="study" value={study} onChange={(v) => setFilter('study', v)} options={studies.map((s) => s.name)} />
        <FilterSelect label="suite" value={sp.get('suite') ?? ''} onChange={(v) => setFilter('suite', v)} options={suites} />
        <FilterSelect label="model" value={sp.get('model') ?? ''} onChange={(v) => setFilter('model', v)} options={labels} />
        <FilterSelect label="thinking" value={sp.get('thinking') ?? ''} onChange={(v) => setFilter('thinking', v)} options={['on', 'off']} />
        <FilterSelect label="seed set" value={sp.get('seed_set') ?? ''} onChange={(v) => setFilter('seed_set', v)} options={['public', 'private']} />
        <FilterSelect label="result" value={sp.get('passed') ?? ''} onChange={(v) => setFilter('passed', v)} options={['true', 'false']} labels={{ true: 'passed', false: 'failed' }} />
        <FilterSelect label="error" value={sp.get('error') ?? ''} onChange={(v) => setFilter('error', v)} options={ERROR_TYPES} />
        {sp.get('run') ? (
          <button type="button" className="chip" aria-pressed="true" onClick={() => setFilter('run', '')}>
            run {sp.get('run')} <Icon name="x" size={12} />
          </button>
        ) : null}
      </div>
      {list.error ? <ErrorBanner error={list.error} onRetry={list.reload} what="Results" /> : null}
      <div className="grid grid-side-main" style={{ gridTemplateColumns: 'minmax(260px, 340px) minmax(0, 1fr)' }}>
        <Card title="Records" sub={list.data ? `${fmtInt(list.data.total)} matching · ↑/↓ to move, Enter to open` : 'GET /api/results'}>
          {!list.data ? (
            <Busy busy={list.slow} label="records">
              {list.slow ? <SkeletonCard rows={6} title={false} /> : <div aria-busy="true" />}
            </Busy>
          ) : records.length === 0 ? (
            <StateMessage icon="inspect" title="No records">
              {study ? 'No results match these filters.' : 'Pick a study to list its records.'}
            </StateMessage>
          ) : (
            <>
              <ul
                ref={listRef}
                className="plain-list"
                role="listbox"
                aria-label="Result records"
                tabIndex={0}
                aria-activedescendant={`rec-${focusIdx}`}
                style={{ gap: 4, maxHeight: 640, overflow: 'auto' }}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                    e.preventDefault();
                    const n = Math.max(0, Math.min(records.length - 1, focusIdx + (e.key === 'ArrowDown' ? 1 : -1)));
                    setFocusIdx(n);
                    document.getElementById(`rec-${n}`)?.scrollIntoView({ block: 'nearest' });
                  } else if (e.key === 'Enter' && records[focusIdx]) {
                    e.preventDefault();
                    open(records[focusIdx]);
                  }
                }}
              >
                {records.map((r, i) => (
                  <li
                    key={`${r.output_ref}-${i}`}
                    id={`rec-${i}`}
                    role="option"
                    aria-selected={r.output_ref === ref}
                    className={`list-row${i === focusIdx ? ' selected' : ''}`}
                    style={{
                      padding: '6px 8px',
                      borderRadius: 6,
                      cursor: 'pointer',
                      background: r.output_ref === ref ? 'var(--color-bg-accent-subtle)' : i === focusIdx ? 'var(--color-bg-subtle)' : undefined,
                    }}
                    onClick={() => {
                      setFocusIdx(i);
                      open(r);
                    }}
                  >
                    <div>
                      <span className="mono">{r.task_id}</span>
                      <span className="t-small t-secondary">
                        {r.model_label} · {r.thinking ? 'on' : 'off'} · {r.suite} · seed {fmtSeed(r.seed, r.seed_set)}
                      </span>
                    </div>
                    {r.error ? <StatusBadge status="fail" label={r.error} /> : <StatusBadge status={r.passed ? 'passed' : 'failed'} />}
                  </li>
                ))}
              </ul>
              {cursor !== null ? (
                <button type="button" className="btn btn-sm" onClick={() => void loadMore()}>
                  Load more
                </button>
              ) : null}
              {moreErr ? <ErrorBanner error={moreErr} onRetry={() => void loadMore()} what="More records" /> : null}
            </>
          )}
        </Card>
        <div className="grid" style={{ alignContent: 'start' }}>
          {ref ? (
            record ? (
              <RecordDetail record={record} />
            ) : list.data ? (
              <RecordDetail record={null} outputRef={ref} />
            ) : (
              <SkeletonCard rows={6} />
            )
          ) : (
            <section className="card">
              <StateMessage icon="inspect" title="Select a record">
                Open a record to see prompt, reasoning, answer, grader verdict and suite detail.
              </StateMessage>
            </section>
          )}
        </div>
      </div>
    </>
  );
}

function FilterSelect({ label, value, onChange, options, labels }: { label: string; value: string; onChange: (v: string) => void; options: string[]; labels?: Record<string, string> }) {
  return (
    <label className="row" style={{ gap: 4 }}>
      <span className="t-small t-secondary">{label}</span>
      <select className="select" style={{ width: 'auto', height: 28 }} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">any</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {labels?.[o] ?? o}
          </option>
        ))}
      </select>
    </label>
  );
}

type DetailTab = 'trace' | 'diff' | 'tests' | 'needles' | 'prompt' | 'reasoning' | 'answer' | 'grader';

function RecordDetail({ record, outputRef }: { record: Result | null; outputRef?: string }) {
  const ref = record?.output_ref ?? outputRef ?? '';
  // Private / masked records: never request content (ST09).
  const masked = record ? record.content_masked || record.seed_set === 'private' : false;
  const [doc, setDoc] = useState<OutputDoc | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [serverMasked, setServerMasked] = useState(false);
  const [loading, setLoading] = useState(false);
  const [raw, setRaw] = useState(false);
  const [tab, setTab] = useState<DetailTab>('answer');

  useEffect(() => {
    setDoc(null);
    setErr(null);
    setServerMasked(false);
    if (masked || !ref) return;
    let alive = true;
    setLoading(true);
    call(client.GET('/api/outputs/{ref}', { params: { path: { ref } } }))
      .then((d) => alive && setDoc(d))
      .catch((e: ApiError) => {
        if (!alive) return;
        if (e.status === 403 && isObj(e.body) && e.body.masked === true) setServerMasked(true);
        else setErr(e);
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [ref, masked]);

  const detail = doc && isObj(doc.detail) ? doc.detail : {};
  const turns = doc ? traceTurns(doc) : [];
  const hasTrace = turns.some((t) => t.toolCalls.length || t.role === 'tool');
  const diff = typeof detail.diff === 'string' ? detail.diff : typeof detail.patch === 'string' ? detail.patch : null;
  const tests = typeof detail.test_output === 'string' ? detail.test_output : Array.isArray(detail.tests) ? detail.tests : null;
  const ndl = doc ? needles(doc) : [];
  const tabs = useMemo(() => {
    const t: { id: DetailTab; label: string }[] = [];
    if (hasTrace) t.push({ id: 'trace', label: 'Trace' });
    if (diff) t.push({ id: 'diff', label: 'Diff' });
    if (tests) t.push({ id: 'tests', label: 'Test output' });
    if (ndl.length) t.push({ id: 'needles', label: 'Needles' });
    t.push({ id: 'prompt', label: 'Prompt' }, { id: 'reasoning', label: 'Reasoning' }, { id: 'answer', label: 'Answer' }, { id: 'grader', label: 'Grader' });
    return t;
  }, [hasTrace, diff, tests, ndl.length]);
  useEffect(() => {
    setTab(tabs[0].id);
  }, [ref, tabs]);

  const ov = record?.error === 'context_overflow' ? overflow(doc, record) : null;
  const isMasked = masked || serverMasked;

  return (
    <>
      <Card
        title={<span className="mono">{record?.task_id ?? doc?.task_id ?? ref}</span>}
        sub={record ? `${record.model_label} · ${record.model_id} · thinking ${record.thinking ? 'on' : 'off'} · ${record.suite} · seed ${fmtSeed(record.seed, record.seed_set)}` : ref}
        actions={
          <>
            {record ? record.error ? <StatusBadge status="fail" label={record.error} /> : <StatusBadge status={record.passed ? 'passed' : 'failed'} label={`${record.passed ? 'Passed' : 'Failed'} · ${fmtScore(record.score * 100)}`} /> : null}
            <button type="button" className="btn btn-sm" onClick={() => setRaw(true)} disabled={isMasked || !doc}>
              Raw JSON
            </button>
          </>
        }
      >
        {record ? (
          <dl className="kv" style={{ gridTemplateColumns: 'repeat(4, auto 1fr)' }}>
            <dt>prompt tok</dt>
            <dd>{fmtInt(record.prompt_tokens)}</dd>
            <dt>completion</dt>
            <dd>{fmtInt(record.completion_tokens)}</dd>
            <dt>reasoning</dt>
            <dd>{fmtInt(record.reasoning_tokens)}</dd>
            <dt>tok/s</dt>
            <dd>{fmtFixed(record.tok_per_s, 1)}</dd>
            <dt>TTFT</dt>
            <dd>{fmtFixed(record.ttft_s, 2)} s</dd>
            <dt>latency</dt>
            <dd>{fmtFixed(record.latency_s, 1)} s</dd>
            <dt>run</dt>
            <dd>{record.run_id}</dd>
            <dt>error</dt>
            <dd>{record.error ?? '—'}</dd>
          </dl>
        ) : null}
      </Card>
      {ov ? <OverflowBanner ov={ov} /> : record?.error === 'context_overflow' ? (
        <Banner tone="danger" title="Context overflow">The prompt plus max_tokens exceeded the loaded context. Token budget not available in the payload.</Banner>
      ) : null}
      {isMasked ? (
        <section className="card">
          <Banner tone="info" title="Private seed set: content masked">
            Seed shown only as a hash ({fmtSeed(record?.seed, 'private')}). Prompts, reasoning and answers of private runs are never requested or displayed.
          </Banner>
          <StateMessage icon="lock" title="Masked">
            Scores and timings above are shown; content stays private.
          </StateMessage>
        </section>
      ) : err ? (
        <ErrorBanner error={err} what="Output" />
      ) : !doc ? (
        <Busy busy={loading} label="output">
          <SkeletonCard rows={5} />
        </Busy>
      ) : (
        <section className="card">
          <Tabs<DetailTab> label="Output views" value={tab} onChange={setTab} tabs={tabs} />
          <TabPanel id={tab}>
            {tab === 'trace' ? (
              <div className="grid">
                {turns.map((t, i) => (
                  <div key={i} className={`turn turn-${t.role}`}>
                    <span className="t-caption">
                      {t.role}
                      {t.toolName ? ` · ${t.toolName}` : ''}
                    </span>
                    {t.content ? <pre className="code">{t.content}</pre> : null}
                    {t.toolCalls.map((c, k) => (
                      <pre key={k} className="code">
                        {c.name}({c.args})
                      </pre>
                    ))}
                  </div>
                ))}
              </div>
            ) : null}
            {tab === 'diff' && diff ? <DiffView text={diff} /> : null}
            {tab === 'tests' && tests ? <pre className="code">{typeof tests === 'string' ? tests : JSON.stringify(tests, null, 2)}</pre> : null}
            {tab === 'needles' ? <NeedlesView doc={doc} /> : null}
            {tab === 'prompt' ? (
              <div className="grid">
                {turns.filter((t) => t.role === 'system' || t.role === 'user').map((t, i) => (
                  <div key={i} className="turn">
                    <span className="t-caption">{t.role}</span>
                    <pre className="code">{t.content}</pre>
                  </div>
                ))}
                {!turns.some((t) => t.role === 'system' || t.role === 'user') ? <p className="t-secondary">No prompt messages in the output record.</p> : null}
              </div>
            ) : null}
            {tab === 'reasoning' ? (
              doc.reasoning ? (
                <>
                  <span className="t-small t-secondary">source: {doc.reasoning_source}</span>
                  <pre className="code">{doc.reasoning}</pre>
                </>
              ) : (
                <p className="t-secondary">No reasoning captured (thinking {doc.thinking ? 'on' : 'off'}; source {doc.reasoning_source}).</p>
              )
            ) : null}
            {tab === 'answer' ? <pre className="code">{doc.final_answer || '(empty answer)'}</pre> : null}
            {tab === 'grader' ? <GraderView grade={doc.grade} /> : null}
          </TabPanel>
        </section>
      )}
      {raw && doc ? (
        <Dialog wide title="Raw output record" onClose={() => setRaw(false)} actions={<button type="button" className="btn" onClick={() => setRaw(false)}>Close</button>}>
          <pre className="code" aria-label="Raw JSON" style={{ maxHeight: '60vh' }}>
            {JSON.stringify(doc, null, 2)}
          </pre>
        </Dialog>
      ) : null}
      {!record && outputRef ? (
        <p className="t-small t-secondary">
          This record is not in the current list (filters or paging). <Link to="/inspect">Clear filters</Link>
        </p>
      ) : null}
    </>
  );
}

function OverflowBanner({ ov }: { ov: { promptTokens: number | null; maxTokens: number | null; loadedCtx: number | null } }) {
  const p = ov.promptTokens ?? 0;
  const m = ov.maxTokens ?? 0;
  const c = ov.loadedCtx ?? 0;
  const scale = Math.max(p + m, c, 1);
  return (
    <section className="banner banner-danger" role="alert" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
      <div className="row">
        <Icon name="xCircle" size={18} />
        <span className="banner-title">Context overflow</span>
      </div>
      <span className="banner-text">
        prompt {fmtInt(ov.promptTokens)} + max_tokens {fmtInt(ov.maxTokens)} = {fmtInt(p + m)} tokens vs loaded context {fmtInt(ov.loadedCtx)}. The task scored 0 and is counted as an error.
      </span>
      <div className="budget-bar" role="img" aria-label={`Token budget: prompt ${p}, max tokens ${m}, loaded context ${c}`}>
        <span className="seg-prompt" style={{ width: `${(100 * p) / scale}%` }} />
        <span className="seg-max" style={{ width: `${(100 * m) / scale}%` }} />
        {c ? <span className="limit" style={{ left: `${(100 * c) / scale}%` }} /> : null}
      </div>
      <div className="legend">
        <span>
          <span className="legend-swatch" style={{ background: 'var(--color-chart-series-1)' }} />
          prompt
        </span>
        <span>
          <span className="legend-swatch" style={{ background: 'var(--color-chart-series-2)' }} />
          max_tokens
        </span>
        <span>| loaded_ctx</span>
      </div>
    </section>
  );
}

function DiffView({ text }: { text: string }) {
  return (
    <pre className="code" aria-label="Unified diff">
      {text.split('\n').map((l, i) => (
        <span key={i} className={l.startsWith('+') && !l.startsWith('+++') ? 'diff-add' : l.startsWith('-') && !l.startsWith('---') ? 'diff-del' : l.startsWith('@@') ? 'diff-hunk' : undefined}>
          {l}
          {'\n'}
        </span>
      ))}
    </pre>
  );
}

function NeedlesView({ doc }: { doc: OutputDoc }) {
  const ns = needles(doc);
  const [sel, setSel] = useState(0);
  const d = isObj(doc.detail) ? doc.detail : {};
  const excerpt = Array.isArray(d.excerpts) ? String(d.excerpts[sel] ?? '') : typeof d.excerpt === 'string' ? d.excerpt : null;
  return (
    <div className="grid">
      <div className="context-bar" aria-label="Context with needle depth markers">
        {ns.map((n, i) => (
          <button
            key={i}
            type="button"
            className={`needle ${n.match ? 'needle-match' : 'needle-miss'}`}
            style={{ left: `${Math.max(0, Math.min(1, n.depth ?? 0)) * 100}%` }}
            aria-label={`Needle ${i + 1} at depth ${n.depth}: ${n.match ? 'match' : 'miss'}`}
            onClick={() => setSel(i)}
          />
        ))}
      </div>
      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Depth</th>
              <th scope="col" className="num">Token offset</th>
              <th scope="col">Expected</th>
              <th scope="col">Answer</th>
              <th scope="col">Match</th>
            </tr>
          </thead>
          <tbody>
            {ns.map((n, i) => (
              <tr key={i} className={i === sel ? 'selected clickable' : 'clickable'} onClick={() => setSel(i)}>
                <td className="mono">{n.depth !== null ? `${Math.round(n.depth * 100)}%` : '—'}</td>
                <td className="num mono">{fmtInt(n.offset)}</td>
                <td className="mono">{n.expected}</td>
                <td className="mono">{n.answer}</td>
                <td>{n.match === null ? '—' : <StatusBadge status={n.match ? 'match' : 'mismatch'} label={n.match ? 'Match' : 'Miss'} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {excerpt ? (
        <>
          <span className="t-caption">Excerpt around needle {sel + 1}</span>
          <pre className="code">{excerpt}</pre>
        </>
      ) : null}
    </div>
  );
}

function GraderView({ grade }: { grade: Record<string, unknown> | undefined }) {
  const g = grade ?? {};
  const rules = Array.isArray(g.rules) ? g.rules : [];
  return (
    <div className="grid">
      <div className="row">
        <StatusBadge status={g.passed === true ? 'passed' : 'failed'} />
        <span>score {typeof g.score === 'number' ? fmtScore(g.score * 100) : '—'}</span>
      </div>
      {typeof g.reason === 'string' ? <p style={{ margin: 0 }}>{g.reason}</p> : null}
      {rules.length ? (
        <ul className="plain-list">
          {rules.map((r, i) => {
            const o = isObj(r) ? r : { name: String(r) };
            return (
              <li key={i} className="list-row">
                <span>{String(o.name ?? o.rule ?? `rule ${i + 1}`)}</span>
                {typeof o.passed === 'boolean' ? <StatusBadge status={o.passed ? 'pass' : 'fail'} /> : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
