import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, P } from '../../api';
import { Badge, Card, Empty, ErrorText, Field, JobButton, JobStatus, UploadButton, useData, useJob } from '../../components';
import type { TabProps } from '../Project';
import AutomationRepo from './AutomationRepo';

const TEMPLATE_COLUMNS = [
  'TC ID', 'Requirement ID', 'Module', 'Feature', 'Scenario', 'Test Case Title', 'Test Type', 'Priority',
  'Preconditions', 'Test Data', 'Steps', 'Expected Result', 'Automation Candidate', 'Status', 'Decision', 'Comments',
];

export default function Inputs(props: TabProps) {
  return (
    <>
      <Documents {...props} />
      <Repositories {...props} />
      <AutomationRepo {...props} />
      <Environments {...props} />
      <TemplateMapping {...props} />
      <GenerateTests {...props} />
    </>
  );
}

function Documents({ project, reload }: TabProps) {
  const { data: docs, reload: reloadDocs } = useData<any[]>(`${P(project.id)}/documents`);
  const done = () => {
    reloadDocs();
    reload();
  };
  const del = async (id: number) => {
    await api.del(`${P(project.id)}/documents/${id}`);
    done();
  };
  const url = `${P(project.id)}/documents`;
  return (
    <Card
      title="Documents"
      actions={
        <>
          <UploadButton url={url} label="Add requirement documents" multiple extra={{ role: 'requirements' }} accept=".pdf,.docx,.xlsx,.md,.txt" onDone={done} />
          <UploadButton url={url} label="Add rate table" multiple extra={{ role: 'rate_table' }} accept=".pdf,.docx,.xlsx,.md,.txt" onDone={done} />
          <UploadButton url={url} label="Add coding standards" multiple extra={{ role: 'coding_rules' }} accept=".pdf,.docx,.xlsx,.md,.txt" onDone={done} />
          {project.app_type !== 'web' && (
            <>
              <UploadButton url={url} label="Postman collection" multiple extra={{ role: 'postman' }} accept=".json" onDone={done} />
              <UploadButton url={url} label="Postman environment" multiple extra={{ role: 'postman_env' }} accept=".json" onDone={done} />
            </>
          )}
        </>
      }
    >
      <p className="muted small">Supported: PDF, Word, Excel, Markdown and text. Postman secrets are masked on upload and never written into generated code. Coding standards are followed when scripts are written for your framework.</p>
      {docs && docs.filter((d) => d.role !== 'template').length === 0 && <Empty>No documents yet. Without documents, AutoQA Studio can derive requirements from the running app or the dev repo. Those are labelled DERIVED.</Empty>}
      {docs && docs.filter((d) => d.role !== 'template').length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>File</th>
                <th>Role</th>
                <th>Sections</th>
                <th>First headings</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {docs
                .filter((d) => d.role !== 'template')
                .map((d) => (
                  <tr key={d.id}>
                    <td>{d.filename}</td>
                    <td>
                      <Badge value={d.role} />
                    </td>
                    <td>{d.section_count}</td>
                    <td className="small muted">{d.preview.slice(0, 4).map((s: any) => s.heading).join(' · ')}</td>
                    <td>
                      <button className="link danger" onClick={() => del(d.id)}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function Repositories({ project, reload }: TabProps) {
  const base = `/api/vcs/projects/${project.id}/repos`;
  const { data: all, reload: reloadRepos } = useData<any[]>(base);
  // The automation repository has its own card below.
  const repos = all?.filter((r) => r.role === 'dev' || !project.state?.automation?.mode);
  const { data: accounts } = useData<any[]>('/api/vcs/accounts');
  const [f, setF] = useState({ role: 'dev', url: '', branch: '', account_id: '' });
  const [err, setErr] = useState('');
  const { job, track } = useJob(() => {
    reloadRepos();
    reload();
  }, { projectId: project.id, kind: 'index_repo' });
  const add = async () => {
    setErr('');
    if (!/^(https|file):\/\//.test(f.url)) return setErr('Enter an https:// repository URL.');
    try {
      const r = await api.post(base, { role: f.role, url: f.url.trim(), branch: f.branch.trim(), account_id: f.account_id ? Number(f.account_id) : null });
      setF({ ...f, url: '', branch: '' });
      track(r.job_id);
      reloadRepos();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title="Dev repository">
      <p className="muted small">The dev repo is the code of the application. With documents or an app URL, it is scanned against the approved test cases before automation. When it is the only input, the test cases come from it. Sign in to your Git provider under Git accounts first for private repos.</p>
      <div className="row">
        <input style={{ flex: 2, minWidth: 260 }} placeholder="https://github.com/org/repo.git" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} aria-label="Repository URL" />
        <input style={{ width: 140 }} placeholder="Branch (optional)" value={f.branch} onChange={(e) => setF({ ...f, branch: e.target.value })} aria-label="Branch" />
        <select style={{ width: 200 }} value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })} aria-label="Git account">
          <option value="">No account (public repo)</option>
          {accounts?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.provider}: {a.username}
            </option>
          ))}
        </select>
        <button className="primary" onClick={add}>
          Add and index
        </button>
      </div>
      <ErrorText text={err} />
      {job && <JobStatus job={job} />}
      {repos?.map((r) => (
        <RepoRow key={r.id} repo={r} projectId={project.id} onChange={() => { reloadRepos(); reload(); }} />
      ))}
    </Card>
  );
}

function RepoRow({ repo, projectId, onChange }: { repo: any; projectId: number; onChange: () => void }) {
  const s = repo.summary;
  const clients: any[] = s.scope?.clients || [];
  const products: any[] = s.scope?.products || [];
  const [client, setClient] = useState(s.confirmed_scope?.client || '');
  const [product, setProduct] = useState(s.confirmed_scope?.product || '');
  const [msg, setMsg] = useState('');
  const { job, track } = useJob(onChange);
  const confirm = async () => {
    const r = await api.put(`/api/vcs/projects/${projectId}/repos/${repo.id}/scope`, { client, product });
    setMsg(`${r.files_in_scope} files in scope.`);
    onChange();
  };
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <div className="row">
        <Badge value={repo.role} /> <strong>{repo.url}</strong> {repo.branch && <span className="chip">{repo.branch}</span>} <Badge value={repo.status} />
        <span className="spacer" />
        <button className="small" onClick={async () => track((await api.post(`/api/vcs/projects/${projectId}/repos/${repo.id}/reindex`)).job_id)}>
          Index again
        </button>
      </div>
      {job && <JobStatus job={job} />}
      <div className="small muted" style={{ marginTop: 6 }}>
        {s.files} files, {s.symbols} symbols. Languages: {Object.entries(s.languages || {}).map(([k, v]) => `${k} ${v}`).join(', ') || 'none yet'}
      </div>
      {repo.role === 'dev' && (clients.length > 0 || products.length > 0) && (
        <div className="row" style={{ marginTop: 8 }}>
          <span className="small">Confirm the scope for this project:</span>
          <select style={{ width: 200 }} value={client} onChange={(e) => setClient(e.target.value)} aria-label="Client">
            <option value="">All clients</option>
            {clients.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
          <select style={{ width: 200 }} value={product} onChange={(e) => setProduct(e.target.value)} aria-label="Product">
            <option value="">All products</option>
            {products.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
          <button className="small" onClick={confirm}>
            Confirm scope
          </button>
          {s.confirmed_scope && <Badge value="confirmed" />}
          <span className="small ok">{msg}</span>
        </div>
      )}
    </div>
  );
}

function Environments({ project, reload }: TabProps) {
  const base = `${P(project.id)}/environments`;
  const { data: envs, reload: reloadEnvs } = useData<any[]>(base);
  const [f, setF] = useState({ name: 'QA', base_url: project.app_url ? new URL(project.app_url).origin : '', kind: 'qa', otp_method: 'manual', otp_wait_seconds: 180, max_login_attempts: 2, allow_irreversible: true });
  const [err, setErr] = useState('');
  const add = async () => {
    setErr('');
    try {
      await api.post(base, f);
      reloadEnvs();
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title="Test environments (allowlist)">
      <p className="muted small">Exploration and test runs only go to these addresses. Production hosts are refused. Logins stop after the set number of failed attempts. CAPTCHA is never bypassed.</p>
      <div className="row">
        <input style={{ width: 120 }} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} aria-label="Environment name" placeholder="Name" />
        <input style={{ flex: 1, minWidth: 240 }} value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })} aria-label="Base URL" placeholder="https://qa.example.com" />
        <select style={{ width: 110 }} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, allow_irreversible: ['test', 'qa', 'dev'].includes(e.target.value) })} aria-label="Kind">
          {['test', 'qa', 'staging', 'uat', 'dev'].map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
        <select style={{ width: 150 }} value={f.otp_method} onChange={(e) => setF({ ...f, otp_method: e.target.value })} aria-label="OTP method">
          <option value="manual">OTP: ask me</option>
          <option value="totp">OTP: TOTP secret</option>
          <option value="mailbox">OTP: test mailbox</option>
          <option value="none">No OTP</option>
        </select>
        <label className="inline small">
          <input type="checkbox" checked={f.allow_irreversible} onChange={(e) => setF({ ...f, allow_irreversible: e.target.checked })} /> Full journey (place orders, pay with a test card)
        </label>
        <button className="primary" onClick={add}>
          Add environment
        </button>
      </div>
      <ErrorText text={err} />
      {envs?.map((e) => (
        <EnvRow key={e.id} env={e} projectId={project.id} onChange={reloadEnvs} />
      ))}
    </Card>
  );
}

function EnvRow({ env, projectId, onChange }: { env: any; projectId: number; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const [a, setA] = useState({ label: 'Test user', username: '', password: '', totp_secret: '', card_number: '', card_expiry: '', card_cvv: '', card_name: '' });
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const save = async () => {
    setErr('');
    try {
      await api.put(`${P(projectId)}/environments/${env.id}/account`, a);
      setA({ ...a, username: '', password: '', totp_secret: '', card_number: '', card_expiry: '', card_cvv: '', card_name: '' });
      setMsg('Saved to the encrypted secret store.');
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const toggleJourney = async (on: boolean) => {
    await api.patch(`${P(projectId)}/environments/${env.id}/full-journey`, { allow_irreversible: on });
    onChange();
  };
  const remove = async (part: 'card' | 'account') => {
    const what = part === 'card' ? 'the saved test card' : 'the saved sign-in details';
    if (!window.confirm(`Delete ${what} for ${env.name}? This cannot be undone.`)) return;
    setErr('');
    try {
      await api.del(`${P(projectId)}/environments/${env.id}/account?part=${part}`);
      setMsg(part === 'card' ? 'Test card deleted.' : 'Sign-in details deleted.');
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const acct = env.account;
  const hasAccount = !!(acct && (acct.username || acct.password || acct.totp));
  const saved = 'Saved. Leave blank to keep it';
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <div className="row">
        <strong>{env.name}</strong> <span>{env.base_url}</span> <Badge value={env.kind} /> <span className="chip">OTP {env.otp_method}</span>
        <label className="inline small" title="When on, exploration and tests complete the whole journey on this environment: place orders and pay with the sandbox test card. Never allowed on production.">
          <input type="checkbox" checked={!!env.allow_irreversible} onChange={(e) => toggleJourney(e.target.checked)} /> Full journey
        </label>
        {env.card && <span className="chip">Test card {env.card}</span>}
        <span className="small muted">
          Account: {acct ? `${acct.label}${acct.username_hint ? ' ' + acct.username_hint : ''} (${[acct.username && 'username', acct.password && 'password', acct.totp && 'TOTP'].filter(Boolean).join(', ') || 'empty'})` : 'none, you will be asked at runtime'}
        </span>
        <span className="spacer" />
        <button className="small" onClick={() => setOpen(!open)}>
          {open ? 'Close' : hasAccount || env.card ? 'Update account and card' : 'Set test account'}
        </button>
        <button className="small danger" onClick={async () => { await api.del(`${P(projectId)}/environments/${env.id}`); onChange(); }}>
          Remove
        </button>
      </div>
      {open && (
        <>
          <p className="small muted" style={{ marginTop: 10 }}>
            Saved values are encrypted and never shown again. To change one, type the new value. A blank field keeps the saved value.
          </p>
          <div className="grid3">
            <Field label="Label">
              <input value={a.label} onChange={(e) => setA({ ...a, label: e.target.value })} />
            </Field>
            <Field label="Username">
              <input autoComplete="off" value={a.username} onChange={(e) => setA({ ...a, username: e.target.value })} placeholder={acct?.username ? `${acct.username_hint || ''} ${saved}`.trim() : ''} />
            </Field>
            <Field label="Password">
              <input type="password" autoComplete="new-password" value={a.password} onChange={(e) => setA({ ...a, password: e.target.value })} placeholder={acct?.password ? saved : ''} />
            </Field>
            {env.otp_method === 'totp' && (
              <Field label="TOTP secret" hint="The base32 secret from the authenticator setup. Codes are made at runtime.">
                <input type="password" autoComplete="off" value={a.totp_secret} onChange={(e) => setA({ ...a, totp_secret: e.target.value })} placeholder={acct?.totp ? saved : ''} />
              </Field>
            )}
            <Field label="Test card number" hint="Sandbox cards only, for example 4242 4242 4242 4242. Real cards are refused.">
              <input autoComplete="off" inputMode="numeric" value={a.card_number} onChange={(e) => setA({ ...a, card_number: e.target.value })} placeholder={env.card ? `${env.card} ${saved}` : '4242 4242 4242 4242'} />
            </Field>
            <Field label="Card expiry (MM/YY)">
              <input autoComplete="off" value={a.card_expiry} onChange={(e) => setA({ ...a, card_expiry: e.target.value })} placeholder={env.card_info?.expiry ? saved : '12/30'} />
            </Field>
            <Field label="Card CVV">
              <input type="password" autoComplete="off" value={a.card_cvv} onChange={(e) => setA({ ...a, card_cvv: e.target.value })} placeholder={env.card_info?.cvv ? saved : '123'} />
            </Field>
            <Field label="Name on card">
              <input autoComplete="off" value={a.card_name} onChange={(e) => setA({ ...a, card_name: e.target.value })} placeholder={env.card_info?.name ? saved : 'Test User'} />
            </Field>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="primary" onClick={save}>
              {hasAccount || env.card ? 'Save changes' : 'Save account'}
            </button>
            {hasAccount && (
              <button className="small danger" onClick={() => remove('account')}>
                Delete sign-in details
              </button>
            )}
            {env.card && (
              <button className="small danger" onClick={() => remove('card')}>
                Delete test card
              </button>
            )}
            <span className="small ok">{msg}</span>
            <ErrorText text={err} />
          </div>
        </>
      )}
    </div>
  );
}

function TemplateMapping({ project, reload }: TabProps) {
  const tm = project.template_mapping || {};
  const [mapping, setMapping] = useState<Record<string, string>>(tm.mapping || {});
  const [msg, setMsg] = useState('');
  const save = async () => {
    await api.put(`${P(project.id)}/template-mapping`, { mapping });
    setMsg('Mapping saved.');
    reload();
  };
  return (
    <Card
      title="Excel test case template"
      actions={<UploadButton url={`${P(project.id)}/documents`} label={tm.headers ? 'Replace template' : 'Upload your template'} multiple extra={{ role: 'template' }} accept=".xlsx,.xlsm" onDone={() => { reload(); window.location.reload(); }} />}
    >
      {!tm.headers ? (
        <p className="muted small">Without a template, exports use the default 16-column layout: {TEMPLATE_COLUMNS.join(', ')}.</p>
      ) : (
        <>
          <p className="muted small">Each column of your template is matched to a AutoQA Studio field. Check the matches and correct any that are wrong.</p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Your column</th>
                  <th>AutoQA Studio field</th>
                </tr>
              </thead>
              <tbody>
                {(tm.headers as string[]).filter(Boolean).map((h) => (
                  <tr key={h}>
                    <td>{h}</td>
                    <td>
                      <select value={mapping[h] || ''} onChange={(e) => setMapping({ ...mapping, [h]: e.target.value })} aria-label={`Field for ${h}`}>
                        <option value="">Leave empty</option>
                        {TEMPLATE_COLUMNS.map((c) => (
                          <option key={c}>{c}</option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="primary" onClick={save}>
              Save mapping
            </button>
            <span className="small ok">{msg}</span>
          </div>
        </>
      )}
    </Card>
  );
}

function GenerateTests({ project, reload }: TabProps) {
  const st = project.state!.inputs;
  const hasUrl = !!project.app_url || st.environments > 0;
  const source = st.documents > 0 ? 'documents' : hasUrl || !st.dev_repo ? 'exploration' : 'code';
  const scanNext = st.dev_repo && source !== 'code' ? ' After you approve the test cases, the dev repo is scanned against them.' : '';
  const [autoApprove, setAutoApprove] = useState(true);
  const [panel, setPanel] = useState(project.settings?.agent_panel !== false);
  const [maxPages, setMaxPages] = useState(25);
  const [result, setResult] = useState<any>(null);
  const base = `/projects/${project.id}`;
  const steps: Record<string, string> = {
    documents: `Your ${st.documents} requirement document(s) will be used.${scanNext}`,
    code: `No documents and no app URL, so the dev repo implementation will be used. Requirements are labelled DERIVED.${st.dev_repo_status && st.dev_repo_status !== 'indexed' ? ` The repo is ${st.dev_repo_status}, so wait for indexing to finish.` : ''}`,
    exploration: `No documents, so a browser will sign in with the test account above and explore ${project.app_url || 'the app'}. Requirements are labelled DERIVED.${scanNext}`,
  };
  return (
    <Card title="Generate test cases">
      <p className="muted small">
        AutoQA Studio picks the source in this order: 1. requirement documents, 2. the running app at its URL, 3. the dev repo implementation. It writes the requirements and then the test cases.
      </p>
      <div className="notice small">{steps[source]}</div>
      <div className="row" style={{ margin: '8px 0' }}>
        {source === 'exploration' && (
          <Field label="Most pages to visit">
            <input type="number" min={1} max={60} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value) || 25)} />
          </Field>
        )}
        <label className="inline small">
          <input type="checkbox" checked={panel} onChange={(e) => setPanel(e.target.checked)} /> Use the three-agent panel. A functional analyst, an adversarial tester and a user advocate each propose scenarios, then challenge each other's. Needs a connected AI (AI providers and models).
        </label>
        <label className="inline small">
          <input type="checkbox" checked={autoApprove} onChange={(e) => setAutoApprove(e.target.checked)} /> Create the test cases right away. The requirements are approved automatically. Untick this to review the requirements first at G1.
        </label>
      </div>
      <JobButton
        label="Generate test cases"
        resume={{ projectId: project.id, kind: "autogen" }}
        start={(c) => api.post(`${P(project.id)}/autogen`, { max_pages: maxPages, auto_approve: autoApprove, panel, confirmed: c })}
        onDone={(j) => { setResult(j.status === 'done' ? j.result || null : null); reload(); }}
      />
      {result && (
        <div className="notice small" style={{ marginTop: 8 }}>
          {result.pages !== undefined && <div>Explored {result.pages} page(s).</div>}
          <div>Created {result.requirements} requirement(s) from {result.source === 'code' ? 'the dev repo' : result.source}.</div>
          {result.stage === 'review_requirements' ? (
            <div>Next: <Link to={`${base}/requirements`}>review and approve them</Link>, then generate test cases on the Test cases tab.</div>
          ) : (
            <div>Created {result.test_cases} test case(s). Next: <Link to={`${base}/test-cases`}>review the test cases</Link>.</div>
          )}
          {result.ai === false && panel && <div className="muted">No AI is connected, so only the built-in rule engine ran. Connect Claude, ChatGPT or Gemini to add the three-agent panel.</div>}
          {result.requirements_panel && <div>Agent panel on requirements: {result.requirements_panel.kept} added after review, {result.requirements_panel.dropped} rejected by the other agents.</div>}
          {result.test_cases_panel && (
            <div>
              Agent panel on test cases: {result.test_cases_panel.kept} added after review, {result.test_cases_panel.dropped} rejected.{' '}
              {Object.values(result.test_cases_panel.agents || {}).map((a: any) => `${a.name}: ${a.proposed + a.added_in_review} found`).join(', ')}
            </div>
          )}
          {(result.notes || []).map((n: string) => <div key={n} className="muted">{n}</div>)}
        </div>
      )}
    </Card>
  );
}
