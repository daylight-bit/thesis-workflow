const path = require('node:path');
const fs = require('node:fs/promises');
const crypto = require('node:crypto');
const { chromium } = require('playwright');
const zh = require('../shared/zhCN.json');

const t = (template, params = {}) => String(template).replace(/\{(\w+)\}/g, (_, key) => String(params[key] ?? ''));
const s = zh.selectors;
const l = zh.logs;
const a = zh.automation;

const DEFAULT_SELECTORS = {
  // 统一身份认证平台当前实际字段为 name=name / placeholder=请输入登录名；保留旧选择器兼容历史页面。
  accountInput: ['input[name="name"]', 'input[placeholder*="登录名"]', 'input[name="username"]', '#username', 'input[placeholder*="账号"]'],
  passwordInput: ['input[name="pwd"]', 'input[placeholder*="登录密码"]', 'input[name="password"]', '#password', 'input[type="password"]'],
  captchaInput: ['input[name="captcha"]', '#captcha', `input[placeholder*="${s.captchaPlaceholder}"]`],
  captchaImage: ['img.captcha', `img[alt*="${s.captchaPlaceholder}"]`, '.captcha-box img'],
  privacyAgreementCheckbox: ['#agreeCheckBox', 'input[type="checkbox"][name*="agree"]'],
  submitButton: ['button[type="submit"]', '.login-btn', `button:has-text("${s.login}")`],
  portalHomeMarker: [`text=${s.portalHome}`, `text=${s.shortcut}`, '.portal-shortcut', '.quick-entry'],
  systemShortcutCard: [`text=${s.shortcut}`, '.system-shortcut', '.portal-shortcut'],
  practicePlatformLink: [`a.service-icon-item:has-text("${s.practicePlatform}")`, 'a[href*="zhsj.ouc-online.com.cn"]', `a:has-text("${s.practicePlatform}")`, `text=${s.practicePlatform}`, `.shortcut-item:has-text("${s.practicePlatform}")`],
  practiceHomeMarker: [`text=${s.practiceHome}`, `text=${s.businessPanel}`, '.layout-main'],
  businessPanel: [`text=${s.businessPanel}`, '.business-progress', '.shortcut-area'],
  progressTable: ['.el-table__body-wrapper table', '.el-table table', 'table'],
  progressRows: ['.el-table__body-wrapper tbody tr', '.el-table tbody tr', 'tbody tr'],
  progressHeaders: ['.el-table__header-wrapper thead th', '.el-table thead th', 'thead th'],
  statusText: ['.thesis-status', '[data-role="thesis-status"]', '.business-progress .status-value', '.business-progress .el-tag', '.business-progress .status', `text=${s.statusRevise}`, `text=${s.statusPassed}`, `text=${s.statusPending}`],
  myThesisLink: [`text=${s.myThesis}`, `a:has-text("${s.myThesis}")`, 'a:has-text("论文")'],
  detailLink: [`a:has-text("${s.studentThesisDetail}")`, `a:has-text("${s.thesisDetail}")`, '.detail-link a'],
  rejectionFeedback: ['.reject-reason', '.feedback-content', '.audit-opinion', '[data-role="feedback"]', '.el-alert__description'],
  approvalLogTrigger: ['button:has-text("审批日志")', 'a:has-text("审批日志")', '[data-role="approval-log"]', '.approval-log-trigger'],
  approvalLogDialog: ['[role="dialog"]', '.el-dialog', '.modal', '.approval-log-dialog'],
  defensePageMarker: [`text=${s.studentThesisDetail}`, `text=${s.myThesis}`, `text=${s.thesisDefense}`, '.thesis-defense-page']
};

const THESIS_ROW_PATTERNS = [/论文/, /毕业设计/, /设计/];
const TYPE_HEADER_PATTERNS = [/类型/, /业务/, /类别/, /项目/];
const STATUS_HEADER_PATTERNS = [/状态/, /进度/, /结果/, /审核/];
const ACTION_HEADER_PATTERNS = [/操作/, /详情/, /查看/, /链接/];

function cellCountHint(rowText) {
  return String(rowText).split(' ').filter(Boolean).length;
}

function normalizeText(value) {
  return String(value || '').replace(/\s+/g, ' ').trim();
}

function captureField(text, labels) {
  const pattern = labels.join('|');
  const isTime = labels.some((label) => /时间/.test(label));
  const valuePattern = isTime ? '(.+?)' : '([^：:]+?)';
  const match = String(text || '').match(new RegExp(`(?:${pattern})[：:]\\s*${valuePattern}(?=\\s+(?:论文题目|指导状态|指导意见|指导批注|指导时间|提交时间|审批时间|开题报告)[：:]|$)`));
  return normalizeText(match?.[1] || '');
}

function parseApprovalLogEntry(entry, index = 0, detailUrl = '') {
  const text = normalizeText(entry?.text);
  if (!text) return null;
  const isTeacher = /指导老师审批/.test(text);
  const title = captureField(text, ['论文题目']);
  const status = captureField(text, ['指导状态', '提交状态']);
  const instruction = captureField(text, ['指导意见', '提交意见']);
  const annotation = captureField(text, ['指导批注', '审批批注']);
  const time = captureField(text, ['指导时间', '提交时间', '审批时间']);
  const links = Array.isArray(entry?.links) ? entry.links : [];
  const download = links.find((item) => /下载|开题报告|论文|批注/.test(String(item?.text || ''))) || links[0] || null;
  return {
    id: `approval_${index + 1}_${crypto.createHash('sha1').update(text).digest('hex').slice(0, 10)}`,
    role: isTeacher ? '指导老师' : '学生',
    title,
    status,
    instruction,
    annotation,
    time,
    text,
    downloadText: normalizeText(download?.text || ''),
    downloadUrl: download?.href || '',
    source: 'platform_approval_log',
    detailUrl,
    capturedAt: new Date().toISOString()
  };
}

function mergeSelectors(overrides = {}) {
  const merged = { ...DEFAULT_SELECTORS };
  for (const [key, value] of Object.entries(overrides || {})) {
    if (!value) continue;
    if (Array.isArray(value)) merged[key] = value;
    else if (typeof value === 'string') merged[key] = value.split(/\r?\n|,/).map((item) => item.trim()).filter(Boolean);
  }
  return merged;
}

class AutomationService {
  constructor({ profileRoot, loginUrl, portalUrl, practicePlatformUrl, detailPageUrl, selectors = DEFAULT_SELECTORS }) {
    this.profileRoot = profileRoot;
    this.loginUrl = loginUrl;
    this.portalUrl = portalUrl;
    this.practicePlatformUrl = practicePlatformUrl;
    this.detailPageUrl = detailPageUrl;
    this.selectors = mergeSelectors(selectors);
  }

  async refreshStatuses(accounts, options = {}) {
    const concurrency = Math.max(1, Math.min(Number(options.concurrency || 5), 10));
    const queue = [...accounts];
    const results = [];
    const queueState = { total: accounts.length, queued: accounts.length, running: 0, completed: 0, failed: 0, currentAccounts: [] };
    this._emitQueue(options, queueState);

    const workers = Array.from({ length: concurrency }, async () => {
      while (queue.length) {
        if (this._shouldCancel(options)) {
          this._log(options, { level: 'warn', stage: 'refresh', message: l.refreshCancelled });
          break;
        }
        const account = queue.shift();
        if (!account) break;
        queueState.queued = Math.max(0, queueState.queued - 1);
        queueState.running += 1;
        queueState.currentAccounts = [...queueState.currentAccounts, account.account];
        this._emitQueue(options, queueState);
        const result = await this._fetchWithRetry(account, options);
        results.push(result);
        queueState.running = Math.max(0, queueState.running - 1);
        queueState.completed += 1;
        if (result.lastError) queueState.failed += 1;
        queueState.currentAccounts = queueState.currentAccounts.filter((item) => item !== account.account);
        this._emitQueue(options, queueState);
        if (typeof options.onStatus === 'function') await options.onStatus(result);
      }
    });

    await Promise.all(workers);
    return results;
  }

  async _fetchWithRetry(account, options = {}) {
    const retries = Math.max(0, Number(options.maxRetries || 0));
    let lastError = null;
    this._log(options, { level: 'info', account: account.account, stage: 'refresh', message: t(l.refreshStart, { account: account.account }) });
    for (let attempt = 0; attempt <= retries; attempt += 1) {
      if (this._shouldCancel(options)) throw new Error(l.cancelled);
      try {
        this._log(options, { level: 'info', account: account.account, stage: 'retry', message: t(l.retryAttempt, { attempt: attempt + 1 }) });
        return await this.fetchLatestStatus(account, options);
      } catch (error) {
        lastError = error;
        this._log(options, { level: 'error', account: account.account, stage: 'retry', message: error.message });
        if (attempt < retries) await new Promise((resolve) => setTimeout(resolve, Math.min(2000 * (attempt + 1), 5000)));
      }
    }
    return { accountId: account._id, account: account.account, thesisStatus: a.fetchFailedStatus, detailUrl: account.detailUrl || '', rawStatusText: '', lastUpdatedAt: new Date().toISOString(), lastError: lastError ? lastError.message : l.fetchFailed };
  }

  async fetchLatestStatus(account, options = {}) {
    const context = await this._launchContext(account, { headless: options.visible ? false : true });
    try {
      try {
        return await this._fetchCurrentOuchnStatus(context, account, options);
      } catch (error) {
        this._log(options, { level: 'warn', account: account.account, stage: 'refresh', message: `国开真实页面快速通道失败，回退兼容流程：${error.message}` });
      }
      const page = await context.newPage();
      await this._ensureLogin(page, account, options);
      const practicePage = await this._enterPracticePlatform(context, page, options);
      const status = await this._readLatestStatus(practicePage, options);
      this._log(options, { level: 'success', account: account.account, stage: 'status', message: t(l.fetchSuccess, { status: status.thesisStatus }) });
      const approvalLogs = await this._readApprovalLog(practicePage, options);
      const platformFeedback = await this._readRejectionFeedback(practicePage, status, approvalLogs);
      return { accountId: account._id, account: account.account, thesisStatus: status.thesisStatus, detailUrl: status.detailUrl, rawStatusText: status.rawStatusText, approvalLogs, platformFeedback, lastUpdatedAt: new Date().toISOString(), lastError: null };
    } finally {
      if (!options.keepAlive) await context.close();
    }
  }

  async _fetchCurrentOuchnStatus(context, account, options) {
    const page = await context.newPage();
    await page.goto(this.loginUrl, { waitUntil: 'domcontentloaded', timeout: 15000 });

    if (!page.url().includes('menhu.pt.ouchn.cn')) {
      const accountInput = page.locator('input[name="name"], input[placeholder*="登录名"]').first();
      const passwordInput = page.locator('input[name="pwd"], input[placeholder*="登录密码"]').first();
      const submitButton = page.locator('button[type="submit"]').first();
      await accountInput.waitFor({ state: 'visible', timeout: 10000 });
      const agreement = page.locator('#agreeCheckBox').first();
      if (await agreement.count() && !(await agreement.isChecked().catch(() => true))) await agreement.check();
      await accountInput.fill(account.account);
      await passwordInput.fill(account.password || '');
      await this._handleCaptcha(page, account, options);
      await submitButton.click();
      await page.waitForURL((url) => url.href.includes('menhu.pt.ouchn.cn'), { timeout: 20000 });
    }

    // OAuth 会先经过移动端中转地址，必须显式进入 PC 门户后再查找“综合实践平台”。
    if (this.portalUrl && !page.url().includes('/site/ouchnPc/index')) {
      await page.goto(this.portalUrl, { waitUntil: 'domcontentloaded', timeout: 15000 });
    }
    await page.waitForLoadState('domcontentloaded', { timeout: 8000 }).catch(() => null);
    await page.waitForTimeout(4000);
    let practiceLink = page.locator('a[href*="zhsj.ouc-online.com.cn"]').first();
    try {
      await practiceLink.waitFor({ state: 'visible', timeout: 12000 });
    } catch (_error) {
      // 失效的 OAuth/门户 Cookie 可能停在“看似已登录”的中转页；清理后执行一次确定性登录。
      await context.clearCookies();
      await page.goto(this.loginUrl, { waitUntil: 'domcontentloaded', timeout: 15000 });
      const accountInput = page.locator('input[name="name"], input[placeholder*="登录名"]').first();
      const passwordInput = page.locator('input[name="pwd"], input[placeholder*="登录密码"]').first();
      await accountInput.waitFor({ state: 'visible', timeout: 10000 });
      const agreement = page.locator('#agreeCheckBox').first();
      if (await agreement.count() && !(await agreement.isChecked().catch(() => true))) await agreement.check();
      await accountInput.fill(account.account);
      await passwordInput.fill(account.password || '');
      await this._handleCaptcha(page, account, options);
      await page.locator('button[type="submit"]').first().click();
      await page.waitForURL((url) => url.href.includes('menhu.pt.ouchn.cn'), { timeout: 20000 });
      await page.goto(this.portalUrl, { waitUntil: 'domcontentloaded', timeout: 15000 });
      await page.waitForTimeout(4000);
      practiceLink = page.locator('a[href*="zhsj.ouc-online.com.cn"]').first();
      await practiceLink.waitFor({ state: 'visible', timeout: 20000 });
    }
    const popupPromise = Promise.race([
      page.waitForEvent('popup', { timeout: 12000 }),
      context.waitForEvent('page', { timeout: 12000 })
    ]);
    await practiceLink.click();
    const practicePage = await popupPromise;
    await practicePage.waitForURL((url) => url.href.includes('zhsj.ouc-online.com.cn'), { timeout: 20000 });
    const myThesisLink = practicePage.getByText(s.myThesis, { exact: true }).first();
    await myThesisLink.waitFor({ state: 'visible', timeout: 15000 });
    await myThesisLink.click();
    await practicePage.waitForURL((url) => url.href.includes('/myDissertation/thesisDefense'), { timeout: 15000 });
    await practicePage.locator('body').waitFor({ state: 'visible', timeout: 10000 });
    await practicePage.waitForTimeout(3000);

    const bodyText = normalizeText(await practicePage.locator('body').innerText());
    if (!practicePage.url().includes('/myDissertation/thesisDefense') || !bodyText.includes('学生论文详情')) {
      throw new Error('没有进入学生论文详情页，拒绝使用首页说明文字推断论文状态');
    }
    const rawStatusText = this._extractStatusCandidate(bodyText);
    if (!rawStatusText) throw new Error('论文详情页已打开，但没有识别到当前论文状态');
    const status = { thesisStatus: this._normalizeStatus(rawStatusText), rawStatusText, detailUrl: practicePage.url() };
    const approvalLogs = await this._readApprovalLog(practicePage, options);
    const platformFeedback = await this._readRejectionFeedback(practicePage, status, approvalLogs);
    this._log(options, { level: 'success', account: account.account, stage: 'status', message: t(l.fetchSuccess, { status: status.thesisStatus }) });
    return { accountId: account._id, account: account.account, ...status, approvalLogs, platformFeedback, lastUpdatedAt: new Date().toISOString(), lastError: null };
  }

  async openBrowserContext(account, options = {}) {
    const context = await this._launchContext(account, { headless: false });
    const page = await context.newPage();
    await this._ensureLogin(page, account, options);
    const practicePage = await this._enterPracticePlatform(context, page, options);
    await this._openThesisDetail(practicePage, options);
    return { success: true, profileDir: this._getProfileDir(account), mode: 'playwright-visible' };
  }

  /**
   * 使用已登录会话提交文件。真实平台选择器由配置提供，并要求读取成功回执。
   */
  async submitDocument(account, documentPath, config, options = {}) {
    const context = await this._launchContext(account, { headless: options.visible !== true });
    try {
      const page = await context.newPage();
      await this._ensureLogin(page, account, options);
      const practicePage = await this._enterPracticePlatform(context, page, options);
      await practicePage.goto(config.submissionUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
      const bodyBefore = normalizeText(await practicePage.locator('body').innerText().catch(() => ''));
      if (/登录|重新认证|会话已过期/.test(bodyBefore) && !practicePage.url().includes('zhsj.ouc-online.com.cn')) {
        throw new Error('平台会话已失效，未执行提交');
      }
      const fileInput = practicePage.locator(config.fileInput).first();
      await fileInput.waitFor({ state: 'attached', timeout: 15000 });
      await fileInput.setInputFiles(documentPath);
      const submitButton = practicePage.locator(config.submitButton).first();
      await submitButton.waitFor({ state: 'visible', timeout: 15000 });
      await submitButton.click();
      const marker = practicePage.getByText(config.successMarker, { exact: false }).first();
      await marker.waitFor({ state: 'visible', timeout: 20000 });
      const receiptText = normalizeText(await marker.textContent().catch(() => '')) || config.successMarker;
      return { success: true, receiptText, receiptUrl: practicePage.url(), submittedAt: new Date().toISOString() };
    } finally {
      await context.close();
    }
  }

  async _launchContext(account, { headless = true } = {}) {
    const profileDir = this._getProfileDir(account);
    await fs.mkdir(profileDir, { recursive: true });
    const context = await chromium.launchPersistentContext(profileDir, { headless, viewport: { width: 1440, height: 900 }, locale: 'zh-CN', acceptDownloads: true, args: ['--disable-blink-features=AutomationControlled'] });
    // 平台异常或网络阻断时必须在有限时间内返回失败，不能让整个监控队列永久卡住。
    context.setDefaultTimeout(15000);
    context.setDefaultNavigationTimeout(30000);
    return context;
  }

  _getProfileDir(account) {
    const hashed = crypto.createHash('sha1').update(String(account.account)).digest('hex').slice(0, 16);
    return path.join(this.profileRoot, hashed);
  }

  async _ensureLogin(page, account, options) {
    this._log(options, { level: 'info', account: account.account, stage: 'login', message: l.enterLogin });
    await page.goto(this.loginUrl, { waitUntil: 'domcontentloaded' });
    if (await this._isPortalPage(page)) {
      this._log(options, { level: 'info', account: account.account, stage: 'portal', message: l.alreadyPortal });
      return;
    }
    const accountInput = await this._locateFirst(page, this.selectors.accountInput, { timeout: 15000, visible: true });
    const passwordInput = await this._locateFirst(page, this.selectors.passwordInput, { timeout: 15000, visible: true });
    const submitButton = await this._locateFirst(page, this.selectors.submitButton, { timeout: 15000, visible: true });
    await this._acceptPrivacyAgreement(page, options);
    await accountInput.fill(account.account);
    await passwordInput.fill(account.password || '');
    await this._handleCaptcha(page, account, options);
    this._log(options, { level: 'info', account: account.account, stage: 'login', message: l.submitLogin });
    await Promise.all([page.waitForLoadState('domcontentloaded'), submitButton.click()]);
    await page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => null);
    if (!(await this._isPortalPage(page)) && this.portalUrl) {
      this._log(options, { level: 'info', account: account.account, stage: 'portal', message: l.gotoPortal });
      await page.goto(this.portalUrl, { waitUntil: 'domcontentloaded' });
    }
    await this._locateFirst(page, this.selectors.portalHomeMarker, { timeout: 15000, visible: true, optional: true });
    this._log(options, { level: 'success', account: account.account, stage: 'portal', message: l.enteredPortal });
  }

  async _handleCaptcha(page, account, options) {
    const captchaImage = await this._locateFirst(page, this.selectors.captchaImage, { timeout: 2000, optional: true, visible: true });
    const captchaInput = await this._locateFirst(page, this.selectors.captchaInput, { timeout: 2000, optional: true, visible: true });
    if (!captchaImage || !captchaInput) return;
    this._log(options, { level: 'warn', account: account.account, stage: 'captcha', message: l.captchaDetected });
    const tempDir = path.join(this.profileRoot, '.captcha');
    await fs.mkdir(tempDir, { recursive: true });
    const filePath = path.join(tempDir, `${account.account}-${Date.now()}.png`);
    await captchaImage.screenshot({ path: filePath });
    let captchaCode = '';
    if (options.captchaMode === 'auto' && typeof options.autoCaptchaHandler === 'function') captchaCode = await options.autoCaptchaHandler({ filePath, account, page });
    else if (typeof options.manualCaptchaHandler === 'function') captchaCode = await options.manualCaptchaHandler({ filePath, account, page });
    if (!captchaCode) throw new Error(l.captchaDetected);
    await captchaInput.fill(String(captchaCode).trim());
    this._log(options, { level: 'info', account: account.account, stage: 'captcha', message: l.captchaFilled });
  }

  async _acceptPrivacyAgreement(page, options) {
    const checkbox = await this._locateFirst(page, this.selectors.privacyAgreementCheckbox || [], { timeout: 2000, optional: true, visible: true });
    if (!checkbox || await checkbox.isChecked().catch(() => true)) return;
    await checkbox.check();
    this._log(options, { level: 'info', stage: 'login', message: '已勾选平台登录所需的隐私协议' });
  }

  async _enterPracticePlatform(context, page, options) {
    if (this.portalUrl && !(await this._isPortalPage(page))) {
      await page.goto(this.portalUrl, { waitUntil: 'domcontentloaded' }).catch(() => null);
    }

    let practiceLink = null;
    const officialPracticeLink = page.locator('a[href*="zhsj.ouc-online.com.cn"]').first();
    try {
      await officialPracticeLink.waitFor({ timeout: 15000, state: 'visible' });
      practiceLink = officialPracticeLink;
    } catch (_error) {
      practiceLink = await this._locateFirst(page, this.selectors.practicePlatformLink, { timeout: 5000, visible: true, optional: true });
    }
    this._log(options, { level: 'info', stage: 'platform', message: l.locatePractice });

    let targetPage = page;
    const tryWaitPracticeReady = async (candidatePage) => {
      await candidatePage.waitForLoadState('domcontentloaded', { timeout: 8000 }).catch(() => null);
      await candidatePage.waitForURL((url) => url.href.includes('zhsj.ouc-online.com.cn'), { timeout: 15000 }).catch(() => null);
      await candidatePage.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => null);
      return candidatePage;
    };

    if (practiceLink) {
      const href = await practiceLink.getAttribute('href').catch(() => '');
      try {
        const popupPromise = Promise.race([
          page.waitForEvent('popup', { timeout: 10000 }),
          context.waitForEvent('page', { timeout: 10000 })
        ]);
        await practiceLink.click();
        targetPage = await popupPromise;
        targetPage = await tryWaitPracticeReady(targetPage);
        this._log(options, { level: 'info', stage: 'platform', message: '综合实践平台入口已打开目标页面' });
      } catch (_error) {
        if (href && !href.startsWith('javascript')) {
          const directPage = await context.newPage();
          await directPage.goto(href, { waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => null);
          targetPage = await tryWaitPracticeReady(directPage);
          this._log(options, { level: 'warn', stage: 'platform', message: '平台入口点击未完成，改为直接访问真实认证地址' });
        } else {
          await page.waitForLoadState('domcontentloaded').catch(() => null);
          targetPage = await tryWaitPracticeReady(page);
        }
      }
    } else if (this.practicePlatformUrl) {
      const officialLoginUrl = new URL('/api/auth/goLogin', this.practicePlatformUrl).toString();
      const directPage = await context.newPage();
      await directPage.goto(officialLoginUrl, { waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => null);
      targetPage = await tryWaitPracticeReady(directPage);
      this._log(options, { level: 'warn', stage: 'platform', message: '门户入口未及时渲染，已通过综合实践平台官方认证入口跳转' });
    }

    if (targetPage.url().includes('iam.pt.ouchn.cn')) {
      this._log(options, { level: 'info', stage: 'platform', message: '检测到统一身份认证中转页，等待自动跳转到综合实践平台' });
      await targetPage.waitForURL((url) => url.href.includes('zhsj.ouc-online.com.cn'), { timeout: 15000 }).catch(() => null);
      await targetPage.waitForLoadState('domcontentloaded').catch(() => null);
      await targetPage.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => null);
    }

    const practiceReady = await this._isPracticeHome(targetPage);
    if (!practiceReady && this.practicePlatformUrl) {
      this._log(options, { level: 'warn', stage: 'platform', message: '综合实践平台首页标记未出现，改为直接访问配置的实践平台地址' });
      await targetPage.goto(this.practicePlatformUrl, { waitUntil: 'domcontentloaded' }).catch(() => null);
      await targetPage.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => null);
    }

    return targetPage;
  }

  async _readLatestStatus(page, options) {
    // 真实平台提供固定论文详情页，优先直达可避免首页业务表扫描造成长时间等待。
    if (this.detailPageUrl) {
      try {
        await this._openThesisDetail(page, options);
        const detailStatus = await this._readStatusFromDetail(page, options);
        if (detailStatus) return detailStatus;
      } catch (error) {
        this._log(options, { level: 'warn', stage: 'status', message: `论文详情页读取失败，回退首页业务区：${error.message}` });
      }
    }

    let businessError = null;
    try {
      return await this._readStatusFromBusinessTable(page, options);
    } catch (error) {
      businessError = error;
      this._log(options, { level: 'warn', stage: 'status', message: `首页业务区读取失败，转到论文详情页继续抓取：${error.message}` });
    }

    await this._openThesisDetail(page, options);
    const detailStatus = await this._readStatusFromDetail(page, options);
    if (detailStatus) return detailStatus;

    throw businessError || new Error(t(a.elementNotFound, { selectors: [...this.selectors.businessPanel, ...this.selectors.statusText].join(' | ') }));
  }

  async _readApprovalLog(page, options = {}) {
    let entries = await this._evaluateApprovalLog(page);
    if (!entries.length) {
      const trigger = await this._locateFirst(page, this.selectors.approvalLogTrigger || [], { timeout: 2500, visible: true, optional: true });
      if (trigger) {
        await trigger.click().catch(() => null);
        await page.waitForTimeout(300).catch(() => null);
        entries = await this._evaluateApprovalLog(page);
      }
    }
    if (entries.length) this._log(options, { level: 'info', stage: 'approval-log', message: `已读取 ${entries.length} 条审批日志` });
    return entries;
  }

  async _evaluateApprovalLog(page) {
    const rawEntries = await page.evaluate(() => {
      const clean = (value) => String(value || '').replace(/\s+/g, ' ').trim();
      const visible = (element) => {
        if (!element) return false;
        const style = window.getComputedStyle(element);
        return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity || 1) > 0 && element.getBoundingClientRect().width > 0;
      };
      const roots = [];
      const labels = [...document.querySelectorAll('*')].filter((element) => visible(element) && /指导老师审批|学生提交/.test(clean(element.textContent)));
      for (const label of labels) {
        let current = label;
        for (let depth = 0; current && depth < 8; depth += 1, current = current.parentElement) {
          const text = clean(current.innerText || current.textContent);
          if (text.length > 80 && text.length < 1800 && /论文题目[：:]/.test(text) && (/指导状态[：:]/.test(text) || /开题报告[：:]/.test(text))) {
            roots.push(current);
            break;
          }
        }
      }
      const unique = [];
      for (const root of roots) {
        const text = clean(root.innerText || root.textContent);
        if (unique.some((item) => item.text === text)) continue;
        const links = [...root.querySelectorAll('a[href]')].map((link) => ({ text: clean(link.textContent), href: link.href })).filter((item) => item.href);
        unique.push({ text, links });
      }
      return unique;
    }).catch(() => []);
    return rawEntries.map((entry, index) => parseApprovalLogEntry(entry, index, page.url())).filter(Boolean);
  }

  async _readRejectionFeedback(page, status, approvalLogs = []) {
    const statusText = String(status?.thesisStatus || '') + String(status?.rawStatusText || '');
    const items = [];
    if (/[驳退]回|不通过|修改/.test(statusText)) {
      for (const selector of this.selectors.rejectionFeedback || []) {
        const locator = page.locator(selector).first();
        const text = normalizeText(await locator.textContent({ timeout: 3000 }).catch(() => ''));
        if (text && !items.some((item) => item.instruction === text)) {
          items.push({ id: `platform_${items.length + 1}`, instruction: text, source: 'platform_detail_page', detailUrl: page.url(), capturedAt: new Date().toISOString(), status: 'pending' });
        }
      }
    }
    for (const log of approvalLogs) {
      const instruction = [log.instruction, log.annotation].filter(Boolean).join('；');
      if (!instruction) continue;
      const pending = /驳退|驳回|不通过|修改|待补充/.test(`${log.status} ${instruction}`);
      if (!items.some((item) => item.instruction === instruction)) items.push({ ...log, instruction, status: pending ? 'pending' : 'info' });
    }
    return items;
  }

  async _readStatusFromBusinessTable(page, options) {
    this._log(options, { level: 'info', stage: 'status', message: l.readBusiness });
    const businessAnchor = await this._locateFirst(page, this.selectors.businessPanel, { timeout: 30000, visible: true, optional: true });

    let rows = page.locator(this.selectors.progressRows.join(', '));
    let headers = page.locator(this.selectors.progressHeaders.join(', '));

    if (businessAnchor) {
      const scopedRows = businessAnchor.locator('xpath=following::table[1]//tbody/tr');
      const scopedHeaders = businessAnchor.locator('xpath=following::table[1]//thead/th');
      this._log(options, { level: 'info', stage: 'status', message: '已在业务进展区域附近定位表格，优先读取该区域数据' });
      await scopedRows.first().waitFor({ timeout: 15000, state: 'attached' }).catch(() => null);
      if (await scopedRows.count().catch(() => 0)) rows = scopedRows;
      if (await scopedHeaders.count().catch(() => 0)) headers = scopedHeaders;
    }

    if (!(await rows.count().catch(() => 0))) {
      this._log(options, { level: 'warn', stage: 'status', message: '业务进展区域未发现数据行，回退到全页表格扫描' });
      rows = page.locator(this.selectors.progressRows.join(', '));
      headers = page.locator(this.selectors.progressHeaders.join(', '));
      await rows.first().waitFor({ timeout: 10000, state: 'attached' }).catch(() => null);
    }

    const headerCount = await headers.count().catch(() => 0);
    let typeColumnIndex = 0;
    let statusColumnIndex = 3;
    let actionColumnIndex = 4;
    if (headerCount > 0) {
      for (let index = 0; index < headerCount; index += 1) {
        const headerText = normalizeText(await headers.nth(index).textContent().catch(() => ''));
        if (TYPE_HEADER_PATTERNS.some((pattern) => pattern.test(headerText))) typeColumnIndex = index;
        if (STATUS_HEADER_PATTERNS.some((pattern) => pattern.test(headerText))) statusColumnIndex = index;
        if (ACTION_HEADER_PATTERNS.some((pattern) => pattern.test(headerText))) actionColumnIndex = index;
      }
    }

    const rowCount = await rows.count().catch(() => 0);
    this._log(options, { level: 'info', stage: 'status', message: `检测到 ${rowCount} 行业务数据，状态列索引 ${statusColumnIndex}` });

    let fallback = null;
    for (let index = 0; index < rowCount; index += 1) {
      const row = rows.nth(index);
      const cells = row.locator('td');
      const cellCount = await cells.count().catch(() => 0);
      if (cellCount <= statusColumnIndex) continue;

      const typeText = normalizeText(await cells.nth(typeColumnIndex).textContent().catch(() => ''));
      const latestStatus = normalizeText(await cells.nth(statusColumnIndex).textContent().catch(() => '')) || a.unrecognizedStatus;
      const actionCell = cells.nth(Math.min(actionColumnIndex, cellCount - 1));
      const detailLink = actionCell.locator('a').first();
      const detailUrl = this._resolveUrl(await detailLink.getAttribute('href').catch(() => ''), page.url());

      const result = { thesisStatus: this._normalizeStatus(latestStatus), rawStatusText: latestStatus, detailUrl };
      if (!fallback) fallback = result;
      if (THESIS_ROW_PATTERNS.some((pattern) => pattern.test(typeText))) {
        this._log(options, { level: 'info', stage: 'status', message: `已命中论文业务行，最新状态：${latestStatus}` });
        return result;
      }
    }

    if (fallback) {
      this._log(options, { level: 'warn', stage: 'status', message: `未命中论文业务行，使用首条状态兜底：${fallback.rawStatusText}` });
      return fallback;
    }

    throw new Error(t(a.elementNotFound, { selectors: this.selectors.businessPanel.join(' | ') }));
  }

  async _readStatusFromDetail(page, options) {
    await this._locateFirst(page, this.selectors.defensePageMarker, { timeout: 10000, visible: true, optional: true });

    const selectorStatus = await this._readStatusFromSelectors(page, this.selectors.statusText, { timeout: 4000 });
    if (selectorStatus) {
      this._log(options, { level: 'info', stage: 'status', message: `已从论文详情页状态标签读取：${selectorStatus.rawStatusText}` });
      return { ...selectorStatus, detailUrl: selectorStatus.detailUrl || page.url() || this.detailPageUrl || '' };
    }

    const bodyText = normalizeText(await page.locator('body').textContent().catch(() => ''));
    const textStatus = this._extractStatusCandidate(bodyText);
    if (textStatus) {
      this._log(options, { level: 'info', stage: 'status', message: `已从论文详情页文本解析状态：${textStatus}` });
      return { thesisStatus: this._normalizeStatus(textStatus), rawStatusText: textStatus, detailUrl: page.url() || this.detailPageUrl || '' };
    }

    throw new Error(t(a.elementNotFound, { selectors: this.selectors.statusText.join(' | ') }));
  }

  async _readStatusFromSelectors(page, selectors, { timeout = 2500 } = {}) {
    for (const selector of selectors) {
      const locator = await this._locateFirst(page, [selector], { timeout, visible: true, optional: true });
      if (!locator) continue;
      const rawText = normalizeText(await locator.textContent().catch(() => ''));
      const status = this._extractStatusCandidate(rawText);
      if (!status) continue;
      return { thesisStatus: this._normalizeStatus(status), rawStatusText: rawText || status, detailUrl: '' };
    }
    return null;
  }

  _extractStatusCandidate(text) {
    const value = normalizeText(text);
    if (!value) return '';

    const workflowMatch = value.match(/(?:选题|开题报告?|初稿|修改稿|终稿)(?:待评审|等待指导|审核中|评审中|指导通过|审核通过|评审通过|驳回|退回|不通过)/);
    if (workflowMatch?.[0]) return workflowMatch[0];

    const labelledMatch = value.match(/(?:当前)?(?:论文|审核)?状态[：: ]*(已通过|待修改|待审|审核中|评审中|已提交)/);
    if (labelledMatch?.[1]) return labelledMatch[1];

    if (value.includes(s.statusPassed) || value.includes('审核通过') || value.includes('评审通过')) return s.statusPassed;
    if (value.includes(s.statusRevise)) return s.statusRevise;
    if (value.includes(s.statusPending) || value.includes('审核中') || value.includes('评审中')) return s.statusPending;
    if (value.includes('提交')) return '已提交';
    return '';
  }

  _resolveUrl(href, baseUrl) {
    if (!href) return '';
    try {
      return new URL(href, baseUrl).toString();
    } catch (_error) {
      return href;
    }
  }

  async _openThesisDetail(page, options) {
    this._log(options, { level: 'info', stage: 'detail', message: l.openThesisPage });
    if (this.detailPageUrl) {
      await page.goto(this.detailPageUrl, { waitUntil: 'domcontentloaded' }).catch(() => null);
      const marker = await this._locateFirst(page, this.selectors.defensePageMarker, { timeout: 8000, visible: true, optional: true });
      if (marker) return;
    }
    const myThesisLink = await this._locateFirst(page, this.selectors.myThesisLink, { timeout: 8000, visible: true, optional: true });
    if (myThesisLink) await Promise.all([page.waitForLoadState('domcontentloaded'), myThesisLink.click()]).catch(() => null);
    const detailLink = await this._locateFirst(page, this.selectors.detailLink, { timeout: 8000, visible: true, optional: true });
    if (detailLink) await Promise.all([page.waitForLoadState('domcontentloaded'), detailLink.click()]).catch(() => null);
  }

  async _isPortalPage(page) {
    const currentUrl = page.url();
    if (!currentUrl.includes('menhu.pt.ouchn.cn')) return false;
    const marker = await this._locateFirst(page, this.selectors.portalHomeMarker, { timeout: 3000, visible: true, optional: true });
    return Boolean(marker) || currentUrl.includes('menhu.pt.ouchn.cn');
  }

  async _isPracticeHome(page) {
    if (!page.url().includes('zhsj.ouc-online.com.cn')) return false;
    const marker = await this._locateFirst(page, this.selectors.practiceHomeMarker, { timeout: 5000, visible: true, optional: true });
    return Boolean(marker);
  }

  _normalizeStatus(text) {
    const value = String(text || '').trim();
    if (!value) return a.unknownStatus;
    const workflowMatch = value.match(/(?:选题|开题报告?|初稿|修改稿|终稿)(?:待评审|等待指导|审核中|评审中|指导通过|审核通过|评审通过|驳回|退回|不通过)/);
    if (workflowMatch?.[0]) return workflowMatch[0];
    if (value.includes(s.statusPassed) || value.includes('审核通过') || value.includes('评审通过')) return s.statusPassed;
    if (value.includes(s.statusRevise)) return s.statusRevise;
    if (value.includes(s.statusPending) || value.includes('审核中') || value.includes('评审中') || value.includes('审核')) return s.statusPending;
    if (value.includes('提交')) return '已提交';
    return value;
  }

  async _locateFirst(page, selectors, options = {}) {
    const timeout = options.timeout || 5000;
    const selectorList = Array.isArray(selectors) ? selectors.filter(Boolean) : [];
    const perSelectorTimeout = Math.max(500, Math.ceil(timeout / Math.max(1, selectorList.length)));
    for (const selector of selectorList) {
      const locator = selector.startsWith('text=') ? page.getByText(selector.replace('text=', ''), { exact: false }) : page.locator(selector).first();
      try {
        await locator.waitFor({ timeout: perSelectorTimeout, state: options.visible ? 'visible' : 'attached' });
        return locator;
      } catch (_error) {}
    }
    if (options.optional) return null;
    throw new Error(t(a.elementNotFound, { selectors: selectorList.join(' | ') }));
  }

  _log(options, entry) { if (typeof options.onLog === 'function') options.onLog(entry); }
  _emitQueue(options, state) { if (typeof options.onQueue === 'function') options.onQueue({ ...state, currentAccounts: [...state.currentAccounts] }); }
  _shouldCancel(options) { return typeof options.shouldCancel === 'function' && options.shouldCancel(); }
}

module.exports = { AutomationService, DEFAULT_SELECTORS, parseApprovalLogEntry };
