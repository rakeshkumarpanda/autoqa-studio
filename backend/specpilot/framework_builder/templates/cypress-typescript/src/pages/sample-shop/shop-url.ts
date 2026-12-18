/**
 * Sample only. The sample tests run against a public practice shop, not your base URL,
 * so they work as soon as the framework is created.
 * The address comes from SAMPLE_APP_URL in environments/<env>.env, through cypress.config.ts.
 */
export function shopUrl(pagePath = ''): string {
  const base = String(Cypress.expose('SAMPLE_APP_URL') || 'https://automation-practice-lab.onrender.com/e2e-shop/');
  return new URL(pagePath, base.endsWith('/') ? base : `${base}/`).toString();
}
