import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, P } from '../../api';
import { Badge, Card, Empty, Gate, JobButton, UploadButton, useData } from '../../components';
import type { TabProps } from '../Project';

export default function TestCases({ project, reload }: TabProps) {
  const url = `${P(project.id)}/testcases`;
  const { data: cases, reload: reloadCases } = useData<any[]>(url);
  const { data: cov, reload: reloadCov } = useData<any>(`${P(project.id)}/coverage`);
  const [filter, setFilter] = useState({ type: '', decision: '', text: '' });
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [open, setOpen] = useState<any | null>(null);
  const [msg, setMsg] = useState('');
  const refresh = () => {
    reloadCases();
    reloadCov();
    reload();
  };
  const types = useMemo(() => [...new Set((cases || []).map((c) => c.test_type))].sort(), [cases]);
  const shown = useMemo(
    () =>
      (cases || []).filter(
        (c) =>
          (!filter.type || c.test_type === filter.type) &&
          (!filter.decision || (filter.decision === 'none' ? !c.decision : c.decision === filter.decision)) &&
          (!filter.text || `${c.key} ${c.title} ${c.requirement_key}`.toLowerCase().includes(filter.text.toLowerCase())),
      ),
    [cases, filter],
  );
  useEffect(() => setSel(new Set()), [filter]); // rows that are no longer on screen must not be changed
  const decide = async (ids: number[], decision: string) => {
    await api.post(`${url}/decision`, { ids, decision });
    setSel(new Set());
    refresh();
  };
  const g2 = project.state!.G2;
  return (
    <>
      <Gate name="G2 Test case approval" passed={g2.passed}>
        {g2.decided} of {g2.total} have a decision. Every case needs Approve, Modify or Reject before scripts are generated.
      </Gate>
      <div style={{ height: 12 }} />
      <Card
        title="Design and review"
        actions={
          <>
            <JobButton label="Generate test cases" resume={{ projectId: project.id, kind: "test_design" }} disabled={!project.state!.G1.approved} title={project.state!.G1.approved ? '' : 'Approve requirements first (G1)'} start={(c) => api.post(`${url}/generate`, { confirmed: c })} onDone={refresh} />
            {cases && cases.length > 0 ? (
              <a href={`${url}/export.xlsx`}>
                <button>Export to Excel ({cases.length})</button>
              </a>
            ) : (
              <button disabled title="There are no test cases yet. Generate them first.">Export to Excel</button>
            )}
            <UploadButton url={`${url}/review`} label="Import reviewed Excel" accept=".xlsx" onDone={(r) => { setMsg(`Imported decisions: ${Object.entries(r).map(([k, v]) => `${k} ${v}`).join(', ')}`); refresh(); }} />
          </>
        }
      >
        <p className="muted small">
          Cases use equivalence partitioning, boundary values, decision tables and state transitions, plus security, usability, accessibility, compatibility, performance and data integrity checks per module. Pricing cases use the rate manual as the oracle. The export has a Decision dropdown for the reviewer.
        </p>
        {msg && <div className="small ok">{msg}</div>}
        {cov && (
          <div className="grid3" style={{ marginTop: 8 }}>
            <div>
              <div className="stat">{cov.coverage_pct}%</div>
              <div className="muted small">
                requirement coverage ({cov.covered} of {cov.requirements})
              </div>
            </div>
            <div>
              <div className="stat">{cov.test_cases}</div>
              <div className="muted small">approved test cases</div>
            </div>
            <div className="chips">
              {Object.entries(cov.by_type || {})
                .filter(([, v]) => (v as number) > 0)
                .map(([k, v]) => (
                  <span key={k} className="chip">
                    {k} {String(v)}
                  </span>
                ))}
            </div>
          </div>
        )}
        {cov?.uncovered?.length > 0 && <div className="notice amber" style={{ marginTop: 8 }}>Not covered yet: {cov.uncovered.join(', ')}</div>}
      </Card>
      {project.state!.G2.passed && project.state!.scan.status !== 'not_needed' && (
        <div className={`notice ${project.state!.scan.status === 'done' ? '' : 'amber'}`}>
          {{
            running: 'The dev repo scan started by itself and is checking the approved test cases.',
            review: `The dev repo scan found ${project.state!.scan.open_issues} issue(s) that need your decision.`,
            failed: 'The dev repo scan did not finish.',
            waiting: project.state!.scan.message || 'The dev repo scan has not run yet.',
            done: 'The dev repo scan is finished.',
          }[project.state!.scan.status as string]}{' '}
          <Link to={`/projects/${project.id}/automation`}>Open Automation</Link>
        </div>
      )}
      <Card
        title={`Test cases (${shown.length})`}
        actions={
          <>
            <input style={{ width: 180 }} placeholder="Search" value={filter.text} onChange={(e) => setFilter({ ...filter, text: e.target.value })} aria-label="Search test cases" />
            <select style={{ width: 170 }} value={filter.type} onChange={(e) => setFilter({ ...filter, type: e.target.value })} aria-label="Filter by type">
              <option value="">All types</option>
              {types.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
            <select style={{ width: 140 }} value={filter.decision} onChange={(e) => setFilter({ ...filter, decision: e.target.value })} aria-label="Filter by decision">
              <option value="">All decisions</option>
              <option value="none">No decision</option>
              <option>Approve</option>
              <option>Modify</option>
              <option>Reject</option>
            </select>
            <button disabled={!sel.size} onClick={() => decide([...sel], 'Approve')}>
              Approve {sel.size || ''}
            </button>
            <button disabled={!sel.size} onClick={() => decide([...sel], 'Reject')}>
              Reject
            </button>
          </>
        }
      >
        {cases && cases.length === 0 && <Empty>No test cases yet.</Empty>}
        {shown.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>
                    <input type="checkbox" aria-label="Select all" checked={sel.size === shown.length} onChange={(e) => setSel(e.target.checked ? new Set(shown.map((c) => c.id)) : new Set())} />
                  </th>
                  <th>ID</th>
                  <th>Req</th>
                  <th>Title</th>
                  <th>Type</th>
                  <th>Priority</th>
                  <th>Auto</th>
                  <th>Decision</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <input type="checkbox" aria-label={`Select ${c.key}`} checked={sel.has(c.id)} onChange={() => { const s = new Set(sel); s.has(c.id) ? s.delete(c.id) : s.add(c.id); setSel(s); }} />
                    </td>
                    <td>
                      <code>{c.key}</code>
                    </td>
                    <td className="small">{c.requirement_key}</td>
                    <td>
                      <button className="link" style={{ textAlign: 'left' }} onClick={() => setOpen(c)}>
                        {c.derived && <span className="badge amber">DERIVED</span>} {c.title}
                      </button>
                    </td>
                    <td className="small">{c.test_type}</td>
                    <td className="small">{c.priority}</td>
                    <td className="small">{c.automation_candidate ? 'Yes' : 'No'}</td>
                    <td>
                      <select value={c.decision} onChange={(e) => decide([c.id], e.target.value)} aria-label={`Decision for ${c.key}`} style={{ width: 120 }}>
                        <option value="">Choose</option>
                        <option>Approve</option>
                        <option>Modify</option>
                        <option>Reject</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {open && <CaseDetail key={open.id} c={open} url={url} onClose={() => setOpen(null)} onSaved={refresh} />}
    </>
  );
}

function CaseDetail({ c, url, onClose, onSaved }: { c: any; url: string; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ title: c.title, preconditions: c.preconditions, test_data: c.test_data, expected: c.expected, comments: c.comments, priority: c.priority });
  return (
    <Card title={`${c.key}: ${c.title}`} actions={<button className="link" onClick={onClose}>Close</button>}>
      <div className="row small" style={{ marginBottom: 8 }}>
        <Badge value={c.test_type} /> <span className="chip">{c.technique}</span> <span className="muted">Requirement {c.requirement_key}</span>
      </div>
      <label className="field">
        <span>Title</span>
        <input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
      </label>
      <label className="field">
        <span>Preconditions</span>
        <textarea value={f.preconditions} onChange={(e) => setF({ ...f, preconditions: e.target.value })} />
      </label>
      <div>
        <strong className="small">Steps</strong>
        <ol className="steps">
          {(c.steps || []).map((s: any, i: number) => (
            <li key={i}>
              {s.action} <span className="muted">Expected: {s.expected}</span>
            </li>
          ))}
        </ol>
      </div>
      <label className="field">
        <span>Test data</span>
        <textarea value={f.test_data} onChange={(e) => setF({ ...f, test_data: e.target.value })} />
      </label>
      <label className="field">
        <span>Expected result</span>
        <textarea value={f.expected} onChange={(e) => setF({ ...f, expected: e.target.value })} />
      </label>
      <label className="field">
        <span>Reviewer comments</span>
        <textarea value={f.comments} onChange={(e) => setF({ ...f, comments: e.target.value })} />
      </label>
      <div className="row">
        <button
          className="primary"
          onClick={async () => {
            await api.put(`${url}/${c.id}`, { ...f, decision: 'Modify' });
            onSaved();
            onClose();
          }}
        >
          Save as Modify
        </button>
        <button onClick={onClose}>Cancel</button>
      </div>
    </Card>
  );
}
