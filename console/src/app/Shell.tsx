import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Icon, type IconName } from '../components/Icon';
import { StatusBadge, Banner, StatusIcon } from '../components/ui';
import { useCrumbs, useShellData } from './shellData';
import { runStudy, toStudy } from '../api/adapters';
import { useTheme } from './theme';

interface NavDef {
  to: string;
  label: string;
  icon: IconName;
  count?: number | null;
  match: (path: string) => boolean;
}

function lastStudy(studies: { name: string }[] | null, runs: { study?: string }[] | null): string | null {
  const fromRun = runs?.find((r) => r.study)?.study;
  return fromRun ?? studies?.[0]?.name ?? null;
}

export function Shell({ children }: { children: ReactNode }) {
  const data = useShellData();
  const loc = useLocation();
  const crumbs = useCrumbs();
  const { theme, toggle } = useTheme();
  const studies = (data.studies ?? []).map(toStudy);
  const study = lastStudy(studies, data.runs);
  const activeRuns = (data.runs ?? []).filter((r) => ['running', 'queued', 'preflight', 'paused'].includes(r.status ?? ''));
  const monitorTarget = activeRuns[0]?.run_id ?? data.runs?.[0]?.run_id;
  const sp = study ? `/${encodeURIComponent(study)}` : '';
  const p = loc.pathname;

  const sections: { title: string | null; items: NavDef[] }[] = [
    { title: null, items: [{ to: '/', label: 'Home', icon: 'home', match: (x) => x === '/' }] },
    {
      title: 'SETUP',
      items: [
        { to: '/models', label: 'Models', icon: 'box', count: data.models?.length || null, match: (x) => x.startsWith('/models') },
        { to: '/hosts', label: 'Hosts & backends', icon: 'server', count: data.env ? data.hosts.filter((h) => h.state !== 'unknown').length || null : null, match: (x) => x.startsWith('/hosts') },
        { to: '/studies', label: 'Studies', icon: 'flask', count: data.studies ? data.studies.filter((x) => x.name !== '_template').length || null : null, match: (x) => x.startsWith('/studies') },
      ],
    },
    {
      title: 'RUN',
      items: [
        { to: '/runs/new', label: 'Run launcher', icon: 'play', match: (x) => x === '/runs/new' },
        {
          to: monitorTarget ? `/runs/${encodeURIComponent(monitorTarget)}` : '/runs',
          label: 'Run monitor',
          icon: 'activity',
          count: data.runs ? activeRuns.length || null : null,
          match: (x) => x.startsWith('/runs/') && x !== '/runs/new',
        },
      ],
    },
    {
      title: 'ANALYZE',
      items: [
        { to: `/results${sp}`, label: 'Results', icon: 'table', match: (x) => x.startsWith('/results') },
        { to: `/comparisons${sp}`, label: 'Comparisons', icon: 'compare', match: (x) => x.startsWith('/comparisons') },
        { to: `/charts${sp}`, label: 'Charts', icon: 'chart', match: (x) => x.startsWith('/charts') },
        { to: study ? `/inspect?study=${encodeURIComponent(study)}` : '/inspect', label: 'Output inspector', icon: 'inspect', match: (x) => x.startsWith('/inspect') },
        { to: `/efficiency${sp}`, label: 'Efficiency', icon: 'gauge', match: (x) => x.startsWith('/efficiency') },
        { to: `/reports${sp}`, label: 'Reports', icon: 'file', match: (x) => x.startsWith('/reports') },
      ],
    },
  ];

  const primary = data.hosts[0];
  // The service bind is intentionally shown as the safe default, not the Vite dev port.
  const bind = '127.0.0.1:7860';
  const hostname = window.location.hostname;
  const loopback = ['127.0.0.1', 'localhost', '::1', '[::1]'].includes(hostname);

  return (
    <div className="shell">
      <a href="#main" className="sr-only" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus(); }}>
        Skip to content
      </a>
      <nav className="sidebar" aria-label="Main">
        <Link to="/" className="brand" aria-label="Crucible Console home">
          <span className="brand-mark">
            <Icon name="flask" size={16} />
          </span>
          <span className="brand-text">
            <span className="brand-name">Crucible</span>
            <span className="t-small t-secondary">Console</span>
          </span>
        </Link>
        {sections.map((s, i) => (
          <div key={i} role="group" aria-label={s.title ?? 'Home'} style={{ display: 'contents' }}>
            {s.title ? <div className="nav-section t-caption">{s.title}</div> : null}
            {i > 0 ? <div className="nav-sep" aria-hidden="true" /> : null}
            {s.items.map((it) => (
              <Link
                key={it.label}
                to={it.to}
                className="nav-item"
                data-tooltip={it.label}
                aria-current={it.match(p) ? 'page' : undefined}
              >
                <Icon name={it.icon} size={16} />
                <span className="label">{it.label}</span>
                {it.count ? <span className="count">{it.count}</span> : null}
              </Link>
            ))}
          </div>
        ))}
        <div className="sidebar-footer">
          {primary ? (
            <div className="host" title={`${primary.name}: ${primary.state}`}>
              <Icon name="server" className="host-text" />
              <span className="host-text">{primary.name}</span>
              <span className="host-text">
                <StatusBadge status={primary.state} />
              </span>
              <span className="host-collapsed">
                <StatusIcon status={primary.state} />
              </span>
            </div>
          ) : null}
          <code className="version t-secondary">crucible {data.health?.version ?? ''}</code>
        </div>
      </nav>
      <div className="main">
        <header className="topbar">
          <ol className="breadcrumb" aria-label="Breadcrumb">
            {crumbs.map((c, i) => (
              <li key={i} aria-current={i === crumbs.length - 1 ? 'page' : undefined}>
                {i > 0 ? <Icon name="chevronRight" size={16} /> : null}
                {c.to && i < crumbs.length - 1 ? <Link to={c.to}>{c.label}</Link> : <span>{c.label}</span>}
              </li>
            ))}
          </ol>
          <JumpSearch />
          <span className="bind mono" title="The Console binds to loopback by default">
            <Icon name="lock" />
            <span>{bind}</span>
          </span>
          <button type="button" className="btn icon-btn" onClick={toggle} aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}>
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
          </button>
        </header>
        <main id="main" className="content" tabIndex={-1}>
          {!loopback ? (
            <Banner tone="warning" title={`Console served on non-loopback address ${hostname}`}>
              Anyone who can reach this address can use the Console. It was started with an explicit remote bind; use only on a trusted network.
            </Banner>
          ) : null}
          {children}
        </main>
      </div>
    </div>
  );
}

interface JumpItem {
  label: string;
  sub: string;
  to: string;
}

function JumpSearch() {
  const data = useShellData();
  const nav = useNavigate();
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState(0);
  const ref = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) && !t.isContentEditable) {
        e.preventDefault();
        ref.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const items = useMemo<JumpItem[]>(() => {
    const all: JumpItem[] = [
      ...(data.models ?? []).map((m) => ({ label: m.display_name, sub: `model · ${m.id}`, to: `/models/${encodeURIComponent(m.id)}` })),
      ...(data.studies ?? []).map((s) => ({ label: String(s.name), sub: 'study', to: `/studies/${encodeURIComponent(String(s.name))}/edit` })),
      ...(data.runs ?? []).map((r) => ({ label: r.run_id, sub: `run · ${runStudy(r)} · ${r.status}`, to: `/runs/${encodeURIComponent(r.run_id)}` })),
      ...data.hosts.map((h) => ({ label: h.name, sub: `host · ${h.endpoint}`, to: '/hosts' })),
    ];
    const s = q.trim().toLowerCase();
    if (!s) return [];
    return all.filter((i) => `${i.label} ${i.sub}`.toLowerCase().includes(s)).slice(0, 8);
  }, [q, data]);

  const go = (i: JumpItem) => {
    setQ('');
    setOpen(false);
    nav(i.to);
  };

  return (
    <div className="jump" role="search">
      <span className="icon-left">
        <Icon name="search" />
      </span>
      <input
        ref={ref}
        type="search"
        role="combobox"
        aria-label="Jump to model, study, run"
        aria-expanded={open && items.length > 0}
        aria-controls="jump-results"
        aria-autocomplete="list"
        aria-activedescendant={open && items[sel] ? `jump-${sel}` : undefined}
        placeholder={"Jump to model, study, run…\u00a0\u00a0/"}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
          setSel(0);
        }}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            setSel((s) => Math.min(items.length - 1, s + 1));
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            setSel((s) => Math.max(0, s - 1));
          } else if (e.key === 'Enter' && items[sel]) {
            e.preventDefault();
            go(items[sel]);
          } else if (e.key === 'Escape') {
            setOpen(false);
            ref.current?.blur();
          }
        }}
      />
      {open && items.length > 0 ? (
        <ul className="jump-results" id="jump-results" role="listbox" aria-label="Jump results">
          {items.map((i, k) => (
            <li key={i.to + i.label} id={`jump-${k}`} role="option" aria-selected={k === sel} onMouseDown={(e) => { e.preventDefault(); go(i); }}>
              <div>{i.label}</div>
              <div className="t-small t-secondary">{i.sub}</div>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
