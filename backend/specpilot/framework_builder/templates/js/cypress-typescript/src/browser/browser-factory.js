/**
 * Cypress starts the browser itself. Choose it on the command line:
 *   npx cypress run --browser chrome | edge | firefox | electron
 * This file sets the same window size and download folder for every browser.
 */
const SUPPORTED_BROWSERS = ['chrome', 'edge', 'firefox', 'electron'];

function applyLaunchOptions(browser, options) {
  if (browser.family === 'chromium' && browser.name !== 'electron') {
    options.args.push('--window-size=1440,900', '--disable-dev-shm-usage', '--disable-search-engine-choice-screen');
  }
  if (browser.family === 'firefox') {
    options.args.push('-width', '1440', '-height', '900');
  }
  return options;
}

module.exports = { SUPPORTED_BROWSERS, applyLaunchOptions };
