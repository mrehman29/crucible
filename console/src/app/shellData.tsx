import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { call, client, type Schemas } from '../api/client';
import { acceptProbe, mergeProbedEnv, toHost, type HostView, type ModelSummary, type ProbeState, type StudyItem } from '../api/adapters';

export interface ShellData {
  models: ModelSummary[] | null;
  studies: StudyItem[] | null;
  runs: Schemas['RunStateResponse'][] | null;
  env: Schemas['EnvStatusResponse'] | null;
  hosts: HostView[];
  health: Schemas['HealthResponse'] | null;
  refresh: () => void;
  /** Last explicit host check; it survives later unprobed refreshes. */
  probe: Schemas['EnvStatusResponse'] | null;
  /**
   * Run an explicit host check (POST /api/env/check) and apply its result to the shell, then
   * refresh. Every caller (Home, Hosts) goes through this one operation. Checks are numbered
   * when they start; ``latest`` is false when a newer check's result was already applied, and
   * such a stale completion changes nothing.
   */
  checkHosts: () => Promise<{ result: Schemas['EnvStatusResponse']; latest: boolean }>;
}

const Ctx = createContext<ShellData>({
  models: null,
  studies: null,
  runs: null,
  env: null,
  hosts: [],
  health: null,
  refresh: () => undefined,
  probe: null,
  checkHosts: () => Promise.reject(new Error('ShellDataProvider is not mounted')),
});

/** Sidebar counts, footer host status and jump-search index, all from list endpoints. */
export function ShellDataProvider({ children, health }: { children: ReactNode; health: Schemas['HealthResponse'] | null }) {
  const [models, setModels] = useState<ModelSummary[] | null>(null);
  const [studies, setStudies] = useState<StudyItem[] | null>(null);
  const [runs, setRuns] = useState<Schemas['RunStateResponse'][] | null>(null);
  const [env, setEnv] = useState<Schemas['EnvStatusResponse'] | null>(null);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((t) => t + 1), []);
  const [probeState, setProbeState] = useState<ProbeState | null>(null);
  const started = useRef(0);
  const applied = useRef(0);
  const checkHosts = useCallback(async () => {
    const seq = ++started.current;
    const result = await call(client.POST('/api/env/check'));
    const latest = seq > applied.current;
    if (latest) applied.current = seq;
    setProbeState((current) => acceptProbe(current, seq, result));
    setTick((t) => t + 1);
    return { result, latest };
  }, []);
  const probe = probeState?.result ?? null;

  useEffect(() => {
    let alive = true;
    void call(client.GET('/api/models')).then(
      (r) => alive && setModels((r.items ?? []) as ModelSummary[]),
      () => undefined,
    );
    void call(client.GET('/api/studies')).then(
      (r) => alive && setStudies((r.items ?? []) as StudyItem[]),
      () => undefined,
    );
    void call(client.GET('/api/runs')).then(
      (r) => alive && setRuns(r.items ?? []),
      () => undefined,
    );
    void call(client.GET('/api/env')).then(
      (r) => alive && setEnv(r),
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [tick]);

  const value = useMemo<ShellData>(
    () => {
      const merged = mergeProbedEnv(env, probe) ?? probe;
      return { models, studies, runs, env: merged, hosts: (merged?.hosts ?? []).map(toHost), health, refresh, probe, checkHosts };
    },
    [models, studies, runs, env, probe, health, refresh, checkHosts],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useShellData = () => useContext(Ctx);

/* ---------- Page meta (breadcrumbs) ---------- */

export interface Crumb {
  label: string;
  to?: string;
}
const MetaCtx = createContext<{ crumbs: Crumb[]; setCrumbs: (c: Crumb[]) => void }>({ crumbs: [], setCrumbs: () => undefined });

export function PageMetaProvider({ children }: { children: ReactNode }) {
  const [crumbs, setCrumbs] = useState<Crumb[]>([]);
  return <MetaCtx.Provider value={{ crumbs, setCrumbs }}>{children}</MetaCtx.Provider>;
}

export function useCrumbs() {
  return useContext(MetaCtx).crumbs;
}

/** Set the breadcrumb and document title for the current page. */
export function usePageMeta(crumbs: Crumb[]) {
  const { setCrumbs } = useContext(MetaCtx);
  const key = JSON.stringify(crumbs);
  useEffect(() => {
    setCrumbs(crumbs);
    document.title = `${crumbs.map((c) => c.label).join(' · ')} · Crucible Console`;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, setCrumbs]);
}
