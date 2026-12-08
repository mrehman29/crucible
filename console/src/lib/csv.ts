/** CSV export built client-side from API payloads (RFC 4180 quoting). */
export function toCsv(rows: readonly (readonly unknown[])[]): string {
  return rows
    .map((r) =>
      r
        .map((c) => {
          let s = c === null || c === undefined ? '' : String(c);
          // Spreadsheet formula injection guard: text cells starting with = + @ are prefixed with '.
          if (typeof c === 'string' && /^[=+@\t\r]/.test(s)) s = `'${s}`;
          return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
        })
        .join(','),
    )
    .join('\r\n');
}

export function downloadText(filename: string, text: string, mime = 'text/csv'): void {
  const url = URL.createObjectURL(new Blob([text], { type: `${mime};charset=utf-8` }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
