import { useState } from 'react';
import { api, P } from '../../api';
import { Badge, Card, Empty, JobButton, UploadButton, useData } from '../../components';
import type { TabProps } from '../Project';

export default function CodeReview({ project, reload }: TabProps) {
  const url = `${P(project.id)}/defects`;
  const { data: defects, reload: reloadDefects } = useData<any[]>(url);
  const [snippet, setSnippet] = useState<{ title: string; text: string } | null>(null);
  const { data: repos } = useData<any[]>(`/api/vcs/projects/${project.id}/repos`);
  const dev = repos?.find((r) => r.role === 'dev');
  const refresh = () => {
    reloadDefects();
    reload();
  };
  const show = async (d: any) => {
    if (!dev || !d.file) return;
    const start = Math.max(1, d.line - 6);
    const r = await api.get(`/api/vcs/projects/${project.id}/repos/${dev.id}/files?path=${encodeURIComponent(d.file)}&start=${start}&end=${d.line + 6}`);
    setSnippet({ title: `${d.file} line ${d.line}`, text: r.text });
  };
  const set = async (d: any, status: string) => {
    await api.put(`${url}/${d.id}`, { status, comments: d.comments || '' });
    refresh();
  };
  return (
    <>
      <Card
        title="Suspected defects"
        actions={
          <>
            <JobButton label="Review the dev code" resume={{ projectId: project.id, kind: "code_review" }} disabled={!dev} title={dev ? '' : 'Add a dev repo first'} start={(c) => api.post(`${url}/review-code`, { confirmed: c })} onDone={refresh} />
            <a href={`${url}/review.xlsx`}>
              <button>Export for review</button>
            </a>
            <UploadButton url={`${url}/review`} label="Import decisions" accept=".xlsx" onDone={refresh} />
          </>
        }
      >
        <p className="muted small">
          Findings are suspected until a person confirms them. Each problem has one record. It turns to fixed when a later run no longer finds it, and to reopened when it comes back. Calculation differences compare approved pricing rules with constants in the code. Security and validation findings follow OWASP categories.
        </p>
        {defects && defects.length === 0 && <Empty>No suspected defects yet.</Empty>}
        {defects && defects.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Finding</th>
                  <th>Category</th>
                  <th>Severity</th>
                  <th>Where</th>
                  <th>Rule</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {defects.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <code>{d.key}</code>
                    </td>
                    <td>
                      {d.title}
                      {(d.seen_count > 1 || d.last_seen) && (
                        <div className="small muted">
                          Seen {d.seen_count || 1} {d.seen_count > 1 ? 'times' : 'time'}
                          {d.last_seen ? `, last in ${d.last_seen}` : ''}
                        </div>
                      )}
                      {(d.evidence || '').length > 220 ? (
                        <details className="small muted">
                          <summary>{d.evidence.slice(0, 160)}...</summary>
                          <div style={{ whiteSpace: 'pre-wrap' }}>{d.evidence}</div>
                        </details>
                      ) : (
                        <div className="small muted">{d.evidence}</div>
                      )}
                    </td>
                    <td>{d.category}</td>
                    <td>
                      <Badge value={d.severity} />
                    </td>
                    <td className="small">
                      {d.file ? (
                        <button className="link" onClick={() => show(d)}>
                          {d.file}:{d.line}
                        </button>
                      ) : (
                        d.source
                      )}
                    </td>
                    <td className="small">{d.rule_ref}</td>
                    <td>
                      <Badge value={d.status} />
                    </td>
                    <td>
                      <div className="row">
                        <button className="small" onClick={() => set(d, 'confirmed')}>
                          Confirm
                        </button>
                        <button className="small" onClick={() => set(d, 'rejected')}>
                          Reject
                        </button>
                        {['confirmed', 'reopened'].includes(d.status) && (
                          <button className="small" onClick={() => set(d, 'fixed')}>
                            Mark fixed
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {snippet && (
        <Card title={snippet.title} actions={<button className="link" onClick={() => setSnippet(null)}>Close</button>}>
          <pre>{snippet.text}</pre>
        </Card>
      )}
    </>
  );
}
