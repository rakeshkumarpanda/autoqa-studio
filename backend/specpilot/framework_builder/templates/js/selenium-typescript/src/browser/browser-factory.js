const { Builder } = require('selenium-webdriver');
const chrome = require('selenium-webdriver/chrome');
const edge = require('selenium-webdriver/edge');
const firefox = require('selenium-webdriver/firefox');
const safari = require('selenium-webdriver/safari');
const path = require('node:path');
const { config } = require('../config/config');

/**
 * Creates a browser for one test.
 * BROWSER: chrome, edge, firefox or safari. HEADLESS: true or false.
 * GRID_URL: a Selenium Grid or cloud address, for example http://localhost:4444.
 * Selenium Manager downloads the right driver. Set DRIVER_PATH or BROWSER_EXECUTABLE_PATH
 * only on machines that block downloads.
 */
const SUPPORTED_BROWSERS = ['chrome', 'edge', 'firefox', 'safari'];

const DOWNLOADS = path.resolve('downloads');
const WINDOW = { width: 1440, height: 900 };
// The password manager is off: after a sign-in its save or breach bubble can take the mouse, so clicks do nothing.
const NO_PASSWORD_MANAGER = { credentials_enable_service: false, 'profile.password_manager_enabled': false, 'profile.password_manager_leak_detection': false };

function chromeOptions() {
  const options = new chrome.Options();
  if (config.headless) options.addArguments('--headless=new');
  options.addArguments(`--window-size=${WINDOW.width},${WINDOW.height}`, '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage', '--disable-search-engine-choice-screen');
  options.setUserPreferences({ 'download.default_directory': DOWNLOADS, 'download.prompt_for_download': false, ...NO_PASSWORD_MANAGER });
  if (process.env.BROWSER_EXECUTABLE_PATH) options.setChromeBinaryPath(process.env.BROWSER_EXECUTABLE_PATH);
  return options;
}

function edgeOptions() {
  const options = new edge.Options();
  if (config.headless) options.addArguments('--headless=new');
  options.addArguments(`--window-size=${WINDOW.width},${WINDOW.height}`);
  options.setUserPreferences({ 'download.default_directory': DOWNLOADS, ...NO_PASSWORD_MANAGER });
  return options;
}

function firefoxOptions() {
  const options = new firefox.Options();
  if (config.headless) options.addArguments('-headless');
  options.addArguments(`--width=${WINDOW.width}`, `--height=${WINDOW.height}`);
  options.setPreference('browser.download.dir', DOWNLOADS);
  options.setPreference('browser.download.folderList', 2);
  return options;
}

async function createDriver(name = config.browser) {
  const browser = name === 'chromium' ? 'chrome' : name;
  if (!SUPPORTED_BROWSERS.includes(browser)) {
    throw new Error(`Unknown browser "${name}". Use one of: ${SUPPORTED_BROWSERS.join(', ')}`);
  }
  const builder = new Builder().forBrowser(browser === 'edge' ? 'MicrosoftEdge' : browser);
  builder.setChromeOptions(chromeOptions()).setEdgeOptions(edgeOptions()).setFirefoxOptions(firefoxOptions()).setSafariOptions(new safari.Options());
  if (config.gridUrl) builder.usingServer(config.gridUrl);
  else if (process.env.DRIVER_PATH && browser === 'chrome') builder.setChromeService(new chrome.ServiceBuilder(process.env.DRIVER_PATH));
  const driver = await builder.build();
  // Explicit waits only. An implicit wait mixed with explicit waits causes random slow failures.
  await driver.manage().setTimeouts({ implicit: 0, pageLoad: config.timeoutMs * 2, script: config.timeoutMs });
  if (browser === 'safari') await driver.manage().window().setRect(WINDOW);
  return driver;
}

module.exports = { SUPPORTED_BROWSERS, createDriver };
