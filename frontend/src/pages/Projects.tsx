import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, Project } from '../api';
import { Badge, Card, Empty, ErrorText, Field, useData } from '../components';
import { DeleteProjectButtons } from './DeleteProject';

const STEPS = ['Project', 'Application', 'Review'];

export default function ProjectsPage() {
  const { data: projects, reload } = useData<Project[]>('/api/projects');
  const [creating, setCreating] = useState(false);
  const [showRemoved, setShowRemoved] = useState(false);
  const [msg, setMsg] = useState('');
  const { data: all, reload: reloadAll } = useData<Project[]>(showRemoved ? '/api/projects?include_archived=true' : null, [showRemoved]);
  const removed = (all || []).filter((p) => p.settings?.archived);
  const done = (name: string) => (how: string) => {
    setMsg(how === 'deleted' ? `${name} was deleted permanently.` : how === 'archived' ? `${name} was removed from the dashboard.` : `${name} is back on the dashboard.`);
    reload();
    reloadAll();
  };
  return (
    <>
      <div className="card-head">
        <h1>Projects</h1>
        <button className="primary" onClick={() => setCreating(true)}>
          New project
        </button>
      </div>
      {msg && <div className="notice">{msg}</div>}
      {creating && <NewProject onCancel={() => setCreating(false)} onCreated={reload} />}
      {projects && projects.length === 0 && !creating && <Empty>No projects yet. Create one to start.</Empty>}
      <div className="grid3">
        {projects?.map((p) => (
          <Card key={p.id}>
            <h3>
              <Link to={`/projects/${p.id}`}>{p.name}</Link>
            </h3>
            <div className="muted small">{[p.client, p.product].filter(Boolean).join(' / ') || 'No client set'}</div>
            <div className="row" style={{ marginTop: 8 }}>
              <Badge value={p.app_type} />
              <Badge value={p.domain} />
            </div>
            {p.app_url && <div className="small muted" style={{ marginTop: 6 }}>{p.app_url}</div>}
            <div className="row" style={{ marginTop: 10 }}>
              <DeleteProjectButtons small project={p} onDone={done(p.name)} />
            </div>
          </Card>
        ))}
      </div>
      <div style={{ marginTop: 16 }}>
        <button className="link" onClick={() => setShowRemoved(!showRemoved)}>
          {showRemoved ? 'Hide removed projects' : 'Show removed projects'}
        </button>
        {showRemoved && (
          <Card title={`Removed projects (${removed.length})`}>
            {removed.length === 0 && <p className="muted small">None.</p>}
            {removed.map((p) => (
              <div key={p.id} className="row" style={{ marginBottom: 6 }}>
                <strong>{p.name}</strong>
                <span className="spacer" />
                <DeleteProjectButtons small project={p} onDone={done(p.name)} />
              </div>
            ))}
          </Card>
        )}
      </div>
    </>
  );
}

function NewProject({ onCancel, onCreated }: { onCancel: () => void; onCreated: () => void }) {
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [f, setF] = useState({ name: '', description: '', client: '', product: '', domain: 'insurance', app_type: 'web', app_url: '' });
  const [err, setErr] = useState('');
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  const validate = (s: number): string => {
    if (s === 0 && !f.name.trim()) return 'Enter a project name.';
    if (s === 0 && f.name.length > 200) return 'Keep the name under 200 characters.';
    if (s === 1 && f.app_type !== 'api' && !f.app_url.trim()) return 'Enter the URL of the test environment for web testing.';
    if (s === 1 && f.app_url && !/^https?:\/\/[^\s]+$/i.test(f.app_url.trim())) return 'The URL must start with http:// or https://';
    if (s === 1 && /:\/\/(www\.|prod\.|production\.)/i.test(f.app_url)) return 'This looks like a production address. SpecPilot only explores test, QA or staging environments.';
    return '';
  };
  const next = () => {
    const e = validate(step);
    setErr(e);
    if (!e) setStep(step + 1);
  };
  const create = async () => {
    try {
      const p = await api.post<Project>('/api/projects', { ...f, name: f.name.trim(), app_url: f.app_url.trim() });
      onCreated();
      nav(`/projects/${p.id}/inputs`);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  return (
    <Card title={`New project: step ${step + 1} of ${STEPS.length}, ${STEPS[step]}`} actions={<button className="link" onClick={onCancel}>Cancel</button>}>
      {step === 0 && (
        <div className="grid2">
          <div>
            <Field label="Project name">
              <input value={f.name} onChange={set('name')} placeholder="ABC Motor quote" />
            </Field>
            <Field label="Description">
              <textarea value={f.description} onChange={set('description')} />
            </Field>
          </div>
          <div>
            <Field label="Domain" hint="Insurance turns on pricing and rating test rules.">
              <select value={f.domain} onChange={set('domain')}>
                <option value="insurance">Insurance</option>
                <option value="generic">General</option>
              </select>
            </Field>
            <Field label="Client" hint="Used to scope multi-client code bases.">
              <input value={f.client} onChange={set('client')} placeholder="ABC Insurance" />
            </Field>
            <Field label="Product">
              <input value={f.product} onChange={set('product')} placeholder="Motor" />
            </Field>
          </div>
        </div>
      )}
      {step === 1 && (
        <div className="grid2">
          <div>
            <Field label="What will you test">
              <select value={f.app_type} onChange={set('app_type')}>
                <option value="web">Web UI</option>
                <option value="api">API only</option>
                <option value="both">Web UI and API</option>
              </select>
            </Field>
            {f.app_type !== 'api' && (
              <Field label="Application URL (test environment)" hint="Never a production address.">
                <input value={f.app_url} onChange={set('app_url')} placeholder="https://qa.example.com/" />
              </Field>
            )}
          </div>
          <div className="notice">
            {f.app_type === 'api'
              ? 'API testing needs a Postman collection. You add it on the Inputs tab.'
              : 'After creating the project, add this environment to the allowlist on the Inputs tab and add a test account.'}
          </div>
        </div>
      )}
      {step === 2 && (
        <dl className="kv">
          <dt>Name</dt>
          <dd>{f.name}</dd>
          <dt>Domain</dt>
          <dd>{f.domain}</dd>
          <dt>Client and product</dt>
          <dd>{[f.client, f.product].filter(Boolean).join(' / ') || 'Not set'}</dd>
          <dt>Testing</dt>
          <dd>{f.app_type === 'both' ? 'Web UI and API' : f.app_type === 'api' ? 'API only' : 'Web UI'}</dd>
          {f.app_type !== 'api' && (
            <>
              <dt>URL</dt>
              <dd>{f.app_url}</dd>
            </>
          )}
        </dl>
      )}
      <ErrorText text={err} />
      <div className="row" style={{ marginTop: 12 }}>
        {step > 0 && <button onClick={() => setStep(step - 1)}>Back</button>}
        {step < STEPS.length - 1 ? (
          <button className="primary" onClick={next}>
            Next
          </button>
        ) : (
          <button className="primary" onClick={create}>
            Create project
          </button>
        )}
      </div>
    </Card>
  );
}
