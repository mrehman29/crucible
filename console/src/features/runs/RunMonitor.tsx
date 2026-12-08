import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError, call, client } from '../../api/client';
import { progressMatrix, runField } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Card, Dialog, ErrorBanner, SkeletonCard, Stat, StatusBadge, useAnnounce, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtClock, fmtDuration, fmtFixed, fmtInt, fmtSeed } from '../../lib/format';
import { SseController, initialMonitor, monitorReducer, TERMINAL, type RunState } from '../../lib/sse';

type Action = 'pause' | 'resume' | 'cancel' | 'continue' | null;

export function RunMonitor() {
  const { id = '' } = useParams();
  const shell = useShellData();
  const toast = useToast();
  const announce = useAnnounce();
  const [st, dispatch] = useReducer(monitorReducer, initialMonitor);
  const [loadErr, setLoadErr] = useState<ApiError | null>(null);
  const [action, setAction] = useState<Action>(null);
  const [actionErr, setActionErr] = useState<ApiError | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [promptDismissed, setPromptDismissed] = useState<string | null>(null);
  const [driftErr, setDriftErr] = useState<string | null>(null);
  const lastId = useRef(0);
  lastId.current = st.lastEventId;
  const ctrl = useRef<SseController | null>(null);
  const snapStudy = st.snapshot ? String(runField(st.snapshot, 'study') ?? '') : '';
  usePageMeta([{ label: 'Run monitor', to: '/runs' }, { label: id }]);

  const reconcile = useCallback(async (): Promise<RunState | null> => {
    const s = await call(client.GET('/api/runs/{run_id}', { params: { path: { run_id: id } } }));
    dispatch({ type: 'snapshot', state: s });
    return s;
  }, [id]);

  // 1) authoritative snapshot, 2) subscribe with Last-Event-ID, reconcile after every close.
  useEffect(() => {
    let alive = true;
    const c = new SseController({
      runId: id,
      reconcile,
      onEvent: (ev) => dispatch({ type: 'event', ev }),
      onConn: (conn) => dispatch({ type: 'conn', conn }),
      getLastEventId: () => lastId.current,
    });
    ctrl.current = c;
    reconcile().then(
      () => {
        // Always subscribe: the server replays the persisted log, then closes for ended runs.
        if (alive) c.subscribe();
      },
      (e: ApiError) => alive && setLoadErr(e),
    );
    return () => {
      alive = false;
      c.stop();
    };
  }, [id, reconcile]);

  const snap = st.snapshot;
  const status = snap?.status ?? '';
  const waiting = snap?.sub_state === 'waiting_operator' || status === 'waiting_operator';
  const prompt = waiting ? st.prompt : null;

  useEffect(() => {
    if (st.resumedAt) {
      toast('Run resumed', 'success');
      announce('Run resumed');
    }
  }, [st.resumedAt, toast, announce]);

  useEffect(() => {
    if (TERMINAL.has(status)) shell.refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  const mutate = async (kind: Exclude<Action, null>, fn: () => Promise<RunState>) => {
    if (action) return;
    setAction(kind);
    setActionErr(null);
    setDriftErr(null);
    try {
      const s = await fn();
      dispatch({ type: 'snapshot', state: s });
      if (['queued', 'running', 'preflight'].includes(s.status ?? '')) ctrl.current?.subscribe();
      return s;
    } catch (e) {
      const err = e as ApiError;
      if (kind === 'resume' && err.status === 409 && /drift/i.test(err.message)) setDriftErr(err.message);
      else setActionErr(err);
      void reconcile().catch(() => undefined);
      return undefined;
    } finally {
      setAction(null);
    }
  };

  const pause = () => mutate('pause', () => call(client.POST('/api/runs/{run_id}/pause', { params: { path: { run_id: id } } })));
  const resume = (force = false) =>
    mutate('resume', () => call(client.POST('/api/runs/{run_id}/resume', { params: { path: { run_id: id } }, body: { force } })));
  const cancel = async () => {
    const r = await mutate('cancel', () => call(client.POST('/api/runs/{run_id}/cancel', { params: { path: { run_id: id } } })));
    if (r) {
      setConfirmCancel(false);
      toast('Run cancelled. Completed results are kept.', 'warning');
    }
  };
  const cont = (pid: string) =>
    mutate('continue', () => call(client.POST('/api/runs/{run_id}/operator/{prompt_id}/continue', { params: { path: { run_id: id, prompt_id: pid } } })));

  const matrix = useMemo(() => progressMatrix(snap), [snap]);
  const labels = Object.keys(matrix);
  const suites = useMemo(() => [...new Set(labels.flatMap((l) => Object.values(matrix[l]).flatMap((m) => Object.keys(m))))], [matrix, labels]);

  if (loadErr && !snap) return <ErrorBanner error={loadErr} onRetry={() => window.location.reload()} what={`Run ${id}`} />;
  if (!snap) return <div aria-busy="true"><SkeletonCard rows={6} /></div>;

  const done = runField<number>(snap, 'tasks_done') ?? 0;
  const total = runField<number>(snap, 'tasks_total') ?? 0;
  const errorsTotal = Object.values(snap.errors ?? {}).reduce((a, b) => a + b, 0);
  const cur = (snap.current_task ?? null) as Record<string, unknown> | null;
  const isPrivate = snap.seed_set === 'private';
  const canPause = ['running', 'queued'].includes(status);
  const canResume = ['paused', 'interrupted'].includes(status) && !waiting;
  const canCancel = !TERMINAL.has(status);
  const rate = runField<number>(snap, 'tasks_per_hour');
  const skipped = (snap.skipped_modes ?? []) as Record<string, string>[];
  const studyName = snapStudy;
  const showPrompt = prompt && promptDismissed !== prompt.prompt_id;
  const promptX = prompt as (typeof prompt & { expected_label?: string; model_id?: string; backend?: string; host_mode?: string }) | null;
  const failedReason = runField<string>(snap, 'error');
  const snapshotTokS = runField<number>(snap, 'live_tok_s');
  const snapshotModel = runField<string>(snap, 'live_model');
  const liveTokS = st.liveTokS ?? snapshotTokS;
  const liveModel = st.liveModel ?? snapshotModel;

  const pct = total ? (100 * done) / total : 0;
  // Without a live matrix (snapshot only) the page shows the run summary: the state frames.
  const compact = labels.length === 0;
  const runLabels = (runField<string[]>(snap, 'models') ?? labels) as string[];
  const runModes = (runField<string[]>(snap, 'modes') ?? [...new Set(labels.flatMap((l) => Object.keys(matrix[l])))]) as string[];
  const startedAt = runField<string>(snap, 'started_at');
  const pausedAt = runField<string>(snap, 'paused_at');
  const stoppedAt = runField<string>(snap, 'stopped_at');
  const resumedAt = runField<string>(snap, 'resumed_at');
  const hm = (iso: string | null | undefined) => fmtClock(iso).slice(0, 5);
  const resumed = Boolean(resumedAt || st.resumedAt) && ['running', 'queued'].includes(status);
  const when = waiting || status === 'paused'
    ? pausedAt ? `paused ${hm(pausedAt)}` : ''
    : status === 'interrupted'
      ? stoppedAt ? `stopped ${hm(stoppedAt)}` : ''
      : resumed && resumedAt
        ? `resumed ${hm(resumedAt)}`
        : [compact || !startedAt ? '' : `started ${hm(startedAt)}`, `elapsed ${fmtDuration(snap.elapsed_s)}`].filter(Boolean).join(' · ');
  const subtitle = [
    studyName,
    `seed set ${snap.seed_set}`,
    runLabels.length ? runLabels.join(' ') : '',
    runModes.length ? `thinking ${runModes.join('/')}` : '',
    when,
    !compact && !TERMINAL.has(status) ? `live via GET /api/runs/{id}/events (SSE)` : '',
  ].filter(Boolean).join(' · ');
  const tone = waiting || status === 'paused' ? 'warning' : status === 'interrupted' || status === 'failed' ? 'danger' : status === 'done' ? 'success' : 'accent';
  const stateWord = waiting ? 'Paused' : status === 'interrupted' ? 'Interrupted' : status === 'paused' ? 'Paused' : status === 'running' ? 'Running' : status;
  const badge = waiting ? (
    <StatusBadge status="paused" label="Paused · waiting for you" icon="stopSolid" />
  ) : resumed ? (
    <StatusBadge status="running" label="Running · resumed" />
  ) : (
    <StatusBadge status={status} />
  );
  const errRate = done ? `${((100 * errorsTotal) / done).toFixed(1)}% of done` : '';
  const ctxTask = cur as (Record<string, unknown> & { bucket?: string; elapsed_s?: number; completion_tokens?: number; ttft_s?: number }) | null;
  const etaClock = runField<string>(snap, 'eta_clock');

  return (
    <>
      {status === 'interrupted' ? (
        <Banner
          tone="danger"
          title={`Run interrupted${stoppedAt ? ` at ${hm(stoppedAt)}` : ''}`}
          action={
            <button type="button" className="btn" onClick={() => void resume(false)} disabled={action !== null}>
              {action === 'resume' ? 'Resuming…' : 'Resume run'}
            </button>
          }
        >
          {failedReason ? `${failedReason}. ` : ''}
          {fmtInt(done)} finished results are saved. Resume skips them and restarts the unfinished task.
        </Banner>
      ) : null}
      {resumed ? (
        <Banner tone="success" title={`Resumed${resumedAt ? ` at ${hm(resumedAt)}` : ''}`}>
          {fmtInt(done)} results kept, {fmtInt(runField<number>(snap, 'rerun') ?? 0)} re-run. {runField<string>(snap, 'resume_detail') ?? 'Completed tasks are skipped.'}
        </Banner>
      ) : null}
      <div className="page-head monitor-head">
        <div>
          <h1 className="t-h1">{id}</h1>
          <span className="t-small t-secondary monitor-sub" title={subtitle}>
            {subtitle}
          </span>
        </div>
        <div className="row">
          {badge}
          {!compact && canPause ? (
            <button type="button" className="btn" onClick={() => void pause()} disabled={action !== null}>
              <Icon name="pause" /> {action === 'pause' ? 'Pausing…' : 'Pause'}
            </button>
          ) : null}
          {!compact && canResume ? (
            <button type="button" className="btn btn-primary" onClick={() => void resume(false)} disabled={action !== null}>
              <Icon name="play" /> {action === 'resume' ? 'Resuming…' : 'Resume'}
            </button>
          ) : null}
          {canCancel ? (
            <button type="button" className={`btn btn-danger${compact ? ' sr-only' : ''}`} onClick={() => setConfirmCancel(true)} disabled={action !== null}>
              <Icon name="stop" /> Cancel run
            </button>
          ) : null}
        </div>
      </div>

      {st.conn === 'reconnecting' && !compact ? (
        <Banner tone="info" title="Reconnecting…">
          The event stream dropped. Tiles keep their last values; the monitor reconnects with Last-Event-ID so no progress is lost or counted twice.
        </Banner>
      ) : null}
      {driftErr ? (
        <Banner
          tone="danger"
          title="Resume refused: fingerprint or engine drift"
          action={
            <button type="button" className="btn btn-danger" onClick={() => void resume(true)} disabled={action !== null}>
              Resume anyway (force)
            </button>
          }
        >
          {driftErr} Results produced after a drift are not comparable for speed. Resume with force only if you accept that.
        </Banner>
      ) : null}
      {waiting && !showPrompt ? (
        <Banner
          tone="warning"
          title="Waiting for the operator"
          action={
            prompt ? (
              <button type="button" className="btn" onClick={() => setPromptDismissed(null)}>
                Open prompt
              </button>
            ) : undefined
          }
        >
          The run is paused until the operator confirms the requested host change.
        </Banner>
      ) : null}
      {status === 'done' ? (
        <Banner
          tone="success"
          title="Run complete"
          action={
            <Link className="btn" to={`/results/${encodeURIComponent(studyName)}?run=${encodeURIComponent(id)}`}>
              Open results
            </Link>
          }
        >
          {fmtInt(done)} tasks finished{errorsTotal ? ` · ${errorsTotal} errors (scored 0, listed separately)` : ''}.
        </Banner>
      ) : null}
      {status === 'failed' ? <Banner tone="danger" title="Run failed">{failedReason ?? 'See the event log for the error.'}</Banner> : null}
      {status === 'cancelled' ? <Banner tone="info" title="Run cancelled">Completed results are kept on disk. A cancelled run cannot be resumed; start a new run.</Banner> : null}
      {isPrivate && !compact ? (
        <Banner tone="info" title="Private seed set">
          Seeds are shown only as hashes; prompts and answers of this run are masked and never requested.
        </Banner>
      ) : null}
      {actionErr ? <ErrorBanner error={actionErr} what="Run action" /> : null}
      {skipped.length ? (
        <Banner tone="info" title={`${skipped.length} mode(s) skipped`}>
          {skipped.map((s) => Object.entries(s).map(([k, v]) => `${k}: ${v}`).join(', ')).join(' · ')}
        </Banner>
      ) : null}

      <div className={`monitor-progress tone-${tone}`}>
        <div className="row-between t-small">
          <span>
            Overall · {fmtInt(done)} / {fmtInt(total)} tasks
          </span>
          <span className="monitor-state">
            <Icon name={tone === 'warning' ? 'stopSolid' : tone === 'danger' ? 'xCircle' : tone === 'success' ? 'checkCircle' : 'loader'} size={12} />
            <span className="t-secondary">{stateWord}</span>
            <span>{Math.round(pct)}%</span>
          </span>
        </div>
        <div className="progress" role="progressbar" aria-label="Overall progress" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
          <span style={{ width: `${pct}%` }} />
        </div>
      </div>

      <div className={`monitor-stats${compact ? ' is-compact' : ''}`}>
        <Stat label="Tasks done" value={fmtInt(done)} sub={`of ${fmtInt(total)} · ${pct.toFixed(1)}%`} />
        {compact ? null : (
          <Stat label="Live speed" value={liveTokS !== null && liveTokS !== undefined ? `${fmtFixed(liveTokS, 1)} tok/s` : '—'} sub={liveModel ?? 'from task_result events'} />
        )}
        <Stat label="Errors" value={fmtInt(errorsTotal)} sub={[errRate, compact ? 'scored 0' : 'scored 0, listed separately'].filter(Boolean).join(' · ')} />
        {compact ? (
          <Stat label="Elapsed" value={fmtDuration(snap.elapsed_s)} sub={startedAt ? `started ${hm(startedAt)}` : '—'} />
        ) : (
          <Stat label="ETA" value={fmtDuration(snap.eta_s)} sub={rate ? `${etaClock ? `≈ ${etaClock} at ` : ''}${fmtInt(rate)} tasks / h` : '—'} />
        )}
      </div>

      {compact ? null : (
        <>
          <div className="monitor-top">
            <Card title="Progress by model × mode × suite" sub={`Cells: done / total for this run. Order: ${labels.join(' → ')}, thinking ${runModes.join(' then ')}.`}>
              <div className="table-wrap">
                <table className="data fixed monitor-matrix">
                  <caption className="sr-only">Progress matrix</caption>
                  <colgroup>
                    <col style={{ width: 120 }} />
                  </colgroup>
                  <thead>
                    <tr>
                      <th scope="col">Model · mode</th>
                      {suites.map((s) => (
                        <th key={s} scope="col">
                          {(s.split('_')[0] ?? s).toUpperCase()}
                          <span className="sr-only"> {s}</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {labels.flatMap((l) =>
                      Object.keys(matrix[l]).map((mode) => {
                        const active = cur && cur.model_label === l && (cur.thinking === true ? 'on' : 'off') === mode;
                        return (
                          <tr key={`${l}-${mode}`} className={active ? 'selected' : undefined}>
                            <th scope="row">
                              <code>{l}</code> <span className="t-secondary">· {mode}</span>
                            </th>
                            {suites.map((s) => {
                              const c = matrix[l][mode][s];
                              if (!c) return <td key={s}>—</td>;
                              const complete = c.done >= c.total;
                              const live = active && (cur?.suite === s || String(cur?.suite ?? '').startsWith(`${s}_`)) && !complete;
                              return (
                                <td key={s}>
                                  <span className={`matrix-cell${complete ? ' is-done' : live ? ' is-live' : ' is-pending'}`}>
                                    <Icon name={complete ? 'checkCircle' : live ? 'loader' : 'clock'} size={14} />
                                    <span className="sr-only">{complete ? 'complete' : live ? 'running' : 'pending'}</span>
                                    {complete ? c.total : `${c.done}/${c.total}`}
                                    {c.errors ? <span className="t-danger"> · {c.errors} err</span> : null}
                                  </span>
                                </td>
                              );
                            })}
                          </tr>
                        );
                      }),
                    )}
                  </tbody>
                </table>
              </div>
              <p className="t-small t-secondary" style={{ margin: 0 }}>
                Row totals: {rowTotals(matrix)}.
              </p>
            </Card>
            <Card title="Current task">
              {ctxTask ? (
                <dl className="kv monitor-kv">
                  <dt>model</dt>
                  <dd>
                    {String(ctxTask.model_label ?? '')} · {String(ctxTask.model_id ?? '')}
                  </dd>
                  <dt>thinking</dt>
                  <dd>{ctxTask.thinking === true ? 'on' : ctxTask.thinking === false ? 'off' : '—'}</dd>
                  <dt>suite</dt>
                  <dd>{[ctxTask.suite, ctxTask.bucket].filter(Boolean).map(String).join(' · ') || '—'}</dd>
                  <dt>task</dt>
                  <dd>{String(ctxTask.task_id ?? '—')}</dd>
                  <dt>seed</dt>
                  <dd>{fmtSeed(ctxTask.seed, snap.seed_set)}</dd>
                  {typeof ctxTask.elapsed_s === 'number' ? (
                    <>
                      <dt>elapsed</dt>
                      <dd>
                        {fmtFixed(ctxTask.elapsed_s, 1)} s{typeof ctxTask.completion_tokens === 'number' ? ` · ${fmtInt(ctxTask.completion_tokens)} tokens` : ''}
                      </dd>
                    </>
                  ) : null}
                  <dt>tok/s</dt>
                  <dd>
                    {liveTokS !== null && liveTokS !== undefined ? `${fmtFixed(liveTokS, 1)} live` : '—'}
                    {typeof ctxTask.ttft_s === 'number' ? ` · TTFT ${fmtFixed(ctxTask.ttft_s, 2)} s` : ''}
                  </dd>
                </dl>
              ) : (
                <p className="t-secondary" style={{ margin: 0 }}>
                  {TERMINAL.has(status) ? 'No task running: the run has ended.' : waiting ? 'Paused for the operator.' : 'No task running right now.'}
                </p>
              )}
            </Card>
          </div>

          <div className="monitor-bottom">
            <Card title="Event log" sub="Newest first · SSE event types: progress, current_task, task_result, operator_prompt, host_check, state">
              {st.log.length === 0 ? (
                <p className="t-secondary" style={{ margin: 0 }}>
                  No events yet.
                </p>
              ) : (
                <ol className="event-log" aria-label="Event log" aria-live="off">
                  {st.log.slice(0, 60).map((e) => (
                    <li key={e.id}>
                      <span className="mono t-secondary">{e.ts ? fmtClock(e.ts) : fmtClock(new Date(e.receivedAt).toISOString())}</span>
                      <span className="tag mono">{e.event}</span>
                      <span>{e.summary}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
            <Card title="Errors so far" sub="error field of the result record (A5.4)">
              {errorsTotal === 0 ? (
                <p className="t-secondary" style={{ margin: 0 }}>
                  No errors.
                </p>
              ) : (
                <div className="table-wrap">
                  <table className="data fixed monitor-errors">
                    <colgroup>
                      <col />
                      <col style={{ width: 90 }} />
                      <col style={{ width: 90 }} />
                    </colgroup>
                    <thead>
                      <tr>
                        <th scope="col">Error</th>
                        <th scope="col" className="num">
                          Count
                        </th>
                        <th scope="col">
                          <span className="sr-only">View</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(snap.errors ?? {}).map(([k, v]) => (
                        <tr key={k}>
                          <td className="mono">{k}</td>
                          <td className="num">{v}</td>
                          <td>
                            <Link className="btn btn-ghost" to={`/inspect?study=${encodeURIComponent(studyName)}&run=${encodeURIComponent(id)}&error=${encodeURIComponent(k)}`}>
                              <Icon name="chevronRight" /> View <span className="sr-only">{k} records</span>
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
        </>
      )}

      {showPrompt && prompt ? (
        <Dialog
          title={promptX?.expected_label && prompt.host ? `Load ${promptX.expected_label} on ${prompt.host}` : 'Operator action needed'}
          role="alertdialog"
          describedBy="op-desc"
          small
          onClose={() => setPromptDismissed(prompt.prompt_id)}
          actions={
            <>
              <button type="button" className="btn" onClick={() => setPromptDismissed(prompt.prompt_id)}>
                Keep paused
              </button>
              <button type="button" className="btn btn-primary" onClick={() => void cont(prompt.prompt_id)} disabled={action !== null}>
                <Icon name="playOutline" /> {action === 'continue' ? 'Checking host…' : 'Continue'}
              </button>
            </>
          }
        >
          <p id="op-desc" style={{ margin: 0 }}>
            {promptX?.host_mode ? `${prompt.host} is ${promptX.host_mode}, so you load models yourself. ` : 'The run is paused. '}
            {promptX?.backend ? `In ${BACKENDS[promptX.backend] ?? promptX.backend} load ` : 'Load '}
            {promptX?.model_id ?? prompt.server_model_key ?? 'the expected model'}
            {prompt.ctx_len ? ` with context ${prompt.ctx_len}` : ''}, then press Continue. Crucible checks the fingerprint before it sends a task.
          </p>
          {prompt.reason ? (
            <Banner tone="warning" title="Host check result">
              {prompt.reason}
            </Banner>
          ) : null}
          {prompt.steps?.length ? (
            <ol className="plain-list" style={{ listStyle: 'decimal', paddingLeft: 20 }}>
              {prompt.steps.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ol>
          ) : null}
          {actionErr && action === null ? (
            <Banner tone="danger" title={`Continue refused (HTTP ${actionErr.status})`} role="alert">
              {actionErr.message}
              {st.hostChecks[0] ? ` · latest host_check: ${Object.entries(st.hostChecks[0]).map(([k, v]) => `${k}=${String(v)}`).join(', ')}` : ''}
            </Banner>
          ) : null}
        </Dialog>
      ) : null}

      {confirmCancel ? (
        <Dialog
          title={`Cancel run ${id}?`}
          role="alertdialog"
          describedBy="cancel-desc"
          small
          onClose={() => setConfirmCancel(false)}
          actions={
            <>
              <button type="button" className="btn" onClick={() => setConfirmCancel(false)}>
                Keep running
              </button>
              <button type="button" className="btn btn-danger" onClick={() => void cancel()} disabled={action !== null}>
                <Icon name="stop" /> {action === 'cancel' ? 'Cancelling…' : 'Cancel run'}
              </button>
            </>
          }
        >
          <p id="cancel-desc" style={{ margin: 0 }}>
            {fmtInt(done)} finished results stay in results/{studyName}/. {fmtInt(Math.max(0, total - done))} tasks will not run. You can start a new run later; cancelled runs cannot be resumed.
          </p>
        </Dialog>
      ) : null}
    </>
  );
}

const BACKENDS: Record<string, string> = { lmstudio: 'LM Studio', ollama: 'Ollama', llamacpp: 'llama.cpp', vllm: 'vLLM' };

/** "1,908 per model × mode (s6 = 90 measurements)": the per-row total, and measured suites by name. */
function rowTotals(m: ReturnType<typeof progressMatrix>): string {
  const first = Object.values(m)[0];
  const row = first ? Object.values(first)[0] : undefined;
  if (!row) return '—';
  const sum = Object.values(row).reduce((a, c) => a + c.total, 0);
  const measured = Object.entries(row).filter(([s]) => /^s6/.test(s));
  return `${fmtInt(sum)} per model × mode${measured.length ? ` (${measured.map(([s, c]) => `${s} = ${c.total} measurements`).join(', ')})` : ''}`;
}
