import { Link, Navigate } from 'react-router-dom';
import { useShellData, usePageMeta } from '../../app/shellData';
import { toStudy } from '../../api/adapters';
import { StateMessage, SkeletonCard } from '../../components/ui';

const TITLES: Record<string, string> = {
  results: 'Results',
  comparisons: 'Comparisons',
  charts: 'Charts',
  efficiency: 'Efficiency',
  reports: 'Reports',
};

/** `/results` etc. without a study: go to the most recent study, or list studies to pick from. */
export function StudyPicker({ area }: { area: string }) {
  const { studies, runs } = useShellData();
  usePageMeta([{ label: TITLES[area] ?? area }]);
  if (studies === null) return <SkeletonCard />;
  const list = studies.map(toStudy);
  const fromRun = runs?.find((r) => r.study && list.some((s) => s.name === r.study))?.study;
  const recent = fromRun ?? (list.length === 1 ? list[0].name : undefined);
  if (recent) return <Navigate to={`/${area}/${encodeURIComponent(recent)}`} replace />;
  if (!list.length)
    return (
      <StateMessage icon="flask" title="No studies yet" action={<Link className="btn btn-primary" to="/studies">Create a study</Link>}>
        Analysis pages need a study with at least one finished run.
      </StateMessage>
    );
  return (
    <section className="card" aria-labelledby="pick">
      <h1 className="t-h2" id="pick">
        Pick a study
      </h1>
      <ul className="plain-list">
        {list.map((s) => (
          <li key={s.name}>
            <Link style={{ textDecoration: "underline", color: "var(--color-text-primary)" }} to={`/${area}/${encodeURIComponent(s.name)}`}>{s.name}</Link> <span className="t-secondary t-small">{s.title}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
