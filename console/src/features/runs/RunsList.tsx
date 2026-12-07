import { Link, useNavigate } from 'react-router-dom';
import { runField, runStudy } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { SkeletonCard, StateMessage, StatusBadge } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtInt, fmtShortTime } from '../../lib/format';

/** `/runs`: every run from GET /api/runs; a row opens its monitor. */
export function RunsList() {
  usePageMeta([{ label: 'Run monitor' }]);
  const { runs } = useShellData();
  const nav = useNavigate();
  if (runs === null) return <SkeletonCard rows={5} />;
  if (!runs.length)
    return (
      <section className="card">
        <StateMessage icon="activity" title="No runs yet" action={<Link className="btn btn-primary" to="/runs/new"><Icon name="play" /> Open run launcher</Link>}>
          Runs appear here once launched from the Console or the CLI.
        </StateMessage>
      </section>
    );
  return (
    <>
      <h1 className="t-h1">Runs</h1>
      <div className="table-wrap">
        <table className="data">
          <caption className="sr-only">Runs</caption>
          <thead>
            <tr>
              <th scope="col">Run</th>
              <th scope="col">Study</th>
              <th scope="col">Seed set</th>
              <th scope="col">Status</th>
              <th scope="col" className="num">Tasks</th>
              <th scope="col">Updated</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id} className="clickable" onClick={() => nav(`/runs/${encodeURIComponent(r.run_id)}`)}>
                <td>
                  <Link className="mono" to={`/runs/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()}>
                    {r.run_id}
                  </Link>
                </td>
                <td>{runStudy(r)}</td>
                <td>{r.seed_set}</td>
                <td>
                  <StatusBadge status={r.sub_state === 'waiting_operator' ? 'waiting_operator' : (r.status ?? '')} />
                </td>
                <td className="num">
                  {fmtInt(runField<number>(r, 'tasks_done'))} / {fmtInt(runField<number>(r, 'tasks_total'))}
                </td>
                <td className="mono">{fmtShortTime(r.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
