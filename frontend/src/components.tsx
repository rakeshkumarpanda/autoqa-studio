import { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { api, Job } from './api';

/** Loads data from a URL and lets the caller reload it. */
export function useData<T = any>(url: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const reload = useCallback(async () => {
    if (!url) return;
    setLoading(true);
    try {
      setData(await api.get<T>(url));
      setError('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, ...deps]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

/** Polls a background job until it ends. */
export function useJob(onDone?: (job: Job) => void, resume?: { projectId: number; kind: string | RegExp }) {
  const [job, setJob] = useState<Job | null>(null);
  const timer = useRef<number>();
  const doneRef = useRef(onDone);
  doneRef.current = onDone;
  const track = useCallback((id: number) => {
    window.clearInterval(timer.current);
    const poll = async () => {
      try {
        const j = await api.get<Job>(`/api/jobs/${id}`);
        setJob(j);
        if (j.status === 'done' || j.status === 'failed' || j.status === 'cancelled') {
          window.clearInterval(timer.current);
          doneRef.current?.(j);
        }
      } catch {
        /* keep polling */
      }
    };
    poll();
    timer.current = window.setInterval(poll, 1200);
  }, []);
  // Coming back to a screen: pick up a job of this kind that is still running, so its progress shows again.
  const resumeKey = resume ? `${resume.projectId}:${String(resume.kind)}` : '';
  useEffect(() => {
    if (!resume) return;
    let cancelled = false;
    api
      .get<Job[]>(`/api/projects/${resume.projectId}/jobs`)
      .then((jobs) => {
        const k = resume.kind;
        const running = jobs.find((j) => ['queued', 'running', 'waiting'].includes(j.status) && (typeof k === 'string' ? j.kind === k : k.test(j.kind)));
        if (running && !cancelled) track(running.id);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumeKey, track]);
  useEffect(() => () => window.clearInterval(timer.current), []);
  return { job, track, clear: () => setJob(null) };
}

/**
 * A button that starts a background job and shows its progress.
 * When the AI layer asks for cost confirmation, the user can confirm and start again.
 */
export function JobButton(props: {
  label: string;
  start: (confirmed: boolean) => Promise<{ job_id: number }>;
  onDone?: (job: Job) => void;
  disabled?: boolean;
  title?: string;
  primary?: boolean;
  /** Show the progress of a job of this kind that is already running when the screen opens. */
  resume?: { projectId: number; kind: string | RegExp };
}) {
  const { job, track } = useJob(props.onDone, props.resume);
  const [err, setErr] = useState('');
  const busy = !!job && !['done', 'failed', 'cancelled'].includes(job.status);
  const go = async (confirmed: boolean) => {
    setErr('');
    try {
      const r = await props.start(confirmed);
      track(r.job_id);
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const needsConfirm = job?.status === 'failed' && /Confirmation needed/i.test(job.message);
  return (
    <div className="jobbox">
      <button className={props.primary === false ? '' : 'primary'} disabled={busy || props.disabled} title={props.title} onClick={() => go(false)}>
        {busy ? 'Working...' : props.label}
      </button>
      {job && <JobStatus job={job} />}
      {needsConfirm && (
        <button className="warn" onClick={() => go(true)}>
          Confirm the cost and start again
        </button>
      )}
      {err && <div className="error">{err}</div>}
    </div>
  );
}

export function JobStatus({ job }: { job: Job }) {
  const [stopping, setStopping] = useState(false);
  const [err, setErr] = useState('');
  const active = job.status === 'running' || job.status === 'queued' || job.status === 'waiting';
  const cls = job.status === 'failed' ? 'error' : job.status === 'done' ? 'ok' : job.status === 'waiting' ? 'warn-text' : 'muted';
  const cancel = async () => {
    if (!window.confirm('Cancel this task? AutoQA Studio stops it and undoes everything it changed, so the project goes back to where it was before you started.')) return;
    setErr('');
    setStopping(true);
    try {
      await api.post(`/api/jobs/${job.id}/cancel`);
    } catch (e) {
      setErr((e as Error).message);
      setStopping(false);
    }
  };
  return (
    <div className={`jobstatus ${cls}`}>
      {(job.status === 'running' || job.status === 'queued') && (
        <div className="bar">
          <div style={{ width: `${Math.max(3, job.progress)}%` }} />
        </div>
      )}
      {active && (
        <button className="small danger" onClick={cancel} disabled={stopping} title="Stop the task and undo its changes">
          {stopping ? 'Cancelling...' : 'Cancel'}
        </button>
      )}
      {err && <span className="error">{err}</span>}
      <span>
        {job.status === 'waiting' ? 'Waiting for your input. ' : ''}
        {job.status === 'done' && !/^finished\.?$/i.test(job.message) ? 'Finished. ' : ''}
        {job.message}
      </span>
    </div>
  );
}

export function Badge({ value }: { value: string | boolean }) {
  const v = String(value);
  const tone =
    /^(passed|approved|approve|done|confirmed|ok|true|indexed|resolved|in_pr|fixed)$/i.test(v) ? 'green'
      : /^(failed|rejected|reject|error|critical|high|product_defect|reopened|false)$/i.test(v) ? 'red'
        : /^(flaky|modify|suspected|medium|waiting|quarantined|draft|blocked|pending|not_verified|needs_human|interrupted|edited|new_version_waiting|new_wording_waiting)$/i.test(v) ? 'amber'
          : 'grey';
  return <span className={`badge ${tone}`}>{v.replace(/_/g, ' ')}</span>;
}

export function Gate({ name, passed, children }: { name: string; passed: boolean; children: ReactNode }) {
  return (
    <div className={`gate ${passed ? 'passed' : ''}`}>
      <div className="gate-head">
        <strong>{name}</strong> <Badge value={passed ? 'passed' : 'pending'} />
      </div>
      <div className="muted small">{children}</div>
    </div>
  );
}

export function Card({ title, children, actions }: { title?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="card">
      {(title || actions) && (
        <div className="card-head">
          {title && <h3>{title}</h3>}
          <div className="row">{actions}</div>
        </div>
      )}
      {children}
    </section>
  );
}

export function ErrorText({ text }: { text: string }) {
  return text ? <div className="error">{text}</div> : null;
}

export function Field(props: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      {props.children}
      {props.hint && <small className="muted">{props.hint}</small>}
    </label>
  );
}

export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose?: () => void }) {
  return (
    <div className="modal-back" role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal">
        <div className="card-head">
          <h3>{title}</h3>
          {onClose && (
            <button className="link" onClick={onClose} aria-label="Close">
              Close
            </button>
          )}
        </div>
        {children}
      </div>
    </div>
  );
}

/** Uploads one or more files with a role to a URL. */
export function UploadButton(props: { url: string; label: string; accept?: string; extra?: Record<string, string>; multiple?: boolean; onDone: (res: any) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const send = async (files: FileList | null) => {
    if (!files || !files.length) return;
    setBusy(true);
    setErr('');
    const form = new FormData();
    const field = props.multiple ? 'files' : 'file';
    Array.from(files).forEach((f) => form.append(field, f));
    Object.entries(props.extra || {}).forEach(([k, v]) => form.append(k, v));
    try {
      props.onDone(await api.upload(props.url, form));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
      if (ref.current) ref.current.value = '';
    }
  };
  return (
    <span className="upload">
      <input ref={ref} type="file" hidden accept={props.accept} multiple={props.multiple} onChange={(e) => send(e.target.files)} />
      <button disabled={busy} onClick={() => ref.current?.click()}>
        {busy ? 'Uploading...' : props.label}
      </button>
      {err && <span className="error"> {err}</span>}
    </span>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}
