import { NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { useData } from './components';
import { Project } from './api';
import ProjectsPage from './pages/Projects';
import ProjectPage from './pages/Project';
import AISettingsPage from './pages/AISettings';
import GitAccountsPage from './pages/GitAccounts';
import RuntimePrompts from './pages/RuntimePrompts';
import HelpPage, { FirstRunPopup } from './pages/Help';
import FrameworkBuilderPage from './pages/FrameworkBuilder';

export default function App() {
  const loc = useLocation();
  const { data: projects } = useData<Project[]>('/api/projects', [loc.pathname.split('/').slice(0, 3).join('/')]);
  return (
    <div className="layout">
      <nav className="sidebar" aria-label="Main">
        <NavLink to="/" className="logo" end>
          AutoQA Studio
        </NavLink>
        <NavLink to="/" end>
          Projects
        </NavLink>
        <NavLink to="/framework-builder">Framework builder</NavLink>
        <NavLink to="/settings/ai">AI providers and models</NavLink>
        <NavLink to="/settings/git">Git accounts</NavLink>
        <NavLink to="/help">How to use</NavLink>
        {projects && projects.length > 0 && <div className="section">Recent projects</div>}
        {projects?.slice(0, 8).map((p) => (
          <NavLink key={p.id} to={`/projects/${p.id}`}>
            {p.name}
          </NavLink>
        ))}
      </nav>
      <main className="main">
        <Routes>
          <Route path="/" element={<><ProjectsPage /><FirstRunPopup /></>} />
          <Route path="/help" element={<HelpPage />} />
          <Route path="/framework-builder" element={<FrameworkBuilderPage />} />
          <Route path="/projects/:id/*" element={<ProjectPage />} />
          <Route path="/settings/ai" element={<AISettingsPage />} />
          <Route path="/settings/git" element={<GitAccountsPage />} />
          <Route path="/settings" element={<GitAccountsPage />} />
        </Routes>
      </main>
      <RuntimePrompts />
    </div>
  );
}
