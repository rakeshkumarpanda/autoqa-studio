const path = require('node:path');

const { config } = require('../config/config');
const { finalStatus, keepAttachment, signature, stripColors, testId, writeResults } = require('./results-writer');

/** Collects every attempt of every test and writes the shared report at the end of the run. */
class PlaywrightReporter {
  reportDir = path.resolve(config.reportDir);
  attempts = new Map ();
  steps = new Map ();
  startedAt = new Date();
  browserName = config.browser;

  onBegin(fullConfig, _suite) {
    this.startedAt = new Date();
    this.browserName = fullConfig.projects.map((p) => p.name).join(', ') || config.browser;
  }

  onTestEnd(test, result) {
    const id = testId(test.location.file, test.titlePath().join(' > '));
    const attachments = result.attachments.map((a, i) => {
      const name = `${result.retry}-${i}-${path.basename(a.path || a.name)}${a.path ? '' : a.contentType === 'image/png' ? '.png' : '.txt'}`;
      let saved;
      if (a.path) saved = keepAttachment(this.reportDir, id, a.path, name);
      else if (a.body) saved = keepAttachment(this.reportDir, id, this.writeBody(id, name, a.body), name);
      return saved ? { name: a.name, type: a.contentType, path: saved } : undefined;
    }).filter((a) => !!a);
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
    this.steps.set(test, result.steps.filter((s) => s.category === 'test.step').map((s) => ({ title: s.title, durationMs: s.duration, status: s.error ? 'failed' : 'passed' })));
  }

  onEnd(result) {
    const tests = [...this.attempts.entries()].map(([test, attempts]) => {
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

  printsToStdio() {
    return false;
  }

  writeBody(id, name, body) {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const fs = require('node:fs');
    const folder = path.join(this.reportDir, 'attachments', id);
    fs.mkdirSync(folder, { recursive: true });
    const file = path.join(folder, name);
    fs.writeFileSync(file, body);
    return file;
  }
}

module.exports = PlaywrightReporter;
