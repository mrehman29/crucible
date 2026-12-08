import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';

export interface ApiState<T> {
  data: T | undefined;
  error: ApiError | null;
  /** True while a request is in flight. */
  loading: boolean;
  /** True only once a pending request has exceeded the 150 ms skeleton threshold (ST03). */
  slow: boolean;
  reload: () => void;
  setData: (d: T | ((prev: T | undefined) => T)) => void;
}

export const SKELETON_DELAY_MS = 150;

/**
 * Request hook. Keeps the last good data on refetch/error (ST04 "data stays usable"),
 * ignores stale responses (a newer request always wins), and exposes `slow` for skeletons.
 */
export function useApi<T>(fn: (signal: AbortSignal) => Promise<T>, deps: readonly unknown[], enabled = true): ApiState<T> {
  const [data, setDataState] = useState<T | undefined>(undefined);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [slow, setSlow] = useState(false);
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    const my = ++seq.current;
    const ac = new AbortController();
    setLoading(true);
    setSlow(false);
    const timer = setTimeout(() => {
      if (seq.current === my) setSlow(true);
    }, SKELETON_DELAY_MS);
    fnRef
      .current(ac.signal)
      .then((d) => {
        if (seq.current !== my) return;
        setDataState(d);
        setError(null);
      })
      .catch((e: unknown) => {
        if (seq.current !== my || ac.signal.aborted) return;
        setError(e instanceof ApiError ? e : new ApiError(0, null, e instanceof Error ? e.message : String(e)));
      })
      .finally(() => {
        clearTimeout(timer);
        if (seq.current !== my) return;
        setLoading(false);
        setSlow(false);
      });
    return () => {
      clearTimeout(timer);
      ac.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, enabled]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  const setData = useCallback((d: T | ((prev: T | undefined) => T)) => {
    seq.current++;
    setDataState((prev) => (typeof d === 'function' ? (d as (p: T | undefined) => T)(prev) : d));
  }, []);
  return { data, error, loading, slow, reload, setData };
}

/** Mutation helper: one request at a time, error captured, returns result or undefined. */
export function useMutation<A extends unknown[], R>(fn: (...args: A) => Promise<R>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const busy = useRef(false);
  const run = useCallback(
    async (...args: A): Promise<R | undefined> => {
      if (busy.current) return undefined;
      busy.current = true;
      setPending(true);
      setError(null);
      try {
        return await fn(...args);
      } catch (e) {
        setError(e instanceof ApiError ? e : new ApiError(0, null, e instanceof Error ? e.message : String(e)));
        return undefined;
      } finally {
        busy.current = false;
        setPending(false);
      }
    },
    [fn],
  );
  return { run, pending, error, setError };
}
