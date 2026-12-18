import { useMemo, useState } from 'react';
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
  const g4 = project.state!.G4;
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
            <JobButton
              label="Generate scripts"
              resume={{ projectId: project.id, kind: "script_generation" }}
              disabled={!project.state!.G2.passed || !project.state!.G3.passed}
              title={!project.state!.G2.passed ? 'Finish the test case review first (G2)' : !project.state!.G3.passed ? 'Confirm the framework first (G3)' : ''}
              start={(c) => api.post(`${url}/generate`, { confirmed: c })}
              onDone={(j) => {
                setDry(j.result?.dry_run || null);
                refresh();
              }}
            />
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
        {dry && (
          <div className={`notice ${dry.ok ? '' : 'amber'}`}>
            Dry run {dry.ran ? (dry.ok ? 'passed' : 'failed') : 'skipped'}: <code>{dry.command}</code>
          </div>
        )}
        {failing.length > 0 && <div className="notice amber">{failing.length} files failed the syntax check. Open them below to see why.</div>}
      </Card>
      <Card title="Pull request to the QA repo">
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
      </Card>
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
                    <td className="small">{(s.test_case_keys || []).length || ''}</td>
                    <td>{s.quality?.syntax ? <Badge value={s.quality.syntax.ok ? 'ok' : 'failed'} /> : ''}</td>
                    <td>
                      <Badge value={s.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {open && files.some((s) => s.id === open.id) && (
            <>
              {open.quality?.syntax && !open.quality.syntax.ok && <div className="error">{open.quality.syntax.message}</div>}
              <pre>{open.code}</pre>
            </>
          )}
        </Card>
      ))}
    </>
  );
}
