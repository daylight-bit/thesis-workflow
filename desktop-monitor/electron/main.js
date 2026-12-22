const path = require('node:path');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const { app, BrowserWindow, ipcMain, shell, dialog, safeStorage } = require('electron');
const { chromium } = require('playwright');

const { AccountManager } = require('../src/services/account_manager');
const { AutomationService } = require('../src/services/auth_logic');
const { resolveMonitorUserDataPath } = require('./monitor_runtime_paths');
const { EmailNotifier } = require('./email_notifier');
const { SubmissionAdapter } = require('../src/services/submission_adapter');

let mainWindow;
let accountManager;
let automationService;
let settingsPath;
let activeRefreshSession = null;
let autoRefreshTimer = null;
let bridgeEventsWatcher = null;
let bridgeRefreshTimer = null;
let emailNotifier;
let submissionAdapter;
let workStarted = false;
const pendingCaptchaResolvers = new Map();

app.setPath('userData', resolveMonitorUserDataPath());

const DEFAULT_SETTINGS = {
  concurrency: 5,
  captchaMode: 'manual',
  openVisibleBrowser: true,
  maxRetries: 2,
  autoRefreshEnabled: true,
  autoRefreshIntervalMinutes: 15,
  autoRefreshRecentCount: 10,
  loginUrl: 'https://iam.pt.ouchn.cn/am/oauth2/authorize?service=initService&response_type=code&client_id=345fcbaf076a4f8a&scope=all&redirect_uri=https%3A%2F%2Fmenhu.pt.ouchn.cn%2Fouchnapp%2Fwap%2Flogin%2Findex&decision=Allow',
  portalUrl: 'https://menhu.pt.ouchn.cn/site/ouchnPc/index',
  practicePlatformUrl: 'https://zhsj.ouc-online.com.cn/#/home',
  detailPageUrl: 'https://zhsj.ouc-online.com.cn/#/myDissertation/thesisDefense',
  selectorOverridesText: '',
  localOutputRoot: path.resolve(__dirname, '..', '..', 'output'),
  emailNotificationEnabled: false,
  emailRecipient: '',
  emailSender: '',
  emailSmtpUser: '',
  emailSmtpHost: 'smtp.qq.com',
  emailSmtpPort: 465,
  emailSmtpSecure: true,
  emailNotifyOnStatusChange: true,
  emailNotifyOnRejection: true,
  emailNotifyOnNewFeedback: true,
  emailCooldownMinutes: 30,
  autoSubmitEnabled: true,
  submissionSelectorsText: ''
};

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1480,
    height: 960,
    minWidth: 1280,
    minHeight: 820,
    backgroundColor: '#F5F5F7',
    title: '论文状态监控助手',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false
    }
  });

  if (app.isPackaged) {
    mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  } else {
    mainWindow.loadURL('http://127.0.0.1:5173');
  }
}

function createServices() {
  const userDataPath = app.getPath('userData');
  const dbPath = path.join(userDataPath, 'db', 'accounts.db');
  const profileRoot = path.join(userDataPath, 'profiles');
  settingsPath = path.join(userDataPath, 'settings.json');

  const credentialStore = safeStorage.isEncryptionAvailable()
    ? {
      encrypt: (value) => `enc:v1:${safeStorage.encryptString(String(value)).toString('base64')}`,
      decrypt: (value) => safeStorage.decryptString(Buffer.from(String(value), 'base64'))
    }
    : null;
  accountManager = new AccountManager({ dbPath, maxAccounts: 500, credentialStore });
  automationService = new AutomationService(buildAutomationConfig(profileRoot, DEFAULT_SETTINGS));
  emailNotifier = new EmailNotifier({ userDataPath, safeStorage, logger: emitRuntimeLog });
  submissionAdapter = new SubmissionAdapter({ automationService, logger: emitRuntimeLog });
}

function registerIpc() {
  ipcMain.handle('settings:get', async () => readSettings());

  ipcMain.handle('settings:save', async (_event, payload) => {
    const safePayload = { ...(payload || {}) };
    // SMTP 授权码只能通过 email:credentials-save 写入系统安全存储。
    delete safePayload.emailSmtpPassword;
    const next = await saveSettings(safePayload);
    const profileRoot = path.join(app.getPath('userData'), 'profiles');
    automationService = new AutomationService(buildAutomationConfig(profileRoot, next));
    submissionAdapter = new SubmissionAdapter({ automationService, logger: emitRuntimeLog });
    setupAutoRefresh(next);
    return next;
  });

  ipcMain.handle('email:credentials-save', async (_event, password) => emailNotifier.savePassword(password));
  ipcMain.handle('email:credentials-status', async () => ({ saved: await emailNotifier.hasPassword(), encryptionAvailable: safeStorage.isEncryptionAvailable() }));
  ipcMain.handle('email:test', async () => {
    const settings = await readSettings();
    return emailNotifier.sendTest(settings);
  });

  ipcMain.handle('examples:get', async () => {
    const examplesDir = path.join(app.getAppPath(), 'examples');
    return {
      examplesDir,
      accountTemplatePath: path.join(examplesDir, 'accounts-template.csv'),
      selectorTemplatePath: path.join(examplesDir, 'selector-overrides.example.json'),
      submissionSelectorTemplatePath: path.join(examplesDir, 'submission-selectors.example.json'),
      submissionSelectorTemplateText: await safeReadText(path.join(examplesDir, 'submission-selectors.example.json')),
      selectorTemplateText: await safeReadText(path.join(examplesDir, 'selector-overrides.example.json'))
    };
  });

  ipcMain.handle('accounts:list', async () => {
    await accountManager.reload();
    return accountManager.listAccounts();
  });

  ipcMain.handle('accounts:save', async (_event, payload) => accountManager.upsertAccount(payload));

  ipcMain.handle('accounts:update', async (_event, { accountId, payload }) => accountManager.updateAccount(accountId, payload));

  ipcMain.handle('accounts:import', async (_event, filePath) => {
    const records = await parseImportFile(filePath);
    return accountManager.bulkUpsertAccounts(records);
  });

  ipcMain.handle('accounts:remove', async (_event, accountId) => {
    await accountManager.removeAccount(accountId);
    return { success: true };
  });

  ipcMain.handle('accounts:clear-attention', async (_event, accountId) => accountManager.clearAttention(accountId));

  ipcMain.handle('accounts:refresh', async (_event, { accountIds = [], concurrency, captchaMode, maxRetries }) => {
    if (!workStarted) throw new Error('请先点击“开始工作”');
    return executeRefreshJobGlobal({ accountIds, concurrency, captchaMode, maxRetries, source: 'manual' });
  });

  ipcMain.handle('accounts:run-auto-refresh-now', async () => {
    if (!workStarted) throw new Error('请先点击“开始工作”');
    return runAutoRefreshJob();
  });

  ipcMain.handle('work:status', async () => ({ started: workStarted, running: Boolean(activeRefreshSession?.running) }));
  ipcMain.handle('work:start', async () => {
    if (workStarted) return { started: true, alreadyStarted: true };
    workStarted = true;
    const settings = await readSettings();
    setupAutoRefresh(settings);
    emitRuntimeLog({ level: 'info', stage: 'work', message: '已开始论文进度监控' });
    runAutoRefreshJob().catch((error) => emitRuntimeLog({ level: 'error', stage: 'work', message: `首次监控失败：${error.message}` }));
    return { started: true, alreadyStarted: false };
  });
  ipcMain.handle('work:stop', async () => {
    workStarted = false;
    if (autoRefreshTimer) { clearInterval(autoRefreshTimer); autoRefreshTimer = null; }
    if (activeRefreshSession) activeRefreshSession.cancelled = true;
    emitRuntimeLog({ level: 'info', stage: 'work', message: '已停止论文进度监控' });
    return { started: false };
  });


  ipcMain.handle('accounts:cancel-refresh', async () => {
    if (activeRefreshSession) {
      activeRefreshSession.cancelled = true;
    }
    return { success: true };
  });

  ipcMain.handle('accounts:export', async (_event, { accountIds = [] } = {}) => {
    const rows = accountIds.length
      ? await accountManager.getAccountsByIds(accountIds)
      : await accountManager.listAccounts();

    const saveResult = await dialog.showSaveDialog(mainWindow, {
      title: '导出账号状态',
      defaultPath: path.join(app.getPath('documents'), `论文状态导出-${Date.now()}.csv`),
      filters: [{ name: 'CSV', extensions: ['csv'] }]
    });

    if (saveResult.canceled || !saveResult.filePath) {
      return { success: false, canceled: true };
    }

    const csv = buildAccountsCsv(rows);
    await fs.writeFile(saveResult.filePath, csv, 'utf-8');
    return { success: true, path: saveResult.filePath };
  });

  ipcMain.handle('logs:export', async (_event, logs = []) => {
    const saveResult = await dialog.showSaveDialog(mainWindow, {
      title: '导出执行日志',
      defaultPath: path.join(app.getPath('documents'), `论文状态日志-${Date.now()}.txt`),
      filters: [{ name: 'Text', extensions: ['txt'] }]
    });

    if (saveResult.canceled || !saveResult.filePath) {
      return { success: false, canceled: true };
    }

    const content = (logs || [])
      .map((item) => `[${item.timestamp || ''}] [${item.level || 'info'}] [${item.stage || 'runtime'}] [${item.account || 'system'}] ${item.message || ''}`)
      .join('\n');
    await fs.writeFile(saveResult.filePath, content, 'utf-8');
    return { success: true, path: saveResult.filePath };
  });

  ipcMain.handle('system:check-playwright', async () => checkPlaywrightRuntime());

  ipcMain.handle('thesis:list-local', async () => {
    const settings = await readSettings();
    await accountManager.reload();
    return scanLocalTheses(settings.localOutputRoot, await accountManager.listAccounts(), settings.autoRefreshIntervalMinutes);
  });

  ipcMain.handle('thesis:pick-output-root', async () => {
    const result = await dialog.showOpenDialog(mainWindow, { title: '选择论文 output 文件夹', properties: ['openDirectory'] });
    if (result.canceled || !result.filePaths[0]) return { canceled: true, settings: await readSettings() };
    return { canceled: false, settings: await saveSettings({ localOutputRoot: result.filePaths[0] }) };
  });

  ipcMain.handle('accounts:open-detail', async (_event, { accountId, visible = true }) => {
    const account = await accountManager.getAccountById(accountId);
    if (!account) {
      throw new Error('账号不存在');
    }
    return automationService.openBrowserContext(account, {
      visible,
      targetUrl: account.detailUrl || undefined
    });
  });

  ipcMain.handle('dialog:pick-file', async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      properties: ['openFile'],
      filters: [{ name: 'JSON / CSV', extensions: ['json', 'csv'] }]
    });
    return result.canceled ? null : result.filePaths[0];
  });

  ipcMain.handle('shell:open-external', async (_event, url) => {
    await shell.openExternal(url);
    return { success: true };
  });

  ipcMain.handle('shell:open-path', async (_event, targetPath) => {
    await shell.openPath(targetPath);
    return { success: true };
  });

  ipcMain.handle('captcha:submit', async (_event, payload) => {
    const handler = pendingCaptchaResolvers.get(payload.requestId);
    if (!handler) {
      throw new Error('验证码请求不存在或已过期');
    }
    pendingCaptchaResolvers.delete(payload.requestId);
    handler.resolve(String(payload.code || '').trim());
    return { success: true };
  });

  ipcMain.handle('captcha:cancel', async (_event, requestId) => {
    const handler = pendingCaptchaResolvers.get(requestId);
    if (!handler) {
      return { success: true };
    }
    pendingCaptchaResolvers.delete(requestId);
    handler.reject(new Error('用户取消了验证码输入'));
    return { success: true };
  });
}

function buildAutomationConfig(profileRoot, settings) {
  return {
    profileRoot,
    loginUrl: settings.loginUrl,
    portalUrl: settings.portalUrl,
    practicePlatformUrl: settings.practicePlatformUrl,
    detailPageUrl: settings.detailPageUrl,
    selectors: parseSelectorOverrides(settings.selectorOverridesText)
  };
}

function parseSelectorOverrides(selectorOverridesText) {
  if (!selectorOverridesText || !String(selectorOverridesText).trim()) {
    return undefined;
  }
  try {
    const parsed = JSON.parse(selectorOverridesText);
    return parsed && typeof parsed === 'object' ? parsed : undefined;
  } catch (_error) {
    return undefined;
  }
}

function emitRuntimeLog(entry) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('runtime:log', {
      timestamp: new Date().toISOString(),
      level: entry.level || 'info',
      message: entry.message || '',
      account: entry.account || '',
      stage: entry.stage || ''
    });
  }
}

function emitQueueStatus(payload) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('runtime:queue', payload);
  }
}

async function readSettings() {
  try {
    const content = await fs.readFile(settingsPath, 'utf-8');
    return { ...DEFAULT_SETTINGS, ...JSON.parse(content) };
  } catch (_error) {
    return { ...DEFAULT_SETTINGS };
  }
}

async function saveSettings(payload = {}) {
  const next = { ...(await readSettings()), ...payload };
  await fs.mkdir(path.dirname(settingsPath), { recursive: true });
  await fs.writeFile(settingsPath, JSON.stringify(next, null, 2), 'utf-8');
  return next;
}

async function safeReadText(filePath) {
  try {
    return await fs.readFile(filePath, 'utf-8');
  } catch (_error) {
    return '';
  }
}

async function syncPlatformFeedbackToLocalMonitor(settings, account, result, statusChanged = false) {
  const feedback = Array.isArray(result.platformFeedback) ? result.platformFeedback.filter((item) => item && item.instruction) : [];
  const approvalLogs = Array.isArray(result.approvalLogs) ? result.approvalLogs.filter((item) => item && item.text) : [];
  const statusText = String(result.thesisStatus || result.rawStatusText || '');
  const isRejected = /[驳退]回|不通过|修改/.test(statusText);
  const isProposalApproved = /开题.*(通过|同意)|开题审核通过/.test(statusText);
  // 每次成功刷新都要写入平台状态与刷新时间；是否变化只影响提醒，不影响“最新状态”证据。
  const root = String(settings.localOutputRoot || '').trim();
  const studentName = String(account.name || '').trim();
  if (!root || !studentName) return;
  const target = path.join(root, studentName, '_artifacts', 'monitor_status.json');
  let current = {};
  try { current = JSON.parse(await fs.readFile(target, 'utf-8')); } catch (_error) { current = {}; }
  await fs.mkdir(path.dirname(target), { recursive: true });
  const now = result.lastUpdatedAt || new Date().toISOString();
  const next = {
    ...current, schema_version: 2, platform_status: result.thesisStatus || current.platform_status || '', last_platform_refresh_at: now,
    platform_feedback: feedback.length ? feedback : (current.platform_feedback || []), platform_feedback_source: feedback.length ? 'platform_detail_page' : (current.platform_feedback_source || ''),
    approval_logs: approvalLogs.length ? approvalLogs : (current.approval_logs || []), approval_logs_source: approvalLogs.length ? 'platform_approval_log' : (current.approval_logs_source || ''),
    local_stage: isRejected ? '导师意见修订' : current.local_stage, local_status: isRejected ? '导师意见待修改' : current.local_status,
    blocking_reasons: isRejected ? ['平台驳回意见未闭环'] : (current.blocking_reasons || []),
    proposal_approval_status: isProposalApproved ? '老师确认通过' : (current.proposal_approval_status || '待提交'),
    thesis_release_status: isProposalApproved && !isRejected ? '已放行' : (isRejected ? '未放行' : (current.thesis_release_status || '未放行'))
  };
  const temporary = `${target}.tmp`;
  await fs.writeFile(temporary, JSON.stringify(next, null, 2), 'utf-8');
  await fs.rename(temporary, target);
}

async function readJsonIfExists(filePath) {
  try { return JSON.parse(await fs.readFile(filePath, 'utf-8')); } catch (_error) { return null; }
}

async function findArtifactFiles(root, targetName, results = []) {
  let entries = [];
  try { entries = await fs.readdir(root, { withFileTypes: true }); } catch (_error) { return results; }
  for (const entry of entries) {
    const entryPath = path.join(root, entry.name);
    if (entry.isFile() && entry.name === targetName) results.push(entryPath);
    else if (entry.isDirectory()) await findArtifactFiles(entryPath, targetName, results);
  }
  return results;
}

async function newestJsonUnder(root, filename) {
  const candidates = await findArtifactFiles(root, filename);
  const withStats = await Promise.all(candidates.map(async (filePath) => ({ filePath, stat: await fs.stat(filePath) })));
  withStats.sort((left, right) => right.stat.mtimeMs - left.stat.mtimeMs);
  if (!withStats.length) return { path: '', value: null, updatedAt: '' };
  return { path: withStats[0].filePath, value: await readJsonIfExists(withStats[0].filePath), updatedAt: withStats[0].stat.mtime.toISOString() };
}

async function readArtifactForWord(studentDir, wordPath, filename) {
  if (!wordPath) return { path: '', value: null, updatedAt: '' };
  const artifactPath = path.join(studentDir, '_artifacts', path.basename(wordPath, path.extname(wordPath)), filename);
  const value = await readJsonIfExists(artifactPath);
  if (!value) return { path: artifactPath, value: null, updatedAt: '' };
  const stat = await fs.stat(artifactPath);
  return { path: artifactPath, value, updatedAt: stat.mtime.toISOString() };
}

function verificationSummary(report) {
  if (!report || typeof report !== 'object') return { overallResult: '', failedChecks: [] };
  const failedChecks = Array.isArray(report.checks)
    ? report.checks.filter((item) => item && item.status !== 'PASS').map((item) => item.name || item.details).filter(Boolean)
    : [];
  return { overallResult: String(report.overall_result || ''), failedChecks };
}

function buildLocalThesisStatus({ hasSubmission, wordCount, qualityGate, verification, render, feedback }) {
  const verificationResult = verificationSummary(verification);
  const unresolvedFeedback = Number(feedback?.unresolved_count || 0);
  const deliveryEligible = qualityGate?.delivery_status === 'final_eligible';
  const renderPassed = render?.available === true && render?.passed === true;
  const verificationPassed = verificationResult.overallResult === 'PASS';
  const reasons = [];
  if (unresolvedFeedback > 0) reasons.push(`导师意见未闭环 ${unresolvedFeedback} 条`);
  if (verificationResult.overallResult && !verificationPassed) reasons.push(`结构验收失败：${verificationResult.failedChecks.slice(0, 2).join('、') || '请查看验收报告'}`);
  if (render?.available === false || render?.passed === false) reasons.push('渲染验收未通过或不可用');
  if (hasSubmission && deliveryEligible && verificationPassed && renderPassed && unresolvedFeedback === 0) return { level: 'ready', label: '可提交', reasons: ['存在唯一可提交终稿，质量、结构和渲染验收均通过'] };
  if (unresolvedFeedback > 0) return { level: 'revise', label: '待按导师意见修改', reasons };
  if (verificationResult.overallResult === 'FAIL' || render?.passed === false) return { level: 'failed', label: '验收失败', reasons };
  if (wordCount > 0 && !deliveryEligible) return { level: 'pending', label: '已有论文，尚不可提交', reasons: reasons.length ? reasons : ['缺少 production 质量门禁或唯一可提交终稿'] };
  return { level: 'missing', label: '尚未生成论文', reasons: ['未发现可提交终稿或历史 Word'] };
}

async function maybeAutoSubmit(settings, account, result) {
  if (!settings.autoSubmitEnabled || settings.userSubmissionConfirmed !== true || !submissionAdapter) return;
  const statusText = String(result?.thesisStatus || '');
  // 已通过、审核中和评审中的材料不重复提交；只有平台明确进入待提交/退回阶段才尝试。
  if (!/(待提交|退回|驳回|待修改|修改)/.test(statusText) || /(审核中|评审中|已通过)/.test(statusText)) return;
  try {
    const report = await scanLocalTheses(settings.localOutputRoot, [account], settings.autoRefreshIntervalMinutes);
    const student = report.students.find((item) => item.studentName === account.name);
    if (!student || student.status.level !== 'ready' || !student.trackedWordPath) {
      emitRuntimeLog({ level: 'info', stage: 'submit', account: account.account, message: '本地论文未通过全部导师意见与渲染验收，暂不提交' });
      return;
    }
    const gate = {
      deliveryStatus: student.deliveryStatus,
      verificationResult: student.verification.overallResult,
      renderPassed: student.render.passed,
      unresolvedFeedback: student.advisorFeedback.unresolvedCount
    };
    const inspected = await submissionAdapter.inspectDocument(student.trackedWordPath, gate);
    if (!inspected.eligible) {
      emitRuntimeLog({ level: 'warn', stage: 'submit', account: account.account, message: `提交前门禁未通过：${inspected.reasons.join('；')}` });
      return;
    }
    if (account.lastSubmissionFingerprint && account.lastSubmissionFingerprint === inspected.fingerprint) return;
    const receipt = await submissionAdapter.submit({ account, documentPath: student.trackedWordPath, settings, gate });
    await accountManager.updateSubmission(account._id, { fingerprint: receipt.fingerprint, receiptText: receipt.receiptText, receiptUrl: receipt.receiptUrl, submittedAt: receipt.submittedAt, error: null });
    emitRuntimeLog({ level: 'success', stage: 'submit', account: account.account, message: `平台自动提交成功：${receipt.receiptText}` });
  } catch (error) {
    await accountManager.updateSubmission(account._id, { error: error.message }).catch(() => null);
    emitRuntimeLog({ level: 'warn', stage: 'submit', account: account.account, message: `自动提交已暂停：${error.message}` });
  }
}

function summarizePlatformStatus(monitorStatus, accounts, refreshIntervalMinutes) {
  const studentId = String(monitorStatus?.student_id || '').trim();
  const studentName = String(monitorStatus?.student_name || '').trim();
  const account = accounts.find((item) => studentId && (item.account === studentId || item.studentId === studentId))
    || accounts.find((item) => studentName && item.name === studentName);
  if (!account) return { linked: false, status: '未关联监控账号', lastRefreshedAt: '', stale: true, error: '' };
  const lastRefreshedAt = String(account.lastPlatformRefreshAt || account.lastUpdatedAt || '');
  const refreshedAt = Date.parse(lastRefreshedAt);
  const staleAfterMs = Math.max(60, Number(refreshIntervalMinutes || DEFAULT_SETTINGS.autoRefreshIntervalMinutes) * 3) * 60 * 1000;
  const stale = !Number.isFinite(refreshedAt) || Date.now() - refreshedAt > staleAfterMs;
  if (account.lastError) return { linked: true, status: '平台状态未刷新', lastRefreshedAt, stale: true, error: String(account.lastError) };
  return { linked: true, status: String(account.thesisStatus || '未抓取'), lastRefreshedAt, stale, error: '' };
}

function applyRecordedLocalStatus(status, monitorStatus, wordCount) {
  const recordedStatus = String(monitorStatus?.local_status || '').trim();
  const recordedReasons = Array.isArray(monitorStatus?.blocking_reasons) ? monitorStatus.blocking_reasons.filter(Boolean).map(String) : [];
  if (status.level === 'ready' || status.level === 'failed' || status.level === 'revise' || !recordedStatus) return status;
  return {
    level: wordCount ? 'pending' : 'missing',
    label: recordedStatus,
    reasons: recordedReasons.length ? recordedReasons : [String(monitorStatus?.local_stage || '论文工作流进行中')]
  };
}

async function scanLocalTheses(outputRoot, accounts = [], refreshIntervalMinutes = DEFAULT_SETTINGS.autoRefreshIntervalMinutes) {
  const root = path.resolve(String(outputRoot || DEFAULT_SETTINGS.localOutputRoot));
  let entries = [];
  try { entries = await fs.readdir(root, { withFileTypes: true }); } catch (_error) { return { root, available: false, students: [], error: '无法读取 output 文件夹，请重新选择目录。' }; }
  const students = [];
  for (const entry of entries.filter((item) => item.isDirectory() && !item.name.startsWith('_'))) {
    const studentDir = path.join(root, entry.name);
    const files = await fs.readdir(studentDir, { withFileTypes: true });
    const words = files.filter((item) => item.isFile() && item.name.toLowerCase().endsWith('.docx') && !item.name.startsWith('~$'));
    const submissionPath = path.join(studentDir, '可提交终稿.docx');
    let hasSubmission = false;
    try { await fs.access(submissionPath); hasSubmission = true; } catch (_error) {}
    const monitor = await readJsonIfExists(path.join(studentDir, '_artifacts', 'monitor_status.json'));
    if (!words.length && !hasSubmission && !monitor) continue;
    const wordsWithStats = await Promise.all(words.map(async (item) => ({ path: path.join(studentDir, item.name), stat: await fs.stat(path.join(studentDir, item.name)) })));
    wordsWithStats.sort((left, right) => right.stat.mtimeMs - left.stat.mtimeMs);
    const trackedWordPath = hasSubmission ? submissionPath : (wordsWithStats[0]?.path || '');
    const [quality, verification, render, feedback, summary] = await Promise.all([
      readArtifactForWord(studentDir, trackedWordPath, 'quality_gate_report.json'), readArtifactForWord(studentDir, trackedWordPath, 'docx_verification.json'),
      readArtifactForWord(studentDir, trackedWordPath, 'render_validation.json'), readArtifactForWord(studentDir, trackedWordPath, 'advisor_feedback_closure.json'),
      readArtifactForWord(studentDir, trackedWordPath, 'run_summary.json')
    ]);
    const computedStatus = buildLocalThesisStatus({ hasSubmission, wordCount: words.length, qualityGate: quality.value, verification: verification.value, render: render.value, feedback: feedback.value });
    const status = applyRecordedLocalStatus(computedStatus, monitor, words.length);
    const latestArtifactAt = [quality.updatedAt, verification.updatedAt, render.updatedAt, feedback.updatedAt, summary.updatedAt].filter(Boolean).sort().at(-1) || '';
    students.push({ studentName: entry.name, studentDir, submissionPath: hasSubmission ? submissionPath : '', trackedWordPath, wordCount: words.length, status, localMonitor: monitor || {}, platform: summarizePlatformStatus(monitor, accounts, refreshIntervalMinutes), qualityProfile: String(quality.value?.quality_profile || ''), deliveryStatus: String(quality.value?.delivery_status || ''), verification: verificationSummary(verification.value), render: { available: Boolean(render.value?.available), passed: Boolean(render.value?.passed) }, advisorFeedback: { available: Boolean(feedback.value?.available), unresolvedCount: Number(feedback.value?.unresolved_count || 0) }, latestArtifactAt });
  }
  students.sort((left, right) => left.studentName.localeCompare(right.studentName, 'zh-CN'));
  return { root, available: true, students };
}

function bridgeEventsDirectory() {
  return path.join(app.getPath('userData'), 'bridge-events');
}

async function consumeBridgeEvents() {
  if (!workStarted) return;
  let entries = [];
  try { entries = await fs.readdir(bridgeEventsDirectory(), { withFileTypes: true }); } catch (_error) { return; }
  const requestedAccounts = [];
  for (const entry of entries) {
    if (!entry.isFile() || !entry.name.endsWith('.json')) continue;
    const eventPath = path.join(bridgeEventsDirectory(), entry.name);
    const event = await readJsonIfExists(eventPath);
    await fs.unlink(eventPath).catch(() => null);
    if (event?.type === 'account_registered' && String(event.account || '').trim()) requestedAccounts.push(String(event.account).trim());
  }
  if (!requestedAccounts.length || activeRefreshSession?.running) return;
  await accountManager.reload();
  const accounts = await Promise.all([...new Set(requestedAccounts)].map((account) => accountManager.getAccountByAccount(account)));
  const ids = accounts.filter(Boolean).map((account) => account._id);
  if (ids.length) await executeRefreshJobGlobal({ accountIds: ids, source: 'bridge' });
}

function scheduleBridgeRefresh() {
  if (bridgeRefreshTimer) clearTimeout(bridgeRefreshTimer);
  bridgeRefreshTimer = setTimeout(() => {
    consumeBridgeEvents().catch((error) => emitRuntimeLog({ level: 'error', stage: 'bridge-refresh', message: error.message }));
  }, 1000);
}

async function setupBridgeEventWatcher() {
  await fs.mkdir(bridgeEventsDirectory(), { recursive: true });
  if (bridgeEventsWatcher) bridgeEventsWatcher.close();
  bridgeEventsWatcher = fsSync.watch(bridgeEventsDirectory(), { persistent: false }, (_eventType, filename) => {
    if (String(filename || '').endsWith('.json')) scheduleBridgeRefresh();
  });
}

function buildAccountsCsv(rows) {
  const headers = ['账号', '姓名', '备注', '当前论文状态', '最后更新时间', '详情链接', '最后错误'];
  const lines = [headers.join(',')];
  for (const row of rows) {
    const values = [
      row.account || '',
      row.name || '',
      row.notes || '',
      row.thesisStatus || '',
      row.lastUpdatedAt || '',
      row.detailUrl || '',
      row.lastError || ''
    ].map(escapeCsvCell);
    lines.push(values.join(','));
  }
  return `\uFEFF${lines.join('\n')}`;
}

function escapeCsvCell(value) {
  const text = String(value ?? '');
  if (text.includes(',') || text.includes('"') || text.includes('\n')) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

async function checkPlaywrightRuntime() {
  try {
    const executablePath = chromium.executablePath();
    await fs.access(executablePath);
    return {
      installed: true,
      executablePath,
      message: '已检测到 Chromium 运行环境'
    };
  } catch (error) {
    return {
      installed: false,
      executablePath: '',
      message: '未检测到 Playwright Chromium，请先执行 npx playwright install chromium',
      error: error.message
    };
  }
}

async function parseImportFile(filePath) {
  const content = await fs.readFile(filePath, 'utf-8');
  const extension = path.extname(filePath).toLowerCase();

  if (extension === '.json') {
    const parsed = JSON.parse(content);
    if (!Array.isArray(parsed)) {
      throw new Error('JSON 导入文件必须是数组');
    }
    return parsed.map(normalizeImportRecord).filter((item) => item.account);
  }

  if (extension === '.csv') {
    const lines = content.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    if (!lines.length) {
      return [];
    }
    const headers = splitCsvLine(lines[0]).map((item) => item.trim());
    return lines.slice(1).map((line) => {
      const values = splitCsvLine(line);
      const record = {};
      headers.forEach((header, index) => {
        record[header] = values[index] || '';
      });
      return normalizeImportRecord(record);
    }).filter((item) => item.account);
  }

  throw new Error('仅支持 JSON 或 CSV 导入');
}

function splitCsvLine(line) {
  const result = [];
  let current = '';
  let inQuotes = false;
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (char === '"') {
      inQuotes = !inQuotes;
      continue;
    }
    if (char === ',' && !inQuotes) {
      result.push(current.trim());
      current = '';
      continue;
    }
    current += char;
  }
  result.push(current.trim());
  return result;
}

function normalizeImportRecord(record) {
  return {
    account: String(record.account || record['账号'] || '').trim(),
    name: String(record.name || record['姓名'] || '').trim(),
    password: String(record.password || record['密码'] || '').trim(),
    notes: String(record.notes || record['备注'] || '').trim()
  };
}

function requestCaptchaInput({ filePath, account }) {
  return new Promise((resolve, reject) => {
    const requestId = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    pendingCaptchaResolvers.set(requestId, { resolve, reject });

    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('captcha:required', {
        requestId,
        filePath,
        account: account.account,
        name: account.name
      });
    }

    setTimeout(() => {
      if (!pendingCaptchaResolvers.has(requestId)) {
        return;
      }
      pendingCaptchaResolvers.delete(requestId);
      reject(new Error('验证码输入超时'));
    }, 180000);
  });
}

async function executeRefreshJobGlobal({ accountIds = [], concurrency, captchaMode, maxRetries, source = 'manual' }) {
    if (activeRefreshSession?.running) {
      throw new Error('当前已有刷新任务正在执行');
    }

    activeRefreshSession = { running: true, cancelled: false, source };
    const settings = await readSettings();
    const accounts = accountIds.length
      ? await accountManager.getAccountsByIds(accountIds)
      : await accountManager.listAccounts();

    try {
      const results = await automationService.refreshStatuses(accounts, {
        concurrency: Number(concurrency || settings.concurrency || DEFAULT_SETTINGS.concurrency),
        captchaMode: captchaMode || settings.captchaMode || DEFAULT_SETTINGS.captchaMode,
        maxRetries: Number(maxRetries ?? settings.maxRetries ?? DEFAULT_SETTINGS.maxRetries),
        shouldCancel: () => Boolean(activeRefreshSession?.cancelled),
        manualCaptchaHandler: ({ filePath, account }) => requestCaptchaInput({ filePath, account }),
        onLog: (entry) => emitRuntimeLog(entry),
        onQueue: (payload) => emitQueueStatus(payload),
        onStatus: async (result) => {
          const previous = await accountManager.getAccountById(result.accountId);
          const updated = await accountManager.updateStatus(result.accountId, {
            thesisStatus: result.thesisStatus,
            detailUrl: result.detailUrl,
            lastError: result.lastError || null,
            rawStatusText: result.rawStatusText || '',
            platformFeedback: result.platformFeedback || [],
            approvalLogs: result.approvalLogs || [],
            lastUpdatedAt: result.lastUpdatedAt
          });
          const statusChanged = Boolean(previous && previous.thesisStatus !== updated.thesisStatus);
          const localStatusNeedsSync = !previous || statusChanged;
          await syncPlatformFeedbackToLocalMonitor(settings, updated, result, localStatusNeedsSync);
          try {
            const notification = await emailNotifier.notifyIfNeeded({ settings, account: updated, previous, updated, result });
            if (notification.sent) emitRuntimeLog({ level: 'info', stage: 'email-notify', account: updated.name, message: '已发送论文状态/反馈通知' });
          } catch (error) {
            // 邮件失败不回滚已抓取的平台状态，下次刷新会继续尝试。
            emitRuntimeLog({ level: 'error', stage: 'email-notify', account: updated.name, message: `邮件通知失败：${error.message}` });
          }
          await maybeAutoSubmit(settings, updated, result);
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('accounts:refresh-progress', {
              ...updated,
              previousThesisStatus: previous?.thesisStatus || '',
              statusChanged
            });
          }
        }
      });

      return results;
    } finally {
      activeRefreshSession = null;
    }
}


app.whenReady().then(async () => {
  createServices();
  await accountManager.init();
  registerIpc();
  createMainWindow();
  await setupBridgeEventWatcher();
  mainWindow.webContents.once('did-finish-load', () => scheduleBridgeRefresh());
});

async function runAutoRefreshJob() {
  if (!workStarted) return { success: true, skipped: true, reason: 'work_not_started' };
  const settings = await readSettings();
  const recentAccounts = await accountManager.listRecentAccounts(settings.autoRefreshRecentCount || DEFAULT_SETTINGS.autoRefreshRecentCount);
  if (!recentAccounts.length) {
    return { success: true, skipped: true };
  }
  return executeRefreshJobGlobal({
    accountIds: recentAccounts.map((item) => item._id),
    concurrency: settings.concurrency,
    captchaMode: settings.captchaMode,
    maxRetries: settings.maxRetries,
    source: 'auto'
  });
}

function setupAutoRefresh(settings) {
  if (autoRefreshTimer) {
    clearInterval(autoRefreshTimer);
    autoRefreshTimer = null;
  }

  if (!workStarted || !settings.autoRefreshEnabled) {
    return;
  }

  const intervalMinutes = Math.max(1, Number(settings.autoRefreshIntervalMinutes || DEFAULT_SETTINGS.autoRefreshIntervalMinutes));
  autoRefreshTimer = setInterval(() => {
    if (activeRefreshSession?.running) {
      return;
    }
    runAutoRefreshJob().catch((error) => emitRuntimeLog({ level: 'error', stage: 'auto-refresh', message: error.message }));
  }, intervalMinutes * 60 * 1000);
}

app.on('window-all-closed', () => {
  if (bridgeEventsWatcher) bridgeEventsWatcher.close();
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
