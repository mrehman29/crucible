import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, type Schemas } from '../../api/client';
import { isObj, needles, overflow, toStudy, traceTurns, type NeedleView, type OutputDoc, type TraceTurn } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, Dialog, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, TabPanel, Tabs } from '../../components/ui';
import { Icon, type IconName } from '../../components/Icon';
import { fmtFixed, fmtInt, fmtSeed } from '../../lib/format';

type Result = Schemas['Result'] & { summary?: string; study?: string };
const PAGE = 100;
/** Record filters shown as chips on the Records card, in display order. */
const FILTERS: [param: string, key: string][] = [
  ['suite', 'suite'],
  ['model', 'model'],
  ['thinking', 'thinking'],
  ['seed_set', 'seed set'],
  ['length', 'length'],
  ['error', 'error'],
];
const ERROR_WORD: Record<string, string> = {
  tool_loop_limit: 'Loop limit',
  timeout: 'Timeout',
  context_overflow: 'Overflow',
  parse_error: 'Parse error',
  api_error: 'API error',
};

const scoreText = (s: number | null | undefined) => (typeof s !== 'number' ? '—' : Number.isInteger(s) && s > 0 ? s.toFixed(1) : String(s));
const isPartial = (r: Result) => !r.passed && !r.error && typeof r.score === 'number' && r.score > 0 && r.score < 1;

/** Short result badge for the records list. */
function ListBadge({ r }: { r: Result }) {
  if (r.error) return <StatusBadge status="fail" label={ERROR_WORD[r.error] ?? r.error} />;
  if (isPartial(r)) return <StatusBadge status="warning" tone="warning" icon="alert" label={`Partial ${scoreText(r.score)}`} />;
  return <StatusBadge status={r.passed ? 'passed' : 'failed'} />;
}

export function Inspector() {
  const { ref } = useParams();
  const [sp, setSp] = useSearchParams();
  const shell = useShellData();
  const study = sp.get('study') ?? '';

  const q = {
    study: study || undefined,
    run_id: sp.get('run') ?? undefined,
    suite: sp.get('suite') ?? undefined,
    model: sp.get('model') ?? undefined,
    thinking: sp.get('thinking') === 'on' ? true : sp.get('thinking') === 'off' ? false : undefined,
    seed_set: sp.get('seed_set') ?? undefined,
    passed: sp.get('passed') === 'true' ? true : sp.get('passed') === 'false' ? false : undefined,
    error: sp.get('error') ?? undefined,
    length: sp.get('length') ?? undefined,
  };
  const qKey = JSON.stringify(q);
  const [pages, setPages] = useState<Result[]>([]);
  const [cursor, setCursor] = useState<number | null>(null);
  const list = useApi((signal) => call(client.GET('/api/results', { params: { query: { ...q, cursor: 0, limit: PAGE } as never }, signal })), [qKey]);
  useEffect(() => {
    if (list.data) {
      setPages((list.data.items ?? []) as Result[]);
      setCursor(list.data.next_cursor ?? null);
    }
  }, [list.data]);
  const [moreErr, setMoreErr] = useState<ApiError | null>(null);
  const loadMore = async () => {
    if (cursor === null) return;
    try {
      const r = await call(client.GET('/api/results', { params: { query: { ...q, cursor, limit: PAGE } as never } }));
      setPages((p) => [...p, ...((r.items ?? []) as Result[])]);
      setCursor(r.next_cursor ?? null);
    } catch (e) {
      setMoreErr(e as ApiError);
    }
  };

  const records = pages;
  const record = ref ? records.find((r) => r.output_ref === ref) ?? null : null;
  usePageMeta([
    ...(study && !ref ? [{ label: study, to: `/results/${encodeURIComponent(study)}` }] : []),
    { label: 'Output inspector', to: ref ? `/inspect${study ? `?study=${encodeURIComponent(study)}` : ''}` : undefined },
    ...(ref ? [{ label: record?.task_id ?? ref.split('/').pop() ?? ref }] : []),
  ]);
  const linkTo = (r: Result) => ({ pathname: `/inspect/${encodeURIComponent(r.output_ref)}`, search: sp.toString() });
  const setFilter = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    setSp(n, { replace: true });
  };
  const studies = (shell.studies ?? []).map(toStudy);
  const note = (list.data as { note?: string } | undefined)?.note;
  // Opened straight from a link with no study filter: the record stands alone, without the list.
  const showList = Boolean(study) || !ref;

  const recordsCard = (
    <Card title="Records" sub={`GET /api/results${study ? `?study=${study}${q.suite ? `&suite=${q.suite}` : ''}` : ''}`}>
      <div className="record-chips" role="group" aria-label="Record filters">
        {!study ? (
          <label className="row" style={{ gap: 4 }}>
            <span className="t-small t-secondary">study</span>
            <select className="select" style={{ width: 'auto', height: 28 }} value="" onChange={(e) => setFilter('study', e.target.value)}>
              <option value="">pick a study</option>
              {studies.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {FILTERS.filter(([p]) => sp.get(p)).map(([p, key]) => (
          <button key={p} type="button" className="chip" aria-pressed="true" aria-label={`Remove filter ${key} ${sp.get(p)}`} onClick={() => setFilter(p, '')}>
            <Icon name="check" size={12} />
            <span>
              {key} {sp.get(p)}
            </span>
            <Icon name="x" size={12} />
          </button>
        ))}
        {sp.get('run') ? (
          <button type="button" className="chip" aria-pressed="true" aria-label={`Remove filter run ${sp.get('run')}`} onClick={() => setFilter('run', '')}>
            <Icon name="check" size={12} />
            <span>run {sp.get('run')}</span>
            <Icon name="x" size={12} />
          </button>
        ) : null}
        {sp.get('passed') ? (
          <button type="button" className="chip" aria-pressed="true" aria-label={`result ${sp.get('passed') === 'true' ? 'passed' : 'failed'}: remove filter`} onClick={() => setFilter('passed', '')}>
            <Icon name="check" size={12} />
            <span>result {sp.get('passed') === 'true' ? 'passed' : 'failed'}</span>
            <Icon name="x" size={12} />
          </button>
        ) : (
          <button type="button" className="chip" onClick={() => setFilter('passed', 'false')}>
            <span className="chip-key">result</span> <span>any</span>
            <span className="sr-only">: show only failed records</span>
            <Icon name="plus" size={12} />
          </button>
        )}
      </div>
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
          <div className="table-wrap">
            <table className="data fixed record-table">
              <caption className="sr-only">Result records</caption>
              <colgroup>
                <col />
                <col style={{ width: 120 }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Task</th>
                  <th scope="col">Result</th>
                </tr>
              </thead>
              <tbody
                onKeyDown={(e) => {
                  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
                  const links = [...e.currentTarget.querySelectorAll('a')];
                  const i = links.indexOf(document.activeElement as HTMLAnchorElement);
                  const n = links[Math.max(0, Math.min(links.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))];
                  if (n) {
                    e.preventDefault();
                    n.focus();
                  }
                }}
              >
                {records.map((r, i) => (
                  <tr key={`${r.output_ref}-${i}`} className={r.output_ref === ref ? 'selected' : undefined} aria-current={r.output_ref === ref ? 'true' : undefined}>
                    <td>
                      <Link className="record-link mono" to={linkTo(r)}>
                        {r.task_id}
                      </Link>
                      <span className="t-small t-secondary record-sub">{r.summary ?? `${r.model_label} · ${r.thinking ? 'on' : 'off'} · seed ${fmtSeed(r.seed, r.seed_set)}`}</span>
                    </td>
                    <td>
                      <ListBadge r={r} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="t-small t-secondary" style={{ margin: 0 }}>
            1 – {records.length} of {fmtInt(list.data.total)}
            {note ? ` ${note}` : ''}
          </p>
          {cursor !== null ? (
            <button type="button" className="btn btn-sm" onClick={() => void loadMore()}>
              Load more
            </button>
          ) : null}
          {moreErr ? <ErrorBanner error={moreErr} onRetry={() => void loadMore()} what="More records" /> : null}
        </>
      )}
    </Card>
  );

  const detail = ref ? (
    record ? (
      <RecordDetail record={record} study={study || record.study || ''} compact={!showList} />
    ) : list.data ? (
      <RecordDetail record={null} outputRef={ref} study={study} compact={!showList} />
    ) : (
      <SkeletonCard rows={6} />
    )
  ) : (
    <section className="card">
      <StateMessage icon="inspect" title="Select a record">
        Open a record to see its trace, diff, needles or token budget, and the grader verdict.
      </StateMessage>
    </section>
  );

  return (
    <>
      <h1 className="sr-only">Output inspector</h1>
      {list.error ? <ErrorBanner error={list.error} onRetry={list.reload} what="Results" /> : null}
      {showList ? (
        <div className="inspector-grid">
          {recordsCard}
          <div className="inspector-detail">{detail}</div>
        </div>
      ) : (
        <div className="inspector-detail">{detail}</div>
      )}
    </>
  );
}

type DetailTab = 'diff' | 'tests' | 'trace' | 'prompt' | 'reasoning' | 'answer' | 'grader';

function RecordDetail({ record, outputRef, study, compact }: { record: Result | null; outputRef?: string; study: string; compact: boolean }) {
  const ref = record?.output_ref ?? outputRef ?? '';
  // Private / masked records: never request content (ST09).
  const masked = record ? record.content_masked || record.seed_set === 'private' : false;
  const [doc, setDoc] = useState<OutputDoc | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [serverMasked, setServerMasked] = useState(false);
  const [loading, setLoading] = useState(false);
  const [raw, setRaw] = useState(false);
  const [tab, setTab] = useState<DetailTab>('prompt');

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

  const d = doc && isObj(doc.detail) ? doc.detail : {};
  const turns = doc ? traceTurns(doc) : [];
  const hasTrace = turns.some((t) => t.toolCalls.length || t.role === 'tool');
  const diff = typeof d.diff === 'string' ? d.diff : typeof d.patch === 'string' ? d.patch : null;
  const tests = Array.isArray(d.tests) ? d.tests.filter(isObj) : null;
  const ndl = doc ? needles(doc) : [];
  const tabs = useMemo(() => {
    const t: { id: DetailTab; label: string }[] = [];
    if (diff) t.push({ id: 'diff', label: 'Diff' });
    if (tests) t.push({ id: 'tests', label: 'Test output' });
    if (hasTrace) t.push({ id: 'trace', label: 'Trace' });
    t.push({ id: 'prompt', label: 'Prompt' });
    if (doc?.reasoning) t.push({ id: 'reasoning', label: 'Reasoning' });
    if (doc?.final_answer) t.push({ id: 'answer', label: 'Answer' });
    t.push({ id: 'grader', label: 'Grader' });
    return t;
  }, [hasTrace, diff, tests, doc?.reasoning, doc?.final_answer]);
  useEffect(() => {
    setTab(tabs[0].id);
  }, [ref, tabs]);

  const isOverflow = record?.error === 'context_overflow';
  const ov = isOverflow ? overflow(doc, record) : null;
  const isMasked = masked || serverMasked;
  const grade = isObj(doc?.grade) ? doc.grade : {};
  const context = typeof d.context === 'string' ? d.context : null;
  const seed = record ? `seed ${fmtSeed(record.seed, record.seed_set)}${record.seed_set === 'public' ? ' (public)' : ''}` : '';
  const sub = record
    ? (compact
        ? [study, record.model_label, `thinking ${record.thinking ? 'on' : 'off'}`, seed, context]
        : [study, `run ${record.run_id}`, `${record.model_label} ${record.model_id}`, `thinking ${record.thinking ? 'on' : 'off'}`, seed, context]
      ).filter(Boolean).join(' · ')
    : ref;
  const meta: [string, string][] = Array.isArray(d.meta)
    ? d.meta.filter((m): m is [string, string] => Array.isArray(m) && m.length === 2).map(([k, v]) => [String(k), String(v)])
    : record
      ? ([
          ['prompt_tokens', fmtInt(record.prompt_tokens)],
          ['completion_tokens', fmtInt(record.completion_tokens)],
          ['reasoning_tokens', fmtInt(record.reasoning_tokens)],
          ['ttft_s', fmtFixed(record.ttft_s, 2)],
          ['latency_s', fmtFixed(record.latency_s, 1)],
          ['tok_per_s', fmtFixed(record.tok_per_s, 1)],
        ] as [string, string][]).filter(([, v]) => v !== '—')
      : [];

  const header = (
    <div className="inspector-head">
      <div className="inspector-titles">
        <h2>{record?.task_id ?? doc?.task_id ?? ref}</h2>
        <p className="t-small t-secondary">{sub}</p>
      </div>
      {record ? <HeadBadge r={record} doc={doc} ndl={ndl} /> : null}
      {isOverflow ? null : (
        <button type="button" className="btn" onClick={() => setRaw(true)} disabled={isMasked || !doc}>
          <Icon name="external" /> Raw JSON
        </button>
      )}
    </div>
  );

  let body: ReactNode;
  if (isOverflow) {
    body = ov ? <OverflowView ov={ov} /> : <Banner tone="danger" title="Prompt did not fit the loaded context">Token budget not available in the payload.</Banner>;
  } else if (isMasked) {
    body = (
      <section className="card">
        <Banner tone="info" title="Private seed set: content masked">
          Seed shown only as a hash ({fmtSeed(record?.seed, 'private')}). Prompts, reasoning and answers of private runs are never requested or displayed.
        </Banner>
        <StateMessage icon="lock" title="Masked">
          Scores and timings above are shown; content stays private.
        </StateMessage>
      </section>
    );
  } else if (err) {
    body = <ErrorBanner error={err} what="Output" />;
  } else if (!doc) {
    body = (
      <Busy busy={loading} label="output">
        <SkeletonCard rows={5} />
      </Busy>
    );
  } else if (ndl.length) {
    body = <NeedlesView ndl={ndl} detail={d} />;
  } else {
    const grader = <GraderCard grade={grade} suite={record?.suite} />;
    const reasoning = doc.reasoning ? <ReasoningCard doc={doc} tokens={record?.reasoning_tokens} /> : null;
    const testsCard = tests ? <TestsCard tests={tests} runner={typeof d.test_runner === 'string' ? d.test_runner : 'tests'} /> : null;
    body = (
      <>
        <Tabs<DetailTab> label="Output views" value={tab} onChange={setTab} tabs={tabs} />
        <TabPanel id={tab}>
          <div className="inspector-panel">
            {tab === 'trace' ? (
              <>
                <TraceCard turns={turns} />
                <div className="grid grid-2 align-start">
                  {grader}
                  {reasoning}
                </div>
                <p className="output-ref">
                  <Icon name="inspect" />
                  <span className="mono">{ref}</span>
                </p>
              </>
            ) : null}
            {tab === 'diff' && diff ? (
              <>
                <DiffCard text={diff} tool={typeof d.patch_tool === 'string' ? d.patch_tool : null} />
                <div className="grid grid-tests align-start">
                  {testsCard}
                  {grader}
                </div>
              </>
            ) : null}
            {tab === 'tests' ? testsCard : null}
            {tab === 'prompt' ? <PromptCard turns={turns} /> : null}
            {tab === 'reasoning' ? <ReasoningCard doc={doc} tokens={record?.reasoning_tokens} full /> : null}
            {tab === 'answer' ? (
              <Card title="Answer" sub="final_answer as graded">
                <CodeLines lines={(doc.final_answer ?? '').split('\n').map((text, i) => ({ n: i + 1, text }))} />
              </Card>
            ) : null}
            {tab === 'grader' ? grader : null}
          </div>
        </TabPanel>
      </>
    );
  }

  return (
    <>
      {header}
      {meta.length && !isOverflow ? (
        <div className="meta-chips">
          {meta.map(([k, v]) => (
            <span key={k} className="meta-chip">
              <span>{k}</span>
              <span className="mono">{v}</span>
            </span>
          ))}
        </div>
      ) : null}
      {body}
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

function HeadBadge({ r, doc, ndl }: { r: Result; doc: OutputDoc | null; ndl: NeedleView[] }) {
  const d = doc && isObj(doc.detail) ? doc.detail : {};
  const tp = typeof d.tests_passed === 'number' ? d.tests_passed : null;
  const tt = typeof d.tests_total === 'number' ? d.tests_total : null;
  const extra = tp !== null && tt !== null ? `${tp} / ${tt} hidden tests` : ndl.length ? `${ndl.filter((n) => n.match).length} / ${ndl.length} needles` : null;
  if (r.error) return <StatusBadge status="fail" label={`${r.error} · score ${scoreText(r.score)}`} />;
  if (r.passed) return <StatusBadge status="passed" label={`Passed · score ${scoreText(r.score)}`} />;
  if (isPartial(r)) return <StatusBadge status="warning" tone="warning" icon="alert" label={['Partial', `score ${scoreText(r.score)}`, extra].filter(Boolean).join(' · ')} />;
  return <StatusBadge status="failed" label={`Failed · ${extra ?? `score ${scoreText(r.score)}`}`} />;
}

type Line = { n: number | string; text: string; tone?: 'add' | 'del' | 'warn'; marker?: string; wrapAtSlash?: boolean };

/** Numbered code lines; tone colors a whole line (diff add/del, highlighted line). */
function CodeLines({ lines, label }: { lines: Line[]; label?: string }) {
  return (
    <div className="code-lines" role="region" aria-label={label}>
      {lines.map((l, i) => (
        <div key={i} className={`code-line${l.tone ? ` code-${l.tone}` : ''}`}>
          <span className="ln">{l.n}</span>
          <span className="code-marker" aria-hidden="true">
            {l.marker ?? ''}
          </span>
          <span className="code-text">
            {l.wrapAtSlash
              ? l.text.split('/').map((part, k, all) => (
                  <span key={k}>
                    {part}
                    {k < all.length - 1 ? (
                      <>
                        /<wbr />
                      </>
                    ) : null}
                  </span>
                ))
              : l.text}
          </span>
        </div>
      ))}
    </div>
  );
}

/** Groups consecutive tool messages into one turn, as the chat loop recorded them. */
function groupTurns(turns: TraceTurn[]): TraceTurn[][] {
  const out: TraceTurn[][] = [];
  for (const t of turns) {
    const last = out[out.length - 1];
    if (t.role === 'tool' && last?.[0].role === 'tool') last.push(t);
    else out.push([t]);
  }
  return out;
}

function TurnBox({ icon, role, summary, lines }: { icon: IconName; role: string; summary: string; lines?: Line[] }) {
  return (
    <div className="turn-box">
      <div className="turn-head">
        <Icon name={icon} />
        <span className="turn-role">{role}</span>
        <span className="turn-summary">{summary}</span>
      </div>
      {lines?.length ? <CodeLines lines={lines} /> : null}
    </div>
  );
}

function TraceCard({ turns }: { turns: TraceTurn[] }) {
  const groups = groupTurns(turns.filter((t) => t.role !== 'system'));
  const callTurns = turns.filter((t) => t.toolCalls.length);
  const calls = callTurns.reduce((n, t) => n + t.toolCalls.length, 0);
  const sub =
    callTurns.length === 1
      ? `${calls} tool call${calls === 1 ? '' : 's'} in one assistant turn${calls > 1 ? ' (parallel)' : ''}`
      : `${calls} tool calls over ${callTurns.length} assistant turns`;
  return (
    <Card title="Tool-call trace" sub={`chat_loop turns as recorded in output_ref · ${sub}`}>
      <div className="turns">
        {groups.map((g, i) => {
          const t = g[0];
          if (t.role === 'tool')
            return <TurnBox key={i} icon="server" role="tool" summary={`${g.length} result${g.length === 1 ? '' : 's'}`} lines={g.map((x, k) => ({ n: k + 1, text: `${x.toolName ?? 'tool'} → ${x.content}` }))} />;
          if (t.role === 'assistant' && t.toolCalls.length)
            return (
              <TurnBox
                key={i}
                icon="terminal"
                role="assistant · tool_calls"
                summary={t.toolCalls.length > 1 ? `${t.toolCalls.length} calls in parallel` : '1 call'}
                lines={t.toolCalls.map((c, k) => ({ n: k + 1, text: `${c.name}(${c.args})` }))}
              />
            );
          if (t.role === 'assistant') return <TurnBox key={i} icon="check" role="assistant · final" summary={`“${t.content}”`} />;
          return <TurnBox key={i} icon="chevronRight" role={t.role} summary={`“${t.content}”`} />;
        })}
      </div>
    </Card>
  );
}

function PromptCard({ turns }: { turns: TraceTurn[] }) {
  const ps = turns.filter((t) => t.role === 'system' || t.role === 'user');
  return (
    <Card title="Prompt" sub="system and user messages sent to the model">
      {ps.length ? (
        <div className="turns">
          {ps.map((t, i) => (
            <TurnBox key={i} icon="chevronRight" role={t.role} summary="" lines={t.content.split('\n').map((text, k) => ({ n: k + 1, text }))} />
          ))}
        </div>
      ) : (
        <p className="t-secondary" style={{ margin: 0 }}>
          No prompt messages in the output record.
        </p>
      )}
    </Card>
  );
}

function GraderCard({ grade, suite }: { grade: Record<string, unknown>; suite?: string }) {
  const rules = Array.isArray(grade.rules) ? grade.rules : [];
  return (
    <Card title="Grader verdict" sub={typeof grade.grader === 'string' ? grade.grader : `${suite ?? ''} grader`}>
      {typeof grade.reason === 'string' ? <p style={{ margin: 0 }}>{grade.reason}</p> : null}
      {rules.length ? (
        <ul className="plain-list grader-rules">
          {rules.map((r, i) => {
            const o = isObj(r) ? r : { name: String(r) };
            const ok = o.passed === true;
            return (
              <li key={i} className={ok ? 'rule-pass' : 'rule-fail'}>
                <Icon name={ok ? 'checkCircle' : 'xCircle'} />
                <span>{String(o.name ?? o.rule ?? `rule ${i + 1}`)}</span>
                <span className="sr-only">{ok ? 'passed' : 'failed'}</span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="t-secondary" style={{ margin: 0 }}>
          score {scoreText(typeof grade.score === 'number' ? grade.score : null)} · passed {String(grade.passed ?? '—')}
        </p>
      )}
    </Card>
  );
}

function ReasoningCard({ doc, tokens, full = false }: { doc: OutputDoc; tokens?: number | null; full?: boolean }) {
  const [open, setOpen] = useState(full);
  return (
    <Card title="Reasoning" sub={`${tokens ? `${fmtInt(tokens)} tokens · ` : ''}extracted from ${doc.reasoning_source ?? 'the output record'}`}>
      <p className={`t-small t-secondary reasoning-text${open ? '' : ' clamp-3'}`}>{doc.reasoning}</p>
      {full ? null : (
        <div>
          <button type="button" className="btn btn-ghost" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            <Icon name="chevronDown" /> {open ? 'Show less' : `Show all ${tokens ? fmtInt(tokens) : ''} tokens`}
          </button>
        </div>
      )}
    </Card>
  );
}

/** Unified diff as numbered lines: removed lines carry the old line number, others the new one. */
function DiffCard({ text, tool }: { text: string; tool: string | null }) {
  const lines: Line[] = [];
  let file = '';
  let oldN = 0;
  let newN = 0;
  let add = 0;
  let del = 0;
  for (const l of text.split('\n')) {
    if (l.startsWith('+++ ')) file = l.slice(4).replace(/^b\//, '');
    else if (l.startsWith('--- ')) continue;
    else if (l.startsWith('@@')) {
      const m = /-(\d+)(?:,\d+)? \+(\d+)/.exec(l);
      if (m) {
        oldN = Number(m[1]);
        newN = Number(m[2]);
      }
    } else if (l.startsWith('-')) {
      lines.push({ n: oldN++, text: l.slice(1), tone: 'del', marker: '-' });
      del++;
    } else if (l.startsWith('+')) {
      lines.push({ n: newN++, text: l.slice(1), tone: 'add', marker: '+' });
      add++;
    } else {
      lines.push({ n: newN++, text: l.slice(1) });
      oldN++;
    }
  }
  return (
    <Card title={`Diff${file ? ` · ${file}` : ''}`} sub={`Patch the model applied${tool ? ` (${tool})` : ''} · 1 file changed, +${add} −${del}`}>
      <CodeLines lines={lines} label="Unified diff" />
    </Card>
  );
}

function TestsCard({ tests, runner }: { tests: Record<string, unknown>[]; runner: string }) {
  return (
    <Card title="Hidden test output" sub={`${runner} · run by the grader after the model finished, never shown to the model`}>
      <CodeLines
        label="Hidden test output"
        lines={tests.map((t, i) => ({
          n: i + 1,
          text: String(t.text ?? ''),
          wrapAtSlash: true,
          tone: t.status === 'fail' ? 'del' : t.status === 'summary' ? 'warn' : undefined,
          marker: t.status === 'fail' ? '-' : t.status === 'summary' ? '›' : undefined,
        }))}
      />
    </Card>
  );
}

const MATCH_BADGE: Record<string, { status: string; label: string }> = {
  exact: { status: 'match', label: 'Exact' },
  numeric: { status: 'match', label: 'Numeric' },
  mismatch: { status: 'mismatch', label: 'Mismatch' },
};

function NeedlesView({ ndl, detail }: { ndl: NeedleView[]; detail: Record<string, unknown> }) {
  const firstMiss = Math.max(0, ndl.findIndex((n) => n.match === false));
  const [sel, setSel] = useState(firstMiss);
  const length = typeof detail.length === 'number' ? detail.length : Math.max(...ndl.map((n) => n.offset ?? 0), 1);
  const W = 772;
  const ex = isObj(detail.excerpts) ? detail.excerpts[ndl[sel]?.id ?? ''] : null;
  const excerpt = isObj(ex) && Array.isArray(ex.lines) ? { start: Number(ex.start_line ?? 1), hl: Number(ex.highlight ?? NaN), lines: ex.lines.map(String) } : null;
  const ticks = [0, 1, 2, 3, 4].map((i) => (length * i) / 4);
  return (
    <>
      <Card title="Needle positions" sub="Where each fact sits in the prompt (token offset / depth) and whether the answer recovered it">
        <svg className="needle-bar" viewBox={`0 -6 ${W} 96`} width={W} height={96} role="img" aria-label={ndl.map((n) => `${n.id} at ${fmtInt(n.offset)} tokens: ${n.match ? 'recovered' : 'missed'}`).join(', ')}>
          <rect x={0} y={16} width={W} height={24} rx={4} fill="var(--color-bg-subtle)" />
          {ndl.map((n) => {
            const x = ((n.offset ?? (n.depth ?? 0) * length) / length) * W;
            const color = n.match ? 'var(--color-text-success)' : 'var(--color-text-danger)';
            return (
              <g key={n.id}>
                <rect x={x - 1.5} y={10} width={3} height={36} rx={1} fill={color} />
                <text x={x} y={6} textAnchor="middle" fill={color} className="needle-label">
                  {n.id} {n.match ? '✓' : '✗'}
                </text>
              </g>
            );
          })}
          {ticks.map((t, i) => (
            <text key={i} x={i === 0 ? 0 : i === 4 ? W : (t / length) * W} y={64} textAnchor={i === 0 ? 'start' : i === 4 ? 'end' : 'middle'} className="tick">
              {Math.round(t)}
            </text>
          ))}
        </svg>
        <div className="table-wrap">
          <table className="data fixed rows-41 needle-table">
            <caption className="sr-only">Needles</caption>
            <colgroup>
              <col style={{ width: 80 }} />
              <col style={{ width: 80 }} />
              <col style={{ width: 120 }} />
              <col />
              <col style={{ width: 156 }} />
              <col style={{ width: 120 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Needle</th>
                <th scope="col" className="num">Depth</th>
                <th scope="col" className="num">Token offset</th>
                <th scope="col">Expected</th>
                <th scope="col">Answer</th>
                <th scope="col">Match</th>
              </tr>
            </thead>
            <tbody>
              {ndl.map((n, i) => {
                const b = (n.kind && MATCH_BADGE[n.kind]) || (n.match === null ? null : n.match ? MATCH_BADGE.exact : MATCH_BADGE.mismatch);
                return (
                  <tr key={n.id} className="clickable" onClick={() => setSel(i)}>
                    <td className="mono">
                      <button type="button" className="link-button mono" aria-pressed={i === sel} onClick={() => setSel(i)}>
                        {n.id}
                      </button>
                    </td>
                    <td className="num mono">{n.depth !== null ? `${Math.round(n.depth * 100)}%` : '—'}</td>
                    <td className="num mono">{fmtInt(n.offset)}</td>
                    <td className="mono">{n.expected}</td>
                    <td className="mono">{n.answer}</td>
                    <td>{b ? <StatusBadge status={b.status} label={b.label} /> : '—'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
      {excerpt ? (
        <Card title={`Context around ${ndl[sel].id}`} sub={`Lines ${fmtInt(excerpt.start)}–${fmtInt(excerpt.start + excerpt.lines.length - 1)} of the prompt · highlighted line holds the needle`}>
          <CodeLines
            label={`Prompt excerpt around ${ndl[sel].id}`}
            lines={excerpt.lines.map((text, i) => {
              const n = excerpt.start + i;
              return n === excerpt.hl ? { n, text, tone: 'warn', marker: '›' } : { n, text };
            })}
          />
        </Card>
      ) : null}
    </>
  );
}

function OverflowView({ ov }: { ov: { promptTokens: number | null; maxTokens: number | null; loadedCtx: number | null } }) {
  const p = ov.promptTokens ?? 0;
  const m = ov.maxTokens ?? 0;
  const c = ov.loadedCtx ?? 0;
  const scale = Math.max(p + m, c, 1);
  const W = 1000;
  const cx = (c / scale) * W;
  return (
    <>
      <Banner tone="danger" title="Prompt did not fit the loaded context" role="alert">
        prompt_tokens {fmtInt(ov.promptTokens)} + max_tokens {fmtInt(ov.maxTokens)} &gt; loaded_ctx {fmtInt(ov.loadedCtx)}. The task is scored 0 and counted under context_overflow, not skipped.
      </Banner>
      <Card title="Token budget" sub="From the result record (A5.4) and backend /props">
        <svg className="budget-svg" viewBox={`0 0 ${W} 60`} width={W} height={60} role="img" aria-label={`Prompt ${fmtInt(p)} tokens plus max_tokens ${fmtInt(m)} against loaded context ${fmtInt(c)}`}>
          <rect x={0} y={10} width={W} height={28} rx={4} fill="var(--color-bg-subtle)" />
          <rect x={0} y={10} width={(p / scale) * W} height={28} rx={4} fill="var(--color-chart-series-1)" />
          {c ? <rect x={cx} y={4} width={3} height={40} rx={1} fill="var(--color-text-danger)" /> : null}
          <text x={8} y={56} className="tick">
            prompt {fmtInt(p)}
          </text>
          {c ? (
            <text x={cx - 4} y={56} textAnchor="end" className="tick" fill="var(--color-text-danger)">
              loaded_ctx {fmtInt(c)}
            </text>
          ) : null}
        </svg>
        <div className="table-wrap">
          <table className="data fixed budget-table">
            <caption className="sr-only">Token budget</caption>
            <colgroup>
              <col />
              <col style={{ width: 200 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Field</th>
                <th scope="col" className="num">Value</th>
              </tr>
            </thead>
            <tbody>
              {(
                [
                  ['prompt_tokens', ov.promptTokens],
                  ['max_tokens', ov.maxTokens],
                  ['loaded_ctx', ov.loadedCtx],
                  ['overflow', p + m - c],
                ] as [string, number | null][]
              ).map(([k, v]) => (
                <tr key={k}>
                  <td className="mono">{k}</td>
                  <td className="num mono">{fmtInt(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
