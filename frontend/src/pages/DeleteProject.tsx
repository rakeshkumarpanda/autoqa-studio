import { useState } from 'react';
import { api, P, Project } from '../api';
import { ErrorText, Modal } from '../components';

/**
 * Two ways to remove a project:
 * - Remove from dashboard: hides it. Nothing is deleted and it can be restored.
 * - Delete permanently: removes every record, secret, upload, cloned repo, script and screenshot.
 */
export function DeleteProjectButtons({ project, onDone, small }: { project: Project; onDone: (how: 'archived' | 'deleted' | 'restored') => void; small?: boolean }) {
  const [mode, setMode] = useState<'' | 'archive' | 'delete'>('');
  const archived = !!project.settings?.archived;
  const cls = small ? 'small' : '';
  return (
    <>
      {archived ? (
        <button className={cls} onClick={async () => { await api.put(`${P(project.id)}/archive`, { archived: false }); onDone('restored'); }}>
          Restore to dashboard
        </button>
      ) : (
        <button className={cls} onClick={() => setMode('archive')}>
          Remove from dashboard
        </button>
      )}
      <button className={`${cls} danger`} onClick={() => setMode('delete')}>
        Delete permanently
      </button>
      {mode && <ConfirmDelete project={project} mode={mode} onClose={() => setMode('')} onDone={onDone} />}
    </>
  );
}

function ConfirmDelete({ project, mode, onClose, onDone }: { project: Project; mode: 'archive' | 'delete'; onClose: () => void; onDone: (how: 'archived' | 'deleted') => void }) {
  const [typed, setTyped] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    setErr('');
    try {
      if (mode === 'archive') {
        await api.put(`${P(project.id)}/archive`, { archived: true });
        onDone('archived');
      } else {
        await api.del(P(project.id));
        onDone('deleted');
      }
      onClose();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  };
  if (mode === 'archive') {
    return (
      <Modal title={`Remove ${project.name} from the dashboard`} onClose={onClose}>
        <p>The project is hidden from the dashboard. Nothing is deleted. You can bring it back from Removed projects on the dashboard.</p>
        <ErrorText text={err} />
        <div className="row">
          <button className="primary" disabled={busy} onClick={go}>
            Remove from dashboard
          </button>
          <button onClick={onClose}>Cancel</button>
        </div>
      </Modal>
    );
  }
  return (
    <Modal title={`Delete ${project.name} permanently`} onClose={onClose}>
      <p>
        This deletes the project and everything in it from this computer: documents, requirements, test cases, scripts, runs, reports, screenshots, cloned repositories and saved test account secrets. It cannot be undone.
      </p>
      <label className="field">
        <span>Type the project name to confirm: {project.name}</span>
        <input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} />
      </label>
      <ErrorText text={err} />
      <div className="row">
        <button className="danger" disabled={busy || typed.trim() !== project.name.trim()} onClick={go}>
          {busy ? 'Deleting...' : 'Delete permanently'}
        </button>
        <button onClick={onClose}>Cancel</button>
      </div>
    </Modal>
  );
}
