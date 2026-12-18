import { useState } from 'react';
import { api } from '../api';
import { Card, ErrorText, Field, useData } from '../components';

const EFFORTS = ['low', 'medium', 'high', 'max'];

/** Claude, ChatGPT and Gemini: sign in once in the browser with the plan you already pay for. No API key. */
export default function AIPlans({ onChange }: { onChange?: () => void }) {
  const { data: plans, reload } = useData<any[]>('/api/ai/plans');
  const { data: conns, reload: reloadConns } = useData<any[]>('/api/ai/connections');
  const keyDefault = conns?.find((c: any) => c.is_default && !['claude_cli', 'codex_cli', 'gemini_cli'].includes(c.provider));
  const refresh = () => { reload(); reloadConns(); onChange?.(); };
  return (
    <Card title="Sign in with your AI plan">
      <p className="muted">
        Pick one and sign in with the account you already pay for. Your browser opens the provider's own sign-in page. AutoQA Studio never sees your password or a key. Each call runs with tools turned off, so the AI can only answer, not run commands. If none is chosen, AutoQA Studio uses the free built-in rule engine.
      </p>
      <div className="grid3">
        {plans?.map((p) => <PlanCard key={p.id} plan={p} onChange={refresh} />)}
        <div className={`plan-card${keyDefault || !plans?.some((p) => p.chosen) ? ' chosen' : ''}`}>
          <div className="row between"><strong>Other connections</strong></div>
          <p className="muted small">API key, OpenRouter, GitHub Copilot, local Ollama or your company model. Add them below.</p>
          <div className="small">{keyDefault ? `In use: ${keyDefault.name}` : plans?.some((p) => p.chosen) ? '' : 'In use: built-in rule engine'}</div>
        </div>
      </div>
    </Card>
  );
}

function PlanCard({ plan, onChange }: { plan: any; onChange: () => void }) {
  const [model, setModel] = useState<string>(plan.model ?? plan.models?.[0]?.id ?? '');
  const [effort, setEffort] = useState<string>(plan.effort_choice || 'medium');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState('');
  const run = async (what: string, fn: () => Promise<any>) => {
    setErr(''); setMsg(''); setBusy(what);
    try {
      const r = await fn();
      if (r?.message) (r.ok === false ? setErr : setMsg)(r.message);
      if (r?.test) r.test.ok ? setMsg(`Connected. Test reply: ${r.test.reply}`) : setErr(`Not ready: ${r.test.message}`);
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy('');
    }
  };
  const badge = !plan.installed ? 'Not installed' : !plan.signed_in ? 'Not signed in' : 'Ready';
  return (
    <div className={`plan-card${plan.chosen ? ' chosen' : ''}`}>
      <div className="row between">
        <strong>{plan.label}</strong>
        <span className={`badge ${badge === 'Ready' ? 'green' : 'grey'}`}>{badge}</span>
      </div>
      <p className="muted small">{plan.plan}</p>
      <div className="small">{plan.detail}</div>
      <div className="row">
        <Field label="Model">
          <select value={model} onChange={(e) => setModel(e.target.value)}>
            {plan.models.map((m: any) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </Field>
        {plan.effort && (
          <Field label="Effort">
            <select value={effort} onChange={(e) => setEffort(e.target.value)}>
              {EFFORTS.map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}
            </select>
          </Field>
        )}
      </div>
      <div className="row">
        {!plan.installed && (
          <button className="primary" disabled={!!busy || !plan.can_install} onClick={() => run('install', () => api.post(`/api/ai/plans/${plan.id}/install`, {}))}>
            {busy === 'install' ? 'Installing...' : 'Install'}
          </button>
        )}
        {plan.installed && !plan.signed_in && (
          <button className="primary" disabled={!!busy} onClick={() => run('connect', () => api.post(`/api/ai/plans/${plan.id}/connect`, {}))}>Connect</button>
        )}
        {plan.installed && plan.signed_in && (
          <button className="link" disabled={!!busy} onClick={() => run('connect', () => api.post(`/api/ai/plans/${plan.id}/connect`, {}))}>Switch account</button>
        )}
        <button disabled={!!busy} onClick={() => run('check', async () => ({}))}>Check again</button>
      </div>
      <div className="row">
        {plan.chosen ? (
          <>
            <span className="badge green">Chosen</span>
            <button className="small" disabled={!!busy} onClick={() => run('use', () => api.post(`/api/ai/plans/${plan.id}/use`, { model, effort }))}>
              {busy === 'use' ? 'Testing...' : 'Save and test'}
            </button>
          </>
        ) : (
          <button disabled={!!busy || !plan.signed_in} onClick={() => run('use', () => api.post(`/api/ai/plans/${plan.id}/use`, { model, effort }))}>
            {busy === 'use' ? 'Testing...' : 'Use this'}
          </button>
        )}
      </div>
      {msg && <div className="small ok-text">{msg}</div>}
      <ErrorText text={err} />
    </div>
  );
}
