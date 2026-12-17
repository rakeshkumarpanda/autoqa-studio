import { TaskSettings, Budgets } from '../AISettings';
import type { TabProps } from '../Project';

export default function ProjectAI({ project }: TabProps) {
  return (
    <>
      <p className="muted">Settings here apply to this project only and override the global defaults. Add providers under AI providers and models.</p>
      <TaskSettings projectId={project.id} />
      <Budgets projectId={project.id} />
    </>
  );
}
