/** Small logger with time and level. Set LOG_LEVEL=debug for more detail. */
const LEVELS = ['debug', 'info', 'warn', 'error'];

const threshold = LEVELS.indexOf((process.env.LOG_LEVEL) || 'info');

function write(level, message) {
  if (LEVELS.indexOf(level) < threshold) return;
  const line = `${new Date().toISOString()} ${level.toUpperCase().padEnd(5)} ${message}`;
  if (level === 'error') console.error(line);
  else console.log(line);
}

const log = {
  debug: (message) => write('debug', message),
  info: (message) => write('info', message),
  warn: (message) => write('warn', message),
  error: (message) => write('error', message),
};

module.exports = { log };
