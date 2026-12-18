import { useState } from 'react';
import { api } from '../api';
import { Badge, Card, Empty, ErrorText, Field, useData } from '../components';
import AIPlans from './AIPlans';

export default function AISettingsPage() {
  return (
    <>
      <h1>AI providers and models</h1>
      <p className="muted">
        Every model call goes through one AI layer with budgets, cost estimates, logging and retries. Credentials and OTPs are never sent to a model. Without any provider, AutoQA Studio uses the free built-in rule engine.
      </p>
      <AIPlans />
      <Connections />
      <TaskSettings projectId={null} />
      <Budgets projectId={null} />
      <Estimate />
      <Logs />
    </>
  );
}

function Connections() {
  const { data: meta } = useData<any>('/api/ai/providers');
  const { data: conns, reload } = useData<any[]>('/api/ai/connections');
  const { data: vcsAccounts } = useData<any[]>('/api/vcs/accounts');
  const blank = { name: '', provider: 'anthropic', base_url: '', api_key: '', default_model: '', is_default: false, paid_approved: false, company_policy_confirmed: false, vcs_account_id: '' };
  const [f, setF] = useState(blank);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const prov = meta?.providers?.find((p: any) => p.id === f.provider);
  const add = async () => {
    setErr('');
    if (!f.name.trim()) return setErr('Give the connection a name.');
    if (prov?.needs_key && f.provider !== 'copilot' && !f.api_key) return setErr('This provider needs an API key.');
    if (f.provider === 'copilot' && !f.api_key && !f.vcs_account_id) return setErr('Copilot needs a GitHub sign-in or a GitHub token.');
    if (f.provider === 'copilot' && !f.company_policy_confirmed) return setErr('Confirm that your Copilot plan or company policy allows use from third-party apps.');
    setBusy(true);
    try {
      const r = await api.post('/api/ai/connections', { ...f, vcs_account_id: f.vcs_account_id ? Number(f.vcs_account_id) : null });
      if (r.test && !r.test.ok) setErr(`Saved, but the connection test failed: ${r.test.message}`);
      setF(blank);
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title="Other connections (API key, Copilot, local or company models)">
      {meta?.notes?.map((n: string) => (
        <div key={n} className="notice small">
          {n}
        </div>
      ))}
      <div className="grid3">
        <Field label="Provider">
          <select value={f.provider} onChange={(e) => { const p = meta?.providers?.find((x: any) => x.id === e.target.value); setF({ ...f, provider: e.target.value, base_url: p?.base_url || '' }); }}>
            {meta?.providers?.filter((p: any) => p.id !== 'offline' && p.kind !== 'plan_signin').map((p: any) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Connection name">
          <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Team Claude key" />
        </Field>
        {f.provider !== 'anthropic' && f.provider !== 'copilot' && (
          <Field label="Base URL" hint="Filled in for known providers. Change it for a proxy or self-hosted gateway.">
            <input value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })} />
          </Field>
        )}
        {f.provider === 'copilot' && (
          <Field label="GitHub sign-in" hint="Uses the signed-in user's Copilot plan.">
            <select value={f.vcs_account_id} onChange={(e) => setF({ ...f, vcs_account_id: e.target.value })}>
              <option value="">Use a token instead</option>
              {vcsAccounts?.filter((a) => a.provider === 'github').map((a) => (
                <option key={a.id} value={a.id}>
                  {a.username}
                </option>
              ))}
            </select>
          </Field>
        )}
        {(prov?.needs_key || f.provider === 'copilot') && (
          <Field label={f.provider === 'copilot' ? 'GitHub token (fine-grained or OAuth, not ghp_)' : 'API key'} hint="Stored encrypted. Never shown again.">
            <input type="password" autoComplete="off" value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} />
          </Field>
        )}
        <Field label="Default model (optional)">
          <input value={f.default_model} onChange={(e) => setF({ ...f, default_model: e.target.value })} placeholder="Picked from the catalog if empty" />
        </Field>
      </div>
      <div className="row">
        <label className="inline small">
          <input type="checkbox" checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} /> Use as the default connection
        </label>
        <label className="inline small">
          <input type="checkbox" checked={f.paid_approved} onChange={(e) => setF({ ...f, paid_approved: e.target.checked })} /> Paid use is approved
        </label>
        {f.provider === 'copilot' && (
          <label className="inline small">
            <input type="checkbox" checked={f.company_policy_confirmed} onChange={(e) => setF({ ...f, company_policy_confirmed: e.target.checked })} /> My plan or company policy allows this
          </label>
        )}
        <button className="primary" disabled={busy} onClick={add}>
          {busy ? 'Testing...' : 'Add and test'}
        </button>
      </div>
      <ErrorText text={err} />
      {conns?.map((c) => (
        <ConnectionRow key={c.id} c={c} onChange={reload} />
      ))}
    </Card>
  );
}

function ConnectionRow({ c, onChange }: { c: any; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState('');
  const [newModel, setNewModel] = useState('');
  const test = async () => {
    setMsg('Testing...');
    try {
      const r = await api.post(`/api/ai/connections/${c.id}/test`);
      setMsg(r.ok ? `OK. ${r.message || ''}` : `Failed: ${r.message}`);
      onChange();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };
  const update = async (patch: Record<string, unknown>) => {
    await api.put(`/api/ai/connections/${c.id}`, { name: c.name, provider: c.provider, base_url: c.base_url, default_model: c.options?.default_model || '', is_default: c.is_default, paid_approved: c.paid_approved, company_policy_confirmed: true, ...patch });
    onChange();
  };
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <div className="row">
        <strong>{c.name}</strong> <span className="chip">{c.provider}</span> <Badge value={c.status || 'unknown'} />
        {c.is_default && <Badge value="default" />}
        {c.paid_approved && <span className="chip">paid approved</span>}
        <span className="small muted">{c.models.length} models</span>
        <span className="spacer" />
        <button className="small" onClick={test}>
          Test
        </button>
        {!c.is_default && (
          <button className="small" onClick={() => update({ is_default: true })}>
            Make default
          </button>
        )}
        <button className="small" onClick={() => setOpen(!open)}>
          {open ? 'Hide models' : 'Models'}
        </button>
        {c.provider !== 'offline' && (
          <button className="small danger" onClick={async () => { await api.del(`/api/ai/connections/${c.id}`); onChange(); }}>
            Remove
          </button>
        )}
      </div>
      {msg && <div className="small muted">{msg}</div>}
      {open && (
        <>
          <div className="table-wrap" style={{ marginTop: 8 }}>
            <table>
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Context</th>
                  <th>Vision</th>
                  <th>Effort</th>
                  <th>Input USD per 1M tokens</th>
                  <th>Output USD per 1M tokens</th>
                </tr>
              </thead>
              <tbody>
                {c.models.map((m: any) => (
                  <ModelRow key={m.id} m={m} onChange={onChange} />
                ))}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <input style={{ width: 260 }} placeholder="Add a model name by hand" value={newModel} onChange={(e) => setNewModel(e.target.value)} aria-label="Model name" />
            <button className="small" disabled={!newModel} onClick={async () => { await api.post(`/api/ai/connections/${c.id}/models?name=${encodeURIComponent(newModel)}`); setNewModel(''); onChange(); }}>
              Add model
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function ModelRow({ m, onChange }: { m: any; onChange: () => void }) {
  const [p, setP] = useState({ in: m.price_in_per_mtok ?? '', out: m.price_out_per_mtok ?? '' });
  const save = async () => {
    await api.put(`/api/ai/models/${m.id}`, { price_in_per_mtok: p.in === '' ? null : Number(p.in), price_out_per_mtok: p.out === '' ? null : Number(p.out) });
    onChange();
  };
  return (
    <tr>
      <td>
        <code>{m.name}</code>
      </td>
      <td>{m.context_window ? m.context_window.toLocaleString() : ''}</td>
      <td>{m.vision ? 'Yes' : ''}</td>
      <td>{m.effort_support ? 'Yes' : ''}</td>
      <td>
        <input style={{ width: 90 }} value={p.in} onChange={(e) => setP({ ...p, in: e.target.value })} onBlur={save} aria-label={`Input price for ${m.name}`} />
      </td>
      <td>
        <input style={{ width: 90 }} value={p.out} onChange={(e) => setP({ ...p, out: e.target.value })} onBlur={save} aria-label={`Output price for ${m.name}`} />
      </td>
    </tr>
  );
}

export function TaskSettings({ projectId }: { projectId: number | null }) {
  const q = projectId ? `?project_id=${projectId}` : '';
  const { data: rows, reload } = useData<any[]>(`/api/ai/settings${q}`);
  const { data: conns } = useData<any[]>('/api/ai/connections');
  const [err, setErr] = useState('');
  const save = async (task: string, patch: any, current: any) => {
    setErr('');
    try {
      await api.put('/api/ai/settings', {
        project_id: projectId,
        task,
        connection_id: current?.connection_id ?? null,
        model: current?.model ?? '',
        effort: current?.effort ?? 'medium',
        fallback_connection_id: current?.fallback_connection_id ?? null,
        fallback_model: current?.fallback_model ?? '',
        ...patch,
      });
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title={projectId ? 'Model per task for this project' : 'Default model per task'}>
      <p className="muted small">Fast tasks suit cheaper models. Pricing, test design and defect review suit stronger models at higher effort. The fallback is used when the main model fails, and is never a paid model that was not approved.</p>
      <ErrorText text={err} />
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Task</th>
              <th>Connection</th>
              <th>Model</th>
              <th>Effort</th>
              <th>Fallback</th>
              <th>In use now</th>
            </tr>
          </thead>
          <tbody>
            {rows?.map((r) => {
              const s = r.saved || {};
              const conn = conns?.find((c) => c.id === s.connection_id);
              const fb = conns?.find((c) => c.id === s.fallback_connection_id);
              return (
                <tr key={r.task}>
                  <td>
                    {r.label}
                    <div className="small muted">
                      {r.tier.replace('_', ' ')} model{r.vision ? ', needs vision' : ''}
                    </div>
                  </td>
                  <td>
                    <select value={s.connection_id ?? ''} onChange={(e) => save(r.task, { connection_id: e.target.value ? Number(e.target.value) : null, model: '' }, s)} aria-label={`Connection for ${r.label}`}>
                      <option value="">Default</option>
                      {conns?.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select value={s.model ?? ''} disabled={!conn} onChange={(e) => save(r.task, { model: e.target.value }, s)} aria-label={`Model for ${r.label}`}>
                      <option value="">Automatic</option>
                      {conn?.models.map((m: any) => (
                        <option key={m.id} value={m.name}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select value={s.effort ?? r.effort} onChange={(e) => save(r.task, { effort: e.target.value }, s)} aria-label={`Effort for ${r.label}`} style={{ width: 100 }}>
                      {['low', 'medium', 'high', 'max'].map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select value={s.fallback_connection_id ?? ''} onChange={(e) => save(r.task, { fallback_connection_id: e.target.value ? Number(e.target.value) : null, fallback_model: '' }, s)} aria-label={`Fallback for ${r.label}`}>
                      <option value="">None</option>
                      {conns?.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                    {fb && (
                      <select value={s.fallback_model ?? ''} onChange={(e) => save(r.task, { fallback_model: e.target.value }, s)} aria-label={`Fallback model for ${r.label}`} style={{ marginTop: 4 }}>
                        <option value="">Automatic</option>
                        {fb.models.map((m: any) => (
                          <option key={m.id} value={m.name}>
                            {m.name}
                          </option>
                        ))}
                      </select>
                    )}
                  </td>
                  <td className="small">
                    {r.resolved.connection}: {r.resolved.model || 'rules'} ({r.resolved.effort_supported ? r.resolved.effort : 'effort not supported'})
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function Budgets({ projectId }: { projectId: number | null }) {
  const q = projectId ? `?project_id=${projectId}` : '';
  const { data: budgets, reload } = useData<any[]>(`/api/ai/budgets${q}`);
  const [f, setF] = useState({ scope: 'project', limit_usd: '', confirm_above_usd: '1' });
  const [err, setErr] = useState('');
  const add = async () => {
    setErr('');
    const limit = Number(f.limit_usd);
    if (!(limit > 0)) return setErr('Enter a limit above zero.');
    try {
      await api.post('/api/ai/budgets', { project_id: projectId, scope: projectId ? f.scope : f.scope === 'project' ? 'day' : f.scope, limit_usd: limit, confirm_above_usd: Number(f.confirm_above_usd) || 0 });
      setF({ ...f, limit_usd: '' });
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title={projectId ? 'Budgets for this project' : 'Global budgets'}>
      <p className="muted small">A warning shows at 80 percent of a budget. Work stops before a call would go over it. Any single job estimated above the confirmation amount asks you first.</p>
      <div className="row">
        <select style={{ width: 160 }} value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })} aria-label="Budget scope">
          {projectId && <option value="project">Whole project</option>}
          <option value="run">Per run</option>
          <option value="day">Per day</option>
        </select>
        <input style={{ width: 120 }} placeholder="Limit USD" value={f.limit_usd} onChange={(e) => setF({ ...f, limit_usd: e.target.value })} aria-label="Limit in USD" />
        <input style={{ width: 200 }} placeholder="Ask me above USD" value={f.confirm_above_usd} onChange={(e) => setF({ ...f, confirm_above_usd: e.target.value })} aria-label="Confirmation threshold in USD" />
        <button className="primary" onClick={add}>
          Add budget
        </button>
      </div>
      <ErrorText text={err} />
      {budgets && budgets.length === 0 && <p className="muted small">No budgets set.</p>}
      {budgets?.map((b) => (
        <div key={b.id} className="row" style={{ marginTop: 6 }}>
          <span className="chip">{b.scope}</span> Limit {b.limit_usd} USD, ask above {b.confirm_above_usd} USD{b.used_usd !== undefined ? `, used ${Number(b.used_usd).toFixed(4)} USD` : ''}
          <button className="link danger" onClick={async () => { await api.del(`/api/ai/budgets/${b.id}`); reload(); }}>
            Remove
          </button>
        </div>
      ))}
    </Card>
  );
}

function Estimate() {
  const { data: meta } = useData<any>('/api/ai/providers');
  const [f, setF] = useState({ task: 'test_design', chars: '200000', calls: '1' });
  const [est, setEst] = useState<any>(null);
  const [err, setErr] = useState('');
  const go = async () => {
    setErr('');
    try {
      setEst(await api.get(`/api/ai/estimate?task=${f.task}&chars=${Number(f.chars) || 0}&calls=${Number(f.calls) || 1}`));
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title="Cost estimate">
      <div className="row">
        <select style={{ width: 260 }} value={f.task} onChange={(e) => setF({ ...f, task: e.target.value })} aria-label="Task">
          {meta?.tasks?.map((t: any) => (
            <option key={t.id} value={t.id}>
              {t.label}
            </option>
          ))}
        </select>
        <input style={{ width: 160 }} value={f.chars} onChange={(e) => setF({ ...f, chars: e.target.value })} aria-label="Input size in characters" placeholder="Input characters" />
        <input style={{ width: 90 }} value={f.calls} onChange={(e) => setF({ ...f, calls: e.target.value })} aria-label="Number of calls" placeholder="Calls" />
        <button onClick={go}>Estimate</button>
      </div>
      <ErrorText text={err} />
      {est && (
        <dl className="kv" style={{ marginTop: 10 }}>
          <dt>Model</dt>
          <dd>
            {est.provider} {est.model}
          </dd>
          <dt>Tokens</dt>
          <dd>
            about {est.tokens_in?.toLocaleString()} in, {est.tokens_out?.toLocaleString()} out
          </dd>
          <dt>Cost</dt>
          <dd>{Number(est.cost_usd).toFixed(4)} USD</dd>
          {!est.price_known && est.provider !== 'offline' && (
            <>
              <dt>Note</dt>
              <dd className="warn-text">The price of this model is not known. Enter it in the model list for an accurate estimate.</dd>
            </>
          )}
          {est.budgets?.map((b: any) => (
            <span key={b.scope} style={{ display: 'contents' }}>
              <dt>Budget {b.scope}</dt>
              <dd className={b.blocked ? 'error' : b.warn ? 'warn-text' : ''}>
                {Number(b.after_usd).toFixed(4)} of {b.limit_usd} USD after this{b.blocked ? ', would be blocked' : b.warn ? ', over 80 percent' : ''}
                {b.confirm ? ', needs your confirmation' : ''}
              </dd>
            </span>
          ))}
        </dl>
      )}
    </Card>
  );
}

function Logs() {
  const { data: logs, reload } = useData<any[]>('/api/ai/logs?limit=100');
  return (
    <Card title="Recent AI calls" actions={<button onClick={reload}>Refresh</button>}>
      {logs && logs.length === 0 && <Empty>No AI calls yet.</Empty>}
      {logs && logs.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>When (UTC)</th>
                <th>Task</th>
                <th>Model</th>
                <th>Tokens</th>
                <th>Cost USD</th>
                <th>Time</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id}>
                  <td className="small">{String(l.created_at).replace('T', ' ').slice(0, 19)}</td>
                  <td>{l.task}</td>
                  <td className="small">
                    {l.provider} {l.model} {l.used_fallback && <Badge value="fallback" />}
                  </td>
                  <td className="small">
                    {l.tokens_in} / {l.tokens_out}
                  </td>
                  <td>{Number(l.cost_usd).toFixed(4)}</td>
                  <td className="small">{(l.duration_ms / 1000).toFixed(1)} s</td>
                  <td>
                    <Badge value={l.status} />
                    {l.error && <div className="small error">{l.error}</div>}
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
