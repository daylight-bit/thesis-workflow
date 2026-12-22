const crypto = require('node:crypto');
const path = require('node:path');
const fs = require('node:fs/promises');
const nodemailer = require('nodemailer');

/**
 * QQ 邮箱通知服务。普通配置与 SMTP 授权码分离保存，授权码只允许进入
 * Electron userData，并优先使用系统 safeStorage 加密。
 */
class EmailNotifier {
  constructor({ userDataPath, safeStorage, logger = () => {} }) {
    this.secretPath = path.join(userDataPath, 'secure', 'email_smtp.secret.json');
    this.statePath = path.join(userDataPath, 'email_notification_state.json');
    this.safeStorage = safeStorage;
    this.logger = logger;
    this.state = null;
  }

  async loadState() {
    if (this.state) return this.state;
    try {
      this.state = JSON.parse(await fs.readFile(this.statePath, 'utf8'));
    } catch (_error) {
      this.state = { lastSentFingerprintByAccount: {}, lastSentAtByAccount: {}, failedAttempts: {} };
    }
    return this.state;
  }

  async saveState() {
    await fs.mkdir(path.dirname(this.statePath), { recursive: true });
    const temporary = `${this.statePath}.tmp`;
    await fs.writeFile(temporary, JSON.stringify(this.state, null, 2), 'utf8');
    await fs.rename(temporary, this.statePath);
  }

  async savePassword(password) {
    const value = String(password || '');
    if (!value) throw new Error('SMTP 授权码不能为空');
    if (!this.safeStorage || !this.safeStorage.isEncryptionAvailable()) {
      throw new Error('当前系统的安全凭据存储不可用，未保存授权码');
    }
    const encrypted = this.safeStorage.encryptString(value).toString('base64');
    await fs.mkdir(path.dirname(this.secretPath), { recursive: true });
    await fs.writeFile(this.secretPath, JSON.stringify({ version: 1, encrypted }, null, 2), { encoding: 'utf8', mode: 0o600 });
    return { saved: true };
  }

  async hasPassword() {
    try {
      const secret = JSON.parse(await fs.readFile(this.secretPath, 'utf8'));
      return Boolean(secret && secret.encrypted && this.safeStorage && this.safeStorage.isEncryptionAvailable());
    } catch (_error) {
      return false;
    }
  }

  async readPassword() {
    const secret = JSON.parse(await fs.readFile(this.secretPath, 'utf8'));
    if (!secret?.encrypted || !this.safeStorage?.isEncryptionAvailable()) {
      throw new Error('SMTP 授权码不存在或系统无法解密');
    }
    return this.safeStorage.decryptString(Buffer.from(secret.encrypted, 'base64'));
  }

  normalizeFeedback(feedback) {
    return (Array.isArray(feedback) ? feedback : [])
      .map((item) => typeof item === 'string' ? item : [item?.category, item?.instruction, item?.source].filter(Boolean).join('：'))
      .map((item) => String(item).replace(/\s+/g, ' ').trim())
      .filter(Boolean);
  }

  fingerprint({ account, status, feedback }) {
    return crypto.createHash('sha256').update(JSON.stringify({
      accountId: account?._id || account?.account || '',
      status: String(status || '').trim(),
      feedback: this.normalizeFeedback(feedback)
    })).digest('hex');
  }

  isRejection(status) {
    return /驳回|退回|不通过|需修改|修改/.test(String(status || ''));
  }

  async createTransport(settings) {
    const user = String(settings.emailSmtpUser || settings.emailSender || '').trim();
    if (!user) throw new Error('未配置 QQ 发件邮箱');
    const password = await this.readPassword();
    return nodemailer.createTransport({
      host: String(settings.emailSmtpHost || 'smtp.qq.com'),
      port: Number(settings.emailSmtpPort || 465),
      secure: settings.emailSmtpSecure !== false,
      auth: { user, pass: password },
      connectionTimeout: 15000,
      greetingTimeout: 15000,
      socketTimeout: 20000
    });
  }

  buildMessage({ settings, account, previous, updated, result, feedback, test = false }) {
    const status = String(result?.thesisStatus || updated?.thesisStatus || '未知');
    const rejection = this.isRejection(status);
    const subject = test ? '【论文监控】QQ 邮箱通知测试' : `【论文监控】${account?.name || '学生'}的论文${rejection ? '已被驳回，需要修改' : '状态有更新'}`;
    const lines = [
      test ? '这是一封测试邮件，说明 QQ 邮箱通知配置可以正常工作。' : '论文监控检测到新的平台状态或老师反馈。',
      '', `学生：${account?.name || '未填写'}`, `学号：${account?.account || '未填写'}`,
      `平台状态：${status}`, `上次状态：${previous?.thesisStatus || '无记录'}`,
      `刷新时间：${result?.lastUpdatedAt || new Date().toISOString()}`,
      `本地论文状态：${rejection ? '导师意见待修改' : (updated?.thesisStatus || '请在监控页面查看')}`
    ];
    if (!test && feedback.length) {
      lines.push('', '老师/平台反馈：');
      feedback.forEach((item, index) => lines.push(`${index + 1}. ${item}`));
    }
    if (!test && result?.detailUrl) lines.push('', `详情页：${result.detailUrl}`);
    lines.push('', '提示：邮件不包含平台密码、Cookie、授权码或论文正文。');
    return { from: settings.emailSender || settings.emailSmtpUser, to: settings.emailRecipient, subject, text: lines.join('\n') };
  }

  async notifyIfNeeded({ settings, account, previous, updated, result }) {
    if (!settings.emailNotificationEnabled || !String(settings.emailRecipient || '').trim()) return { sent: false, skipped: 'disabled_or_recipient_missing' };
    const feedback = this.normalizeFeedback(result?.platformFeedback);
    // 首次抓取只建立基线，不因“未知 → 当前状态”发送噪声邮件；若同时有驳回或反馈，仍会通知。
    const statusChanged = Boolean(previous && String(previous.thesisStatus || '') !== String(updated?.thesisStatus || ''));
    const rejection = this.isRejection(result?.thesisStatus || updated?.thesisStatus);
    const shouldNotify = (settings.emailNotifyOnStatusChange !== false && statusChanged)
      || (settings.emailNotifyOnNewFeedback !== false && feedback.length > 0)
      || (settings.emailNotifyOnRejection !== false && rejection);
    if (!shouldNotify) return { sent: false, skipped: 'no_new_event' };

    const state = await this.loadState();
    const key = account?._id || account?.account || account?.name || 'unknown';
    const fingerprint = this.fingerprint({ account, status: result?.thesisStatus || updated?.thesisStatus, feedback });
    const now = Date.now();
    const lastAt = Number(state.lastSentAtByAccount[key] || 0);
    const cooldown = Math.max(0, Number(settings.emailCooldownMinutes || 30)) * 60 * 1000;
    if (state.lastSentFingerprintByAccount[key] === fingerprint && now - lastAt < cooldown) return { sent: false, skipped: 'duplicate_or_cooldown' };

    try {
      const transport = await this.createTransport(settings);
      await transport.sendMail(this.buildMessage({ settings, account, previous, updated, result, feedback }));
    } catch (error) {
      state.failedAttempts[key] = Number(state.failedAttempts[key] || 0) + 1;
      await this.saveState();
      throw error;
    }
    state.lastSentFingerprintByAccount[key] = fingerprint;
    state.lastSentAtByAccount[key] = now;
    delete state.failedAttempts[key];
    await this.saveState();
    return { sent: true };
  }

  async sendTest(settings) {
    if (!String(settings.emailRecipient || '').trim()) throw new Error('请先填写收件 QQ 邮箱');
    const transport = await this.createTransport(settings);
    await transport.sendMail(this.buildMessage({ settings, test: true }));
    return { sent: true };
  }
}

module.exports = { EmailNotifier };
