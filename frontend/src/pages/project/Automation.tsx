import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, P } from '../../api';
import { Badge, Card, ErrorText, Field, JobButton, JobStatus, useData, useJob } from '../../components';
import type { TabProps } from '../Project';
import AutomationRepo from './AutomationRepo';

/** From approved test cases to a reviewed branch: scan, repository, run, review, push. */
export default function Automation({ project, reload }: TabProps) {
  const url = `${P(project.id)}/automation`;
  const { data: a, reload: reloadState } = useData<any>(url);
  const { data: envs } = useData<any[]>(`${P(project.id)}/environments`);
  const [f, setF] = useState({ environment_id: '', install: true, unattended: false });
  const [ready, setReady] = useState(false);
  const refresh = () => {
    reloadState();
    reload();
  };
  if (!a) return <div className="muted">Loading...</div>;
  const base = `/projects/${project.id}`;
  const blockers: { step: string; text: string }[] = a.blockers;
  const at = (step: string) => blockers.find((b) => b.step === step);
  const env = f.environment_id || (envs?.length === 1 ? String(envs[0].id) : '');
  const scanOpen = a.scan.status !== 'not_needed' && a.scan.status !== 'done';
  const finished = a.phase === 'review' || a.phase === 'pushed';
  return (
    <>
      <Card title="Order of work">
        <ol className="flow">
          <FlowStep done={!at('test_cases')} title="Test cases approved" text={at('test_cases')?.text} link={<Link to={`${base}/test-cases`}>Open test cases</Link>} />
          {a.scan.status !== 'not_needed' && <FlowStep done={a.scan.status === 'done'} title="Dev repo scanned" text={at('scan')?.text} />}
          <FlowStep done={!at('setup')} title="Automation repository and branch" text={at('setup')?.text} />
          <FlowStep done={!at('framework')} title="Framework confirmed" text={at('framework')?.text} link={<Link to={`${base}/framework`}>Open framework</Link>} />
          <FlowStep done={finished} title="Scripts written, run and checked for flaky tests" />
          <FlowStep done={a.phase === 'pushed'} title="Report reviewed and branch pushed by you" />
        </ol>
      </Card>
      {a.scan.status !== 'not_needed' && !at('test_cases') && (scanOpen || !ready) && !finished && <Scan project={project} state={a} onChange={refresh} onContinue={() => setReady(true)} />}
      <AutomationRepo project={project} reload={reload} onChange={reloadState} />
      <Card title="Start automation">
        <p className="muted small">
          The branch {a.branch ? <code>{a.branch}</code> : ''} is created first. Then the page objects and tests are written in it and run. Failing tests are repeated, and every test runs once more at the end, so flaky tests and false failures are found. AutoQA Studio then stops and
          waits for your review. Nothing is pushed.
        </p>
        {blockers.length > 0 && a.phase !== 'running' && (
          <div className="notice amber">
            {blockers.map((b) => (
              <div key={b.step + b.text}>{b.text}</div>
            ))}
          </div>
        )}
        <div className="grid3">
          <Field label="Environment">
            <select value={env} onChange={(e) => setF({ ...f, environment_id: e.target.value })}>
              <option value="">Choose</option>
              {envs?.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name} ({e.base_url})
                </option>
              ))}
            </select>
          </Field>
          <div>
            <label className="inline small">
              <input type="checkbox" checked={f.install} onChange={(e) => setF({ ...f, install: e.target.checked })} /> Install dependencies first
            </label>
            <label className="inline small">
              <input type="checkbox" checked={f.unattended} onChange={(e) => setF({ ...f, unattended: e.target.checked })} /> Unattended (do not wait for OTP prompts)
            </label>
          </div>
        </div>
        <JobButton
          label={finished ? 'Write and run again' : 'Start automation'}
          resume={{ projectId: project.id, kind: 'automation' }}
          disabled={blockers.length > 0 || !env}
          title={blockers[0]?.text || (!env ? 'Choose an environment' : '')}
          start={(c) => api.post(`${url}/start`, { ...f, environment_id: Number(env), confirmed: c })}
          onDone={refresh}
        />
      </Card>
      {finished && <Review project={project} state={a} onChange={refresh} />}
    </>
  );
}

function FlowStep({ done, title, text, link }: { done: boolean; title: string; text?: string; link?: React.ReactNode }) {
  return (
    <li className={done ? 'done' : ''}>
      <strong>{title}</strong> <Badge value={done ? 'done' : 'pending'} />
      {text && (
        <div className="small muted">
          {text} {link}
        </div>
      )}
    </li>
  );
}

function Scan({ project, state, onChange, onContinue }: { project: TabProps['project']; state: any; onChange: () => void; onContinue: () => void }) {
  const url = `${P(project.id)}/defects`;
  const { data, reload } = useData<any[]>(url);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const s = state.scan;
  const refresh = () => {
    reload();
    onChange();
  };
  const { job, track } = useJob(refresh, { projectId: project.id, kind: 'dev_scan' });
  const issues = (data || []).filter((d) => d.source === 'code_review' && d.test_case_keys?.length && d.status !== 'fixed');
  const open = issues.filter((d) => ['suspected', 'reopened'].includes(d.status));
  const decide = async (rows: any[], status: string) => {
    setBusy(true);
    setErr('');
    try {
      for (const d of rows) await api.put(`${url}/${d.id}`, { status, comments: d.comments || '' });
    } catch (e) {
      setErr((e as Error).message);
    }
    setBusy(false);
    refresh();
  };
  const start = async () => {
    setErr('');
    try {
      track((await api.post(`${P(project.id)}/automation/scan`)).job_id);
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card
      title="Dev repo scan"
      actions={
        open.length > 1 && (
          <>
            <button disabled={busy} onClick={() => decide(open, 'confirmed')}>
              Confirm all {open.length}
            </button>
            <button disabled={busy} onClick={() => decide(open, 'rejected')}>
              Reject all {open.length}
            </button>
          </>
        )
      }
    >
      <p className="muted small">
        The scan starts by itself when every test case has a decision, and it checks the code against the approved ones. Confirm the real issues and reject the others. A test case with a confirmed issue is still automated with the correct expected result, so it fails until the
        developers fix the issue.
      </p>
      {job && ['queued', 'running', 'waiting', 'failed'].includes(job.status) && <JobStatus job={job} />}
      {(s.status === 'waiting' || s.status === 'failed') && !(job && ['queued', 'running', 'waiting'].includes(job.status)) && (
        <div className="notice amber">
          {s.message || 'The scan has not run yet.'}{' '}
          <button className="small" onClick={start}>
            Scan now
          </button>
        </div>
      )}
      {['review', 'done'].includes(s.status) && (
        <p>
          {s.checked_cases} test cases checked. {s.found === 0 ? 'No issue was found.' : `${s.found} issue(s) found, ${s.open_issues} still need your decision.`}
          {s.left_out > 0 && (
            <span className="muted">
              {' '}
              {s.left_out} finding(s) that belong to no approved test case were left out. To see everything, use <Link to={`/projects/${project.id}/code-review`}>Code review</Link>.
            </span>
          )}
        </p>
      )}
      {issues.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Issue</th>
                <th>Test cases</th>
                <th>Where</th>
                <th>Severity</th>
                <th>Decision</th>
              </tr>
            </thead>
            <tbody>
              {issues.map((d) => (
                <tr key={d.id}>
                  <td>
                    <strong>{d.title}</strong>
                    <div className="small muted">{d.evidence}</div>
                  </td>
                  <td className="small">{d.test_case_keys.join(', ')}</td>
                  <td className="small">{d.file ? `${d.file}:${d.line}` : ''}</td>
                  <td>
                    <Badge value={d.severity} />
                  </td>
                  <td>
                    <div className="row">
                      <Badge value={d.status} />
                      {d.status !== 'confirmed' && (
                        <button className="small" disabled={busy} onClick={() => decide([d], 'confirmed')}>
                          Confirm
                        </button>
                      )}
                      {d.status !== 'rejected' && (
                        <button className="small" disabled={busy} onClick={() => decide([d], 'rejected')}>
                          Reject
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
      <ErrorText text={err} />
      <div className="row" style={{ marginTop: 10 }}>
        <button className="primary" disabled={s.status !== 'done'} title={s.status === 'done' ? '' : 'Decide on every issue first'} onClick={onContinue}>
          Continue
        </button>
      </div>
    </Card>
  );
}

function Review({ project, state: a, onChange }: { project: TabProps['project']; state: any; onChange: () => void }) {
  const url = `${P(project.id)}/automation`;
  const report = `${P(project.id)}/runs/${a.run_id}/report`;
  const [remote, setRemote] = useState('');
  const [pr, setPr] = useState(false);
  const [diff, setDiff] = useState<{ id: number; text: string } | null>(null);
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const attempt = async (work: () => Promise<void>) => {
    setErr('');
    setBusy(true);
    try {
      await work();
    } catch (e) {
      setErr((e as Error).message);
    }
    setBusy(false);
  };
  const show = (c: any) => (diff?.id === c.id ? setDiff(null) : attempt(async () => setDiff({ id: c.id, text: (await api.get(`${url}/changes/${c.id}`)).diff })));
  const review = (c: any, keep: boolean) =>
    attempt(async () => {
      await api.post(`${url}/changes/${c.id}`, { keep });
      onChange();
    });
  const push = () =>
    attempt(async () => {
      if (a.stable === false && !window.confirm('Some tests cannot be trusted yet. Push the branch anyway?')) return;
      setOut(await api.post(`${url}/push`, { url: remote.trim(), open_pr: pr }));
      onChange();
    });
  return (
    <Card
      title="Review and push"
      actions={
        <>
          <a href={report} target="_blank" rel="noreferrer">
            <button className="primary">Open the execution report</button>
          </a>
          <a href={`${report}?download=true`}>
            <button>Download</button>
          </a>
        </>
      }
    >
      {a.stable ? (
        <div className="notice">The tests are stable. No flaky test and no false failure was found. Failures in the report point to the application.</div>
      ) : (
        <div className="notice amber">
          {a.unstable?.length ? `${a.unstable.length} test(s) cannot be trusted yet. Check them in the report before you push.` : 'No test ran, so there is no result to trust yet.'}
          <ul>
            {(a.unstable || []).slice(0, 10).map((u: any) => (
              <li key={u.test} className="small">
                {u.test}. {u.why}
              </li>
            ))}
          </ul>
        </div>
      )}
      {a.changed_files.length > 0 && (
        <>
          <h4>Existing files that were changed</h4>
          <p className="muted small">Each addition is marked with a comment in the file. Undo puts the earlier text back. Run again after an undo, because a test may need the addition.</p>
          {a.changed_files.map((c: any) => (
            <div key={c.id} style={{ marginBottom: 8 }}>
              <div className="row">
                <code>{c.path}</code> <Badge value={c.review} />
                <span className="spacer" />
                <button className="small" disabled={busy} onClick={() => show(c)}>
                  {diff?.id === c.id ? 'Hide changes' : 'View changes'}
                </button>
                {c.review === 'waiting' && (
                  <button className="small" disabled={busy} onClick={() => review(c, true)}>
                    Keep
                  </button>
                )}
                {c.review !== 'undone' && (
                  <button className="small" disabled={busy} onClick={() => review(c, false)}>
                    Undo
                  </button>
                )}
              </div>
              <div className="small muted">{c.note}</div>
              {diff?.id === c.id && <pre>{diff!.text}</pre>}
            </div>
          ))}
        </>
      )}
      <h4>Push</h4>
      <p className="muted small">
        The scripts are committed on <code>{a.branch}</code> on this computer. The push happens only when you press the button.
      </p>
      {!a.remote && (
        <Field label="Remote repository link" hint="The framework has no remote yet. Create an empty repository and paste its link.">
          <input value={remote} onChange={(e) => setRemote(e.target.value)} placeholder="https://github.com/org/automation.git" />
        </Field>
      )}
      <div className="row">
        <button className="primary" disabled={busy || (!a.remote && !remote.trim())} onClick={push}>
          {a.phase === 'pushed' ? 'Push again' : 'Push the branch'}
        </button>
        {!a.pr_url && (
          <label className="inline small">
            <input type="checkbox" checked={pr} onChange={(e) => setPr(e.target.checked)} /> Also open a pull request
          </label>
        )}
        {a.phase === 'pushed' && <Badge value="done" />}
      </div>
      {out && (
        <p className="ok">
          The branch {out.branch} is pushed to {out.remote}. {out.note}
        </p>
      )}
      {(out?.pr_url || a.pr_url) && (
        <p>
          Pull request:{' '}
          <a href={out?.pr_url || a.pr_url} target="_blank" rel="noreferrer">
            {out?.pr_url || a.pr_url}
          </a>
        </p>
      )}
      <ErrorText text={err} />
    </Card>
  );
}
