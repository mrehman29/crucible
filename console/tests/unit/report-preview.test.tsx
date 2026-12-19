import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Markdown, tableCells } from '../../src/features/reports/Reports';

describe('report preview table cells', () => {
  it('splits on delimiters only and shows an escaped pipe as a literal pipe', () => {
    expect(tableCells('| A\\|B | 0.5 |')).toEqual(['A|B', '0.5']);
    // The generator escapes only pipes, so a backslash before an escaped pipe stays literal.
    expect(tableCells('| A\\\\|B | x |')).toEqual(['A\\|B', 'x']);
    expect(tableCells('| a | |')).toEqual(['a', '']);
    expect(tableCells('|---|---:|')).toEqual(['---', '---:']);
    expect(tableCells('| line one<br>line two |')).toEqual(['line one<br>line two']);
    expect(tableCells('| trailing \\| |')).toEqual(['trailing |']);
  });

  it('renders escaped pipes inside one cell and hides the generation marker', () => {
    const text = [
      '| Claim | Value |',
      '|---|---:|',
      '| label A\\|B | 1 |',
      '',
      `<!-- crucible-generation-sha256: ${'a'.repeat(64)} -->`,
    ].join('\n');
    const { container } = render(<Markdown text={text} />);
    const cells = [...container.querySelectorAll('tbody td')].map((td) => td.textContent);
    expect(cells).toEqual(['label A|B', '1']);
    expect(container.querySelectorAll('thead th')).toHaveLength(2);
    expect(container.textContent).not.toContain('crucible-generation');
  });
});
