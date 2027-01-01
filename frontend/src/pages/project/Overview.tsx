import { Link } from 'react-router-dom';
import { Card, Gate, JobStatus } from '../../components';
import type { TabProps } from '../Project';

export default function Overview({ project }: TabProps) {
  const s = project.state!;
  const base = `/projects/${project.id}`;
  return (
    <>
      {s.inputs.errors.length > 0 && (
        <div className="notice amber">
          {s.inputs.errors.map((e) => (
            <div key={e}>{e}</div>
          ))}
        </div>
      )}
      <Card title="Workflow gates">
        <div className="grid3">
          <Gate name="Inputs" passed={s.inputs.ok}>
            {s.inputs.documents} documents, dev repo {s.inputs.dev_repo ? s.inputs.dev_repo_status : 'not added'}, automation framework {s.automation.mode ? 'chosen' : s.inputs.qa_repo ? s.inputs.qa_repo_status : 'not chosen'}, {s.inputs.postman} Postman collections, {s.inputs.environments} environments.{' '}
            <Link to={`${base}/inputs`}>Open inputs</Link>
          </Gate>
          <Gate name="G1 Requirements" passed={s.G1.passed}>
            {s.G1.approved} of {s.G1.total} approved. {s.G1.derived_pending > 0 && `${s.G1.derived_pending} DERIVED items still need review. `}
            <Link to={`${base}/requirements`}>Review</Link>
          </Gate>
          <Gate name="G2 Test cases" passed={s.G2.passed}>
            {s.G2.decided} of {s.G2.total} decided, {s.G2.approved} approved. <Link to={`${base}/test-cases`}>Review</Link>
          </Gate>
          <Gate name="G3 Framework" passed={s.G3.passed}>
            {s.G3.profile ? `Profile from ${s.G3.source}.` : 'No framework chosen yet.'} <Link to={`${base}/framework`}>Open</Link>
          </Gate>
          <Gate name="Automation" passed={['review', 'pushed'].includes(s.automation.phase || '')}>
            {s.scan.status === 'review' ? `${s.scan.open_issues} issue(s) from the dev repo scan need your decision. ` : ''}
            {s.automation.phase === 'pushed' ? 'The branch is pushed.' : s.automation.phase === 'review' ? 'The report waits for your review.' : 'Not run yet.'} <Link to={`${base}/automation`}>Open</Link>
          </Gate>
          <Gate name="G4 Scripts" passed={s.G4.passed}>
            {s.G4.scripts} script files, {s.G4.in_pr} in a pull request. <Link to={`${base}/scripts`}>Open</Link>
          </Gate>
          <Gate name="G5 Results" passed={s.G5.passed}>
            {s.G5.open_failures} failures not yet explained, {s.G5.suspected_defects} suspected defects to review. <Link to={`${base}/runs`}>Open runs</Link>
          </Gate>
        </div>
      </Card>
      {s.jobs.length > 0 && (
        <Card title="Running now">
          {s.jobs.map((j) => (
            <div key={j.id} style={{ marginBottom: 8 }}>
              <strong>{j.kind.replace(/_/g, ' ')}</strong>
              <JobStatus job={j} />
            </div>
          ))}
        </Card>
      )}
      <Card title="Suggested order">
        <ol className="steps">
          <li>Add documents, the dev repo, the automation framework and the test environment on Inputs.</li>
          <li>Generate the test cases, then approve or reject each one (G2).</li>
          <li>The dev repo scan starts by itself and checks the approved test cases. Confirm or reject each issue on Automation. There is no scan when the test cases came from the dev repo itself.</li>
          <li>Give the branch a name and confirm the framework (G3).</li>
          <li>Start automation. The branch is created first, then the scripts are written and run until no flaky test or false failure is left.</li>
          <li>Review the execution report and the changed files, then push the branch yourself.</li>
        </ol>
      </Card>
    </>
  );
}
