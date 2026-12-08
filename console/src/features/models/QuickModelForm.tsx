import { useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, call, client, isValidationResult, type ValidationIssue, type ValidationResult } from '../../api/client';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Card, ErrorBanner, Field, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { issuesByField } from '../../lib/validation';

const SOURCE = 'POST /api/models?dry_run=true';

/**
 * Quick add (ST13): the few fields a served model needs, on one card. Save validates with
 * POST /api/models?dry_run=true first and writes models/<id>.yaml only when that passes.
 */
export function QuickModelForm() {
  usePageMeta([{ label: 'Models', to: '/models' }, { label: 'New model' }]);
  const shell = useShellData();
  const nav = useNavigate();
  const toast = useToast();
  const hosts = shell.hosts;
  const [f, setF] = useState({ id: '', host: '', ctx_len: '', sha256: '', api_key_env: 'CRUCIBLE_ENDPOINT_KEY', thinking: 'supported' });
  const [server, setServer] = useState<{ result: ValidationResult; forJson: string } | null>(null);
  const [pending, setPending] = useState(false);
  const [reqErr, setReqErr] = useState<ApiError | null>(null);
  const bannerRef = useRef<HTMLDivElement>(null);
  const host = f.host || hosts[0]?.name || '';
  const hostView = hosts.find((h) => h.name === host);

  const payload = useMemo(
    () => ({
      id: f.id,
      display_name: f.id,
      tags: {},
      artifact: { format: 'gguf', sha256: f.sha256 || null },
      serving: { backend: hostView?.backend ?? null, host: host || null, ctx_len: /^\d+$/.test(f.ctx_len) ? Number(f.ctx_len) : f.ctx_len || null, api_key_env: f.api_key_env || null },
      reasoning: { supports_thinking: f.thinking === 'supported' },
    }),
    [f, host, hostView?.backend],
  );
  const json = JSON.stringify(payload);
  const current = server && server.forJson === json ? server.result : null;
  const errors = current && !current.valid ? (current.errors ?? []) : [];
  const byField = issuesByField(errors);
  const at = (...paths: string[]): ValidationIssue[] => paths.flatMap((p) => byField[p] ?? []);
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));

  const save = async () => {
    setPending(true);
    setReqErr(null);
    const body = payload as unknown as Record<string, never>;
    try {
      const r = await call(client.POST('/api/models', { params: { query: { dry_run: true } }, body }));
      const result = isValidationResult(r) ? r : { valid: true, errors: [], warnings: [] };
      setServer({ result, forJson: json });
      if (!result.valid) {
        setTimeout(() => bannerRef.current?.focus(), 0);
        return;
      }
      const res = await call(client.POST('/api/models', { params: { query: { dry_run: false } }, body }));
      const mid = 'model' in res ? res.model.id : f.id;
      shell.refresh();
      toast(`Saved models/${mid}.yaml`);
      nav(`/models/${encodeURIComponent(mid)}`);
    } catch (e) {
      const err = e as ApiError;
      if (err.validation) {
        setServer({ result: err.validation, forJson: json });
        setTimeout(() => bannerRef.current?.focus(), 0);
      } else setReqErr(err);
    } finally {
      setPending(false);
    }
  };

  return (
    <>
      <h1 className="sr-only">New model</h1>
      {errors.length ? (
        <div ref={bannerRef} tabIndex={-1} className="focus-target">
          <Banner tone="danger" title={`${errors.length} field${errors.length === 1 ? '' : 's'} need${errors.length === 1 ? 's' : ''} attention`} role="alert">
            {SOURCE} (proposed) returned {errors.length} error{errors.length === 1 ? '' : 's'}. Nothing was written to models/.
          </Banner>
        </div>
      ) : null}
      {reqErr ? <ErrorBanner error={reqErr} what="Save" /> : null}
      <form
        className="grid quick-model"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
        noValidate
      >
        <Card title="Model" sub="Writes models/<id>.yaml">
          <div className="form-grid quick-grid">
            <Field label="ID" id="qm-id" issues={at('id')}>
              {(p) => <input {...p} className="input mono" value={f.id} onChange={(e) => set('id', e.target.value)} autoComplete="off" spellCheck={false} />}
            </Field>
            <Field label="Backend host" id="qm-host" issues={at('serving.host', 'serving.backend')}>
              {(p) => (
                <select {...p} className="select mono" value={host} onChange={(e) => set('host', e.target.value)}>
                  {hosts.length ? null : <option value="">No hosts configured</option>}
                  {hosts.map((h) => (
                    <option key={h.name} value={h.name}>
                      {h.name} ({h.backend})
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Context length" id="qm-ctx" issues={at('serving.ctx_len')}>
              {(p) => <input {...p} className="input mono" inputMode="numeric" value={f.ctx_len} onChange={(e) => set('ctx_len', e.target.value)} />}
            </Field>
            <Field label="sha256" id="qm-sha" issues={at('artifact.sha256')}>
              {(p) => <input {...p} className="input mono" value={f.sha256} onChange={(e) => set('sha256', e.target.value)} spellCheck={false} />}
            </Field>
            <Field label="API key env var" id="qm-key" hint="Name only. The value stays in your environment." issues={at('serving.api_key_env')}>
              {(p) => <input {...p} className="input mono" value={f.api_key_env} onChange={(e) => set('api_key_env', e.target.value)} spellCheck={false} />}
            </Field>
            <Field label="Thinking" id="qm-think" issues={at('reasoning.supports_thinking')}>
              {(p) => (
                <select {...p} className="select mono" value={f.thinking} onChange={(e) => set('thinking', e.target.value)}>
                  <option value="supported">supported (on / off)</option>
                  <option value="unsupported">not supported (off only)</option>
                </select>
              )}
            </Field>
          </div>
        </Card>
        <div className="row quick-actions">
          <button type="submit" className="btn btn-primary" disabled={pending || errors.length > 0}>
            <Icon name="check" /> {pending ? 'Checking…' : 'Save model'}
          </button>
          <Link className="btn btn-link" to="/models">
            Cancel
          </Link>
        </div>
      </form>
    </>
  );
}
