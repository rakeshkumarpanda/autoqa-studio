import { useState } from 'react';
import { api } from '../api';
import { Card, Empty, ErrorText, Field, useData } from '../components';

export default function GitAccountsPage() {
  const { data: providers } = useData<any[]>('/api/vcs/providers');
  const { data: accounts, reload } = useData<any[]>('/api/vcs/accounts');
  const [f, setF] = useState({ provider: 'github', token: '', host: '' });
  const [host, setHost] = useState('https://gitlab.com');
  const [err, setErr] = useState('');
  const addToken = async () => {
    setErr('');
    try {
      await api.post('/api/vcs/tokens', f);
      setF({ ...f, token: '' });
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <>
      <h1>Git accounts</h1>
      <p className="muted">Sign in to read private repos, clone the QA framework and open pull requests. Tokens are stored encrypted and used only for Git calls.</p>
      <Card title="Sign in with OAuth">
        <div className="row">
          {providers?.map((p) =>
            p.oauth_configured ? (
              <a key={p.id} href={`/api/vcs/login/${p.id}${p.id === 'gitlab' ? `?host=${encodeURIComponent(host)}` : ''}`}>
                <button className="primary">Sign in with {p.label}</button>
              </a>
            ) : (
              <button key={p.id} disabled title={`Set SPECPILOT_${p.id.toUpperCase()}_CLIENT_ID and _CLIENT_SECRET on the server. Callback URL: ${p.redirect_uri}`}>
                {p.label} (not set up)
              </button>
            ),
          )}
        </div>
        {providers?.some((p) => p.id === 'gitlab' && p.oauth_configured) && (
          <Field label="GitLab host (self-managed)">
            <input value={host} onChange={(e) => setHost(e.target.value)} />
          </Field>
        )}
        <p className="muted small">An administrator registers AutoQA Studio as an OAuth app with each provider once. Hover a disabled button to see the callback URL to register.</p>
      </Card>
      <Card title="Or add a fine-grained token">
        <div className="grid3">
          <Field label="Provider">
            <select value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value })}>
              <option value="github">GitHub</option>
              <option value="gitlab">GitLab</option>
              <option value="bitbucket">Bitbucket</option>
              <option value="azure">Azure DevOps</option>
            </select>
          </Field>
          <Field label="Token" hint="Give it read access to code and write access to pull requests on the repos you need. Nothing more.">
            <input type="password" autoComplete="off" value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} />
          </Field>
          {(f.provider === 'gitlab' || f.provider === 'azure') && (
            <Field label={f.provider === 'azure' ? 'Organisation URL' : 'Host'}>
              <input value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} placeholder={f.provider === 'azure' ? 'https://dev.azure.com/your-org' : 'https://gitlab.com'} />
            </Field>
          )}
        </div>
        <button className="primary" disabled={f.token.length < 8} onClick={addToken}>
          Check and save token
        </button>
        <ErrorText text={err} />
      </Card>
      <Card title="Connected accounts">
        {accounts && accounts.length === 0 && <Empty>No accounts yet.</Empty>}
        {accounts?.map((a) => (
          <div key={a.id} className="row" style={{ marginBottom: 6 }}>
            <span className="chip">{a.provider}</span> <strong>{a.username}</strong> <span className="small muted">{a.host}</span> <span className="small muted">{a.scopes}</span>
            <button className="link danger" onClick={async () => { await api.del(`/api/vcs/accounts/${a.id}`); reload(); }}>
              Remove
            </button>
          </div>
        ))}
      </Card>
    </>
  );
}
