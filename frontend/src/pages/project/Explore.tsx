import { useState } from 'react';
import { api, P } from '../../api';
import { Badge, Card, Empty, Field, JobButton, useData } from '../../components';
import type { TabProps } from '../Project';

export default function Explore({ project, reload }: TabProps) {
  const { data: pages, reload: reloadPages } = useData<any[]>(`${P(project.id)}/pages`);
  const [f, setF] = useState({ url: project.app_url, max_pages: 25, fill_forms: true, submit_forms: false });
  const [open, setOpen] = useState<number | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const refresh = () => {
    reloadPages();
    reload();
  };
  if (project.app_type === 'api') return <Empty>This project tests APIs only. Exploration is for web screens.</Empty>;
  return (
    <>
      <Card title="Explore the application">
        <p className="muted small">
          A real browser signs in with the stored test account (or asks you), records every screen, ranks locators and captures network calls. It only visits allowlisted environments, stops on CAPTCHA, stops after the set number of failed logins and never clicks delete, pay or submit-order style actions unless the environment allows it. Screenshots mask password and OTP fields.
        </p>
        <div className="grid3">
          <Field label="Start URL">
            <input value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
          </Field>
          <Field label="Most pages to visit">
            <input type="number" min={1} max={60} value={f.max_pages} onChange={(e) => setF({ ...f, max_pages: Math.min(60, Math.max(1, Number(e.target.value) || 1)) })} />
          </Field>
          <div>
            <label className="inline small">
              <input type="checkbox" checked={f.fill_forms} onChange={(e) => setF({ ...f, fill_forms: e.target.checked })} /> Fill forms with safe sample data
            </label>
            <label className="inline small">
              <input type="checkbox" checked={f.submit_forms} onChange={(e) => setF({ ...f, submit_forms: e.target.checked })} /> Submit forms to capture API calls
            </label>
          </div>
        </div>
        <JobButton
          label="Start exploration"
          resume={{ projectId: project.id, kind: "exploration" }}
          start={(c) => api.post(`${P(project.id)}/explore`, { ...f, confirmed: c })}
          onDone={(j) => {
            setNotes([...(j.result?.notes || []), ...(j.result?.warnings || [])]);
            refresh();
          }}
        />
        {notes.length > 0 && (
          <div className="notice amber" style={{ marginTop: 8 }}>
            {notes.map((n) => (
              <div key={n}>{n}</div>
            ))}
          </div>
        )}
        {pages && pages.length > 0 && (
          <div className="notice small" style={{ marginTop: 8 }}>
            No requirement documents? Turn the explored pages into requirements (labelled DERIVED). Review and approve them in the Requirements tab, then generate test cases and scripts as usual.
            <div style={{ marginTop: 6 }}>
              <JobButton label="Generate requirements from these pages" resume={{ projectId: project.id, kind: "requirements_exploration" }} start={(c) => api.post(`${P(project.id)}/requirements/generate?source=exploration`, { confirmed: c })} onDone={() => setNotes(['Requirements created. Open the Requirements tab to review and approve them.'])} />
            </div>
          </div>
        )}
        {project.settings?.login_flow && <p className="small ok">Sign-in steps recorded. Generated tests sign in with credentials from environment variables.</p>}
      </Card>
      <Card title={`Page objects (${pages?.length || 0})`}>
        {pages && pages.length === 0 && <Empty>No pages yet. Run the exploration.</Empty>}
        {pages?.map((po) => (
          <div key={po.id} className="card">
            <div className="row">
              <strong>{po.name}</strong>
              <span className="small muted">{po.url}</span>
              <span className="chip">
                {po.checks.unique} of {po.checks.total} locators unique
              </span>
              {po.network?.length > 0 && <span className="chip">{po.network.length} API calls</span>}
              <span className="spacer" />
              <button className="small" onClick={() => setOpen(open === po.id ? null : po.id)}>
                {open === po.id ? 'Hide' : 'Details'}
              </button>
            </div>
            {open === po.id && (
              <div className="grid2" style={{ marginTop: 10 }}>
                <div>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Element</th>
                          <th>Kind</th>
                          <th>Locator</th>
                          <th>API field</th>
                        </tr>
                      </thead>
                      <tbody>
                        {po.elements.map((e: any, i: number) => (
                          <tr key={i}>
                            <td>
                              {e.name}
                              {e.sensitive && <> <Badge value="sensitive" /></>}
                              {e.irreversible && <> <Badge value="irreversible" /></>}
                            </td>
                            <td className="small">{e.kind}{e.data_type ? ` (${e.data_type})` : ''}</td>
                            <td className="small">
                              <code>
                                {e.locator.strategy}: {e.locator.value}
                              </code>
                              {e.locator.unique === false && <div className="warn-text">Not unique</div>}
                            </td>
                            <td className="small">{e.api_name || ''}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <h3 style={{ marginTop: 12 }}>Generated page object</h3>
                  <pre>{po.code}</pre>
                </div>
                <div>{po.checks.screenshot && <img className="shot" alt={`Screenshot of ${po.name}`} src={`${P(project.id)}/pages/${po.id}/screenshot`} />}</div>
              </div>
            )}
          </div>
        ))}
      </Card>
    </>
  );
}
