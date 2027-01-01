import { P } from '../../api';

export interface TestStep {
  at: number;
  element: string;
  label: string;
  locator: string;
  action: string;
  value: string;
  result: string;
}

/** What one test did: each step with the locator variable, the logs and the last page. */
export default function StepDetail({ projectId, result }: { projectId: number; result: any }) {
  const steps: TestStep[] = result.steps || [];
  return (
    <div className="steps-detail">
      {steps.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>No.</th>
              <th>Time</th>
              <th>Locator variable</th>
              <th>Field and locator</th>
              <th>Action</th>
              <th>Value or check</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {steps.map((s, i) => (
              <tr key={i} className={s.result === 'failed' ? 'bad' : ''}>
                <td>{i + 1}</td>
                <td>{s.at} s</td>
                <td>
                  <code>{s.element}</code>
                </td>
                <td>
                  {s.label}
                  {s.locator && (
                    <div className="muted">
                      <code>{s.locator}</code>
                    </div>
                  )}
                </td>
                <td>{s.action}</td>
                <td>{s.value}</td>
                <td>{s.result}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {result.message && (
        <>
          <h4>Message</h4>
          <pre>{result.message}</pre>
        </>
      )}
      {(steps.length > 0 || result.logs) && (
        <>
          <h4>Logs</h4>
          <pre>{result.logs || 'The browser wrote no messages during this test.'}</pre>
        </>
      )}
      {result.screenshot && (
        <>
          <h4>Last page</h4>
          <p className="muted small">{result.page_url}</p>
          <img loading="lazy" alt={`Last page of ${result.test_name}`} src={`${P(projectId)}/results/${result.id}/screenshot`} />
        </>
      )}
      {!steps.length && !result.message && !result.logs && <p className="muted small">Nothing was recorded for this test.</p>}
    </div>
  );
}

