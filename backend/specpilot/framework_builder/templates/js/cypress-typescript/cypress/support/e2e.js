// Runs before every spec file.
const { register: registerCypressGrep } = require('@cypress/grep');
require('./commands');

// Lets you run one suite by tag: npx cypress run --expose grep=@smoke
registerCypressGrep();
