import { useEffect, useMemo, useState } from 'react';
import { api, P } from '../../api';
import { Badge, Card, Empty, Gate, JobButton, UploadButton, useData } from '../../components';
import type { TabProps } from '../Project';

export default function Requirements({ project, reload }: TabProps) {
  const url = `${P(project.id)}/requirements`;
  const { data: reqs, reload: reloadReqs } = useData<any[]>(url);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [filter, setFilter] = useState({ kind: '', status: '', text: '' });
  const [editing, setEditing] = useState<any | null>(null);
  const [msg, setMsg] = useState('');
  const refresh = () => {
    reloadReqs();
    reload();
  };
  const shown = useMemo(
    () => (reqs || []).filter((r) => (!filter.kind || r.kind === filter.kind) && (!filter.status || r.status === filter.status) && (!filter.text || `${r.key} ${r.title} ${r.description}`.toLowerCase().includes(filter.text.toLowerCase()))),
    [reqs, filter],
  );
  useEffect(() => setSel(new Set()), [filter]); // rows that are no longer on screen must not be changed
  const [compare, setCompare] = useState<number | null>(null);
  const waiting = (reqs || []).filter((r) => r.proposed?.title);
  const choose = async (r: any, use: 'new' | 'mine') => {
    await api.post(`${url}/${r.id}/proposed`, { use });
    setCompare(null);
    refresh();
  };
  const bulk = async (status: string) => {
    await api.post(`${url}/status`, { ids: [...sel], status });
    setSel(new Set());
    refresh();
  };
  const toggle = (id: number) => {
    const s = new Set(sel);
    s.has(id) ? s.delete(id) : s.add(id);
    setSel(s);
  };
  const g1 = project.state!.G1;
  return (
    <>
      <Gate name="G1 Requirements approval" passed={g1.passed}>
        {g1.approved} approved, {g1.pending} still draft. Requirements derived from code are labelled DERIVED and need a subject matter expert to approve them before they are used.
      </Gate>
      <div style={{ height: 12 }} />
      <Card
        title="Generate"
        actions={
          <>
            <JobButton label="From documents" resume={{ projectId: project.id, kind: "requirements_documents" }} start={(c) => api.post(`${url}/generate?source=documents`, { confirmed: c })} onDone={refresh} />
            <JobButton label="From app exploration (DERIVED)" resume={{ projectId: project.id, kind: "requirements_exploration" }} primary={false} start={(c) => api.post(`${url}/generate?source=exploration`, { confirmed: c })} onDone={refresh} />
            <JobButton label="Derive from code (DERIVED)" resume={{ projectId: project.id, kind: "requirements_code" }} primary={false} start={(c) => api.post(`${url}/generate?source=code`, { confirmed: c })} onDone={refresh} />
          </>
        }
      >
        <div className="row small">
          <span className="muted">Download as Word:</span>
          <a href={`${url}/document/requirement`}>Requirements (BRD)</a>
          <a href={`${url}/document/business_rule`}>Business rules</a>
          <a href={`${url}/document/pricing_rule`}>Pricing specification</a>
          <span className="spacer" />
          <a href={`${url}/review.xlsx`}>
            <button className="small">Export for review (Excel)</button>
          </a>
          <UploadButton url={`${url}/review`} label="Import review decisions" accept=".xlsx" onDone={(r) => { setMsg(`Imported: ${JSON.stringify(r.summary || r)}`); refresh(); }} />
        </div>
        {msg && <div className="small ok">{msg}</div>}
      </Card>
      <Card
        title={`Requirements (${shown.length})`}
        actions={
          <>
            <input style={{ width: 200 }} placeholder="Search" value={filter.text} onChange={(e) => setFilter({ ...filter, text: e.target.value })} aria-label="Search requirements" />
            <select style={{ width: 150 }} value={filter.kind} onChange={(e) => setFilter({ ...filter, kind: e.target.value })} aria-label="Filter by kind">
              <option value="">All kinds</option>
              <option value="requirement">Requirements</option>
              <option value="business_rule">Business rules</option>
              <option value="pricing_rule">Pricing rules</option>
            </select>
            <select style={{ width: 130 }} value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })} aria-label="Filter by status">
              <option value="">All statuses</option>
              <option value="draft">Draft</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </select>
            <button disabled={!sel.size} onClick={() => bulk('approved')}>
              Approve {sel.size || ''}
            </button>
            <button disabled={!sel.size} onClick={() => bulk('rejected')}>
              Reject
            </button>
          </>
        }
      >
        {waiting.length > 0 && (
          <div className="notice amber">
            The source now words {waiting.length} approved or edited requirements differently. Your wording stays in use until you choose. Open New wording on the row to compare.
          </div>
        )}
        {reqs && reqs.length === 0 && <Empty>No requirements yet. Generate them from documents, derive them from code, or explore the app first (Exploration tab) and click From app exploration.</Empty>}
        {shown.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>
                    <input type="checkbox" aria-label="Select all" checked={shown.length > 0 && sel.size === shown.length} onChange={(e) => setSel(e.target.checked ? new Set(shown.map((r) => r.id)) : new Set())} />
                  </th>
                  <th>ID</th>
                  <th>Kind</th>
                  <th>Title</th>
                  <th>Source</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <input type="checkbox" aria-label={`Select ${r.key}`} checked={sel.has(r.id)} onChange={() => toggle(r.id)} />
                    </td>
                    <td>
                      <code>{r.key}</code>
                    </td>
                    <td>
                      <Badge value={r.kind} />
                    </td>
                    <td>
                      {r.derived && <span className="badge amber">DERIVED</span>} {r.title}
                      {r.details?.table && <div className="small muted">Table with {r.details.table.length - 1} rows</div>}
                      {r.proposed?.title && (
                        <div>
                          <Badge value="new_wording_waiting" />{' '}
                          <button className="link" onClick={() => setCompare(compare === r.id ? null : r.id)}>
                            New wording
                          </button>
                          {compare === r.id && (
                            <div className="notice small">
                              <strong>Now:</strong> {r.title}. {r.description}
                              <br />
                              <strong>New:</strong> {r.proposed.title}. {r.proposed.description}
                              <div className="row" style={{ marginTop: 6 }}>
                                <button className="small" onClick={() => choose(r, 'new')}>
                                  Use the new wording
                                </button>
                                <button className="small" onClick={() => choose(r, 'mine')}>
                                  Keep mine
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                      {r.derived && <div className="small muted">Confidence {Math.round((r.confidence || 0) * 100)}%</div>}
                    </td>
                    <td className="small muted">{r.source_ref}</td>
                    <td>
                      <Badge value={r.status} />
                    </td>
                    <td>
                      <button className="link" onClick={() => setEditing({ ...r })}>
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {editing && (
        <Card title={`Edit ${editing.key}`}>
          <label className="field">
            <span>Title</span>
            <input value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} />
          </label>
          <label className="field">
            <span>Description</span>
            <textarea value={editing.description} onChange={(e) => setEditing({ ...editing, description: e.target.value })} />
          </label>
          <div className="grid3">
            <label className="field">
              <span>Module</span>
              <input value={editing.module} onChange={(e) => setEditing({ ...editing, module: e.target.value })} />
            </label>
            <label className="field">
              <span>Feature</span>
              <input value={editing.feature} onChange={(e) => setEditing({ ...editing, feature: e.target.value })} />
            </label>
            <label className="field">
              <span>Status</span>
              <select value={editing.status} onChange={(e) => setEditing({ ...editing, status: e.target.value })}>
                <option value="draft">Draft</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
              </select>
            </label>
          </div>
          <div className="row">
            <button
              className="primary"
              onClick={async () => {
                const { title, description, module, feature, status } = editing;
                await api.put(`${url}/${editing.id}`, { title, description, module, feature, status });
                setEditing(null);
                refresh();
              }}
            >
              Save
            </button>
            <button onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </Card>
      )}
    </>
  );
}
