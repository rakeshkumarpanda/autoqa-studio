import { useEffect, useState } from 'react';
import { api, P } from '../../api';
import { Badge, Card, ErrorText, JobStatus, useData, useJob } from '../../components';
import { EMPTY_SETUP, Setup, SetupForm, setupBody, setupProblem } from '../AutomationSetup';
import type { TabProps } from '../Project';

const split = (path: string) => {
  const at = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'));
  return { parent: path.slice(0, at) || '/', name: path.slice(at + 1) };
};

const fromState = (a: any): Setup => ({
  ...EMPTY_SETUP,
  mode: a?.mode || '',
  url: a?.mode === 'folder' ? '' : a?.url || '',
  path: a?.mode === 'folder' ? a.path : '',
  ...(a?.mode === 'new' ? split(a.path) : {}),
  base_branch: a?.base_branch || '',
  branch: a?.branch || '',
  account_id: a?.account_id ? String(a.account_id) : '',
});

const MODE_TEXT: Record<string, string> = { repo: 'Repository', folder: 'Folder on this computer', new: 'New framework' };

/** Choose or change the automation repository of a project. */
export default function AutomationRepo({ project, reload, onChange }: TabProps & { onChange?: () => void }) {
  const url = `${P(project.id)}/automation`;
  const { data: a, reload: reloadState } = useData<any>(url);
  const [form, setForm] = useState<Setup | null>(null);
  const [err, setErr] = useState('');
  const refresh = () => {
    reloadState();
    reload();
    onChange?.();
  };
  const { job, track } = useJob((j) => {
    if (j.status === 'done') setForm(null);
    refresh();
  }, { projectId: project.id, kind: 'automation_setup' });
  useEffect(() => {
    if (a && !a.mode && !form) setForm(EMPTY_SETUP);
  }, [a, form]);
  const save = async () => {
    const problem = form ? (form.mode ? setupProblem(form) : 'Choose one of the options.') : '';
    setErr(problem);
    if (problem || !form) return;
    try {
      const r = await api.post(url, setupBody(form));
      if (r.needs_git) setErr(`${r.message} Tick the box above to allow it.`);
      else track(r.job_id);
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  if (!a) return null;
  const busy = !!job && ['queued', 'running', 'waiting'].includes(job.status);
  return (
    <Card title="Automation framework" actions={a.mode && !form ? <button onClick={() => setForm(fromState(a))}>Change</button> : undefined}>
      {form ? (
        <>
          <p className="muted small">Scripts are written here. AutoQA Studio reads the whole framework and its coding rules first, reuses what is there and never pushes by itself.</p>
          <SetupForm value={form} onChange={setForm} project={project.name} />
          <div className="row" style={{ marginTop: 12 }}>
            <button className="primary" onClick={save} disabled={busy || !form.mode}>
              {busy ? 'Working...' : form.mode === 'new' ? 'Save' : 'Save and read the framework'}
            </button>
            {a.mode && (
              <button onClick={() => setForm(null)} disabled={busy}>
                Cancel
              </button>
            )}
          </div>
        </>
      ) : (
        <dl className="kv">
          <dt>{MODE_TEXT[a.mode]}</dt>
          <dd>{a.mode === 'repo' ? a.url : a.path}</dd>
          <dt>Branch</dt>
          <dd>
            {a.branch || 'No name yet'} {a.branch_ready ? <Badge value="created" /> : <span className="muted small">It is created when automation starts.</span>}
          </dd>
          <dt>Remote</dt>
          <dd>{a.remote || a.url || 'None yet. You can add the link before the push.'}</dd>
        </dl>
      )}
      <ErrorText text={err} />
      {job && <JobStatus job={job} />}
    </Card>
  );
}
