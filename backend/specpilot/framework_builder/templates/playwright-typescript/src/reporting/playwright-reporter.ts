import * as path from 'node:path';
import type { FullConfig, FullResult, Reporter, Suite, TestCase, TestResult, TestStep } from '@playwright/test/reporter';
import { config } from '../config/config';
import { finalStatus, keepAttachment, signature, stripColors, testId, writeResults, type Attempt, type TestRecord } from './results-writer';

/** Collects every attempt of every test and writes the shared report at the end of the run. */
export default class PlaywrightReporter implements Reporter {
  private readonly reportDir = path.resolve(config.reportDir);
  private readonly attempts = new Map<TestCase, Attempt[]>();
  private readonly steps = new Map<TestCase, TestRecord['steps']>();
  private startedAt = new Date();
  private browserName = config.browser;

  onBegin(fullConfig: FullConfig, _suite: Suite): void {
    this.startedAt = new Date();
    this.browserName = fullConfig.projects.map((p) => p.name).join(', ') || config.browser;
  }

  onTestEnd(test: TestCase, result: TestResult): void {
    const id = testId(test.location.file, test.titlePath().join(' > '));
    const attachments = result.attachments.map((a, i) => {
      const name = `${result.retry}-${i}-${path.basename(a.path || a.name)}${a.path ? '' : a.contentType === 'image/png' ? '.png' : '.txt'}`;
      let saved: string | undefined;
      if (a.path) saved = keepAttachment(this.reportDir, id, a.path, name);
      else if (a.body) saved = keepAttachment(this.reportDir, id, this.writeBody(id, name, a.body), name);
      return saved ? { name: a.name, type: a.contentType, path: saved } : undefined;
    }).filter((a): a is { name: string; type: string; path: string } => !!a);
    const status = result.status === 'passed' ? 'passed' : result.status === 'skipped' ? 'skipped' : 'failed';
    const error = result.error ? stripColors(result.error.message || String(result.error.value || '')) : '';
    this.attempts.set(test, [...(this.attempts.get(test) || []), {
      index: result.retry,
      status,
      durationMs: result.duration,
      startedAt: result.startTime.toISOString(),
      error: error ? { message: error, stack: stripColors(result.error?.stack || ''), signature: signature(error) } : undefined,
      attachments,
    }]);
    this.steps.set(test, result.steps.filter((s) => s.category === 'test.step').map((s: TestStep) => ({ title: s.title, durationMs: s.duration, status: s.error ? 'failed' : 'passed' })));
  }

  onEnd(result: FullResult): void {
    const tests: TestRecord[] = [...this.attempts.entries()].map(([test, attempts]) => {
      const file = path.relative(process.cwd(), test.location.file).split(path.sep).join('/');
      const titles = test.titlePath().filter(Boolean);
      return {
        id: testId(test.location.file, test.titlePath().join(' > ')),
        title: test.title,
        fullTitle: titles.join(' > '),
        suite: titles.length > 3 ? titles.slice(2, -1).join(' > ') : file,
        file,
        status: finalStatus(attempts),
        durationMs: attempts.reduce((s, a) => s + a.durationMs, 0),
        tags: [...new Set([...test.tags, ...(test.title.match(/@\w+/g) || [])])],
        attempts,
        steps: this.steps.get(test) || [],
      };
    });
    writeResults(this.reportDir, {
      project: process.env.PROJECT_NAME || '__PROJECT_NAME__',
      tool: 'Playwright',
      language: 'TypeScript',
      env: config.env,
      baseUrl: config.baseUrl,
      browser: { name: this.browserName, headless: config.headless },
      startedAt: this.startedAt.toISOString(),
      durationMs: result.duration,
    }, tests, path.resolve('src/reporting/report-shell.html'), config.reportSingleFile);
  }

  printsToStdio(): boolean {
    return false;
  }

  private writeBody(id: string, name: string, body: Buffer): string {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const fs = require('node:fs') as typeof import('node:fs');
    const folder = path.join(this.reportDir, 'attachments', id);
    fs.mkdirSync(folder, { recursive: true });
    const file = path.join(folder, name);
    fs.writeFileSync(file, body);
    return file;
  }
}
