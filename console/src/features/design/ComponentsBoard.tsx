import type { CSSProperties, ReactNode } from 'react';
import { Icon, type IconName } from '../../components/Icon';
import { StatusBadge } from '../../components/ui';
import { call, client } from '../../api/client';
import { toStudy } from '../../api/adapters';
import { useApi } from '../../lib/useApi';

/**
 * 01 Design system · Components (Figma 32:780). Laid out on the Figma frame's own 5052 × 3102
 * coordinates and scaled to the 4096-px export with CSS zoom. Model, study and host values are
 * read from the service (fixtures in tests), never written in Console source.
 */
const W = 5052;

function A({ x, y, w, h, children, className, style }: { x: number; y: number; w?: number; h?: number; children?: ReactNode; className?: string; style?: CSSProperties }) {
  return (
    <div className={`cb-abs${className ? ` ${className}` : ''}`} style={{ left: x, top: y, width: w, height: h, ...style }}>
      {children}
    </div>
  );
}

const Label = ({ x, y, children }: { x: number; y: number; children: ReactNode }) => (
  <A x={x} y={y} className="cb-label">
    {children}
  </A>
);

const ICON_GRID: IconName[][] = [
  ['check', 'x', 'alert', 'alertCircle', 'info', 'checkCircle', 'xCircle', 'loader', 'pause', 'playOutline', 'stop', 'chevronDown', 'chevronRight', 'search', 'plus', 'server', 'cpu', 'lock', 'eyeOff'],
  ['external', 'refresh', 'download', 'filter', 'wifiOff', 'home', 'box', 'flask', 'play', 'activity', 'table', 'compare', 'chart', 'inspect', 'gauge', 'file', 'moon', 'more', 'terminal'],
  ['clock', 'edit', 'copy', 'trash', 'key', 'dot'],
];

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
const BTN_CLASS: Record<Variant, string> = { primary: 'btn btn-primary', secondary: 'btn', ghost: 'btn btn-ghost', danger: 'btn btn-danger' };
const STATES = ['default', 'hover', 'focus', 'disabled'] as const;

export function ComponentsBoard() {
  const models = useApi((signal) => call(client.GET('/api/models', { signal })), []);
  const studies = useApi((signal) => call(client.GET('/api/studies', { signal })), []);
  const health = useApi((signal) => call(client.GET('/api/health', { signal })), []);
  const env = useApi((signal) => call(client.GET('/api/env', { signal })), []);
  const ms = (models.data?.items ?? []) as { id: string; display_name?: string; tags?: Record<string, string> }[];
  const m0 = ms[0];
  const other = ms.find((m) => m.tags?.family && m.tags.family !== m0?.tags?.family);
  const study = (studies.data?.items ?? []).map((s) => toStudy(s as Record<string, unknown>)).find((s) => !s.name.startsWith('_'))?.name ?? '';
  const host = (env.data?.hosts ?? [])[0] as { name?: string; status?: string } | undefined;
  const hostName = host?.name ?? '';
  const family = m0?.tags?.family ?? '';
  const displayBase = (m0?.display_name ?? '').split(' · ')[0];

  const buttonRow = (v: Variant, y: number, xs: number[]) =>
    STATES.map((st, i) => (
      <A key={st} x={40 + xs[i]} y={440 + y}>
        <button type="button" className={`${BTN_CLASS[v]} cb-${st}`} disabled={st === 'disabled'} tabIndex={-1}>
          Button
        </button>
      </A>
    ));

  const field = (kind: 'input' | 'select', st: (typeof STATES)[number] | 'error', x: number, y: number) => (
    <A key={`${kind}-${st}`} x={x} y={y} w={280} className={`field cb-field cb-${st}`}>
      <span className="field-label">{kind === 'input' ? 'Endpoint' : 'Backend'}</span>
      {kind === 'input' ? (
        <input className="input mono" readOnly tabIndex={-1} value="http://192.168.1.40:1234/v1" disabled={st === 'disabled'} aria-invalid={st === 'error' || undefined} aria-label="Endpoint" />
      ) : (
        <select className="select mono" tabIndex={-1} disabled={st === 'disabled'} aria-invalid={st === 'error' || undefined} aria-label="Backend" defaultValue="lmstudio">
          <option>lmstudio</option>
        </select>
      )}
      {st === 'error' ? (
        <div className="error">
          <Icon name="alertCircle" size={16} />
          <span>{kind === 'input' ? 'Must be a URL ending in /v1' : 'Choose a backend'}</span>
        </div>
      ) : (
        <div className="hint">{kind === 'input' ? 'OpenAI-compatible base URL' : 'lmstudio | llamacpp | vllm | ollama | openai_compat'}</div>
      )}
    </A>
  );

  return (
    <div className="components-board" style={{ width: W, height: 3102, zoom: 4096 / W }}>
      <A x={40} y={40} className="cb-title">
        Components
      </A>

      {/* ---------- Column 1 ---------- */}
      <Label x={40} y={160}>Icons</Label>
      {ICON_GRID.map((row, r) => row.map((n, c) => (
        <A key={`${r}-${c}`} x={40 + 24 + c * 32} y={196 + 24 + r * 32}>
          <Icon name={n} />
        </A>
      )))}

      <Label x={40} y={404}>Button</Label>
      {buttonRow('primary', 24, [24, 117, 210, 303])}
      {buttonRow('secondary', 84, [24, 119, 214, 309])}
      {buttonRow('ghost', 146, [24, 117, 210, 303])}
      {buttonRow('danger', 206, [24, 117, 210, 303])}

      <Label x={40} y={786}>Input</Label>
      {(['default', 'focus', 'error', 'disabled'] as const).map((st, i) => field('input', st, 64 + i * 304, 846))}
      <Label x={40} y={1034}>Select</Label>
      {(['default', 'focus', 'error', 'disabled'] as const).map((st, i) => field('select', st, 64 + i * 304, 1094))}

      <Label x={40} y={1282}>Checkbox</Label>
      {[true, false].map((checked, r) =>
        (['default', 'focus', 'disabled'] as const).map((st, c) => (
          <A key={`${r}-${c}`} x={64 + c * 103} y={1342 + r * 44}>
            <label className={`checkbox cb-check cb-${st}`}>
              <input type="checkbox" checked={checked} disabled={st === 'disabled'} readOnly tabIndex={-1} /> s2_tools
            </label>
          </A>
        )),
      )}

      <Label x={40} y={1510}>Toggle</Label>
      {[true, false].map((on, r) =>
        (['default', 'focus'] as const).map((st, c) => (
          <A key={`${r}-${c}`} x={64 + c * (on ? 149 : 151)} y={1570 + r * 44} className={`cb-toggle cb-${st}`}>
            <span className="switch" role="switch" aria-checked={on} aria-label="Thinking">
              <span className="switch-knob" />
            </span>
            <span>Thinking</span>
            <span className="t-strong">{on ? 'On' : 'Off'}</span>
          </A>
        )),
      )}

      <Label x={40} y={1738}>Segment</Label>
      {[true, false].map((sel, r) =>
        (['default', 'focus'] as const).map((st, c) => (
          <A key={`${r}-${c}`} x={64 + c * (sel ? 91 : 89)} y={1798 + r * 54} className={`cb-seg ${sel ? 'is-on' : ''} cb-${st}`}>
            public
          </A>
        )),
      )}

      <Label x={40} y={1984}>Tag chip</Label>
      {(['tag', 'off', 'on'] as const).map((kind, r) =>
        (['default', 'focus'] as const).map((st, c) => (
          <A key={`${kind}-${c}`} x={56 + c * (kind === 'tag' ? 116 : kind === 'off' ? 134 : 150)} y={2036 + [0, 36, 74][r]} className={`cb-chip cb-chip-${kind} cb-${st}`}>
            {kind === 'on' ? <Icon name="check" size={12} /> : null}
            <span className="chip-key">family</span> {family}
            {kind === 'off' ? <Icon name="plus" size={12} /> : kind === 'on' ? <Icon name="x" size={12} /> : null}
          </A>
        )),
      )}

      <Label x={40} y={2228}>Menu option</Label>
      {(['default', 'hover', 'selected'] as const).map((st, i) => (
        <A key={st} x={56 + i * 296} y={2280} w={280} h={36} className={`cb-menu cb-menu-${st}`}>
          <span>lmstudio</span>
          {st === 'selected' ? <Icon name="check" /> : null}
        </A>
      ))}

      {/* ---------- Column 2 ---------- */}
      <Label x={1540} y={160}>Status badge</Label>
      <A x={1556} y={212} className="cb-row" style={{ gap: 16 }}>
        <StatusBadge status="passed" />
        <StatusBadge status="warn" />
        <StatusBadge status="failed" />
        <StatusBadge status="info" tone="info" icon="info" label="Info" />
        <StatusBadge status="queued" tone="neutral" label="Queued" />
        <StatusBadge status="running" />
        <StatusBadge status="paused" />
      </A>

      <Label x={1540} y={332}>Progress</Label>
      {([
        ['accent', 'loader', 'Running', '62%'],
        ['warning', 'pause', 'Paused', '62%'],
        ['danger', 'xCircle', 'Error', '62%'],
        ['success', 'checkCircle', 'Done', '100%'],
      ] as const).map(([tone, icon, word, pct], i) => (
        <A key={word} x={1556 + i * 276} y={384} w={260} className={`cb-progress tone-${tone}`}>
          <div className="cb-progress-head">
            <span>s3_longctx · 179 / 288</span>
            <span className="cb-progress-state">
              <Icon name={icon} size={12} />
              <span className="t-secondary">{word}</span>
              <span className="mono">{pct}</span>
            </span>
          </div>
          <div className="progress">
            <span style={{ width: tone === 'success' ? '100%' : '62%' }} />
          </div>
        </A>
      ))}

      <Label x={1540} y={506}>Toast</Label>
      {([
        ['success', 'checkCircle', 'Model check passed', `${m0?.id ?? ''} · 5 of 5 checks`, 24, 24],
        ['warning', 'alert', 'Engine version drift', `${hostName} reports llama.cpp b6120; run started on b6098`, 428, 24],
        ['danger', 'xCircle', 'Run failed to start', 'POST /api/runs returned 409: GPU lock held by run 2026-12-10T14-00Z_core', 24, 128],
        ['info', 'info', 'Report draft generated', `report/${study}/README_section.md`, 428, 128],
      ] as const).map(([tone, icon, title, sub, x, y]) => (
        <A key={title} x={1540 + x} y={542 + y} w={380} className={`cb-toast tone-${tone}`}>
          <Icon name={icon} />
          <div>
            <div className="t-strong">{title}</div>
            <div className="t-small t-secondary">{sub}</div>
          </div>
          <Icon name="x" />
        </A>
      ))}

      <Label x={1540} y={854}>Banner</Label>
      {([
        ['warning', 'alert', `Wrong model loaded on ${hostName}`, `Expected ${other?.id ?? ''}, server lists ${m0?.id ?? ''}. Load the expected model, then re-check.`, 'Re-check', 24],
        ['danger', 'xCircle', 'Backend offline', 'GET http://192.168.1.40:1234/v1/models timed out after 5 s.', 'Retry', 126],
        ['info', 'info', 'Operator step needed', `Load M2 on ${hostName} with ctx 65536, then press Continue.`, 'Continue', 212],
        ['success', 'checkCircle', 'Preflight passed', 'All 6 checks passed. The run can start.', 'Start run', 298],
      ] as const).map(([tone, icon, title, text, action, y]) => (
        <A key={title} x={1564} y={890 + y} w={720} className={`banner banner-${tone} cb-banner`}>
          <Icon name={icon} />
          <div className="banner-body">
            <div className="banner-title">{title}</div>
            <div className="banner-text">{text}</div>
          </div>
          <button type="button" className="btn" tabIndex={-1}>
            {action}
          </button>
        </A>
      ))}

      <Label x={1540} y={1354}>State message</Label>
      {([
        ['box', '', 'No models yet', 'Add a model YAML or use the form. Crucible reads models/<model_id>.yaml.', 'add'],
        ['loader', 'info', 'Loading results…', `Querying /api/results for ${study}.`, ''],
        ['alertCircle', 'danger', 'Couldn’t load results', 'GET /api/results returned 500 (analysis cache corrupt). Details are in the server log.', 'retry'],
        ['wifiOff', 'danger', 'Crucible service unreachable', 'The Console can’t reach the API at 127.0.0.1:7860. Is “crucible ui” still running?', 'retry'],
        ['eyeOff', 'warning', 'Private seeds are masked', 'Seeds come from CRUCIBLE_PRIVATE_SEEDS and stay hidden until results are published. Only seed hashes are shown.', ''],
      ] as const).map(([icon, tone, title, text, action], i) => (
        <A key={title} x={1564 + i * 424} y={1414} w={400} className="cb-state">
          <span className={`cb-state-icon${tone ? ` tone-${tone}` : ''}`}>
            <Icon name={icon} size={20} />
          </span>
          <div className="t-h3">{title}</div>
          <p>{text}</p>
          {action === 'add' ? (
            <button type="button" className="btn btn-primary" tabIndex={-1}>
              <Icon name="plus" /> Add model
            </button>
          ) : action === 'retry' ? (
            <button type="button" className="btn" tabIndex={-1}>
              <Icon name="refresh" /> Retry
            </button>
          ) : null}
        </A>
      ))}

      <Label x={1540} y={1756}>Dialog</Label>
      <A x={1540} y={1792} w={480} className="dialog dialog-small cb-dialog">
        <div className="dialog-head">
          <div className="t-h3">Cancel run 2026-12-10T14-00Z_core?</div>
          <Icon name="x" />
        </div>
        <p>Finished task results stay in results/{study}/raw/. Unfinished tasks are marked cancelled and can be resumed later with the same run_id.</p>
        <div className="dialog-actions">
          <button type="button" className="btn" tabIndex={-1}>
            Keep running
          </button>
          <button type="button" className="btn btn-danger" tabIndex={-1}>
            <Icon name="stop" /> Cancel run
          </button>
        </div>
      </A>

      <Label x={1540} y={2056}>JSON viewer</Label>
      <A x={1564} y={2116} w={560} className="cb-json">
        <div className="cb-json-head">
          <span>JSON · RESULT RECORD (A5.4)</span>
          <span className="cb-link">Copy</span>
        </div>
        {[
          ['1', '▾', '{'],
          ['2', '', '  "task_id": "s2-parallel-0042",'],
          ['3', '', `  "model_id": "${m0?.id ?? ''}",`],
          ['4', '', '  "thinking": true, "seed": 1,'],
          ['5', '', '  "passed": true, "score": 1.0,', 'hl'],
          ['6', '', '  "error": null,'],
          ['7', '▸', '   "usage": { … 3 keys },'],
          ['8', '▸', '   "timing": { … 4 keys },'],
          ['9', '', '  "output_ref": "outputs/…/s2-parallel-0042__…__t1__s1.json"'],
          ['10', '', '}'],
        ].map(([n, caret, text, hl]) => (
          <div key={n} className={`cb-json-line${hl ? ' is-hl' : ''}`}>
            <span className="ln">{n}</span>
            <span className="caret">{caret}</span>
            <span>{text}</span>
          </div>
        ))}
      </A>
      <A x={2148} y={2116} w={560} className="cb-json">
        <div className="cb-json-head">
          <span>JSON · RESULT RECORD (A5.4)</span>
          <span className="cb-link">Copy</span>
        </div>
        <div className="cb-json-line">
          <span className="ln">1</span>
          <span className="caret">▸</span>
          <span>{'{ task_id, model_id, thinking, seed, passed, score, error, usage, timing, output_ref }'}</span>
        </div>
      </A>

      {/* ---------- Column 3 ---------- */}
      <Label x={3804} y={160}>Nav item</Label>
      {(['default', 'hover', 'active', 'focus'] as const).map((st, i) => (
        <A key={st} x={3820 + i * 224} y={212} w={208} h={36} className={`nav-item cb-nav cb-nav-${st}`}>
          <Icon name="home" />
          <span className="label">Home</span>
        </A>
      ))}

      <Label x={3804} y={344}>Tab</Label>
      {(['default', 'active', 'focus'] as const).map((st, i) => (
        <A key={st} x={3820 + [0, 125, 251][i]} y={396} w={i === 1 ? 110 : 109} h={38} className={`cb-tab cb-tab-${st}`}>
          Leaderboard
        </A>
      ))}

      <Label x={3804} y={530}>Table/Header cell</Label>
      {([['left', false], ['left', true], ['right', false], ['right', true]] as const).map(([al, sort], i) => (
        <A key={i} x={3820 + i * 156} y={582} w={140} h={31} className={`cb-th cb-${al}`}>
          MODEL{sort ? <Icon name="chevronDown" size={12} /> : null}
        </A>
      ))}

      <Label x={3804} y={709}>Table/Cell</Label>
      {([
        ['text', displayBase],
        ['mono', 's2-parallel-0042'],
        ['num', '68.5'],
      ] as const).map(([type, text], r) =>
        [false, true].map((sel, c) => (
          <A key={`${r}-${c}`} x={3820 + c * 156} y={761 + r * 53} w={140} h={37} className={`cb-td cb-td-${type}${sel ? ' is-sel' : ''}`}>
            <span>{text}</span>
          </A>
        )),
      )}

      <Label x={3804} y={1000}>Code line</Label>
      {([
        ['', '', '    return sorted(items, key=priority)'],
        ['add', '+', '    return sorted(items, key=lambda t: (t.priority, t.id))'],
        ['del', '-', '    return sorted(items, key=priority)'],
        ['warn', '›', '"needle_7": "VX-4471"'],
      ] as const).map(([tone, marker, text], i) => (
        <A key={i} x={3820} y={1044 + i * 28} w={640} h={20} className={`cb-code${tone ? ` is-${tone}` : ''}`}>
          <span className="ln">42</span>
          <span className="mk">{marker}</span>
          <span>{text}</span>
        </A>
      ))}

      <Label x={3804} y={1236}>Stat tile</Label>
      <A x={3804} y={1272} w={220} h={104} className="cb-stat">
        <div className="t-caption">Crucible score · M2</div>
        <div className="t-kpi">71.4</div>
        <div className="t-small t-secondary">95% CI 69.1–73.6</div>
      </A>

      <Label x={3804} y={1456}>Legend item</Label>
      <A x={3820} y={1508} className="cb-row cb-legend" style={{ gap: 16 }}>
        {Array.from({ length: 8 }, (_, i) => (
          <span key={i}>
            <span className="legend-dot" style={{ background: `var(--color-chart-series-${i + 1})` }} />M{i + 1}
          </span>
        ))}
      </A>

      <Label x={3804} y={1620}>Chart frame/Header</Label>
      <A x={3804} y={1656} w={560} h={38} className="cb-chart-head">
        <div>
          <div className="t-strong">Crucible Score by model</div>
          <div className="t-small t-secondary">thinking on · public seeds 1–3 · 95% CI</div>
        </div>
        <div className="cb-row" style={{ gap: 24 }}>
          <span className="cb-link">PNG</span>
          <span className="cb-link">SVG</span>
          <span className="cb-link">1080²</span>
        </div>
      </A>
      <Label x={3804} y={1774}>Chart frame/Footnote</Label>
      <A x={3804} y={1810} w={560} className="t-small t-secondary">
        Source: /api/analysis/{study} · run 2026-12-10T14-00Z_core · n = 1,818 tasks per model
      </A>

      <Label x={3804} y={1906}>Sidebar</Label>
      <A x={3828} y={1966} w={232} h={900}>
        <BoardSidebar host={hostName} version={health.data?.version ?? ''} />
      </A>
      <A x={4084} y={1966} w={64} h={900}>
        <BoardSidebar collapsed host={hostName} version={health.data?.version ?? ''} />
      </A>

      <Label x={3804} y={2970}>Top bar</Label>
      <A x={3804} y={3006} w={1208} h={56}>
        <header className="topbar cb-topbar">
          <ol className="breadcrumb" aria-label="Breadcrumb">
            <li>
              <span>{study}</span>
            </li>
            <li aria-current="page">
              <Icon name="chevronRight" size={16} />
              <span>Results</span>
            </li>
          </ol>
          <div className="jump">
            <span className="icon-left">
              <Icon name="search" />
            </span>
            <input className="input" readOnly tabIndex={-1} aria-label="Jump" placeholder="Jump to model, study, run…  /" />
          </div>
          <span className="bind mono">
            <Icon name="lock" />
            <span>127.0.0.1:7860</span>
          </span>
          <span className="btn icon-btn">
            <Icon name="moon" />
          </span>
        </header>
      </A>
    </div>
  );
}

const NAV: (string | [string, IconName, number?])[] = [
  ['Home', 'home'],
  'SETUP',
  ['Models', 'box', 8],
  ['Hosts & backends', 'server', 3],
  ['Studies', 'flask', 3],
  'RUN',
  ['Run launcher', 'play'],
  ['Run monitor', 'activity', 1],
  'ANALYZE',
  ['Results', 'table'],
  ['Comparisons', 'compare'],
  ['Charts', 'chart'],
  ['Output inspector', 'inspect'],
  ['Efficiency', 'gauge'],
  ['Reports', 'file'],
];

function BoardSidebar({ collapsed = false, host, version }: { collapsed?: boolean; host: string; version: string }) {
  return (
    <nav className={`sidebar cb-sidebar${collapsed ? ' is-collapsed' : ''}`} aria-label={collapsed ? 'Sidebar collapsed' : 'Sidebar'}>
      <span className="brand">
        <span className="brand-mark">
          <Icon name="flask" size={16} />
        </span>
        <span className="brand-text">
          <span className="brand-name">Crucible</span>
          <span className="t-small t-secondary">Console</span>
        </span>
      </span>
      {NAV.map((n, i) =>
        typeof n === 'string' ? (
          <div key={i} className="nav-section t-caption">
            {n}
          </div>
        ) : (
          <span key={i} className="nav-item">
            <Icon name={n[1]} size={16} />
            <span className="label">{n[0]}</span>
            {n[2] ? <span className="count">{n[2]}</span> : null}
          </span>
        ),
      )}
      <div className="sidebar-footer">
        <div className="host">
          <Icon name="server" className="host-text" />
          <span className="host-text">{host}</span>
          <span className="host-text">
            <StatusBadge status="up" />
          </span>
          <span className="host-collapsed">
            <Icon name="checkCircle" />
          </span>
        </div>
        <code className="version t-secondary">crucible {version}</code>
      </div>
    </nav>
  );
}
