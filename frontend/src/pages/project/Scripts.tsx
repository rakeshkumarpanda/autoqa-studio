import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, P } from '../../api';
import { Badge, Card, Empty, ErrorText, Gate, JobButton, useData } from '../../components';
import type { TabProps } from '../Project';

export default function Scripts({ project, reload }: TabProps) {
  const url = `${P(project.id)}/scripts`;
  const { data: scripts, reload: reloadScripts } = useData<any[]>(url);
  const [open, setOpen] = useState<any | null>(null);
  const [pr, setPr] = useState({ title: 'AutoQA Studio: generated page objects and tests', branch: '' });
  const [prResult, setPrResult] = useState<{ url: string; branch: string } | null>(null);
  const [err, setErr] = useState('');
  const [dry, setDry] = useState<any>(null);
  const [diff, setDiff] = useState<{ id: number; text: string } | null>(null);
  const refresh = () => {
    reloadScripts();
    reload();
  };
  const groups = useMemo(() => {
    const g: Record<string, any[]> = {};
    (scripts || []).forEach((s) => (g[s.kind] = g[s.kind] || []).push(s));
    return g;
  }, [scripts]);
  const failing = (scripts || []).filter((s) => s.quality?.syntax && !s.quality.syntax.ok);
  const waiting = (scripts || []).filter((s) => s.quality?.pending_code != null);
  const gone = (scripts || []).filter((s) => s.quality?.no_longer_generated);
  const notVerified = (scripts || []).reduce((n, s) => n + Object.keys(s.quality?.not_verified || {}).length, 0);
  const compare = async (s: any) => {
    if (diff?.id === s.id) return setDiff(null);
    setErr('');
    try {
      setDiff({ id: s.id, text: (await api.get(`${url}/${s.id}/diff`)).diff });
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const choose = async (s: any, use: 'new' | 'mine') => {
    setErr('');
    try {
      await api.post(`${url}/${s.id}/version`, { use });
      setDiff(null);
      setOpen(null);
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const g4 = project.state!.G4;
  const own = !!project.state!.automation?.mode;
  const openPr = async () => {
    setErr('');
    try {
      setPrResult(await api.post(`${url}/pull-request`, pr));
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <>
      <Gate name="G4 Script review" passed={g4.passed}>
        Review the page objects and scripts, then approve them here or open a pull request to the QA repo for code review.
      </Gate>
      <div style={{ height: 12 }} />
      <Card
        title="Generate scripts"
        actions={
          <>
            {!own && <JobButton
              label="Generate scripts"
              resume={{ projectId: project.id, kind: "script_generation" }}
              disabled={!project.state!.G2.passed || !project.state!.G3.passed}
              title={!project.state!.G2.passed ? 'Finish the test case review first (G2)' : !project.state!.G3.passed ? 'Confirm the framework first (G3)' : ''}
              start={(c) => api.post(`${url}/generate`, { confirmed: c })}
              onDone={(j) => {
                setDry(j.result?.dry_run || null);
                refresh();
              }}
            />}
            <a href={`${url}/download`}>
              <button disabled={!scripts?.length}>Download as zip</button>
            </a>
            <button disabled={!scripts?.length} onClick={async () => { await api.post(`${url}/approve`); refresh(); }}>
              Approve all drafts
            </button>
          </>
        }
      >
        <p className="muted small">Each file passes a syntax check, then the whole suite gets a dry run (collect or compile) before review. Only approved test cases become scripts. API tests come from the Postman collection with secrets read from environment variables.</p>
        {own && (
          <div className="notice">
            This project has its own automation repository. Scripts are written, run and pushed on the <Link to={`/projects/${project.id}/automation`}>Automation</Link> tab.
          </div>
        )}
        {dry && (
          <div className={`notice ${dry.ok ? '' : 'amber'}`}>
            Dry run {dry.ran ? (dry.ok ? 'passed' : 'failed') : 'skipped'}: <code>{dry.command}</code>
          </div>
        )}
        {notVerified > 0 && (
          <div className="notice">
            {notVerified} test cases are marked Not verified, because no automatic check can prove their expected result. They are skipped with the reason and never counted as passed.
          </div>
        )}
        {failing.length > 0 && <div className="notice amber">{failing.length} files failed the syntax check. Open them below to see why.</div>}
      </Card>
      {(waiting.length > 0 || gone.length > 0) && (
        <Card title="Files you edited">
          {waiting.length > 0 && <p className="muted small">You edited these files, so your version stays in use. A newer generated version is waiting. Look at the differences, then choose one.</p>}
          {waiting.map((s) => (
            <div key={s.id} style={{ marginBottom: 10 }}>
              <div className="row">
                <code>{s.path}</code>
                <span className="spacer" />
                <button className="small" onClick={() => compare(s)}>
                  {diff?.id === s.id ? 'Hide differences' : 'View differences'}
                </button>
                <button className="small" onClick={() => choose(s, 'new')}>
                  Use the new version
                </button>
                <button className="small" onClick={() => choose(s, 'mine')}>
                  Keep mine
                </button>
              </div>
              {diff?.id === s.id && <pre>{diff!.text}</pre>}
            </div>
          ))}
          {gone.length > 0 && (
            <p className="muted small">
              Kept because you edited them, although the generator no longer makes them: {gone.map((s) => s.path).join(', ')}
            </p>
          )}
          <ErrorText text={err} />
        </Card>
      )}
      {!own && <Card title="Pull request to the QA repo">
        <div className="row">
          <input style={{ flex: 2, minWidth: 260 }} value={pr.title} onChange={(e) => setPr({ ...pr, title: e.target.value })} aria-label="Pull request title" />
          <input style={{ width: 220 }} placeholder="Branch (optional)" value={pr.branch} onChange={(e) => setPr({ ...pr, branch: e.target.value })} aria-label="Branch name" />
          <button className="primary" disabled={!scripts?.length || !project.state!.inputs.qa_repo} title={project.state!.inputs.qa_repo ? '' : 'Add a QA repo on Inputs'} onClick={openPr}>
            Open pull request
          </button>
        </div>
        <ErrorText text={err} />
        {prResult && (
          <p className="ok">
            Pull request opened on branch {prResult.branch}: <a href={prResult.url} target="_blank" rel="noreferrer">{prResult.url}</a>
          </p>
        )}
      </Card>}
      {scripts && scripts.length === 0 && <Empty>No scripts yet.</Empty>}
      {Object.entries(groups).map(([kind, files]) => (
        <Card key={kind} title={`${kind} files (${files.length})`}>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>File</th>
                  <th>Test cases</th>
                  <th>Syntax</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {files.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <button className="link" onClick={() => setOpen(open?.id === s.id ? null : s)}>
                        {s.path}
                      </button>
                    </td>
                    <td className="small">
                      {(s.test_case_keys || []).length || ''}
                      {Object.keys(s.quality?.not_verified || {}).length > 0 && <span className="muted">, {Object.keys(s.quality.not_verified).length} not verified</span>}
                    </td>
                    <td>{s.quality?.syntax ? <Badge value={s.quality.syntax.ok ? 'ok' : 'failed'} /> : ''}</td>
                    <td>
                      <Badge value={s.status} /> {s.quality?.pending_code != null ? <Badge value="new_version_waiting" /> : s.quality?.edited && <Badge value="edited" />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {open && files.some((s) => s.id === open.id) && (
            <>
              {open.quality?.syntax && !open.quality.syntax.ok && <div className="error">{open.quality.syntax.message}</div>}
              {Object.entries(open.quality?.not_verified || {}).map(([k, why]) => (
                <div className="small muted" key={k}>
                  {k} is not verified: {String(why)}
                </div>
              ))}
              <pre>{open.code}</pre>
            </>
          )}
        </Card>
      ))}
    </>
  );
}
