import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
  type KeyboardEvent as ReactKeyboardEvent,
} from 'react';
import { Icon, type IconName } from './Icon';
import type { ApiError, ValidationIssue } from '../api/client';
import { fieldPath } from '../lib/validation';

/* ---------- Status badge: icon + word, never color alone ---------- */

export type Tone = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

const STATUS: Record<string, { tone: Tone; icon: IconName; word: string; spin?: boolean }> = {
  up: { tone: 'success', icon: 'checkCircle', word: 'Up' },
  down: { tone: 'danger', icon: 'xCircle', word: 'Offline' },
  error: { tone: 'danger', icon: 'xCircle', word: 'Error' },
  unknown: { tone: 'neutral', icon: 'clock', word: 'Unknown' },
  unchecked: { tone: 'neutral', icon: 'circle', word: 'Not checked' },
  todo: { tone: 'warning', icon: 'alert', word: 'To do' },
  waiting: { tone: 'neutral', icon: 'clock', word: 'Waiting' },
  pass: { tone: 'success', icon: 'checkCircle', word: 'Pass' },
  passed: { tone: 'success', icon: 'checkCircle', word: 'Passed' },
  fail: { tone: 'danger', icon: 'xCircle', word: 'Fail' },
  failed: { tone: 'danger', icon: 'xCircle', word: 'Failed' },
  warn: { tone: 'warning', icon: 'alert', word: 'Warning' },
  warning: { tone: 'warning', icon: 'alert', word: 'Warning' },
  skip: { tone: 'neutral', icon: 'minus', word: 'Skipped' },
  skipped: { tone: 'neutral', icon: 'minus', word: 'Skipped' },
  pending: { tone: 'neutral', icon: 'clock', word: 'Pending' },
  running: { tone: 'info', icon: 'loader', word: 'Running', spin: true },
  queued: { tone: 'info', icon: 'clock', word: 'Queued' },
  preflight: { tone: 'info', icon: 'loader', word: 'Preflight', spin: true },
  paused: { tone: 'warning', icon: 'pause', word: 'Paused' },
  waiting_operator: { tone: 'warning', icon: 'pause', word: 'Waiting for operator' },
  interrupted: { tone: 'danger', icon: 'alert', word: 'Interrupted' },
  done: { tone: 'success', icon: 'checkCircle', word: 'Done' },
  cancelled: { tone: 'neutral', icon: 'stop', word: 'Cancelled' },
  valid: { tone: 'success', icon: 'checkCircle', word: 'Valid' },
  invalid: { tone: 'danger', icon: 'xCircle', word: 'Invalid' },
  set: { tone: 'success', icon: 'checkCircle', word: 'Set' },
  notset: { tone: 'warning', icon: 'alert', word: 'Not set' },
  match: { tone: 'success', icon: 'checkCircle', word: 'Match' },
  mismatch: { tone: 'danger', icon: 'xCircle', word: 'Mismatch' },
  wording: { tone: 'warning', icon: 'alert', word: 'Wording' },
  supported: { tone: 'success', icon: 'checkCircle', word: 'Supported' },
  rejected: { tone: 'danger', icon: 'xCircle', word: 'Rejected' },
  inconclusive: { tone: 'warning', icon: 'alert', word: 'Inconclusive' },
  text_only: { tone: 'neutral', icon: 'file', word: 'Text only' },
  masked: { tone: 'info', icon: 'lock', word: 'Masked' },
  never: { tone: 'neutral', icon: 'circle', word: 'Never checked' },
  unreachable: { tone: 'danger', icon: 'xCircle', word: 'Unreachable' },
  sha: { tone: 'warning', icon: 'alert', word: 'sha256 not set' },
  checking: { tone: 'info', icon: 'loader', word: 'Checking', spin: true },
  current: { tone: 'info', icon: 'info', word: 'Current' },
  template: { tone: 'neutral', icon: 'clock', word: 'Template' },
};

export function StatusBadge({ status, label, tone, icon }: { status: string; label?: string; tone?: Tone; icon?: IconName }) {
  const s = STATUS[status] ?? { tone: 'neutral' as Tone, icon: 'circle' as IconName, word: status || 'Unknown' };
  return (
    <span className={`badge badge-${tone ?? s.tone}`} data-status={status}>
      <Icon name={icon ?? s.icon} size={12} className={s.spin ? 'spin' : undefined} />
      {label ?? s.word}
    </span>
  );
}

/** Icon-only status, for the collapsed sidebar; the label stays available to assistive tech. */
export function StatusIcon({ status }: { status: string }) {
  const s = STATUS[status] ?? { tone: 'neutral' as Tone, icon: 'circle' as IconName, word: status || 'Unknown' };
  return (
    <span className={`status-icon status-${s.tone}`} data-status={status}>
      <Icon name={s.icon} size={16} />
      <span className="sr-only">{s.word}</span>
    </span>
  );
}

/* ---------- Banner ---------- */

const BANNER_ICON: Record<string, IconName> = { warning: 'alert', danger: 'xCircle', info: 'info', success: 'checkCircle' };

export function Banner({
  tone,
  title,
  children,
  action,
  role,
}: {
  tone: 'warning' | 'danger' | 'info' | 'success';
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  role?: 'alert' | 'status';
}) {
  return (
    <div className={`banner banner-${tone}`} role={role ?? (tone === 'danger' ? 'alert' : 'status')}>
      <Icon name={BANNER_ICON[tone]} size={16} />
      <div className="banner-body">
        <div className="banner-title">{title}</div>
        {children ? <div className="banner-text">{children}</div> : null}
      </div>
      {action}
    </div>
  );
}

/** ST04: danger banner with error id and Retry; existing data stays rendered by the caller. */
export function ErrorBanner({ error, onRetry, what }: { error: ApiError; onRetry?: () => void; what?: string }) {
  const title = error.isNetwork
    ? `Could not reach the Crucible service${what ? ` for ${what}` : ''}`
    : `${what ? `${what}: ` : ''}request failed (HTTP ${error.status})`;
  return (
    <Banner
      tone="danger"
      title={title}
      action={
        onRetry ? (
          <button type="button" className="btn" onClick={onRetry}>
            <Icon name="refresh" /> Retry
          </button>
        ) : undefined
      }
    >
      {error.message} · error id <code>{error.errorId}</code>. Data on disk is unchanged; nothing was lost.
    </Banner>
  );
}

/* ---------- State message (empty, masked …) ---------- */

export function StateMessage({
  icon,
  title,
  children,
  action,
  tone,
  align,
}: {
  icon: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  tone?: 'warning' | 'info';
  align?: 'start';
}) {
  return (
    <div className={`state-msg${align ? ` state-msg-${align}` : ''}`}>
      <span className={`state-icon${tone ? ` state-icon-${tone}` : ''}`}>
        <Icon name={icon} size={20} />
      </span>
      <h2 className="t-h3">{title}</h2>
      {children ? <p className="t-secondary">{children}</p> : null}
      {action}
    </div>
  );
}

/* ---------- Skeleton (ST03) ---------- */

export function Skeleton({ h = 14, w = '100%' }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} aria-hidden="true" />;
}

export function SkeletonCard({ rows = 4, title = true }: { rows?: number; title?: boolean }) {
  return (
    <div className="card" aria-hidden="true">
      {title ? <Skeleton h={18} w="40%" /> : null}
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} h={28} />
      ))}
    </div>
  );
}

/** Wraps content that is loading: aria-busy + a single polite announcement. */
export function Busy({ busy, label, children }: { busy: boolean; label: string; children: ReactNode }) {
  const announce = useAnnounce();
  const said = useRef(false);
  useEffect(() => {
    if (busy && !said.current) {
      said.current = true;
      announce(`Loading ${label}`);
    }
    if (!busy) said.current = false;
  }, [busy, label, announce]);
  return (
    <div aria-busy={busy} aria-live="off" style={{ display: 'contents' }}>
      {children}
    </div>
  );
}

/* ---------- Announcer + toasts ---------- */

interface ToastItem {
  id: number;
  text: string;
  tone: Tone;
}
const UiCtx = createContext<{ announce: (t: string) => void; toast: (t: string, tone?: Tone) => void }>({
  announce: () => undefined,
  toast: () => undefined,
});

export function UiProvider({ children }: { children: ReactNode }) {
  const [msg, setMsg] = useState('');
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const n = useRef(0);
  const announce = useCallback((t: string) => {
    setMsg('');
    setTimeout(() => setMsg(t), 20);
  }, []);
  const toast = useCallback((text: string, tone: Tone = 'success') => {
    const id = ++n.current;
    setToasts((ts) => [...ts, { id, text, tone }]);
    setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== id)), 5000);
  }, []);
  return (
    <UiCtx.Provider value={{ announce, toast }}>
      {children}
      <div className="sr-only" role="status" aria-live="polite" data-testid="announcer">
        {msg}
      </div>
      <div className="toast-region" role="region" aria-label="Notifications">
        {toasts.map((t) => (
          <div key={t.id} className="toast" role="status">
            <Icon name={t.tone === 'danger' ? 'xCircle' : t.tone === 'warning' ? 'alert' : 'checkCircle'} />
            {t.text}
          </div>
        ))}
      </div>
    </UiCtx.Provider>
  );
}

export const useAnnounce = () => useContext(UiCtx).announce;
export const useToast = () => useContext(UiCtx).toast;

/* ---------- Dialog (accessible modal) ---------- */

export function Dialog({
  title,
  children,
  actions,
  onClose,
  wide,
  small,
  role = 'dialog',
  describedBy,
}: {
  title: string;
  children: ReactNode;
  actions: ReactNode;
  onClose?: () => void;
  wide?: boolean;
  /** Compact confirm dialog with a close button, placed under the page summary (S10 states). */
  small?: boolean;
  role?: 'dialog' | 'alertdialog';
  describedBy?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const el = ref.current;
    const focusables = () =>
      el ? Array.from(el.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])')) : [];
    (small ? el : focusables()[0] ?? el)?.focus();
    return () => prev?.focus?.();
  }, [small]);
  const onKey = (e: ReactKeyboardEvent) => {
    if (e.key === 'Escape' && onClose) {
      e.stopPropagation();
      onClose();
    }
    if (e.key === 'Tab' && ref.current) {
      const f = Array.from(ref.current.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])'));
      if (!f.length) return;
      const first = f[0];
      const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  };
  return (
    <div className={`dialog-backdrop${small ? ' dialog-backdrop-small' : ''}`} onKeyDown={onKey}>
      <div
        ref={ref}
        className={`dialog${wide ? ' dialog-wide' : ''}${small ? ' dialog-small' : ''}`}
        role={role}
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={describedBy}
        tabIndex={-1}
      >
        {small ? (
          <div className="dialog-head">
            <h2 className="t-h3" id={titleId}>
              {title}
            </h2>
            {onClose ? (
              <button type="button" className="icon-plain" aria-label="Close" onClick={onClose}>
                <Icon name="x" />
              </button>
            ) : null}
          </div>
        ) : (
          <h2 className="t-h2" id={titleId}>
            {title}
          </h2>
        )}
        {children}
        <div className="dialog-actions">{actions}</div>
      </div>
    </div>
  );
}

/* ---------- Tabs ---------- */

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: { id: T; label: ReactNode }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: ReactKeyboardEvent, i: number) => {
    const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const j = (i + d + tabs.length) % tabs.length;
    onChange(tabs[j].id);
    refs.current[j]?.focus();
  };
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button
          key={t.id}
          ref={(el) => {
            refs.current[i] = el;
          }}
          type="button"
          role="tab"
          id={`tab-${t.id}`}
          aria-selected={t.id === value}
          aria-controls={`panel-${t.id}`}
          tabIndex={t.id === value ? 0 : -1}
          onClick={() => onChange(t.id)}
          onKeyDown={(e) => onKey(e, i)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function TabPanel({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={`panel-${id}`} aria-labelledby={`tab-${id}`} className="grid">
      {children}
    </div>
  );
}

/* ---------- Segmented control ---------- */

export function Segment<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: { id: T; label: string; disabled?: boolean }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="row" role="group" aria-label={label}>
      <span className="t-small t-secondary">{label}</span>
      <div className="segment">
        {options.map((o) => (
          <button key={o.id} type="button" aria-pressed={o.id === value} disabled={o.disabled} onClick={() => onChange(o.id)}>
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/* ---------- Card ---------- */

export function Card({
  title,
  sub,
  actions,
  children,
  className,
  labelledBy,
}: {
  title?: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  className?: string;
  labelledBy?: string;
}) {
  const id = useId();
  return (
    <section className={`card${className ? ` ${className}` : ''}`} aria-labelledby={title ? (labelledBy ?? id) : undefined}>
      {title || actions ? (
        <div className="card-head">
          <div>
            {title ? (
              <h2 className="t-h3" id={labelledBy ?? id}>
                {title}
              </h2>
            ) : null}
            {sub ? <div className="t-small t-secondary">{sub}</div> : null}
          </div>
          {actions ? <div className="row">{actions}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <section className="card stat" aria-label={label}>
      <div className="t-caption">{label}</div>
      <div className="t-kpi">{value}</div>
      {sub ? <div className="t-small t-secondary">{sub}</div> : null}
    </section>
  );
}

/* ---------- Form fields with server-mapped errors ---------- */

export function Field({
  label,
  issues,
  hint,
  children,
  id,
}: {
  label: string;
  issues?: ValidationIssue[];
  hint?: ReactNode;
  children: (props: { id: string; 'aria-invalid': boolean; 'aria-describedby'?: string }) => ReactNode;
  id?: string;
}) {
  const auto = useId();
  const fid = id ?? auto;
  const errId = `${fid}-err`;
  const hintId = `${fid}-hint`;
  const has = Boolean(issues && issues.length);
  const describedBy = [has ? errId : null, hint && !has ? hintId : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="field">
      <label htmlFor={fid}>{label}</label>
      {children({ id: fid, 'aria-invalid': has, 'aria-describedby': describedBy })}
      {hint && !has ? (
        <div className="hint" id={hintId}>
          {hint}
        </div>
      ) : null}
      {has ? (
        <div className="error" id={errId}>
          <Icon name="alertCircle" size={16} />
          <span>{issues!.map((i) => i.message).join('; ')}</span>
        </div>
      ) : null}
    </div>
  );
}

/** Problems table for ST13/ST14: field path → code → message, from the server result. */
export function ProblemsTable({ issues, kind }: { issues: ValidationIssue[]; kind: 'error' | 'warning' }) {
  if (!issues.length) return null;
  return (
    <div className="table-wrap">
      <table className="data">
        <caption className="sr-only">{kind === 'error' ? 'Validation errors' : 'Validation warnings'}</caption>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Code</th>
            <th scope="col">Message</th>
            <th scope="col">Level</th>
          </tr>
        </thead>
        <tbody>
          {issues.map((i, k) => (
            <tr key={`${i.path}-${i.code}-${k}`}>
              <td>
                <code>{fieldPath(i.path)}</code>
              </td>
              <td>
                <code>{i.code}</code>
              </td>
              <td>{i.message}</td>
              <td>
                <StatusBadge status={kind === 'error' ? 'fail' : 'warn'} label={kind === 'error' ? 'Error' : 'Warning'} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------- Misc ---------- */

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const toast = useToast();
  return (
    <button
      type="button"
      className="btn btn-sm"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(
          () => toast('Copied to clipboard'),
          () => toast('Copy failed', 'danger'),
        );
      }}
    >
      <Icon name="copy" size={14} /> {label}
    </button>
  );
}

export function SeriesSwatch({ index }: { index: number }) {
  return <span className="legend-swatch" style={{ background: `var(--color-chart-series-${(index % 8) + 1})` }} aria-hidden="true" />;
}
