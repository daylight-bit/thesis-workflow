const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('monitorApi', {
  getSettings: () => ipcRenderer.invoke('settings:get'),
  saveSettings: (payload) => ipcRenderer.invoke('settings:save', payload),
  saveEmailCredentials: (password) => ipcRenderer.invoke('email:credentials-save', password),
  getEmailCredentialStatus: () => ipcRenderer.invoke('email:credentials-status'),
  testEmailNotification: () => ipcRenderer.invoke('email:test'),
  getExamples: () => ipcRenderer.invoke('examples:get'),
  checkPlaywright: () => ipcRenderer.invoke('system:check-playwright'),
  listLocalTheses: () => ipcRenderer.invoke('thesis:list-local'),
  pickLocalOutputRoot: () => ipcRenderer.invoke('thesis:pick-output-root'),
  listAccounts: () => ipcRenderer.invoke('accounts:list'),
  saveAccount: (payload) => ipcRenderer.invoke('accounts:save', payload),
  updateAccount: (payload) => ipcRenderer.invoke('accounts:update', payload),
  importAccounts: (filePath) => ipcRenderer.invoke('accounts:import', filePath),
  exportAccounts: (payload) => ipcRenderer.invoke('accounts:export', payload),
  removeAccount: (accountId) => ipcRenderer.invoke('accounts:remove', accountId),
  clearAttention: (accountId) => ipcRenderer.invoke('accounts:clear-attention', accountId),
  refreshAccounts: (payload) => ipcRenderer.invoke('accounts:refresh', payload),
  runAutoRefreshNow: () => ipcRenderer.invoke('accounts:run-auto-refresh-now'),
  startWork: () => ipcRenderer.invoke('work:start'),
  stopWork: () => ipcRenderer.invoke('work:stop'),
  getWorkStatus: () => ipcRenderer.invoke('work:status'),
  cancelRefresh: () => ipcRenderer.invoke('accounts:cancel-refresh'),
  openAccountDetail: (payload) => ipcRenderer.invoke('accounts:open-detail', payload),
  exportLogs: (logs) => ipcRenderer.invoke('logs:export', logs),
  pickFile: () => ipcRenderer.invoke('dialog:pick-file'),
  openExternal: (url) => ipcRenderer.invoke('shell:open-external', url),
  openPath: (targetPath) => ipcRenderer.invoke('shell:open-path', targetPath),
  submitCaptcha: (payload) => ipcRenderer.invoke('captcha:submit', payload),
  cancelCaptcha: (requestId) => ipcRenderer.invoke('captcha:cancel', requestId),
  onRefreshProgress: (handler) => {
    const listener = (_event, payload) => handler(payload);
    ipcRenderer.on('accounts:refresh-progress', listener);
    return () => ipcRenderer.removeListener('accounts:refresh-progress', listener);
  },
  onCaptchaRequired: (handler) => {
    const listener = (_event, payload) => handler(payload);
    ipcRenderer.on('captcha:required', listener);
    return () => ipcRenderer.removeListener('captcha:required', listener);
  },
  onRuntimeLog: (handler) => {
    const listener = (_event, payload) => handler(payload);
    ipcRenderer.on('runtime:log', listener);
    return () => ipcRenderer.removeListener('runtime:log', listener);
  },
  onQueueStatus: (handler) => {
    const listener = (_event, payload) => handler(payload);
    ipcRenderer.on('runtime:queue', listener);
    return () => ipcRenderer.removeListener('runtime:queue', listener);
  }
});
