const fs = require('node:fs/promises');
const crypto = require('node:crypto');

/**
 * 学校平台提交适配器。
 * 选择器必须由真实平台页面核验后配置；缺少任一选择器时主动阻断，避免误传文件。
 */
class SubmissionAdapter {
  constructor({ automationService, logger = () => {} } = {}) {
    this.automationService = automationService;
    this.logger = logger;
  }

  parseConfig(settings = {}) {
    const text = String(settings.submissionSelectorsText || '').trim();
    if (!text) return null;
    try {
      const value = JSON.parse(text);
      if (!value || typeof value !== 'object') return null;
      return {
        submissionUrl: String(value.submissionUrl || '').trim(),
        fileInput: String(value.fileInput || '').trim(),
        submitButton: String(value.submitButton || '').trim(),
        successMarker: String(value.successMarker || '').trim(),
        stage: String(value.stage || '').trim()
      };
    } catch (_error) {
      return null;
    }
  }

  async inspectDocument(documentPath, gate = {}) {
    const result = { eligible: false, fingerprint: '', reasons: [] };
    if (!documentPath) { result.reasons.push('未找到待提交 Word'); return result; }
    try {
      const data = await fs.readFile(documentPath);
      result.fingerprint = crypto.createHash('sha256').update(data).digest('hex');
    } catch (error) {
      result.reasons.push(`无法读取 Word：${error.message}`);
      return result;
    }
    if (gate.deliveryStatus !== 'final_eligible') result.reasons.push('质量门禁不是 final_eligible');
    if (gate.verificationResult !== 'PASS') result.reasons.push('结构验收未通过');
    if (gate.renderPassed !== true) result.reasons.push('渲染验收未通过');
    if (Number(gate.unresolvedFeedback || 0) > 0) result.reasons.push(`导师意见未闭环 ${gate.unresolvedFeedback} 条`);
    result.eligible = result.reasons.length === 0;
    return result;
  }

  async submit({ account, documentPath, settings, gate }) {
    const config = this.parseConfig(settings);
    if (!config || !config.submissionUrl || !config.fileInput || !config.submitButton || !config.successMarker) {
      throw new Error('未配置并核验真实平台提交选择器，已阻断自动提交');
    }
    if (settings.userSubmissionConfirmed !== true) {
      throw new Error('最终提交必须由用户明确确认，已停在待提交确认');
    }
    const inspected = await this.inspectDocument(documentPath, gate);
    if (!inspected.eligible) throw new Error(`提交前验收未通过：${inspected.reasons.join('；')}`);
    const receipt = await this.automationService.submitDocument(account, documentPath, config, { visible: false });
    if (!receipt || !receipt.success || !receipt.receiptText) throw new Error('平台未返回明确提交成功回执，已阻断');
    this.logger({ level: 'success', stage: 'submit', account: account.account, message: `已取得${config.stage || '文件'}提交回执` });
    return { ...receipt, fingerprint: inspected.fingerprint, stage: config.stage };
  }
}

module.exports = { SubmissionAdapter };
