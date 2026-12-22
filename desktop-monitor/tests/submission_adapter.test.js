const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { SubmissionAdapter } = require('../src/services/submission_adapter');

test('未核验平台选择器时自动提交必须阻断', async () => {
  const adapter = new SubmissionAdapter({ automationService: {} });
  await assert.rejects(() => adapter.submit({ account: {}, documentPath: 'missing.docx', settings: {}, gate: {} }), /未配置并核验真实平台提交选择器/);
});

test('自动提交前检查质量、结构、渲染和导师意见', async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'submission-adapter-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const file = path.join(root, '论文.docx');
  await fs.writeFile(file, 'fixture');
  const adapter = new SubmissionAdapter({ automationService: {} });
  const result = await adapter.inspectDocument(file, { deliveryStatus: 'final_eligible', verificationResult: 'PASS', renderPassed: true, unresolvedFeedback: 1 });
  assert.equal(result.eligible, false);
  assert.match(result.reasons.join('；'), /导师意见未闭环/);
});

test('平台没有成功回执时不得标记提交成功', async () => {
  const adapter = new SubmissionAdapter({ automationService: { submitDocument: async () => ({ success: true, receiptText: '' }) } });
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'submission-receipt-'));
  const file = path.join(root, '论文.docx');
  await fs.writeFile(file, 'fixture');
  await assert.rejects(() => adapter.submit({ account: { account: 'a' }, documentPath: file, settings: { userSubmissionConfirmed: true, submissionSelectorsText: JSON.stringify({ submissionUrl: 'https://example.test', fileInput: 'input[type=file]', submitButton: 'button', successMarker: '提交成功' }) }, gate: { deliveryStatus: 'final_eligible', verificationResult: 'PASS', renderPassed: true, unresolvedFeedback: 0 } }), /平台未返回明确提交成功回执/);
  await fs.rm(root, { recursive: true, force: true });
});

test('没有用户最终确认时停在待提交确认', async () => {
  const adapter = new SubmissionAdapter({ automationService: { submitDocument: async () => ({ success: true, receiptText: 'ok' }) } });
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'submission-confirm-'));
  const file = path.join(root, '论文.docx');
  await fs.writeFile(file, 'fixture');
  const settings = { submissionSelectorsText: JSON.stringify({ submissionUrl: 'https://example.test', fileInput: 'input[type=file]', submitButton: 'button', successMarker: '提交成功' }) };
  await assert.rejects(() => adapter.submit({ account: {}, documentPath: file, settings, gate: { deliveryStatus: 'final_eligible', verificationResult: 'PASS', renderPassed: true, unresolvedFeedback: 0 } }), /用户明确确认/);
  await fs.rm(root, { recursive: true, force: true });
});
