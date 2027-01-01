// Small typed client for the AutoQA Studio API. Every call goes to the same origin (/api).

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      if (typeof body.detail === 'string') msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { loc?: string[]; msg: string }) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ');
    } catch {
      /* not JSON */
    }
    throw new ApiError(msg, res.status);
  }
  const type = res.headers.get('content-type') || '';
  return (type.includes('application/json') ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T = any>(url: string) => fetch(url).then((r) => handle<T>(r)),
  post: <T = any>(url: string, body?: unknown) =>
    fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) }).then((r) => handle<T>(r)),
  put: <T = any>(url: string, body: unknown) =>
    fetch(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => handle<T>(r)),
  patch: <T = any>(url: string, body: unknown) =>
    fetch(url, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => handle<T>(r)),
  del: <T = any>(url: string) => fetch(url, { method: 'DELETE' }).then((r) => handle<T>(r)),
  upload: <T = any>(url: string, form: FormData) => fetch(url, { method: 'POST', body: form }).then((r) => handle<T>(r)),
};

export interface Job {
  id: number;
  kind: string;
  status: 'queued' | 'running' | 'waiting' | 'done' | 'failed' | 'cancelled';
  progress: number;
  message: string;
  result: Record<string, any>;
}

export interface ScanState {
  status: 'not_needed' | 'waiting' | 'running' | 'failed' | 'review' | 'done';
  open_issues: number;
  message: string;
}

export interface GateState {
  scan: ScanState;
  automation: { mode: string | null; branch: string | null; phase: string | null; stable: boolean | null; run_id: number | null };
  inputs: { documents: number; dev_repo: boolean; dev_repo_status: string; qa_repo: boolean; qa_repo_status: string; postman: number; environments: number; ok: boolean; errors: string[] };
  G1: { total: number; approved: number; pending: number; derived_pending: number; passed: boolean };
  G2: { total: number; decided: number; approved: number; passed: boolean };
  G3: { profile: boolean; source: string; passed: boolean };
  G4: { scripts: number; in_pr: number; passed: boolean };
  G5: { suspected_defects: number; open_failures: number; last_run: number | null; passed: boolean };
  jobs: Job[];
}

export interface Project {
  id: number;
  name: string;
  description: string;
  client: string;
  product: string;
  domain: string;
  app_type: 'web' | 'api' | 'both';
  app_url: string;
  stage: string;
  template_mapping: Record<string, any>;
  settings: Record<string, any>;
  state?: GateState;
  overview?: ProjectOverview;
}

export interface ProjectOverview {
  screens: number;
  requirements: number;
  test_cases: number;
  approved_cases: number;
  last_run: { status: string; total: number; passed: number; failed: number; skipped: number; at: string } | null;
}

export const P = (id: number | string) => `/api/projects/${id}`;
