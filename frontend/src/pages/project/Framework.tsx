import { useEffect, useState } from 'react';
import { api, P } from '../../api';
import { Badge, Card, ErrorText, Field, Gate, JobStatus, useData, useJob } from '../../components';
import type { TabProps } from '../Project';

export default function Framework({ project, reload }: TabProps) {
  const url = `${P(project.id)}/framework`;
  const { data: fp, reload: reloadFp } = useData<any>(url);
  const [wiz, setWiz] = useState(false);
  const [err, setErr] = useState('');
  const refresh = () => {
    reloadFp();
    reload();
  };
  const confirm = async () => {
    setErr('');
    try {
      await api.post(`${url}/confirm`);
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const d = fp?.data || {};
  const own = ['repo', 'folder'].includes(project.state!.automation?.mode || '') && fp?.source === 'repo';
  const rules = d.rules;
  const { job, track } = useJob(refresh, { projectId: project.id, kind: 'framework_read' });
  const again = async () => {
    setErr('');
    try {
      track((await api.post(`${P(project.id)}/automation/read`)).job_id);
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <>
      <Gate name="G3 Framework confirmation" passed={project.state!.G3.passed}>
        Confirm the framework AutoQA Studio will write code for. With your own automation repository or folder, this is what was found in it. Without one, choose a new framework in the wizard.
      </Gate>
      <div style={{ height: 12 }} />
      {fp ? (
        <Card
          title={`Framework profile (${fp.source === 'repo' ? 'read from your framework' : 'new framework'})`}
          actions={
            <>
              {fp.confirmed ? <Badge value="confirmed" /> : <button className="primary" onClick={confirm}>Confirm framework</button>}
              {own ? <button onClick={again}>Read the framework again</button> : <button onClick={() => setWiz(!wiz)}>{wiz ? 'Close wizard' : 'Choose a different framework'}</button>}
            </>
          }
        >
          <dl className="kv">
            <dt>Tool</dt>
            <dd>{d.tool || 'API only'}</dd>
            <dt>Language</dt>
            <dd>{d.language}</dd>
            <dt>Build tool</dt>
            <dd>{d.build_tool}</dd>
            <dt>Test runner</dt>
            <dd>{d.runner}</dd>
            <dt>API library</dt>
            <dd>{d.api_library || 'None'}</dd>
            {d.base_package && (
              <>
                <dt>Base package</dt>
                <dd>{d.base_package}</dd>
              </>
            )}
            <dt>Locator order</dt>
            <dd>{(d.locator_strategy || []).join(', ')}</dd>
            <dt>Naming</dt>
            <dd>{Object.entries(d.naming || {}).map(([k, v]) => `${k}: ${v}`).join(', ')}</dd>
            {(d.base_classes || []).length > 0 && (
              <>
                <dt>Base classes</dt>
                <dd>{d.base_classes.map((b: any) => b.name).join(', ')}</dd>
              </>
            )}
            {(d.utilities || []).length > 0 && (
              <>
                <dt>Utilities reused</dt>
                <dd>{d.utilities.map((b: any) => b.name).slice(0, 12).join(', ')}</dd>
              </>
            )}
            {(d.page_objects || []).length > 0 && (
              <>
                <dt>Page objects found</dt>
                <dd>
                  {d.page_objects.length}: {d.page_objects.slice(0, 12).join(', ')}
                </dd>
              </>
            )}
          </dl>
          {own && rules && (
            <>
              <h4>Written coding rules</h4>
              {rules.documents.length === 0 ? (
                <p className="muted small">No written rules were found, so the style of the existing code is followed. You can add a document with "Add coding standards" on the Inputs tab, then read the framework again.</p>
              ) : (
                <p className="small">Read from: {rules.documents.join(', ')}</p>
              )}
              {rules.written.length > 0 && (
                <ul className="small">
                  {rules.written.map((r: any, i: number) => (
                    <li key={i}>{r.rule}: {r.value} <span className="muted">({r.source})</span></li>
                  ))}
                </ul>
              )}
              {rules.differences.length > 0 && (
                <div className="notice amber">
                  <div>The existing code differs from the written rules here. New code follows the written rules.</div>
                  <ul className="small">
                    {rules.differences.map((r: any, i: number) => (
                      <li key={i}>{r.rule}: the rule says {r.written}, the code uses {r.code} <span className="muted">({r.source})</span></li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
          {job && <JobStatus job={job} />}
          <ErrorText text={err} />
          {fp.source !== 'repo' && <p className="muted small">New frameworks include a STANDARDS.md guide, a sign-in helper, OTP providers (manual, TOTP, mailbox) and JUnit XML reporting.</p>}
        </Card>
      ) : (
        !wiz && (
          <Card title="No framework yet">
            <p className="muted">Add a QA repo on Inputs to analyse your existing framework, or start the wizard to create a new one.</p>
            <button className="primary" onClick={() => setWiz(true)}>
              Start the framework wizard
            </button>
          </Card>
        )
      )}
      {wiz && <Wizard project={project} onSaved={() => { setWiz(false); refresh(); }} />}
    </>
  );
}

const L = (labels: Record<string, string>, k: string) => labels?.[k] || k;

function Wizard({ project, onSaved }: { project: TabProps['project']; onSaved: () => void }) {
  const [f, setF] = useState({ tool: '', language: '', build_tool: '', runner: '', api_library: '', base_package: 'com.specpilot.qa' });
  const [opts, setOpts] = useState<any>({});
  const [err, setErr] = useState('');
  const apiOnly = project.app_type === 'api';
  useEffect(() => {
    const q = new URLSearchParams({ app_type: project.app_type });
    if (f.tool) q.set('tool', f.tool);
    if (f.language) q.set('language', f.language);
    api.get(`/api/wizard/options?${q}`).then(setOpts).catch((e) => setErr(e.message));
  }, [f.tool, f.language, project.app_type]);
  useEffect(() => {
    // Pick the first valid choice when the options change.
    setF((x) => ({
      ...x,
      build_tool: opts.build?.includes(x.build_tool) ? x.build_tool : opts.build?.[0] || '',
      runner: opts.runner?.includes(x.runner) ? x.runner : opts.runner?.[0] || '',
      api_library: opts.api?.includes(x.api_library) ? x.api_library : (project.app_type !== 'web' || opts.api_required) && opts.api ? opts.api[0] : '',
    }));
  }, [opts, project.app_type]);
  const save = async () => {
    setErr('');
    if (!apiOnly && !f.tool) return setErr('Choose a tool.');
    if (!f.language) return setErr('Choose a language.');
    if (f.language === 'java' && !/^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(f.base_package)) return setErr('The base package must look like com.company.qa');
    try {
      await api.post(`${P(project.id)}/framework/wizard`, f);
      onSaved();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const labels = opts.labels || {};
  return (
    <Card title="New framework wizard">
      <p className="muted small">Only valid combinations are offered. For example, Cypress offers JavaScript and TypeScript only.</p>
      {!apiOnly && (
        <p className="muted small">
          Web projects get the same standard framework as the Framework builder: page objects, utilities, browser factory, CI files and
          the themed report. Generated tests go into feature folders inside it. FRAMEWORK_GUIDE.md explains the flow and every utility.
        </p>
      )}
      <div className="grid3">
        {!apiOnly && (
          <Field label="1. Tool">
            <select value={f.tool} onChange={(e) => setF({ ...f, tool: e.target.value, language: '' })}>
              <option value="">Choose</option>
              {(opts.tools || []).map((t: string) => (
                <option key={t} value={t}>
                  {L(labels, t)}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label={apiOnly ? '1. Language' : '2. Language'}>
          <select value={f.language} disabled={!apiOnly && !f.tool} onChange={(e) => setF({ ...f, language: e.target.value })}>
            <option value="">Choose</option>
            {(opts.languages || []).map((t: string) => (
              <option key={t} value={t}>
                {L(labels, t)}
              </option>
            ))}
          </select>
        </Field>
        {opts.build && (
          <>
            <Field label="Build tool">
              <select value={f.build_tool} onChange={(e) => setF({ ...f, build_tool: e.target.value })}>
                {opts.build.map((t: string) => (
                  <option key={t} value={t}>
                    {L(labels, t)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Test runner">
              <select value={f.runner} onChange={(e) => setF({ ...f, runner: e.target.value })}>
                {opts.runner.map((t: string) => (
                  <option key={t} value={t}>
                    {L(labels, t)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={`API library${opts.api_required ? ' (required)' : ''}`}>
              <select value={f.api_library} onChange={(e) => setF({ ...f, api_library: e.target.value })}>
                {project.app_type === 'web' && !opts.api_required && <option value="">None</option>}
                {opts.api.map((t: string) => (
                  <option key={t} value={t}>
                    {L(labels, t)}
                  </option>
                ))}
              </select>
            </Field>
            {f.language === 'java' && (
              <Field label="Base package">
                <input value={f.base_package} onChange={(e) => setF({ ...f, base_package: e.target.value })} />
              </Field>
            )}
          </>
        )}
      </div>
      <ErrorText text={err} />
      <button className="primary" onClick={save} disabled={!f.language}>
        Save framework choice
      </button>
    </Card>
  );
}
