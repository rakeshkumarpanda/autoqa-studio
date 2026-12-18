// Runs before every spec file.
import { register as registerCypressGrep } from '@cypress/grep';
import './commands';

// Lets you run one suite by tag: npx cypress run --expose grep=@smoke
registerCypressGrep();
