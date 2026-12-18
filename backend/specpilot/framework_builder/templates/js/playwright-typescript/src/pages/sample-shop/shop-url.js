const { setting } = require('../../config/config');

/**
 * Sample only. The sample tests run against a public practice shop, not your BASE_URL,
 * so they work as soon as the framework is created.
 * The address comes from SAMPLE_APP_URL in environments/<env>.env.
 */
function shopUrl(pagePath = '') {
  const base = setting('SAMPLE_APP_URL', 'https://automation-practice-lab.onrender.com/e2e-shop/');
  return new URL(pagePath, base.endsWith('/') ? base : `${base}/`).toString();
}

module.exports = { shopUrl };
