import { chromium, devices, firefox, webkit, type Browser, type LaunchOptions, type Project } from '@playwright/test';
import { config } from '../config/config';

/**
 * Every browser the framework can run on.
 * Set BROWSER to one name, a comma list (chromium,firefox) or "all".
 * Set GRID_URL to a Playwright server (ws://host:3000/) to run on a remote machine or grid.
 */
const BROWSERS: Record<string, Project['use']> = {
  chromium: { ...devices['Desktop Chrome'] },
  chrome: { ...devices['Desktop Chrome'], channel: 'chrome' },
  edge: { ...devices['Desktop Edge'], channel: 'msedge' },
  firefox: { ...devices['Desktop Firefox'] },
  webkit: { ...devices['Desktop Safari'] },
  safari: { ...devices['Desktop Safari'] },
  'mobile-chrome': { ...devices['Pixel 7'] },
  'mobile-safari': { ...devices['iPhone 14'] },
};

/** A local browser path, for machines that block browser downloads. */
function launchOptions(): LaunchOptions {
  const path = process.env.BROWSER_EXECUTABLE_PATH;
  return path ? { executablePath: path } : {};
}

export function browserProjects(selection: string): Project[] {
  const names = selection === 'all'
    ? ['chromium', 'firefox', 'webkit']
    : selection.split(',').map((name) => name.trim()).filter(Boolean);
  return names.map((name) => {
    const use = BROWSERS[name];
    if (!use) throw new Error(`Unknown browser "${name}". Use one of: ${Object.keys(BROWSERS).join(', ')}, all`);
    return { name, use: { ...use, launchOptions: launchOptions() } };
  });
}

export function remoteConnection(): { wsEndpoint: string } | undefined {
  return config.gridUrl ? { wsEndpoint: config.gridUrl } : undefined;
}

/** Starts a browser outside the test runner, for example in a data setup script. */
export async function launchBrowser(name = config.browser): Promise<Browser> {
  const type = name === 'firefox' ? firefox : name === 'webkit' || name === 'safari' ? webkit : chromium;
  if (config.gridUrl) return type.connect(config.gridUrl);
  const channel = name === 'chrome' ? 'chrome' : name === 'edge' ? 'msedge' : undefined;
  return type.launch({ headless: config.headless, channel, ...launchOptions() });
}
