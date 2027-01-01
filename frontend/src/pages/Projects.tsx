import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, Project, ProjectOverview } from '../api';
import { Badge, Card, Empty, ErrorText, Field, useData } from '../components';
import { EMPTY_SETUP, Setup, SetupForm, setupBody, setupProblem } from './AutomationSetup';
import { DeleteProjectButtons } from './DeleteProject';

const STEPS = ['Project', 'Application', 'Automation framework', 'Review'];

function nextStep(o?: ProjectOverview): { text: string; to: string } {
  if (!o || (o.screens === 0 && o.requirements === 0)) return { text: 'Generate test cases', to: 'inputs' };
  if (o.test_cases === 0) return { text: 'Generate test cases', to: 'inputs' };
  if (o.approved_cases === 0) return { text: 'Review and approve test cases', to: 'test-cases' };
  if (!o.last_run) return { text: 'Start automation', to: 'automation' };
  return { text: 'See the latest run', to: 'runs' };
}

function ProjectCard({ p, onDone }: { p: Project; onDone: (how: string) => void }) {
  const o = p.overview;
  const run = o?.last_run;
  const pct = run && run.total ? Math.round((100 * run.passed) / run.total) : 0;
  const next = nextStep(o);
  return (
    <div className="card project-card">
      <div className="project-card-head">
        <div style={{ minWidth: 0 }}>
          <h3>
            <Link to={`/projects/${p.id}`}>{p.name}</Link>
          </h3>
          <div className="muted small">{[p.client, p.product].filter(Boolean).join(' / ') || 'No client set'}</div>
        </div>
        <div className="row">
          <Badge value={p.app_type} />
          <Badge value={p.domain} />
        </div>
      </div>
      {p.app_url && (
        <a className="small project-url" href={p.app_url} target="_blank" rel="noreferrer" title={p.app_url}>
          {p.app_url}
        </a>
      )}
      <div className="stat-row">
        <div className="stat"><div className="stat-num">{o?.screens ?? 0}</div><div className="stat-label">Screens</div></div>
        <div className="stat"><div className="stat-num">{o?.requirements ?? 0}</div><div className="stat-label">Requirements</div></div>
        <div className="stat"><div className="stat-num">{o?.test_cases ?? 0}</div><div className="stat-label">Cases</div></div>
        <div className="stat">
          <div className="stat-num">{run ? `${pct}%` : '0%'}</div>
          <div className="stat-label">{run ? 'Pass rate' : 'Not run yet'}</div>
        </div>
      </div>
      {run && run.total > 0 && (
        <div className="pass-bar" title={`${run.passed} passed, ${run.failed} failed, ${run.skipped} skipped`}>
          <span className="pass" style={{ width: `${(100 * run.passed) / run.total}%` }} />
          <span className="fail" style={{ width: `${(100 * run.failed) / run.total}%` }} />
          <span className="skip" style={{ width: `${(100 * run.skipped) / run.total}%` }} />
        </div>
      )}
      {run && run.total > 0 && (
        <div className="small muted">{run.passed} passed, {run.failed} failed, {run.skipped} skipped</div>
      )}
      <div className="project-card-foot">
        <Link className="button primary" to={`/projects/${p.id}/${next.to}`}>
          {next.text}
        </Link>
        <span className="spacer" />
        <MoreMenu>
          <DeleteProjectButtons small project={p} onDone={onDone} />
        </MoreMenu>
      </div>
    </div>
  );
}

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
      <div className="project-grid">
        {projects?.map((p) => (
          <ProjectCard key={p.id} p={p} onDone={done(p.name)} />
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
  const [auto, setAuto] = useState<Setup>(EMPTY_SETUP);
  const [made, setMade] = useState<Project | null>(null);
  const [err, setErr] = useState('');
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  const validate = (s: number): string => {
    if (s === 0 && !f.name.trim()) return 'Enter a project name.';
    if (s === 0 && f.name.length > 200) return 'Keep the name under 200 characters.';
    if (s === 1 && f.app_type !== 'api' && !f.app_url.trim()) return 'Enter the URL of the test environment for web testing.';
    if (s === 1 && f.app_url && !/^https?:\/\/[^\s]+$/i.test(f.app_url.trim())) return 'The URL must start with http:// or https://';
    if (s === 1 && /:\/\/(www\.|prod\.|production\.)/i.test(f.app_url)) return 'This looks like a production address. AutoQA Studio only explores test, QA or staging environments.';
    if (s === 2) return setupProblem(auto);
    return '';
  };
  const next = () => {
    const e = validate(step);
    setErr(e);
    if (!e) setStep(step + 1);
  };
  const create = async () => {
    try {
      // When only the automation framework is refused, the project exists already and is not created twice.
      const p = made || (await api.post<Project>('/api/projects', { ...f, name: f.name.trim(), app_url: f.app_url.trim() }));
      setMade(p);
      onCreated();
      if (auto.mode) {
        const r = await api.post(`/api/projects/${p.id}/automation`, setupBody(auto));
        if (r.needs_git) {
          setErr(`${r.message} Tick the box to allow it.`);
          return setStep(2);
        }
      }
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
        <>
          <p className="muted small">Do you already have an automation framework? Give its repository link or its folder, and AutoQA Studio reads it and follows its style. You can also leave this open and choose later on the Inputs tab.</p>
          <SetupForm value={auto} onChange={setAuto} project={f.name.trim()} />
          {auto.mode && (
            <button type="button" className="link" onClick={() => setAuto(EMPTY_SETUP)}>
              Choose later
            </button>
          )}
        </>
      )}
      {step === 3 && (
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
          <dt>Automation framework</dt>
          <dd>{auto.mode === 'repo' ? auto.url : auto.mode === 'folder' ? auto.path : auto.mode === 'new' ? `New framework in ${setupBody(auto).path}` : 'Choose later'}</dd>
          {auto.mode && (
            <>
              <dt>Branch for the scripts</dt>
              <dd>{auto.branch || 'No name yet'}</dd>
            </>
          )}
        </dl>
      )}
      <ErrorText text={err} />
      <div className="row" style={{ marginTop: 12 }}>
        {step > 0 && !(made && step < 3) && <button onClick={() => setStep(step - 1)}>Back</button>}
        {step < STEPS.length - 1 ? (
          <button className="primary" onClick={next}>
            Next
          </button>
        ) : (
          <button className="primary" onClick={create}>
            {made ? 'Save the automation framework' : 'Create project'}
          </button>
        )}
      </div>
    </Card>
  );
}

/** A "More" dropdown that closes on a click outside it or on Escape. */
function MoreMenu({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (e: Event) => {
      const el = ref.current;
      if (!el || !el.open) return;
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !el.contains(e.target as Node)) el.open = false;
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('touchstart', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('touchstart', close);
      document.removeEventListener('keydown', close);
    };
  }, []);
  return (
    <details className="more-menu" ref={ref}>
      <summary title="More actions">More</summary>
      <div className="more-menu-body">{children}</div>
    </details>
  );
}
