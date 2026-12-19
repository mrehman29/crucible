import { describe, expect, it } from 'vitest';
import type { Analysis } from '../../src/api/adapters';
import { evidenceHref } from '../../src/features/common/evidenceLinks';

describe('displayed evidence navigation', () => {
  for (const view of ['results', 'comparisons', 'efficiency'] as const) {
    it(`${view} carries displayed run and mode`, () => {
      const payload = { requested_scope: { kind: 'run', run_id: 'old/run' } } as unknown as Analysis;
      const href = evidenceHref(view, 'a b', payload, 'off', view === 'comparisons' ? 'C1' : undefined);
      const url = new URL(href, 'http://localhost');
      expect(url.pathname).toBe(`/${view}/a%20b`);
      expect(url.searchParams.get('run')).toBe('old/run');
      expect(url.searchParams.get('thinking')).toBe('off');
      if (view === 'comparisons') expect(url.searchParams.get('c')).toBe('C1');
    });
    it(`${view} does not infer run scope from the sole source run`, () => {
      const payload = { requested_scope: { kind: 'pooled' }, run_id: 'sole-run' } as unknown as Analysis;
      expect(evidenceHref(view, 'demo', payload, 'on')).not.toContain('run=');
      expect(evidenceHref(view, 'demo', {} as Analysis, null)).toBe(`/${view}/demo`);
    });
  }
});
