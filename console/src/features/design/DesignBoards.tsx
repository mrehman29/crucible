import { useEffect } from 'react';
import { useParams, useLocation } from 'react-router-dom';
import { Icon, type IconName } from '../../components/Icon';
import { Banner, StatusBadge } from '../../components/ui';
import { call, client } from '../../api/client';
import { toStudy } from '../../api/adapters';
import { useApi } from '../../lib/useApi';

/**
 * Design-reference harness: renders the non-screen Figma boards (cover, design system,
 * main flow) from the live tokens/components so the screenshot gate can compare them.
 * Route: /#/design/<frame>. Not linked from the app navigation.
 */
const COLOR_GROUPS: Record<string, string[]> = {
  bg: ['canvas', 'surface', 'surface-raised', 'subtle', 'accent', 'accent-subtle', 'success-subtle', 'warning-subtle', 'danger-subtle', 'neutral-subtle', 'danger', 'success', 'warning', 'overlay'],
  text: ['primary', 'secondary', 'on-accent', 'accent', 'success', 'warning', 'danger', 'success-subtle', 'warning-subtle', 'danger-subtle', 'info-subtle', 'neutral-subtle'],
  border: ['default', 'strong', 'focus', 'danger'],
  chart: ['grid', 'axis', 'series-1', 'series-2', 'series-3', 'series-4', 'series-5', 'series-6', 'series-7', 'series-8'],
};

function ColorBoard({ mode }: { mode: 'light' | 'dark' }) {
  useEffect(() => {
    document.documentElement.dataset.theme = mode;
  }, [mode]);
  return (
    <div className="reference-board">
      <h1 className="t-display">Color · {mode === 'light' ? 'Light' : 'Dark'}</h1>
      <p className="t-secondary" style={{ margin: 0 }}>
        Semantic color variables (collection Color). Text pairs meet WCAG AA 4.5:1 on canvas, surface and their subtle backgrounds; chart series meet 3:1 on both canvases. Status always pairs color with an icon and a word.
      </p>
      {Object.entries(COLOR_GROUPS).map(([g, names]) => (
        <section key={g} className="grid" style={{ gap: 24 }}>
          <h2 className="t-h3">{g}</h2>
          <div className="row" style={{ gap: 16, alignItems: 'flex-start' }}>
            {names.map((n) => (
              <div key={n} className="swatch">
                <div className="swatch-chip" style={{ background: `var(--color-${g}-${n})` }} />
                <span>{n}</span>
                <code className="t-secondary">--{g}-{n}</code>
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

const TYPE: [string, string, string][] = [
  ['Display · Inter Semi Bold · 28px', 't-display', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Heading/H1 · Inter Semi Bold · 22px', 't-h1', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Heading/H2 · Inter Semi Bold · 18px', 't-h2', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Heading/H3 · Inter Semi Bold · 15px', 't-h3', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Body/Default · Inter Regular · 14px', '', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Body/Strong · Inter Medium · 14px', 't-strong', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Body/Small · Inter Regular · 12px', 't-small', 'Crucible Score 71.4 [69.1–73.6]'],
  ['Label/Caption · Inter Semi Bold · 11px', 't-caption', 'CRUCIBLE SCORE 71.4 [69.1–73.6]'],
  ['Numeric/KPI · Inter Semi Bold · 24px', 't-kpi', '71.4'],
  ['Mono/Default · JetBrains Mono Regular · 13px', 'mono', 's3-multineedle-0213 · 32,768'],
  ['Mono/Small · JetBrains Mono Regular · 12px', 'mono-small', 's3-multineedle-0213 · 32,768'],
];

function TypeBoard() {
  return (
    <div className="reference-board type-board">
      <h1 className="t-display">Type ramp</h1>
      <p className="t-secondary" style={{ margin: 0 }}>Inter for UI text, JetBrains Mono for ids, paths, numbers in tables and code. Text styles bind to the Typography collection.</p>
      {TYPE.map(([n, cls, spec]) => (
        <div key={n} className="row" style={{ gap: 24, flexWrap: 'nowrap' }}>
          <code style={{ width: 360, flex: 'none' }} className="t-secondary">
            {n}
          </code>
          <span className={cls}>{spec}</span>
        </div>
      ))}
    </div>
  );
}

function SpacingBoard() {
  const space = [0, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64];
  const radius: [string, number][] = [['none', 0], ['sm', 4], ['md', 6], ['lg', 10], ['full', 999]];
  return (
    <div className="reference-board spacing-board">
      <h1 className="t-display">Spacing & radius</h1>
      <p className="t-secondary" style={{ margin: 0 }}>4-px base. Only these steps are used for padding and gaps (collection Spacing). Radius from collection Radius.</p>
      <div className="space-list">
        {space.map((s) => <div key={s} className="space-row"><code>space/{s}</code><span className="space-sample" style={{ width: s, height: 16 }} /><span>{s} px</span></div>)}
      </div>
      <div className="radius-row">
        {radius.map(([n, r]) => (
          <div key={n} className="radius-sample">
            <div style={{ borderRadius: r }} />
            <code>radius-{n}</code>
          </div>
        ))}
      </div>
    </div>
  );
}

const ICONS: IconName[] = ['home', 'box', 'server', 'flask', 'play', 'activity', 'table', 'compare', 'chart', 'inspect', 'gauge', 'file', 'search', 'lock', 'moon', 'refresh', 'plus', 'filter', 'download', 'copy', 'pause', 'stop', 'alert', 'info', 'checkCircle', 'xCircle', 'clock', 'loader'];

function ComponentsBoard() {
  return (
    <div className="reference-board">
      <h1 className="t-display">Components</h1>
      <div className="row">{ICONS.map((i) => <Icon key={i} name={i} size={20} />)}</div>
      <div className="row">
        <button className="btn btn-primary" type="button">Primary</button>
        <button className="btn" type="button">Secondary</button>
        <button className="btn btn-danger" type="button">Danger</button>
        <button className="btn btn-ghost" type="button">Ghost</button>
        <button className="btn" type="button" disabled>Disabled</button>
      </div>
      <div className="row">
        <input className="input" aria-label="Input" defaultValue="Input" style={{ width: 200 }} />
        <input className="input" aria-label="Invalid input" aria-invalid="true" defaultValue="Invalid" style={{ width: 200 }} />
        <select className="select" aria-label="Select" style={{ width: 200 }}><option>Select</option></select>
        <label className="checkbox"><input type="checkbox" defaultChecked /> Checkbox</label>
        <div className="segment"><button type="button" aria-pressed="true">on</button><button type="button" aria-pressed="false">off</button></div>
        <span className="chip">family <strong>any</strong></span>
      </div>
      <div className="row">
        {['up', 'down', 'unknown', 'running', 'paused', 'interrupted', 'done', 'cancelled', 'valid', 'invalid', 'masked', 'sha'].map((s) => <StatusBadge key={s} status={s} />)}
      </div>
      <div className="grid" style={{ maxWidth: 900 }}>
        <Banner tone="warning" title="Warning: wrong model loaded">Expected vs found.</Banner>
        <Banner tone="danger" title="Danger">Host offline.</Banner>
        <Banner tone="info" title="Info">Overlapping intervals.</Banner>
        <Banner tone="success" title="Success">Run resumed.</Banner>
      </div>
      <div className="progress" style={{ maxWidth: 400 }}><span style={{ width: '55%' }} /></div>
    </div>
  );
}

const FLOW = ['Add model', 'Check', 'Use in study', 'Launch', 'Load remote model', 'Monitor', 'Results', 'Report'];

function FlowBoard() {
  return (
    <div className="reference-board">
      <h1 className="t-display">F01 Main user flow</h1>
      <div className="row" style={{ gap: 8, flexWrap: 'nowrap' }}>
        {FLOW.map((f, i) => (
          <div key={f} className="row" style={{ flexWrap: 'nowrap' }}>
            <div className="card" style={{ width: 150 }}>
              <span className="step-num">{i + 1}</span>
              <span className="t-strong">{f}</span>
            </div>
            {i < FLOW.length - 1 ? <Icon name="chevronRight" /> : null}
          </div>
        ))}
      </div>
    </div>
  );
}

/** Frame index, as design/tools/frames.json lists it (cover excluded). */
const FRAME_INDEX: [string, string, string, string][] = [
  ["Color · Light", "01 Design system", "Design system", "30:4152"],
  ["Color · Dark", "01 Design system", "Design system", "30:4323"],
  ["Type ramp", "01 Design system", "Design system", "30:4022"],
  ["Spacing & radius", "01 Design system", "Design system", "30:4058"],
  ["Components (incl. icons)", "01 Design system", "Design system", "32:780"],
  ["F01 Main user flow", "02 Flows", "All areas (flow)", "31:2"],
  ["S01 Home · 1440", "03 Screens", "Home", "12:2"],
  ["S02 Models · Registry · 1440", "03 Screens", "Models", "13:322"],
  ["S03 Models · Detail & check · 1440", "03 Screens", "Models", "13:771"],
  ["S04 Models · Add model form · 1440", "03 Screens", "Models", "15:789"],
  ["S05 Hosts & backends · 1440", "03 Screens", "Hosts & backends", "16:1383"],
  ["S06 Studies · List · 1440", "03 Screens", "Studies", "16:1733"],
  ["S07 Studies · Builder (setup) · 1440", "03 Screens", "Studies", "17:1583"],
  ["S08 Studies · Builder (analysis) · 1440", "03 Screens", "Studies", "17:2140"],
  ["S09 Run launcher · Preflight · 1440", "03 Screens", "Run launcher", "18:2239"],
  ["S10 Run monitor · Live · 1440", "03 Screens", "Run monitor", "19:2489"],
  ["S11 Results · Leaderboard · 1440", "03 Screens", "Results", "20:2767"],
  ["S12 Results · 5-model study · 1440", "03 Screens", "Results", "22:3069"],
  ["S13 Comparisons & hypotheses · 1440", "03 Screens", "Comparisons & hypotheses", "23:3329"],
  ["S14 Charts · Gallery · 1440", "03 Screens", "Charts", "24:3610"],
  ["S15 Output inspector · S2 tool trace · 1440", "03 Screens", "Output inspector", "25:3833"],
  ["S16 Output inspector · S1 diff & tests · 1440", "03 Screens", "Output inspector", "26:4073"],
  ["S17 Output inspector · S3 needles · 1440", "03 Screens", "Output inspector", "26:4458"],
  ["S18 Efficiency · 1440", "03 Screens", "Efficiency", "28:4557"],
  ["S19 Reports · 1440", "03 Screens", "Reports", "28:4914"],
  ["S01 Home · 1024", "03 Screens", "Home", "28:5199"],
  ["S02 Models · Registry · 1024", "03 Screens", "Models", "28:5600"],
  ["S09 Run launcher · Preflight · 1024", "03 Screens", "Run launcher", "28:5956"],
  ["S10 Run monitor · Live · 1024", "03 Screens", "Run monitor", "28:6275"],
  ["S11 Results · Leaderboard · 1024", "03 Screens", "Results", "28:6779"],
  ["S11 Results · Leaderboard · 1440 · Dark", "03 Screens", "Results", "28:7204"],
  ["S10 Run monitor · Live · 1440 · Dark", "03 Screens", "Run monitor", "28:7420"],
  ["ST01 Empty · Models registry", "04 States", "States", "29:2"],
  ["ST02 Empty · Home first run", "04 States", "States", "29:238"],
  ["ST03 Loading · Results", "04 States", "States", "29:449"],
  ["ST04 Error · Results API 500", "04 States", "States", "29:634"],
  ["ST05 Backend offline · Hosts", "04 States", "States", "29:795"],
  ["ST06 Service offline · full page", "04 States", "States", "29:996"],
  ["ST07 Wrong model loaded · Run launcher", "04 States", "States", "29:1016"],
  ["ST08 Context overflow · Output inspector", "04 States", "States", "29:1251"],
  ["ST09 Private seeds masked · Results & inspector", "04 States", "States", "30:1140"],
  ["ST10 Run paused · Operator prompt", "04 States", "States", "30:1360"],
  ["ST11 Run interrupted", "04 States", "States", "30:1553"],
  ["ST12 Run resumed", "04 States", "States", "30:1726"],
  ["ST13 Validation errors · Add model form", "04 States", "States", "30:1911"],
  ["ST14 Validation errors · Study builder", "04 States", "States", "30:2119"],
  ["ST15 Cancel run · Confirm dialog", "04 States", "States", "30:2335"],
  ["ST16 State matrix", "04 States", "States", "30:2541"],
];

function Cover() {
  const pages = [
    ['00 Cover & index', 'This page: every frame and the A6 row it covers'],
    ['01 Design system', 'Color (light/dark), type, spacing, radius, icons, 25 component sets with variants and states'],
    ['02 Flows', 'F01 main user flow with branches; FigJam copy linked in design/README.md'],
    ['03 Screens', 'S01–S19 at 1440; S01, S02, S09, S10, S11 at 1024; S10 and S11 in dark mode'],
    ['04 States', 'ST01–ST15 state frames and ST16 state matrix'],
  ];
  // Sample names come from the service (fixtures in tests), never from Console source.
  const studies = useApi((signal) => call(client.GET('/api/studies', { signal })), []);
  const items = (studies.data?.items ?? []).map((x) => toStudy(x as Record<string, unknown>)).filter((x) => !x.name.startsWith('_'));
  const main = items[0];
  const big = items.find((x) => x.labels.length > (main?.labels.length ?? 0));
  const short = (t: string | undefined, n: string) => (t ?? n).split(':')[0];
  return (
    <div className="reference-board cover-board">
      <div className="cover-title">
        <Icon name="flask" className="cover-mark" />
        <h1 className="t-display">Crucible Console</h1>
      </div>
      <p className="t-secondary cover-desc">
        WP0 design for the local web UI of Project Crucible (crucible ui). Covers every row of PLAN.md A6. Sample data is illustrative and computed by design/tools/sample_data*.py so every number agrees across frames.
        {main ? ` Main sample: ${short(main.title, main.name)} (${main.labels.join(', ')});` : ''}
        {big ? ` S12 shows a ${big.labels.length}-model study to prove the layout scales from 2 to 8 models.` : ''}
      </p>
      <div className="cover-pills">
        <StatusBadge status="info" tone="info" icon="info" label="Status · in review (WP0)" />
        <StatusBadge status="note" tone="neutral" icon="clock" label="Desktop 1440 · key screens 1024" />
        <StatusBadge status="note" tone="neutral" icon="clock" label="Light + dark modes" />
        <StatusBadge status="pass" tone="success" icon="checkCircle" label="WCAG AA checked" />
        <StatusBadge status="note" tone="neutral" icon="clock" label={`${FRAME_INDEX.length + 1} frames incl. cover`} />
      </div>
      <section className="card cover-card" aria-labelledby="cover-pages">
        <div>
          <h2 className="t-h3" id="cover-pages">Pages</h2>
          <p className="t-small t-secondary">Open a page from the left panel</p>
        </div>
        <div className="table-wrap">
          <table className="data fixed cover-table">
            <colgroup>
              <col style={{ width: 220 }} />
              <col />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Page</th>
                <th scope="col">Contents</th>
              </tr>
            </thead>
            <tbody>
              {pages.map(([page, contents]) => (
                <tr key={page}>
                  <td>{page}</td>
                  <td>{contents}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="card cover-card" aria-labelledby="cover-index">
        <div>
          <h2 className="t-h3" id="cover-index">Frame index</h2>
          <p className="t-small t-secondary">Same list as design/coverage.md; PNGs in design/frames/&lt;page&gt;__&lt;frame&gt;.png</p>
        </div>
        <div className="table-wrap">
          <table className="data fixed cover-table">
            <colgroup>
              <col />
              <col style={{ width: 170 }} />
              <col style={{ width: 230 }} />
              <col style={{ width: 101 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Frame</th>
                <th scope="col">Page</th>
                <th scope="col">A6 row</th>
                <th scope="col">Node</th>
              </tr>
            </thead>
            <tbody>
              {FRAME_INDEX.map(([frame, page, a6, node]) => (
                <tr key={node}>
                  <td>{frame}</td>
                  <td>{page}</td>
                  <td>{a6}</td>
                  <td className="mono">{node}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}


/** ST16: which state frame each screen uses ("*" drawn frame, "o" shared pattern, "-" cannot happen). */
const STATE_COLS = ['Empty', 'Loading', 'Error', 'Offline', 'Wrong model', 'Ctx overflow', 'Masked', 'Run state', 'Validation'];
const STATE_ROWS: [string, string][] = [
  ['Home', '*ST02 oST03 oST04 *ST05* oST07 - - oST10 -'],
  ['Models registry', '*ST01 oST03 oST04 oST05 - - - - -'],
  ['Model detail & check', '- oST03 oST04 oST05 oST07 - - - -'],
  ['Add model form', '- oST03 oST04 oST06 - - - - *ST13'],
  ['Hosts & backends', 'oST01 oST03 oST04 *ST05 oST07 - - - oST13'],
  ['Studies list', 'oST01 oST03 oST04 oST06 - - - - -'],
  ['Study builder', '- oST03 oST04 oST06 - - - - *ST14'],
  ['Run launcher', 'oST01 oST03 oST04 oST05 *ST07 - oST09 - oST14'],
  ['Run monitor', 'oST01 oST03 oST04 oST05 oST10 - oST09 *ST10–12,_15 -'],
  ['Results', 'oST01 *ST03 *ST04 oST06 - - *ST09 - -'],
  ['Comparisons', 'oST01 oST03 oST04 oST06 - - oST09 - -'],
  ['Charts', 'oST01 oST03 oST04 oST06 - - oST09 - -'],
  ['Output inspector', 'oST01 oST03 oST04 oST06 - *ST08 *ST09 - -'],
  ['Efficiency', 'oST01 oST03 oST04 oST06 - - - - -'],
  ['Reports', 'oST01 oST03 oST04 oST06 - - oST09 - oST14'],
];

function StateMatrixBoard() {
  return (
    <div className="reference-board state-board">
      <h1 className="t-h1">State matrix</h1>
      <p className="t-secondary" style={{ margin: 0 }}>Every screen handles every state that can reach it. ● = drawn frame (ST id); ○ = uses the shared pattern from that frame; — = cannot happen on this screen.</p>
      <div className="state-card">
        <div className="table-wrap">
          <table className="data fixed state-table">
            <caption className="sr-only">State matrix</caption>
            <colgroup>
              <col style={{ width: 180 }} />
              {STATE_COLS.map((c) => (
                <col key={c} style={{ width: 122 }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Screen</th>
                {STATE_COLS.map((c) => (
                  <th key={c} scope="col">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {STATE_ROWS.map(([screen, cells]) => (
                <tr key={screen}>
                  <th scope="row">{screen}</th>
                  {cells.split(' ').map((c, i) => (
                    <td key={i}>
                      {c === '-' ? (
                        '—'
                      ) : (
                        <span className="state-cell">
                          <span className={c[0] === '*' ? 'state-dot is-drawn' : 'state-dot'} aria-hidden="true" />
                          <span className="sr-only">{c[0] === '*' ? 'drawn frame ' : 'shared pattern '}</span>
                          {c.slice(1).replace('_', ' ')}
                        </span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className="t-small t-secondary" style={{ margin: 0 }}>
        * ST06 (service offline) replaces every screen: the Console shell cannot load data without crucible ui --port 7860.
      </p>
    </div>
  );
}

export function DesignBoards() {
  const loc = useLocation();
  const { frame } = useParams();
  const name = frame ?? loc.pathname.replace('/design/', '');
  switch (name) {
    case 'color-light':
      return <ColorBoard mode="light" />;
    case 'color-dark':
      return <ColorBoard mode="dark" />;
    case 'type-ramp':
      return <TypeBoard />;
    case 'spacing-and-radius':
      return <SpacingBoard />;
    case 'components':
      return <ComponentsBoard />;
    case 'state-matrix':
      return <StateMatrixBoard />;
    case 'f01-main-user-flow':
      return <FlowBoard />;
    default:
      return <Cover />;
  }
}
