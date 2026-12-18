import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { Card, ErrorText, Field, JobButton } from '../components';

/**
 * Framework builder: creates a test automation framework on its own, with no project needed.
 * Standard mode builds the AutoQA standard framework. Custom mode lets the AI shape it from the user's description.
 */

interface Options {
  tools: Record<string, { label: string; languages: string[] }>;
  languages: Record<string, { label: string; build: string[] }>;
  runners: { tool: string; language: string; runner: string }[];
  ci: Record<string, string>;
  browsers: Record<string, string[]>;
  max_instructions: number;
}

interface Preview {
  stack: string;
  files: string[];
  file_count: number;
  test_files: string[];
}

const BUILD_LABELS: Record<string, string> = { npm: 'npm', yarn: 'Yarn', pnpm: 'pnpm', pip: 'pip', poetry: 'Poetry', maven: 'Maven', gradle: 'Gradle' };

const INCLUDED = [
  'Page objects and components',
  'Browser factory for every browser',
  'Action layer with waits and report steps',
  'Date, math, random, data and text utilities',
  'JSON, CSV, Excel, YAML, PDF, text and properties file utilities',
  'Themed HTML report with pass, fail, flaky, screenshots and attachments',
  'CI files that return the report as a download',
  'Sample tests on a practice shop that run with no setup',
];

const EXAMPLE = `Example: Keep page objects in src/screens. Add a folder tests/api for API tests next to the UI tests.
Read test data from Excel files in test-data. Name tests <feature>.test.ts.`;

function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export default function FrameworkBuilderPage() {
  const [opts, setOpts] = useState<Options | null>(null);
  const [f, setF] = useState({
    tool: 'playwright',
    language: 'typescript',
    build_tool: 'npm',
    browser: '',
    project_name: 'ui-automation',
    base_url: 'https://example.com/',
    java_package: 'com.company.automation',
    ci: ['github', 'gitlab'] as string[],
    pages_job: false,
  });
  const [mode, setMode] = useState<'standard' | 'custom'>('standard');
  const [instructions, setInstructions] = useState('');
  const [preview, setPreview] = useState<Preview | null>(null);
  const [openFile, setOpenFile] = useState<{ path: string; content: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [custom, setCustom] = useState<any>(null);

  useEffect(() => {
    api.get<Options>('/api/framework-builder/options').then(setOpts).catch((e) => setErr(e.message));
  }, []);

  const languages = opts?.tools[f.tool]?.languages || [];
  const builds = opts?.languages[f.language]?.build || [];
  const browsers = opts?.browsers[f.tool] || [];
  const runner = opts?.runners.find((r) => r.tool === f.tool && r.language === f.language)?.runner || '';

  // Keep the choices valid when the tool or language changes.
  useEffect(() => {
    if (!opts) return;
    setF((x) => {
      const langs = opts.tools[x.tool]?.languages || [];
      const language = langs.includes(x.language) ? x.language : langs[0];
      const b = opts.languages[language]?.build || [];
      const br = opts.browsers[x.tool] || [];
      return { ...x, language, build_tool: b.includes(x.build_tool) ? x.build_tool : b[0], browser: br.includes(x.browser) ? x.browser : br[0] || '' };
    });
  }, [opts, f.tool, f.language]);

  const body = useMemo(() => ({ ...f }), [f]);

  // Refresh the file list whenever a choice changes.
  useEffect(() => {
    if (!opts || !f.build_tool) return;
    const t = window.setTimeout(() => {
      api
        .post<Preview>('/api/framework-builder/preview', body)
        .then((p) => {
          setPreview(p);
          setErr('');
        })
        .catch((e) => setErr(e.message));
    }, 250);
    return () => window.clearTimeout(t);
  }, [body, opts, f.build_tool]);

  const validate = (): string => {
    if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,60}$/.test(f.project_name)) return 'The project name can use letters, numbers, dots, dashes and underscores.';
    if (!/^https?:\/\/\S+$/i.test(f.base_url)) return 'The application address must start with http:// or https://';
    if (f.language === 'java' && !/^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(f.java_package)) return 'The Java package must look like com.company.automation';
    return '';
  };

  const download = async () => {
    const problem = validate();
    if (problem) return setErr(problem);
    setErr('');
    setBusy(true);
    try {
      const res = await fetch('/api/framework-builder/download', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(typeof detail.detail === 'string' ? detail.detail : 'The framework could not be built. Check your choices and try again.');
      }
      saveBlob(await res.blob(), `${f.project_name}.zip`);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const showFile = async (path: string) => {
    if (openFile?.path === path) return setOpenFile(null);
    try {
      const q = new URLSearchParams({ path, tool: f.tool, language: f.language, build_tool: f.build_tool, project_name: f.project_name, base_url: f.base_url, java_package: f.java_package });
      setOpenFile(await api.get(`/api/framework-builder/preview-file?${q}`));
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const toggleCi = (key: string) => setF((x) => ({ ...x, ci: x.ci.includes(key) ? x.ci.filter((c) => c !== key) : [...x.ci, key] }));

  if (!opts) {
    return (
      <>
        <h1>Framework builder</h1>
        {err ? <ErrorText text={err} /> : <p className="muted">Loading the choices...</p>}
      </>
    );
  }

  return (
    <>
      <h1>Framework builder</h1>
      <p className="muted">
        Create a ready to run test automation framework for your tool and language, without starting a project. Download it, add your tests, and push it to
        your repository. It runs in CI and returns the report as a download.
      </p>

      <Card title="1. Choose your stack">
        <div className="grid3">
          <Field label="Tool">
            <select value={f.tool} onChange={(e) => setF({ ...f, tool: e.target.value })}>
              {Object.entries(opts.tools).map(([k, v]) => (
                <option key={k} value={k}>
                  {v.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Language">
            <select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>
              {languages.map((l) => (
                <option key={l} value={l}>
                  {opts.languages[l]?.label || l}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Build tool" hint={runner ? `Test runner: ${runner}` : undefined}>
            <select value={f.build_tool} onChange={(e) => setF({ ...f, build_tool: e.target.value })}>
              {builds.map((b) => (
                <option key={b} value={b}>
                  {BUILD_LABELS[b] || b}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Default browser" hint="Any supported browser can still be chosen at run time.">
            <select value={f.browser} onChange={(e) => setF({ ...f, browser: e.target.value })}>
              {browsers.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Project name">
            <input value={f.project_name} onChange={(e) => setF({ ...f, project_name: e.target.value.trim() })} />
          </Field>
          <Field label="Address of the application under test" hint="Goes into environments/qa.env. You can change it later.">
            <input value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value.trim() })} />
          </Field>
          {f.language === 'java' && (
            <Field label="Java package">
              <input value={f.java_package} onChange={(e) => setF({ ...f, java_package: e.target.value.trim() })} />
            </Field>
          )}
        </div>
        <div style={{ marginTop: 12 }}>
          <div className="small muted" style={{ marginBottom: 6 }}>
            CI files to include
          </div>
          <div className="row" style={{ flexWrap: 'wrap', gap: 14 }}>
            {Object.entries(opts.ci).map(([k, label]) => (
              <label key={k} className="inline">
                <input type="checkbox" checked={f.ci.includes(k)} onChange={() => toggleCi(k)} /> {label}
              </label>
            ))}
            <label className="inline" title="Also publish the report as a web page on GitHub Pages or GitLab Pages">
              <input type="checkbox" checked={f.pages_job} onChange={(e) => setF({ ...f, pages_job: e.target.checked })} /> Publish the report as a web page
            </label>
          </div>
        </div>
      </Card>

      <div style={{ height: 12 }} />
      <Card title="2. Choose how it is built">
        <div className="grid2">
          <div className={`plan-card ${mode === 'standard' ? 'chosen' : ''}`} onClick={() => setMode('standard')} role="button" tabIndex={0}>
            <strong>AutoQA standard framework (recommended)</strong>
            <span className="small muted">
              The structure agreed by our review panel: widely used conventions, simple to read, ready for parallel runs. The same structure is used when a project
              generates scripts, so generated and hand-written tests run together.
            </span>
          </div>
          <div className={`plan-card ${mode === 'custom' ? 'chosen' : ''}`} onClick={() => setMode('custom')} role="button" tabIndex={0}>
            <strong>Describe your own structure</strong>
            <span className="small muted">
              Tell the AI how your team wants folders, names and layers. It adapts the standard framework and checks every file. Needs a connected AI model. Without
              one, you get the standard framework.
            </span>
          </div>
        </div>
        {mode === 'custom' && (
          <div style={{ marginTop: 12 }}>
            <Field label="Your structure, in your own words" hint={`${instructions.length} of ${opts.max_instructions} characters. Never include passwords or tokens.`}>
              <textarea rows={6} maxLength={opts.max_instructions} placeholder={EXAMPLE} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
            </Field>
          </div>
        )}
        <div className="chips" style={{ marginTop: 12 }}>
          {INCLUDED.map((x) => (
            <span key={x} className="chip">
              {x}
            </span>
          ))}
        </div>
      </Card>

      <div style={{ height: 12 }} />
      <Card title="3. Build and download">
        <ErrorText text={err} />
        {mode === 'standard' ? (
          <button className="primary" onClick={download} disabled={busy}>
            {busy ? 'Building...' : `Download ${f.project_name}.zip`}
          </button>
        ) : (
          <JobButton
            label="Build my framework"
            disabled={instructions.trim().length < 10}
            title={instructions.trim().length < 10 ? 'Describe the structure you want first' : undefined}
            start={async (confirmed) => {
              const problem = validate();
              if (problem) throw new Error(problem);
              setCustom(null);
              return api.post('/api/framework-builder/custom', { ...body, instructions, confirmed });
            }}
            onDone={(job) => job.status === 'done' && setCustom(job.result)}
          />
        )}
        {custom && (
          <div className="notice" style={{ marginTop: 12 }}>
            <p style={{ marginTop: 0 }}>{custom.summary}</p>
            {(custom.notes || []).length > 0 && (
              <ul className="small">
                {custom.notes.map((n: string, i: number) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            )}
            <a className="button primary" href={custom.download} download>
              Download {f.project_name}.zip ({custom.file_count} files)
            </a>
          </div>
        )}
        <p className="small muted">
          After you unzip it, open README.md. Start with the sample tests: they run against a public practice shop with no setup, and the README walks through one
          test from the config to the report.
        </p>
      </Card>

      {preview && (
        <>
          <div style={{ height: 12 }} />
          <Card title={`What is inside: ${preview.stack}, ${preview.file_count} files`}>
            <p className="small muted">Select a file to read it. This shows the standard framework.</p>
            <div className="table-wrap" style={{ maxHeight: 360, overflow: 'auto' }}>
              <ul className="small" style={{ listStyle: 'none', paddingLeft: 0, margin: 0, fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace' }}>
                {preview.files.map((p) => (
                  <li key={p}>
                    <button className="link" onClick={() => showFile(p)} style={{ padding: '2px 0', fontWeight: openFile?.path === p ? 700 : 400 }}>
                      {p}
                    </button>
                    {preview.test_files.includes(p) && <span className="chip" style={{ marginLeft: 6 }}>test</span>}
                  </li>
                ))}
              </ul>
            </div>
            {openFile && (
              <pre style={{ marginTop: 12, maxHeight: 480, overflow: 'auto', background: '#0f172a', color: '#e2e8f0', padding: 12, borderRadius: 6, fontSize: 12.5 }}>
                {openFile.content}
              </pre>
            )}
          </Card>
        </>
      )}
    </>
  );
}
