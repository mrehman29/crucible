import { describe, expect, it } from 'vitest';
import { toCsv } from '../../src/lib/csv';
import { toYaml } from '../../src/lib/yaml';

describe('toCsv', () => {
  it('quotes commas, quotes and newlines (RFC 4180)', () => {
    expect(toCsv([['a', 'b,c', 'd"e', 'f\ng'], [1, null, undefined, 2.5]])).toBe('a,"b,c","d""e","f\ng"\r\n1,,,2.5');
  });
  it('neutralizes spreadsheet formulas in text cells but keeps negative numbers', () => {
    expect(toCsv([['=HYPERLINK("x")', '@cmd', -1.5]])).toBe(`"'=HYPERLINK(""x"")",'@cmd,-1.5`);
  });
});

describe('toYaml (live preview)', () => {
  it('emits nested maps, inline scalar lists and lists of maps', () => {
    const y = toYaml({
      id: 'mock-a',
      tags: { family: 'mock' },
      seeds: { public: [1, 2, 3] },
      models: [
        { label: 'A', model_id: '_mock-a' },
        { label: 'B', model_id: '_mock-b' },
      ],
      empty: {},
      none: null,
      flag: true,
    });
    expect(y).toBe(
      [
        'id: mock-a',
        'tags:',
        '  family: mock',
        'seeds:',
        '  public: [1, 2, 3]',
        'models:',
        '  - label: A',
        '    model_id: _mock-a',
        '  - label: B',
        '    model_id: _mock-b',
        'empty: {}',
        'none: null',
        'flag: true',
        '',
      ].join('\n'),
    );
  });
  it('quotes strings that would parse as other YAML types', () => {
    expect(toYaml({ a: 'true', b: '12', c: '', d: 'http://x:1/v1', e: 'on' })).toBe('a: "true"\nb: "12"\nc: ""\nd: "http://x:1/v1"\ne: "on"\n');
  });
});
