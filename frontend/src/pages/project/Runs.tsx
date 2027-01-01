import { Fragment, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, P } from '../../api';
import { Badge, Card, Empty, Field, Gate, JobButton, useData } from '../../components';
import type { TabProps } from '../Project';
import StepDetail from './StepTable';

export default function Runs({ project, reload }: TabProps) {
  const { data: runs, reload: reloadRuns } = useData<any[]>(`${P(project.id)}/runs`);
  const { data: envs } = useData<any[]>(`${P(project.id)}/environments`);
  const [f, setF] = useState({ environment_id: '', reruns: 3, install: true, docker: false, unattended: false });
  const [current, setCurrent] = useState<number | null>(null);
  const runId = current ?? runs?.[0]?.id ?? null;
  const refresh = () => {
    reloadRuns();
    reload();
  };
  const g5 = project.state!.G5;
  return (
    <>
      <Gate name="G5 Results triage" passed={g5.passed}>
        The goal is that every failure is explained, not that every test is green. Each failure is classed as a product defect, test script defect, locator issue, test data issue, environment issue, flaky or blocked. Product defects become suspected defects for review.
      </Gate>
      <div style={{ height: 12 }} />
      <Card title="Start a run">
        <div className="grid3">
          <Field label="Environment">
            <select value={f.environment_id} onChange={(e) => setF({ ...f, environment_id: e.target.value })}>
              <option value="">Choose</option>
              {envs?.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name} ({e.base_url})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Runs of each failing test" hint="Only the tests that failed run again, to find flaky ones. Passing tests run once. 1 to 10.">
            <input type="number" min={1} max={10} value={f.reruns} onChange={(e) => setF({ ...f, reruns: Math.min(10, Math.max(1, Number(e.target.value) || 1)) })} />
          </Field>
          <div>
            <label className="inline small">
              <input type="checkbox" checked={f.install} onChange={(e) => setF({ ...f, install: e.target.checked })} /> Install dependencies first
            </label>
            <label className="inline small">
              <input type="checkbox" checked={f.docker} onChange={(e) => setF({ ...f, docker: e.target.checked })} /> Run inside Docker
            </label>
            <label className="inline small">
              <input type="checkbox" checked={f.unattended} onChange={(e) => setF({ ...f, unattended: e.target.checked })} /> Unattended (do not wait for OTP prompts)
            </label>
          </div>
        </div>
        <JobButton
          label="Run tests"
          resume={{ projectId: project.id, kind: "execution" }}
          disabled={!f.environment_id || !project.state!.G4.scripts}
          title={!project.state!.G4.scripts ? 'Generate scripts first' : !f.environment_id ? 'Choose an environment' : ''}
          start={async () => {
            const r = await api.post(`${P(project.id)}/runs`, { ...f, environment_id: Number(f.environment_id) });
            setCurrent(r.run_id);
            reloadRuns();
            return r;
          }}
          onDone={refresh}
        />
      </Card>
      {runs && runs.length === 0 && <Empty>No runs yet.</Empty>}
      {runs && runs.length > 0 && (
        <Card title="Runs">
          <div className="row">
            {runs.map((r) => (
              <button key={r.id} className={r.id === runId ? 'primary small' : 'small'} onClick={() => setCurrent(r.id)}>
                Run {r.id}: {r.status}
                {r.summary?.total ? `, ${r.summary.passed}/${r.summary.total} passed` : ''}
                {r.summary?.not_verified ? `, ${r.summary.not_verified} not verified` : ''}
              </button>
            ))}
          </div>
        </Card>
      )}
      {runId && <RunDetail key={`${runId}-${runs?.find((r) => r.id === runId)?.status}`} projectId={project.id} runId={runId} onChange={refresh} />}
    </>
  );
}

function RunDetail({ projectId, runId, onChange }: { projectId: number; runId: number; onChange: () => void }) {
  const { data: run, reload } = useData<any>(`${P(projectId)}/runs/${runId}`);
  const [filter, setFilter] = useState('problems');
  const [open, setOpen] = useState<number | null>(null);
  const [showLog, setShowLog] = useState(false);
  const results = useMemo(() => (run?.results || []).filter((r: any) => filter === 'all' || (filter === 'problems' ? !['passed', 'skipped', 'not_verified'].includes(r.status) : r.status === filter)), [run, filter]);
  if (!run) return null;
  const s = run.summary || {};
  const triage = async (r: any, triage_status: string) => {
    await api.put(`${P(projectId)}/results/${r.id}`, { triage_status, note: '' });
    reload();
    onChange();
  };
  return (
    <Card
      title={`Run ${run.id}`}
      actions={
        <>
          <a href={`${P(projectId)}/reports/html?run_id=${run.id}`} target="_blank" rel="noreferrer">
            <button className="small">HTML report</button>
          </a>
          <a href={`${P(projectId)}/runs/${run.id}/report`} target="_blank" rel="noreferrer">
            <button className="small primary">Execution report</button>
          </a>
          <a href={`${P(projectId)}/reports/xlsx?run_id=${run.id}`}>
            <button className="small">Excel</button>
          </a>
          <a href={`${P(projectId)}/reports/pdf?run_id=${run.id}`}>
            <button className="small">PDF</button>
          </a>
          <button className="small" onClick={reload}>
            Refresh
          </button>
        </>
      }
    >
      <div className="grid3">
        <div>
          <div className="stat">
            {s.passed ?? 0}/{s.total ?? 0}
          </div>
          <div className="muted small">passed</div>
        </div>
        <div>
          <div className="stat">{(s.failed ?? 0) + (s.flaky ?? 0) + (s.blocked ?? 0) + (s.needs_human ?? 0)}</div>
          <div className="muted small">
            failed {s.failed ?? 0}, flaky {s.flaky ?? 0}, blocked {s.blocked ?? 0}, needs a person {s.needs_human ?? 0}, skipped {s.skipped ?? 0}
          </div>
        </div>
        <div>
          <div className="stat">{s.not_verified ?? 0}</div>
          <div className="muted small">not verified, not counted as passed</div>
        </div>
        <div>
          <Badge value={s.every_failure_explained ? (s.failed || s.flaky || s.blocked ? 'Every failure explained' : 'No failures') : run.status} />
          <div className="chips" style={{ marginTop: 6 }}>
            {Object.entries(s.classes || {}).map(([k, v]) => (
              <span className="chip" key={k}>
                {k} {String(v)}
              </span>
            ))}
          </div>
        </div>
      </div>
      <p className="small muted">
        Command: <code>{run.command}</code>
      </p>
      {run.status === 'interrupted' && <div className="notice amber">AutoQA Studio closed while this run was going, so it did not finish. Start a new run.</div>}
      {s.tests_ran === false && <div className="notice amber">No test ran. The suite could not start, so this run says nothing about the app. Open the log to see why.</div>}
      {s.needs_human > 0 && <div className="notice amber">{s.needs_human} failures could not be explained automatically. Read each message, then set the triage value.</div>}
      {s.not_verified > 0 && (
        <div className="notice">
          {s.not_verified} test cases have no automatic check that can prove their expected result.{' '}
          <button className="link" onClick={() => setFilter('not_verified')}>
            See the reason for each one.
          </button>{' '}
          Then add the missing detail to the test case or test it by hand.
        </div>
      )}
      {s.classes?.['Product defect'] > 0 && (
        <div className="notice amber">
          Product defects were found. They are listed as suspected defects on the <Link to={`/projects/${projectId}/code-review`}>Code review</Link> tab for confirmation.
        </div>
      )}
      <div className="row" style={{ margin: '8px 0' }}>
        <select style={{ width: 200 }} value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter results">
          <option value="problems">Failures and flaky</option>
          <option value="all">All results</option>
          <option value="passed">Passed</option>
          <option value="not_verified">Not verified</option>
          <option value="skipped">Skipped</option>
        </select>
        <button className="small" onClick={() => setShowLog(!showLog)}>
          {showLog ? 'Hide log' : 'Show log'}
        </button>
      </div>
      {showLog && <pre>{run.log}</pre>}
      {results.length === 0 ? (
        <Empty>Nothing to show for this filter.</Empty>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Test</th>
                <th>Result</th>
                <th>Class</th>
                <th>Reason</th>
                <th>Triage</th>
              </tr>
            </thead>
            <tbody>
              {results.map((r: any) => (
                <Fragment key={r.id}>
                  <tr>
                    <td className="small">
                      <button className="link" style={{ textAlign: 'left' }} onClick={() => setOpen(open === r.id ? null : r.id)}>
                        {r.test_name}
                      </button>
                      {r.attempts?.length > 1 && <div className="muted">Attempts: {r.attempts.map((a: any) => (typeof a === 'string' ? a : a.status)).join(', ')}</div>}
                    </td>
                    <td>
                      <Badge value={r.status} />
                    </td>
                    <td>{r.classification && <Badge value={r.classification} />}</td>
                    <td className="small" style={{ minWidth: 220 }}>
                      {r.reason}
                      {r.fixed && <div className="ok">{r.fix_note}</div>}
                    </td>
                    <td>
                      {!['passed', 'skipped', 'not_verified'].includes(r.status) && (
                        <select value={r.triage_status} onChange={(e) => triage(r, e.target.value)} aria-label={`Triage ${r.test_name}`} style={{ width: 130 }}>
                          <option value="open">Open</option>
                          <option value="confirmed">Confirmed</option>
                          <option value="quarantined">Quarantined</option>
                          <option value="resolved">Resolved</option>
                        </select>
                      )}
                    </td>
                  </tr>
                  {open === r.id && (
                    <tr>
                      <td colSpan={5}>
                        <StepDetail projectId={projectId} result={r} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
