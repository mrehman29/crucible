import { act, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

type Env = { hosts: { name: string; endpoint: string; backend: string; remote: boolean; status: string }[] };
const host = (status: string) => ({ name: 'gpu', endpoint: 'http://gpu:8080', backend: 'engine', remote: false, status });
const env = (status: string): Env => ({ hosts: [host(status)] });

// Each POST /api/env/check returns a promise the test resolves by hand, in any order.
const pending: ((value: Env) => void)[] = [];
vi.mock('../../src/api/client', () => ({
  call: (p: Promise<unknown>) => p,
  client: {
    GET: (path: string) => Promise.resolve(path === '/api/env' ? env('unknown') : { items: [] }),
    POST: () => new Promise<Env>((resolve) => pending.push(resolve)),
  },
}));

const { ShellDataProvider, useShellData } = await import('../../src/app/shellData');

let shell: ReturnType<typeof useShellData> | null = null;
function Probe() {
  shell = useShellData();
  return <span data-testid="state">{shell.hosts.map((h) => h.state).join(',') || 'none'}</span>;
}

describe('shell host checks', () => {
  it('applies the POST result and keeps it through an unprobed GET refresh', async () => {
    render(
      <ShellDataProvider health={null}>
        <Probe />
      </ShellDataProvider>,
    );
    // The span renders 'none' first; wait for the initial GET to mark the host unchecked.
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('unknown'));
    let outcome: { latest: boolean } | undefined;
    await act(async () => {
      const check = shell!.checkHosts();
      pending.shift()!(env('up'));
      outcome = await check;
    });
    // The refresh after the check returns unchecked hosts; the successful check still shows.
    expect(outcome!.latest).toBe(true);
    expect(screen.getByTestId('state')).toHaveTextContent('up');
  });

  it('ignores an older check that completes after a newer one', async () => {
    render(
      <ShellDataProvider health={null}>
        <Probe />
      </ShellDataProvider>,
    );
    // The span renders 'none' first; wait for the initial GET to mark the host unchecked.
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('unknown'));
    const outcomes: boolean[] = [];
    await act(async () => {
      const first = shell!.checkHosts(); // the host was down when this started
      const second = shell!.checkHosts(); // the host recovered
      const [resolveFirst, resolveSecond] = [pending.shift()!, pending.shift()!];
      resolveSecond(env('up'));
      outcomes.push((await second).latest);
      resolveFirst(env('down'));
      outcomes.push((await first).latest);
    });
    expect(outcomes).toEqual([true, false]);
    expect(screen.getByTestId('state')).toHaveTextContent('up');
  });
});
