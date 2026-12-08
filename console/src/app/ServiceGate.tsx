import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { call, client, type Schemas } from '../api/client';
import { Icon } from '../components/Icon';
import { CopyButton } from '../components/ui';

export const SERVICE_RETRY_MS = 10_000;
const HEALTH_POLL_MS = 15_000;

/**
 * ST06: if `/api/health` fails, replace the whole app with the service-offline page and
 * retry automatically every 10 s. Distinct from a serving-host being offline (ST05).
 */
export function ServiceGate({ children }: { children: (health: Schemas['HealthResponse']) => ReactNode }) {
  const [health, setHealth] = useState<Schemas['HealthResponse'] | null>(null);
  const [offline, setOffline] = useState(false);
  const [checking, setChecking] = useState(true);
  const [countdown, setCountdown] = useState(SERVICE_RETRY_MS / 1000);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const check = useCallback(async () => {
    setChecking(true);
    try {
      const h = await call(client.GET('/api/health'));
      setHealth(h);
      setOffline(false);
    } catch {
      setOffline(true);
    } finally {
      setChecking(false);
      setCountdown(SERVICE_RETRY_MS / 1000);
    }
  }, []);

  useEffect(() => {
    void check();
  }, [check]);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void check(), offline ? SERVICE_RETRY_MS : HEALTH_POLL_MS);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [offline, health, check]);

  useEffect(() => {
    if (!offline) return;
    const t = setInterval(() => setCountdown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(t);
  }, [offline]);

  if (offline) {
    return (
      <div className="offline-page">
        <main className="card" aria-labelledby="offline-title">
          <span className="state-msg" style={{ padding: 0 }}>
            <span className="state-icon">
              <Icon name="wifiOff" size={22} />
            </span>
          </span>
          <h1 className="t-h1" id="offline-title">
            Crucible service is not running
          </h1>
          <p className="t-secondary" style={{ margin: 0 }}>
            The Console could not reach <code>GET /api/health</code>. Start the service from the repository root, then this page reconnects by itself.
          </p>
          <div className="row" style={{ justifyContent: 'center' }}>
            <code className="tag">crucible ui</code>
            <CopyButton text="crucible ui" label="Copy command" />
          </div>
          <p className="t-small t-secondary" role="status" aria-live="polite" style={{ margin: 0 }}>
            {checking ? 'Checking…' : `Retrying automatically every 10 s (next in ${countdown} s).`}
          </p>
          <button type="button" className="btn btn-primary" onClick={() => void check()} disabled={checking}>
            <Icon name="refresh" /> Retry now
          </button>
        </main>
      </div>
    );
  }
  if (!health) {
    return (
      <div className="offline-page" aria-busy="true">
        <span className="sr-only" role="status">
          Connecting to the Crucible service
        </span>
      </div>
    );
  }
  return <>{children(health)}</>;
}
