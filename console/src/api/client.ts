/**
 * Thin wrapper over the client generated from the frozen `crucible/api/openapi.json`.
 * Endpoint paths, parameters and response types all come from `schema.gen.ts`
 * (regenerate with `npm run gen:api`; CI fails on drift). No hand-written endpoint types.
 */
import createClient from 'openapi-fetch';
import type { components, paths } from './schema.gen';

export type Schemas = components['schemas'];
export type ValidationIssue = Schemas['ValidationIssue'];
export type ValidationResult = Schemas['ValidationResult'];

/** Error raised for any non-2xx response or transport failure. Keeps the server body. */
export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;
  readonly errorId: string;
  constructor(status: number, body: unknown, message?: string) {
    super(message ?? describeBody(status, body));
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
    this.errorId = makeErrorId(status);
  }
  /** Network failure (no HTTP response at all). */
  get isNetwork(): boolean {
    return this.status === 0;
  }
  /** Validation payload in the shared G02 shape, when the server sent one. */
  get validation(): ValidationResult | null {
    return isValidationResult(this.body) ? this.body : null;
  }
}

let errorCounter = 0;
function makeErrorId(status: number): string {
  errorCounter += 1;
  const t = Date.now().toString(36).slice(-5);
  return `ERR-${status || 'NET'}-${t}${errorCounter}`;
}

export function isValidationResult(body: unknown): body is ValidationResult {
  return (
    typeof body === 'object' &&
    body !== null &&
    'valid' in body &&
    typeof (body as { valid: unknown }).valid === 'boolean'
  );
}

/** Message for an error body: `{detail: string}`, FastAPI 422 list, or validation result. */
export function describeBody(status: number, body: unknown): string {
  if (status === 0) return 'Network error: the Crucible service did not respond.';
  if (typeof body === 'object' && body !== null) {
    const b = body as Record<string, unknown>;
    if (typeof b.detail === 'string') return b.detail;
    if (Array.isArray(b.detail)) {
      return b.detail
        .map((d) => (typeof d === 'object' && d && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d)))
        .join('; ');
    }
    if (isValidationResult(body)) {
      const first = body.errors?.[0];
      return first ? `${first.code}: ${first.message}` : 'Validation failed';
    }
    if (b.masked === true) return 'Output is masked (private seed set).';
  }
  if (typeof body === 'string' && body) return body;
  return `HTTP ${status}`;
}

const baseUrl = typeof window !== 'undefined' ? window.location.origin : 'http://127.0.0.1';

export const client = createClient<paths>({ baseUrl });

type FetchResult<T> = { data?: T; error?: unknown; response: Response };

/**
 * Await a generated-client call, returning data or throwing ApiError.
 * Usage: `await call(client.GET('/api/models'))`.
 */
export async function call<T>(p: Promise<FetchResult<T>>): Promise<T> {
  let res: FetchResult<T>;
  try {
    res = await p;
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError(0, null);
  }
  if (!res.response.ok) {
    throw new ApiError(res.response.status, res.error ?? null);
  }
  return res.data as T;
}

/**
 * Build a same-origin URL for binary/download endpoints declared in the OpenAPI
 * (charts, charts.zip, report file). The path template is typed against `paths`.
 */
export function apiUrl<P extends keyof paths>(
  path: P,
  params: Record<string, string>,
  query?: Record<string, string | number | undefined>,
): string {
  let p = String(path);
  for (const [k, v] of Object.entries(params)) {
    p = p.replace(`{${k}}`, k === 'file' ? v.split('/').map(encodeURIComponent).join('/') : encodeURIComponent(v));
  }
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== '') q.set(k, String(v));
  const qs = q.toString();
  return qs ? `${p}?${qs}` : p;
}
