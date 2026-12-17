import { P } from '../../api';
import { Card, Empty, useData } from '../../components';
import type { TabProps } from '../Project';

export default function Audit({ project }: TabProps) {
  const { data: events, reload } = useData<any[]>(`${P(project.id)}/audit`);
  return (
    <Card title="Audit log" actions={<button onClick={reload}>Refresh</button>}>
      <p className="muted small">Every gate decision, agent action, login attempt, prompt and pull request is recorded. Secret values are never written here.</p>
      {events && events.length === 0 && <Empty>No events yet.</Empty>}
      {events && events.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>When (UTC)</th>
                <th>Who</th>
                <th>Action</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id}>
                  <td className="small">{String(e.created_at).replace('T', ' ').slice(0, 19)}</td>
                  <td>{e.actor}</td>
                  <td>{e.action.replace(/_/g, ' ')}</td>
                  <td className="small muted">
                    {Object.entries(e.detail || {})
                      .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`)
                      .join(', ')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
