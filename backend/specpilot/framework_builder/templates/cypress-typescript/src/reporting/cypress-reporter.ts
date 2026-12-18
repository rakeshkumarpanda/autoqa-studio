import * as path from 'node:path';
import { config } from '../config/config';
import { finalStatus, keepAttachment, signature, stripColors, testId, writeResults, type Attempt, type TestRecord } from './results-writer';

/**
 * Turns the Cypress run results into the shared report.
 * Cypress names failure screenshots after the test titles, which links each one to its test and attempt.
 */
interface CyTest { title: string[]; state: string; duration?: number; displayError?: string | null; attempts?: { state: string }[] }
interface CyScreenshot { path: string; name?: string | null; takenAt?: string }
interface CyRun { spec: { relative: string }; tests: CyTest[] | null; screenshots?: CyScreenshot[]; stats?: { duration?: number } }
interface CyResults { runs?: CyRun[]; startedTestsAt?: string; totalDuration?: number; browserName?: string; browserVersion?: string; status?: string }

function attemptOf(file: string): number {
  const match = path.basename(file).match(/\(attempt (\d+)\)/);
  return match ? Number(match[1]) - 1 : 0;
}

export function writeCypressReport(results: CyResults): void {
  if (!results || results.status === 'failed' || !results.runs) return;
  const reportDir = path.resolve(config.reportDir);
  const tests: TestRecord[] = [];
  for (const run of results.runs) {
    const shots = run.screenshots || [];
    for (const t of run.tests || []) {
      const fullTitle = t.title.join(' > ');
      const id = testId(run.spec.relative, fullTitle);
      const states = t.attempts && t.attempts.length ? t.attempts.map((a) => a.state) : [t.state];
      const prefix = t.title.join(' -- ');
      const attempts: Attempt[] = states.map((state, index) => {
        const status = state === 'passed' ? 'passed' : state === 'pending' || state === 'skipped' ? 'skipped' : 'failed';
        const files = shots.filter((s) => path.basename(s.path).startsWith(prefix.slice(0, 200)) && attemptOf(s.path) === index);
        const message = status === 'failed' && t.displayError ? stripColors(t.displayError) : '';
        return {
          index,
          status,
          durationMs: index === states.length - 1 ? t.duration || 0 : 0,
          error: message ? { message: message.split('\n')[0], stack: message, signature: signature(message) } : undefined,
          attachments: files.map((s) => ({ name: 'screenshot', type: 'image/png', path: keepAttachment(reportDir, id, s.path, `${index}-${path.basename(s.path)}`) || '' })).filter((a) => a.path),
        };
      });
      tests.push({
        id,
        title: t.title[t.title.length - 1],
        fullTitle,
        suite: t.title.slice(0, -1).join(' > ') || run.spec.relative,
        file: run.spec.relative,
        status: finalStatus(attempts),
        durationMs: t.duration || 0,
        tags: fullTitle.match(/@[\w-]+/g) || [],
        attempts,
        steps: [],
      });
    }
  }
  writeResults(reportDir, {
    project: process.env.PROJECT_NAME || '__PROJECT_NAME__',
    tool: 'Cypress',
    language: 'TypeScript',
    env: config.env,
    baseUrl: config.baseUrl,
    browser: { name: results.browserName || 'chrome', version: results.browserVersion, headless: true },
    startedAt: results.startedTestsAt || new Date().toISOString(),
    durationMs: results.totalDuration || 0,
  }, tests, path.resolve('src/reporting/report-shell.html'), config.reportSingleFile);
}
