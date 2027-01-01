import { NavLink, Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import { DeleteProjectButtons } from './DeleteProject';
import { P, Project } from '../api';
import { Badge, useData } from '../components';
import Overview from './project/Overview';
import Inputs from './project/Inputs';
import Requirements from './project/Requirements';
import CodeReview from './project/CodeReview';
import TestCases from './project/TestCases';
import Framework from './project/Framework';
import Explore from './project/Explore';
import Automation from './project/Automation';
import Scripts from './project/Scripts';
import Runs from './project/Runs';
import Reports from './project/Reports';
import Audit from './project/Audit';
import ProjectAI from './project/ProjectAI';

export interface TabProps {
  project: Project;
  reload: () => void;
}

const TABS: [string, string][] = [
  ['overview', 'Overview'],
  ['inputs', 'Inputs'],
  ['requirements', 'Requirements (G1)'],
  ['code-review', 'Code review'],
  ['test-cases', 'Test cases (G2)'],
  ['framework', 'Framework (G3)'],
  ['explore', 'Exploration'],
  ['automation', 'Automation'],
  ['scripts', 'Scripts (G4)'],
  ['runs', 'Runs (G5)'],
  ['reports', 'Reports'],
  ['ai', 'AI models'],
  ['audit', 'Audit log'],
];

export default function ProjectPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: project, error, reload } = useData<Project>(id ? P(id) : null, [id]);
  if (error) return <div className="error">{error}</div>;
  if (!project) return <div className="muted">Loading...</div>;
  const props: TabProps = { project, reload };
  return (
    <>
      <div className="row" style={{ marginBottom: 6 }}>
        <h1 style={{ margin: 0 }}>{project.name}</h1>
        <Badge value={project.app_type} />
        <Badge value={project.domain} />
        <span className="spacer" />
        <DeleteProjectButtons small project={project} onDone={(how) => (how === 'restored' ? reload() : nav('/', { replace: true }))} />
      </div>
      <div className="muted small" style={{ marginBottom: 12 }}>
        {[project.client, project.product, project.app_url].filter(Boolean).join(' · ')}
      </div>
      <nav className="tabs" aria-label="Project sections">
        {TABS.map(([path, label]) => (
          <NavLink key={path} to={`/projects/${project.id}/${path}`}>
            {label}
          </NavLink>
        ))}
      </nav>
      <Routes>
        <Route index element={<Navigate to="overview" replace />} />
        <Route path="overview" element={<Overview {...props} />} />
        <Route path="inputs" element={<Inputs {...props} />} />
        <Route path="requirements" element={<Requirements {...props} />} />
        <Route path="code-review" element={<CodeReview {...props} />} />
        <Route path="test-cases" element={<TestCases {...props} />} />
        <Route path="framework" element={<Framework {...props} />} />
        <Route path="explore" element={<Explore {...props} />} />
        <Route path="automation" element={<Automation {...props} />} />
        <Route path="scripts" element={<Scripts {...props} />} />
        <Route path="runs" element={<Runs {...props} />} />
        <Route path="reports" element={<Reports {...props} />} />
        <Route path="ai" element={<ProjectAI {...props} />} />
        <Route path="audit" element={<Audit {...props} />} />
      </Routes>
    </>
  );
}
