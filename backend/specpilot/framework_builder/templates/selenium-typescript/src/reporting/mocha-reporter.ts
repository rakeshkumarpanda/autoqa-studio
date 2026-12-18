import * as path from 'node:path';
import { reporters, Runner, type MochaOptions, type Test } from 'mocha';
import { config } from '../config/config';
import { attachmentsFor } from './attachments';
import { finalStatus, signature, stripColors, testId, writeResults, type Attempt, type TestRecord } from './results-writer';

/**
 * Prints progress like the spec reporter and writes the shared report at the end.
 * A test that failed and then passed on retry is reported as flaky.
 */
const { EVENT_RUN_BEGIN, EVENT_RUN_END, EVENT_TEST_FAIL, EVENT_TEST_PASS, EVENT_TEST_PENDING, EVENT_TEST_RETRY } = Runner.constants;

class MochaReporter extends reporters.Spec {
  private readonly attempts = new Map<string, { test: Test; list: Attempt[] }>();
  private startedAt = new Date();

  constructor(runner: Runner, options?: MochaOptions) {
    super(runner, options);
    runner.on(EVENT_RUN_BEGIN, () => { this.startedAt = new Date(); });
    runner.on(EVENT_TEST_RETRY, (test: Test, error: Error) => this.add(test, 'failed', error));
    runner.on(EVENT_TEST_PASS, (test: Test) => this.add(test, 'passed'));
    runner.on(EVENT_TEST_FAIL, (test: Test, error: Error) => this.add(test, 'failed', error));
    runner.on(EVENT_TEST_PENDING, (test: Test) => this.add(test, 'skipped'));
    runner.once(EVENT_RUN_END, () => this.write());
  }

  private add(test: Test, status: Attempt['status'], error?: Error): void {
    const key = test.fullTitle();
    const entry = this.attempts.get(key) || { test, list: [] };
    const message = error ? stripColors(error.message || String(error)) : '';
    entry.list.push({
      index: entry.list.length,
      status,
      durationMs: test.duration || 0,
      error: error ? { message, stack: stripColors(error.stack || ''), signature: signature(message) } : undefined,
      attachments: [],
    });
    entry.test = test;
    this.attempts.set(key, entry);
  }

  private write(): void {
    const tests: TestRecord[] = [...this.attempts.entries()].map(([fullTitle, { test, list }]) => {
      list.forEach((attempt) => { attempt.attachments = attachmentsFor(fullTitle, attempt.index); });
      const file = test.file ? path.relative(process.cwd(), test.file).split(path.sep).join('/') : '';
      return {
        id: testId(fullTitle),
        title: test.title,
        fullTitle,
        suite: test.parent?.fullTitle() || file,
        file,
        status: finalStatus(list),
        durationMs: list.reduce((sum, a) => sum + a.durationMs, 0),
        tags: test.fullTitle().match(/@[\w-]+/g) || [],
        attempts: list,
        steps: [],
      };
    });
    writeResults(path.resolve(config.reportDir), {
      project: process.env.PROJECT_NAME || '__PROJECT_NAME__',
      tool: 'Selenium',
      language: 'TypeScript',
      env: config.env,
      baseUrl: config.baseUrl,
      browser: { name: config.browser, headless: config.headless },
      startedAt: this.startedAt.toISOString(),
      durationMs: Date.now() - this.startedAt.getTime(),
    }, tests, path.resolve('src/reporting/report-shell.html'), config.reportSingleFile);
  }
}

module.exports = MochaReporter;
