import { useEffect, useState } from 'react';
import { api } from '../api';
import { Field, Modal } from '../components';

interface Prompt {
  id: number;
  site: string;
  environment: string;
  field_type: 'username' | 'password' | 'otp' | 'security_answer';
  reason: string;
  timeout_seconds: number;
  created_at: string;
}

const LABEL: Record<string, string> = {
  username: 'Username',
  password: 'Password',
  otp: 'One-time verification code',
  security_answer: 'Security answer',
};

/**
 * Shows a secure prompt when exploration or a test run needs a value from a person
 * (plan 7.13.6). Values go straight to the waiting job and are never shown again.
 * OTPs are never stored.
 */
export default function RuntimePrompts() {
  const [prompts, setPrompts] = useState<Prompt[]>([]);
  const [value, setValue] = useState('');
  const [save, setSave] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const p = await api.get<Prompt[]>('/api/prompts');
        if (alive) setPrompts(p);
      } catch {
        /* server may be restarting */
      }
    };
    poll();
    const t = window.setInterval(poll, 2500);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  const current = prompts[0];
  if (!current) return null;
  const secret = current.field_type !== 'username';
  const canSave = current.field_type === 'username' || current.field_type === 'password';
  const started = new Date(current.created_at + (current.created_at.endsWith('Z') ? '' : 'Z')).getTime();
  const left = Math.max(0, Math.round((started + current.timeout_seconds * 1000 - Date.now()) / 1000));

  const done = () => {
    setValue('');
    setSave(false);
    setErr('');
    setPrompts((ps) => ps.slice(1));
  };
  const answer = async () => {
    try {
      await api.post(`/api/prompts/${current.id}/answer`, { value, save: canSave && save });
      done();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const cancel = async () => {
    await api.post(`/api/prompts/${current.id}/cancel`).catch(() => undefined);
    done();
  };

  return (
    <Modal title="AutoQA Studio needs your input">
      <p>
        {current.reason || 'A step needs a value from you.'} Site: <strong>{current.site}</strong>
        {current.environment ? ` (${current.environment})` : ''}.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (value) answer();
        }}
      >
        <Field label={LABEL[current.field_type] || 'Value'} hint={`The step is marked Blocked if nobody answers. About ${left} seconds left.`}>
          <input autoFocus type={secret ? 'password' : 'text'} autoComplete={current.field_type === 'otp' ? 'one-time-code' : 'off'} value={value} maxLength={500} onChange={(e) => setValue(e.target.value)} />
        </Field>
        {canSave ? (
          <label className="inline small">
            <input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} /> Save to the encrypted secret store for this environment
          </label>
        ) : (
          <p className="muted small">One-time codes are used once and never stored.</p>
        )}
        {err && <div className="error">{err}</div>}
        <div className="row" style={{ marginTop: 12 }}>
          <button type="submit" className="primary" disabled={!value}>
            Send
          </button>
          <button type="button" onClick={cancel}>
            Skip and mark Blocked
          </button>
        </div>
      </form>
    </Modal>
  );
}
