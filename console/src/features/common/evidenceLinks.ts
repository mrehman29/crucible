import { analysisScope, scopeRunId, type Analysis } from '../../api/adapters';

/** Navigate using the payload on screen, never a pending request's selectors. */
export function evidenceHref(view: 'comparisons' | 'results' | 'efficiency', study: string, payload: Analysis, mode: string | null, comparisonId?: string): string {
  const q = new URLSearchParams();
  const run = scopeRunId(analysisScope(payload));
  if (run) q.set('run', run);
  if (mode) q.set('thinking', mode);
  if (comparisonId) q.set('c', comparisonId);
  return `/${view}/${encodeURIComponent(study)}${q.size ? `?${q}` : ''}`;
}
