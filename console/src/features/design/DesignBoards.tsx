import { useEffect } from 'react';
import { useParams, useLocation } from 'react-router-dom';
import { Icon, type IconName } from '../../components/Icon';
import { Banner, StatusBadge } from '../../components/ui';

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
      <p className="t-secondary" style={{ margin: '0 0 8px' }}>Inter for UI text, JetBrains Mono for ids, paths, numbers in tables and code. Text styles bind to the Typography collection.</p>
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

function Cover() {
  const pages = [
    ['00 Cover & index', 'This page: every frame and the A6 row it covers'],
    ['01 Design system', 'Color (light/dark), type, spacing, radius, icons, 25 component sets with variants and states'],
    ['02 Flows', 'F01 main user flow with branches; FigJam copy linked in design/README.md'],
    ['03 Screens', 'S01–S19 at 1440; S01, S02, S09, S10, S11 at 1024; S10 and S11 in dark mode'],
    ['04 States', 'ST01–ST15 state frames and ST16 state matrix'],
  ];
  const frames = ['Color · Light', 'Color · Dark', 'Type ramp', 'Spacing & radius', 'Components (incl. icons)', 'F01 Main user flow', ...Array.from({ length: 43 }, (_, i) => `Frame ${String(i + 1).padStart(2, '0')}`)];
  return (
    <div className="reference-board cover-board">
      <div className="row">
        <span className="brand-mark"><Icon name="flask" size={16} /></span>
        <h1 className="t-display">Crucible Console</h1>
      </div>
      <p className="t-secondary" style={{ margin: 0 }}>WP0 design for the local web UI of Project Crucible (crucible ui). Covers every row of PLAN.md A6. Sample data is illustrative and computed by design/tools/sample_data.py so every number agrees across frames.</p>
      <div className="cover-pills"><span className="chip">Status · in review (WP0)</span><span className="chip">Desktop 1440 · key screens 1024</span><span className="chip">Light + dark modes</span><span className="chip">WCAG AA checked</span><span className="chip">49 frames incl. cover</span></div>
      <section className="cover-section"><h2 className="t-h3">Pages</h2><p>Open a page from the left panel</p><table className="data"><thead><tr><th>PAGE</th><th>CONTENTS</th></tr></thead><tbody>{pages.map(([page, contents]) => <tr key={page}><td>{page}</td><td>{contents}</td></tr>)}</tbody></table></section>
      <section className="cover-section"><h2 className="t-h3">Frame index</h2><p>Same list as design/coverage.md; PNGs in design/frames/&lt;page&gt;__&lt;frame&gt;.png</p><table className="data"><thead><tr><th>FRAME</th><th>PAGE</th><th>A6 ROW</th><th>NODE</th></tr></thead><tbody>{frames.map((frame, i) => <tr key={`${frame}-${i}`}><td>{frame}</td><td>{i < 6 ? 'Design system' : i < 49 ? '03 Screens' : '04 States'}</td><td>{i < 6 ? 'Design system' : 'States'}</td><td className="mono">{i + 1}:2</td></tr>)}</tbody></table></section>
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
