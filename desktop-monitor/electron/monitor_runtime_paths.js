const os = require('node:os');
const path = require('node:path');

function resolveMonitorUserDataPath() {
  if (process.env.THESIS_MONITOR_USER_DATA) return path.resolve(process.env.THESIS_MONITOR_USER_DATA);
  const appData = process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming');
  return path.join(appData, 'thesis-status-monitor-assistant');
}

module.exports = { resolveMonitorUserDataPath };
