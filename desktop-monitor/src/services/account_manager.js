const path = require('node:path');
const fs = require('node:fs/promises');
const Datastore = require('@seald-io/nedb');

class AccountManager {
  constructor({ dbPath, maxAccounts = 500, credentialStore = null }) {
    this.dbPath = dbPath;
    this.maxAccounts = maxAccounts;
    this.credentialStore = credentialStore;
    this.db = null;
  }

  _protectPassword(password) {
    const value = String(password || '');
    if (!value || !this.credentialStore?.encrypt) return value;
    if (value.startsWith('enc:v1:')) return value;
    return this.credentialStore.encrypt(value);
  }

  _restorePassword(value) {
    const stored = String(value || '');
    if (!stored || !this.credentialStore?.decrypt) return stored;
    if (!stored.startsWith('enc:v1:')) return stored;
    try { return this.credentialStore.decrypt(stored.slice('enc:v1:'.length)); } catch (_error) { return ''; }
  }

  _publicAccount(account) {
    if (!account) return account;
    return { ...account, password: this._restorePassword(account.password) };
  }

  async init() {
    await fs.mkdir(path.dirname(this.dbPath), { recursive: true });
    this.db = new Datastore({ filename: this.dbPath, autoload: true, timestampData: true });
    await this._ensureIndex('account', true);
    await this._ensureIndex('createdAt', false);
    await this._ensureIndex('lastUpdatedAt', false);
  }

  async _ensureIndex(fieldName, unique) {
    return new Promise((resolve, reject) => {
      this.db.ensureIndex({ fieldName, unique }, (error) => {
        if (error) reject(error);
        else resolve();
      });
    });
  }

  async _find(query = {}, sort = { createdAt: 1 }) {
    return new Promise((resolve, reject) => {
      this.db.find(query).sort(sort).exec((error, docs) => {
        if (error) reject(error);
        else resolve(docs || []);
      });
    });
  }

  async _findOne(query) {
    return new Promise((resolve, reject) => {
      this.db.findOne(query, (error, doc) => {
        if (error) reject(error);
        else resolve(doc || null);
      });
    });
  }

  async _insert(doc) {
    return new Promise((resolve, reject) => {
      this.db.insert(doc, (error, newDoc) => {
        if (error) reject(error);
        else resolve(newDoc);
      });
    });
  }

  async _update(query, update, options = {}) {
    return new Promise((resolve, reject) => {
      this.db.update(query, update, options, (error) => {
        if (error) reject(error);
        else resolve();
      });
    });
  }

  async _remove(query, options = {}) {
    return new Promise((resolve, reject) => {
      this.db.remove(query, options, (error, count) => {
        if (error) reject(error);
        else resolve(count);
      });
    });
  }

  async listAccounts() {
    const accounts = await this._find({}, { createdAt: -1 });
    return accounts.map((account) => this._publicAccount(account));
  }

  async reload() {
    return new Promise((resolve, reject) => {
      this.db.loadDatabase((error) => {
        if (error) reject(error);
        else resolve();
      });
    });
  }

  async listRecentAccounts(limit = 10) {
    const items = await this._find({}, { updatedAt: -1 });
    return items.slice(0, Math.max(1, Number(limit || 10))).map((account) => this._publicAccount(account));
  }

  async getAccountById(accountId) {
    return this._publicAccount(await this._findOne({ _id: accountId }));
  }

  async getAccountByAccount(account) {
    return this._publicAccount(await this._findOne({ account: String(account || '').trim() }));
  }

  async getAccountsByIds(accountIds) {
    const accounts = await this._find({ _id: { $in: accountIds } }, { createdAt: 1 });
    return accounts.map((account) => this._publicAccount(account));
  }

  async upsertAccount(payload) {
    const now = new Date().toISOString();
    const account = String(payload.account || '').trim();
    if (!account) {
      throw new Error('账号不能为空');
    }
    const existing = await this._findOne({ account });
    const normalized = {
      account,
      name: String(payload.name ?? existing?.name ?? '').trim(),
      password: Object.prototype.hasOwnProperty.call(payload, 'password')
        ? this._protectPassword(payload.password)
        : String(existing?.password || ''),
      notes: String(payload.notes ?? existing?.notes ?? '').trim(),
      studentId: String(payload.studentId ?? existing?.studentId ?? '').trim(),
      major: String(payload.major ?? existing?.major ?? '').trim(),
      attentionRequired: Boolean(payload.attentionRequired ?? existing?.attentionRequired ?? false),
      thesisStatus: payload.thesisStatus ?? existing?.thesisStatus ?? '未抓取',
      detailUrl: payload.detailUrl ?? existing?.detailUrl ?? '',
      rawStatusText: payload.rawStatusText ?? existing?.rawStatusText ?? '',
      platformFeedback: payload.platformFeedback ?? existing?.platformFeedback ?? [],
      approvalLogs: payload.approvalLogs ?? existing?.approvalLogs ?? [],
      lastError: payload.lastError ?? existing?.lastError ?? null,
      platformRefreshRequestedAt: payload.platformRefreshRequestedAt ?? existing?.platformRefreshRequestedAt ?? null,
      lastPlatformRefreshAt: payload.lastPlatformRefreshAt ?? existing?.lastPlatformRefreshAt ?? null,
      updatedAt: now,
      lastUpdatedAt: payload.lastUpdatedAt ?? existing?.lastUpdatedAt ?? null
      ,lastSubmissionFingerprint: payload.lastSubmissionFingerprint ?? existing?.lastSubmissionFingerprint ?? ''
      ,lastSubmissionReceipt: payload.lastSubmissionReceipt ?? existing?.lastSubmissionReceipt ?? ''
      ,lastSubmissionReceiptUrl: payload.lastSubmissionReceiptUrl ?? existing?.lastSubmissionReceiptUrl ?? ''
      ,lastSubmissionAt: payload.lastSubmissionAt ?? existing?.lastSubmissionAt ?? null
      ,lastSubmissionError: payload.lastSubmissionError ?? existing?.lastSubmissionError ?? null
    };
    if (existing) {
      await this._update({ _id: existing._id }, { $set: normalized }, {});
      return this.getAccountById(existing._id);
    }

    const created = await this._insert({
      ...normalized,
      createdAt: now
    });

    await this._enforceLimit();
    return this.getAccountById(created._id);
  }

  async bulkUpsertAccounts(records = []) {
    const results = [];
    for (const record of records) {
      try {
        const saved = await this.upsertAccount(record);
        results.push({ success: true, account: record.account, data: saved });
      } catch (error) {
        results.push({
          success: false,
          account: record.account || '',
          error: error.message
        });
      }
    }
    return {
      total: records.length,
      successCount: results.filter((item) => item.success).length,
      failedCount: results.filter((item) => !item.success).length,
      results
    };
  }

  async updateAccount(accountId, payload) {
    const current = await this.getAccountById(accountId);
    if (!current) {
      throw new Error('账号不存在');
    }

    const nextAccount = String(payload.account || '').trim();
    if (!nextAccount) {
      throw new Error('账号不能为空');
    }

    const duplicate = await this._findOne({ account: nextAccount });
    if (duplicate && duplicate._id !== accountId) {
      throw new Error('账号已存在');
    }

    await this._update(
      { _id: accountId },
      {
        $set: {
          account: nextAccount,
          name: String(payload.name || '').trim(),
          password: this._protectPassword(payload.password || ''),
          notes: String(payload.notes || '').trim(),
          attentionRequired: Boolean(payload.attentionRequired ?? current.attentionRequired ?? false),
          updatedAt: new Date().toISOString()
        }
      },
      {}
    );

    return this.getAccountById(accountId);
  }

  async updateStatus(accountId, payload) {
    const now = new Date().toISOString();
    const current = await this.getAccountById(accountId);
    const nextStatus = payload.thesisStatus;
    const statusChanged = Boolean(current && current.thesisStatus && current.thesisStatus !== nextStatus);
    await this._update(
      { _id: accountId },
      {
        $set: {
          thesisStatus: payload.thesisStatus,
          detailUrl: payload.detailUrl || '',
          rawStatusText: payload.rawStatusText || '',
          platformFeedback: Array.isArray(payload.platformFeedback) ? payload.platformFeedback : (current?.platformFeedback || []),
          approvalLogs: Array.isArray(payload.approvalLogs) ? payload.approvalLogs : (current?.approvalLogs || []),
          lastError: payload.lastError || null,
          attentionRequired: statusChanged ? true : Boolean(current?.attentionRequired),
          lastUpdatedAt: payload.lastUpdatedAt || now,
          lastPlatformRefreshAt: payload.lastUpdatedAt || now,
          platformRefreshRequestedAt: null,
          updatedAt: now
        }
      },
      {}
    );
    return this.getAccountById(accountId);
  }

  async clearAttention(accountId) {
    await this._update(
      { _id: accountId },
      { $set: { attentionRequired: false, updatedAt: new Date().toISOString() } },
      {}
    );
    return this.getAccountById(accountId);
  }

  async updateSubmission(accountId, payload = {}) {
    const current = await this.getAccountById(accountId);
    if (!current) throw new Error('账号不存在');
    await this._update({ _id: accountId }, { $set: {
      lastSubmissionFingerprint: String(payload.fingerprint || current.lastSubmissionFingerprint || ''),
      lastSubmissionReceipt: String(payload.receiptText || current.lastSubmissionReceipt || ''),
      lastSubmissionReceiptUrl: String(payload.receiptUrl || current.lastSubmissionReceiptUrl || ''),
      lastSubmissionAt: payload.submittedAt || current.lastSubmissionAt || null,
      lastSubmissionError: payload.error || null,
      updatedAt: new Date().toISOString()
    } }, {});
    return this.getAccountById(accountId);
  }

  async removeAccount(accountId) {
    await this._remove({ _id: accountId }, {});
  }

  async _enforceLimit() {
    const accounts = await this._find({}, { createdAt: 1 });
    if (accounts.length <= this.maxAccounts) {
      return;
    }

    const overflow = accounts.length - this.maxAccounts;
    const toDelete = accounts.slice(0, overflow).map((item) => item._id);
    await this._remove({ _id: { $in: toDelete } }, { multi: true });
  }
}

module.exports = {
  AccountManager
};
