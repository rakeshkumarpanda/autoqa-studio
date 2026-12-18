import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { createHash } from 'node:crypto';

/**
 * Writes one run in the shared results format (schema v1) and builds the HTML report.
 * Output in the report folder:
 *   results.json   every test with its attempts, errors and attachments
 *   junit.xml      for the test tab of GitHub, GitLab, Azure, Jenkins and Bitbucket
 *   report.html    the themed report, opens from disk with no server
 *   attachments/   screenshots, videos, traces and other files
 * This code never throws, so a reporting problem cannot change the test result.
 */
export type Status = 'passed' | 'failed' | 'skipped' | 'flaky';

export interface Attachment { name: string; type: string; path: string }
export interface Attempt {
  index: number;
  status: 'passed' | 'failed' | 'skipped';
  durationMs: number;
  startedAt?: string;
  error?: { message: string; stack?: string; signature?: string };
  attachments: Attachment[];
}
export interface TestRecord {
  id: string;
  title: string;
  fullTitle: string;
  suite: string;
  file: string;
  status: Status;
  durationMs: number;
  tags: string[];
  attempts: Attempt[];
  steps: { title: string; durationMs: number; status: string }[];
}
export interface RunInfo {
  project: string;
  tool: string;
  language: string;
  env: string;
  baseUrl: string;
  browser: { name: string; version?: string; headless?: boolean };
  startedAt: string;
  finishedAt?: string;
  durationMs: number;
}

export function testId(...parts: string[]): string {
  return createHash('sha1').update(parts.join('|')).digest('hex').slice(0, 12);
}

/** Error text with numbers, ids and addresses removed, so the same cause groups together. */
export function signature(message: string): string {
  return (message.split('\n')[0] || '')
    .replace(/\u001b\[[0-9;]*m/g, '')
    .replace(/https?:\/\/\S+/g, '<url>')
    .replace(/\b[0-9a-f]{8,}\b/gi, '<id>')
    .replace(/\d+/g, 'N')
    .slice(0, 200);
}

export function stripColors(text: string): string {
  return text.replace(/\u001b\[[0-9;]*m/g, '');
}

/** A passed final attempt after a failed one means the test is flaky. */
export function finalStatus(attempts: Attempt[]): Status {
  if (!attempts.length) return 'skipped';
  const last = attempts[attempts.length - 1].status;
  if (last === 'passed') return attempts.some((a) => a.status === 'failed') ? 'flaky' : 'passed';
  return last;
}

/** Copies a file into reports/attachments/<test id>/ and returns its path relative to the report. */
export function keepAttachment(reportDir: string, id: string, source: string, name?: string): string | undefined {
  try {
    if (!source || !fs.existsSync(source)) return undefined;
    const folder = path.join(reportDir, 'attachments', id);
    fs.mkdirSync(folder, { recursive: true });
    const safeName = (name || path.basename(source)).replace(/[^\w.-]+/g, '-');
    const target = path.join(folder, safeName);
    if (path.resolve(source) !== path.resolve(target)) fs.copyFileSync(source, target);
    return path.relative(reportDir, target).split(path.sep).join('/');
  } catch {
    return undefined;
  }
}

function ciDetails(): Record<string, string> {
  const e = process.env;
  if (e.GITHUB_ACTIONS) return { ciProvider: 'GitHub Actions', ciUrl: `${e.GITHUB_SERVER_URL}/${e.GITHUB_REPOSITORY}/actions/runs/${e.GITHUB_RUN_ID}`, buildId: e.GITHUB_RUN_NUMBER || '', branch: e.GITHUB_REF_NAME || '', commit: e.GITHUB_SHA || '' };
  if (e.GITLAB_CI) return { ciProvider: 'GitLab CI', ciUrl: e.CI_PIPELINE_URL || '', buildId: e.CI_PIPELINE_ID || '', branch: e.CI_COMMIT_REF_NAME || '', commit: e.CI_COMMIT_SHA || '' };
  if (e.TF_BUILD) return { ciProvider: 'Azure Pipelines', ciUrl: `${e.SYSTEM_COLLECTIONURI}${e.SYSTEM_TEAMPROJECT}/_build/results?buildId=${e.BUILD_BUILDID}`, buildId: e.BUILD_BUILDNUMBER || '', branch: e.BUILD_SOURCEBRANCHNAME || '', commit: e.BUILD_SOURCEVERSION || '' };
  if (e.JENKINS_URL) return { ciProvider: 'Jenkins', ciUrl: e.BUILD_URL || '', buildId: e.BUILD_NUMBER || '', branch: e.BRANCH_NAME || e.GIT_BRANCH || '', commit: e.GIT_COMMIT || '' };
  if (e.BITBUCKET_BUILD_NUMBER) return { ciProvider: 'Bitbucket Pipelines', ciUrl: `https://bitbucket.org/${e.BITBUCKET_REPO_FULL_NAME}/pipelines/results/${e.BITBUCKET_BUILD_NUMBER}`, buildId: e.BITBUCKET_BUILD_NUMBER, branch: e.BITBUCKET_BRANCH || '', commit: e.BITBUCKET_COMMIT || '' };
  return { ciProvider: e.CI ? 'CI' : '', ciUrl: '', buildId: '', branch: '', commit: '' };
}

function xml(text: string): string {
  return stripColors(text).replace(/[<>&"']/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&apos;' }[c] as string))
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '');
}

function junit(tests: TestRecord[], run: RunInfo): string {
  const suites = new Map<string, TestRecord[]>();
  tests.forEach((t) => suites.set(t.suite || t.file || 'tests', [...(suites.get(t.suite || t.file || 'tests') || []), t]));
  const body = [...suites.entries()].map(([name, list]) => {
    const failures = list.filter((t) => t.status === 'failed').length;
    const skipped = list.filter((t) => t.status === 'skipped').length;
    const time = list.reduce((s, t) => s + t.durationMs, 0) / 1000;
    const cases = list.map((t) => {
      const last = t.attempts[t.attempts.length - 1];
      let inner = '';
      if (t.status === 'failed') inner = `<failure message="${xml(last?.error?.message?.split('\n')[0] || 'failed')}">${xml(last?.error?.stack || last?.error?.message || '')}</failure>`;
      if (t.status === 'skipped') inner = '<skipped/>';
      if (t.status === 'flaky') inner = `<system-out>${xml(`Flaky: passed on attempt ${t.attempts.length}`)}</system-out>`;
      return `    <testcase classname="${xml(name)}" name="${xml(t.title)}" time="${(t.durationMs / 1000).toFixed(3)}">${inner}</testcase>`;
    }).join('\n');
    return `  <testsuite name="${xml(name)}" tests="${list.length}" failures="${failures}" skipped="${skipped}" time="${time.toFixed(3)}">\n${cases}\n  </testsuite>`;
  }).join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<testsuites name="${xml(run.project)}" tests="${tests.length}">\n${body}\n</testsuites>\n`;
}

const IMAGE_LIMIT_BYTES = 20 * 1024 * 1024;

/** Puts screenshots inside the HTML file, up to 20 MB, so one file can be shared. */
function inlineImages(reportDir: string, tests: TestRecord[]): TestRecord[] {
  let used = 0;
  return tests.map((t) => ({
    ...t,
    attempts: t.attempts.map((a) => ({
      ...a,
      attachments: a.attachments.map((att) => {
        if (!att.type.startsWith('image/')) return att;
        const file = path.join(reportDir, att.path);
        if (!fs.existsSync(file)) return att;
        const size = fs.statSync(file).size;
        if (used + size > IMAGE_LIMIT_BYTES) return att;
        used += size;
        return { ...att, path: `data:${att.type};base64,${fs.readFileSync(file).toString('base64')}` };
      }),
    })),
  }));
}

export function writeResults(reportDir: string, run: RunInfo, tests: TestRecord[], shellFile: string, singleFile = false): void {
  try {
    fs.mkdirSync(reportDir, { recursive: true });
    const summary = { total: tests.length, passed: 0, failed: 0, flaky: 0, skipped: 0 };
    tests.forEach((t) => { summary[t.status] += 1; });
    const data = {
      schemaVersion: 1,
      run: { ...run, os: `${os.type()} ${os.release()}`, finishedAt: run.finishedAt || new Date().toISOString(), ...ciDetails() },
      summary,
      tests,
    };
    fs.writeFileSync(path.join(reportDir, 'results.json'), JSON.stringify(data, null, 2), 'utf8');
    fs.writeFileSync(path.join(reportDir, 'junit.xml'), junit(tests, run), 'utf8');
    if (fs.existsSync(shellFile)) {
      const forHtml = singleFile ? { ...data, tests: inlineImages(reportDir, tests) } : data;
      const json = JSON.stringify(forHtml).replace(/</g, '\\u003c');
      const html = fs.readFileSync(shellFile, 'utf8').replace('/*__RESULTS__*/', () => json);
      fs.writeFileSync(path.join(reportDir, 'report.html'), html, 'utf8');
    }
    console.log(`\nReport: ${path.resolve(reportDir, 'report.html')}  (passed ${summary.passed}, failed ${summary.failed}, flaky ${summary.flaky}, skipped ${summary.skipped})`);
  } catch (error) {
    console.error(`Could not write the report: ${(error as Error).message}`);
  }
}
