import { P } from '../../api';
import { Badge, Card, Empty, useData } from '../../components';
import type { TabProps } from '../Project';

export default function Reports({ project }: TabProps) {
  const { data, reload } = useData<any>(`${P(project.id)}/reports/summary`);
  if (!data) return <div className="muted">Loading...</div>;
  const cov = data.coverage;
  const runId = data.last_run?.run?.id;
  const q = runId ? `?run_id=${runId}` : '';
  const totalCost = (data.ai || []).reduce((a: number, r: any) => a + (r.cost_usd || 0), 0);
  return (
    <>
      <Card
        title="Download"
        actions={
          <>
            <a href={`${P(project.id)}/reports/html${q}`} target="_blank" rel="noreferrer">
              <button>HTML report</button>
            </a>
            <a href={`${P(project.id)}/reports/xlsx${q}`}>
              <button>Excel workbook</button>
            </a>
            <a href={`${P(project.id)}/reports/pdf${q}`}>
              <button>PDF</button>
            </a>
            <button onClick={reload}>Refresh</button>
          </>
        }
      >
        <p className="muted small">Each report covers requirement coverage and traceability, the latest run, suspected defects and AI usage. Requirements derived from code are marked DERIVED.</p>
      </Card>
      <div className="grid2">
        <Card title="Coverage">
          <div className="stat">{cov.coverage_pct}%</div>
          <div className="muted small">
            {cov.covered} of {cov.requirements} approved requirements have approved test cases. {cov.test_cases} test cases.
          </div>
          <div className="chips" style={{ marginTop: 8 }}>
            {Object.entries(cov.by_type || {})
              .filter(([, v]) => (v as number) > 0)
              .map(([k, v]) => (
                <span className="chip" key={k}>
                  {k} {String(v)}
                </span>
              ))}
          </div>
        </Card>
        <Card title="Latest run">
          {data.last_run ? (
            <>
              <div className="stat">
                {data.last_run.run.summary?.passed ?? 0}/{data.last_run.run.summary?.total ?? 0}
              </div>
              <div className="muted small">
                passed in run {runId}
                {data.last_run.run.summary?.not_verified ? `, ${data.last_run.run.summary.not_verified} not verified` : ''}
              </div>
              <div className="chips" style={{ marginTop: 8 }}>
                {Object.entries(data.last_run.run.summary?.classes || {}).map(([k, v]) => (
                  <span className="chip" key={k}>
                    {k} {String(v)}
                  </span>
                ))}
              </div>
            </>
          ) : (
            <Empty>No runs yet.</Empty>
          )}
        </Card>
      </div>
      <Card title={`Traceability (${cov.matrix.length} requirements)`}>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Requirement</th>
                <th>Title</th>
                <th>Status</th>
                <th>Test cases</th>
              </tr>
            </thead>
            <tbody>
              {cov.matrix.map((r: any) => (
                <tr key={r.key}>
                  <td>
                    <code>{r.key}</code> {r.derived && <span className="badge amber">DERIVED</span>}
                  </td>
                  <td className="small">{r.title}</td>
                  <td>
                    <Badge value={r.status} />
                  </td>
                  <td>{r.total}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title={`Suspected defects (${data.defects.length})`}>
        {data.defects.length === 0 ? (
          <Empty>None.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Title</th>
                  <th>Source</th>
                  <th>Severity</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {data.defects.map((d: any) => (
                  <tr key={d.key}>
                    <td>
                      <code>{d.key}</code>
                    </td>
                    <td className="small">{d.title}</td>
                    <td className="small">{d.source}</td>
                    <td>
                      <Badge value={d.severity} />
                    </td>
                    <td>
                      <Badge value={d.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card title={`AI usage (total ${totalCost.toFixed(4)} USD)`}>
        {(data.ai || []).length === 0 ? (
          <Empty>No AI calls yet. The built-in rule engine is free and is not logged as AI usage.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Provider</th>
                  <th>Model</th>
                  <th>Effort</th>
                  <th>Calls</th>
                  <th>Tokens in</th>
                  <th>Tokens out</th>
                  <th>Cost USD</th>
                </tr>
              </thead>
              <tbody>
                {data.ai.map((r: any, i: number) => (
                  <tr key={i}>
                    <td>{r.task}</td>
                    <td>{r.provider}</td>
                    <td>{r.model}</td>
                    <td>{r.effort}</td>
                    <td>{r.calls}</td>
                    <td>{r.tokens_in}</td>
                    <td>{r.tokens_out}</td>
                    <td>{r.cost_usd.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
