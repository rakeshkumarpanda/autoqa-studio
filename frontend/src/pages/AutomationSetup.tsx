import { useEffect, useState } from 'react';
import { api } from '../api';
import { ErrorText, Field, Modal, useData } from '../components';

export type SetupMode = '' | 'repo' | 'folder' | 'new';

export interface Setup {
  mode: SetupMode;
  url: string;
  path: string;
  parent: string;
  name: string;
  base_branch: string;
  branch: string;
  account_id: string;
  allow_git_init: boolean;
}

export const EMPTY_SETUP: Setup = { mode: '', url: '', path: '', parent: '', name: '', base_branch: '', branch: '', account_id: '', allow_git_init: false };

interface FolderList {
  path: string;
  parent: string;
  dirs: { name: string; path: string; git: boolean }[];
  home: string;
  drives: string[];
  git: boolean;
  separator: string;
}

const MODES: [SetupMode, string, string][] = [
  ['repo', 'Repository link', 'Your team already has an automation framework in Git.'],
  ['folder', 'Folder on this computer', 'The automation framework is already on this computer.'],
  ['new', 'Create a new framework', 'There is no framework yet. AutoQA Studio creates one and keeps using it for this project.'],
];

const join = (parent: string, name: string) => (!parent ? '' : parent.endsWith('/') || parent.endsWith('\\') ? parent + name : parent + (parent.includes('\\') ? '\\' : '/') + name);

/** What is still missing in the form, in words. An empty text means it is complete. */
export function setupProblem(s: Setup): string {
  if (!s.mode) return '';
  if (s.mode === 'repo' && !/^(https|file):\/\/\S+$/i.test(s.url.trim())) return 'Enter the https:// link of the automation repository.';
  if (s.mode === 'folder' && !s.path.trim()) return 'Choose the folder of your automation framework.';
  if (s.mode === 'new' && !s.parent.trim()) return 'Choose where the new framework is saved.';
  if (s.mode === 'new' && !/^[^\\/:*?"<>|]+$/.test(s.name.trim())) return 'Give the new framework folder a name without slashes or special characters.';
  if (/\s/.test(s.branch.trim())) return 'A branch name cannot have spaces.';
  return '';
}

export function setupBody(s: Setup) {
  return {
    mode: s.mode,
    url: s.url.trim(),
    path: s.mode === 'new' ? join(s.parent.trim(), s.name.trim()) : s.path.trim(),
    base_branch: s.mode === 'new' ? '' : s.base_branch.trim(),
    branch: s.branch.trim(),
    account_id: s.mode === 'repo' && s.account_id ? Number(s.account_id) : null,
    allow_git_init: s.allow_git_init,
  };
}

export function suggestBranch(project: string): string {
  const d = new Date();
  const day = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
  return `autoqa/${project.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'tests'}-${day}`;
}

/** The questions about the automation repository. Used when a project is created and on the Inputs and Automation tabs. */
export function SetupForm({ value, onChange, project }: { value: Setup; onChange: (s: Setup) => void; project: string }) {
  const { data: accounts } = useData<any[]>('/api/vcs/accounts');
  const [picking, setPicking] = useState(false);
  const [local, setLocal] = useState(true);
  const [needsGit, setNeedsGit] = useState(false);
  const set = (k: keyof Setup) => (e: { target: { value: string } }) => onChange({ ...value, [k]: e.target.value });
  useEffect(() => {
    api.get('/api/fs/browse').catch((e) => e.status === 403 && setLocal(false));
  }, []);
  useEffect(() => {
    if (value.mode !== 'folder' || !value.path.trim()) return setNeedsGit(false);
    const t = window.setTimeout(() => {
      api.get<FolderList>(`/api/fs/browse?path=${encodeURIComponent(value.path.trim())}`).then((r) => setNeedsGit(!r.git)).catch(() => setNeedsGit(false));
    }, 400);
    return () => window.clearTimeout(t);
  }, [value.mode, value.path]);
  const suggestion = suggestBranch(project);
  return (
    <>
      <div className="choices" role="radiogroup" aria-label="Automation framework">
        {MODES.filter(([m]) => local || m === 'repo').map(([m, title, text]) => (
          <label key={m} className={`choice ${value.mode === m ? 'on' : ''}`}>
            <input type="radio" name="automation-mode" checked={value.mode === m} onChange={() => onChange({ ...value, mode: m, name: value.name || `${project.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'project'}-automation` })} />
            <span>
              <strong>{title}</strong>
              <small className="muted">{text}</small>
            </span>
          </label>
        ))}
      </div>
      {!local && <p className="muted small">This installation does not allow folders on the server, so only a repository link can be used.</p>}
      {value.mode && (
        <div className="grid2" style={{ marginTop: 12 }}>
          <div>
            {value.mode === 'repo' && (
              <>
                <Field label="Automation repository link">
                  <input value={value.url} onChange={set('url')} placeholder="https://github.com/org/automation.git" />
                </Field>
                <Field label="Git account" hint="Needed for a private repository. Sign in under Git accounts first.">
                  <select value={value.account_id} onChange={set('account_id')}>
                    <option value="">Choose by the address</option>
                    {accounts?.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.provider}: {a.username}
                      </option>
                    ))}
                  </select>
                </Field>
              </>
            )}
            {value.mode === 'folder' && (
              <div className="pick">
                <Field label="Folder of the automation framework">
                  <input value={value.path} onChange={set('path')} placeholder="Choose the folder or paste its full path" />
                </Field>
                <button type="button" onClick={() => setPicking(true)}>
                  Choose folder
                </button>
              </div>
            )}
            {value.mode === 'new' && (
              <>
                <div className="pick">
                  <Field label="Save the framework in">
                    <input value={value.parent} onChange={set('parent')} placeholder="Choose a folder or paste its full path" />
                  </Field>
                  <button type="button" onClick={() => setPicking(true)}>
                    Choose folder
                  </button>
                </div>
                <Field label="Name of the new folder" hint={value.parent && value.name ? `It will be ${join(value.parent, value.name)}` : undefined}>
                  <input value={value.name} onChange={set('name')} />
                </Field>
                <Field label="Remote repository link (optional)" hint="You can add it later, before the push.">
                  <input value={value.url} onChange={set('url')} placeholder="https://github.com/org/automation.git" />
                </Field>
              </>
            )}
          </div>
          <div>
            <Field label="Branch for the scripts" hint="The branch is created on this computer before any script is written. Later scripts go into the same branch until it is merged.">
              <input value={value.branch} onChange={set('branch')} placeholder={suggestion} />
            </Field>
            {value.branch !== suggestion && (
              <button type="button" className="link small" onClick={() => onChange({ ...value, branch: suggestion })}>
                Use {suggestion}
              </button>
            )}
            {value.mode !== 'new' && (
              <Field label="Base branch (optional)" hint={value.mode === 'repo' ? 'Blank means the default branch of the repository.' : 'Blank means the branch that is open in the folder now.'}>
                <input value={value.base_branch} onChange={set('base_branch')} placeholder="main" />
              </Field>
            )}
          </div>
        </div>
      )}
      {needsGit && (
        <div className="notice amber">
          <div>This folder is not a Git folder yet. A branch needs Git.</div>
          <label className="inline">
            <input type="checkbox" checked={value.allow_git_init} onChange={(e) => onChange({ ...value, allow_git_init: e.target.checked })} /> Set up Git in this folder and save the files that are there now as the first commit
          </label>
        </div>
      )}
      {picking && (
        <FolderPicker
          start={value.mode === 'new' ? value.parent : value.path}
          onClose={() => setPicking(false)}
          onPick={(path) => {
            onChange(value.mode === 'new' ? { ...value, parent: path } : { ...value, path });
            setPicking(false);
          }}
        />
      )}
    </>
  );
}

function FolderPicker({ start, onPick, onClose }: { start: string; onPick: (path: string) => void; onClose: () => void }) {
  const [list, setList] = useState<FolderList | null>(null);
  const [err, setErr] = useState('');
  const open = async (path: string) => {
    setErr('');
    try {
      setList(await api.get<FolderList>(`/api/fs/browse?path=${encodeURIComponent(path)}`));
    } catch (e) {
      setErr((e as Error).message);
      if (!list && path) setList(await api.get<FolderList>('/api/fs/browse'));
    }
  };
  useEffect(() => {
    open(start.trim());
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <Modal title="Choose a folder" onClose={onClose}>
      {list && (
        <>
          <div className="row">
            <button type="button" className="small" disabled={!list.parent} onClick={() => open(list.parent)}>
              Up
            </button>
            <button type="button" className="small" onClick={() => open(list.home)}>
              Home
            </button>
            {list.drives.map((d) => (
              <button type="button" key={d} className="small" onClick={() => open(d)}>
                {d}
              </button>
            ))}
            <code className="grow">{list.path}</code>
          </div>
          <div className="folders">
            {list.dirs.length === 0 && <div className="muted small">No folders in here.</div>}
            {list.dirs.map((d) => (
              <button type="button" key={d.path} onClick={() => open(d.path)}>
                <span>{d.name}</span>
                {d.git && <span className="chip">Git</span>}
              </button>
            ))}
          </div>
          <div className="row" style={{ marginTop: 12 }}>
            <button type="button" className="primary" onClick={() => onPick(list.path)}>
              Use this folder
            </button>
            <button type="button" onClick={onClose}>
              Cancel
            </button>
          </div>
        </>
      )}
      <ErrorText text={err} />
    </Modal>
  );
}
