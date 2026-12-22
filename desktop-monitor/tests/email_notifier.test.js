const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const nodemailer = require('nodemailer');
const { EmailNotifier } = require('../electron/email_notifier');

const settings = {
  emailNotificationEnabled: true,
  emailRecipient: 'receiver@qq.com',
  emailSender: 'sender@qq.com',
  emailSmtpUser: 'sender@qq.com',
  emailCooldownMinutes: 30
};

async function buildNotifier() {
  const root = await fs.mkdtemp(path.join('F:/CodexData/Temp', 'email-notifier-'));
  const notifier = new EmailNotifier({
    userDataPath: root,
    safeStorage: { isEncryptionAvailable: () => true },
    logger: () => {}
  });
  notifier.readPassword = async () => 'AUTH-CODE-PRIVATE';
  return { root, notifier };
}

test('状态无变化不发送，驳回发送且相同反馈去重', async (t) => {
  const sent = [];
  const original = nodemailer.createTransport;
  nodemailer.createTransport = () => ({ sendMail: async (message) => sent.push(message) });
  t.after(() => { nodemailer.createTransport = original; });
  const { root, notifier } = await buildNotifier();
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const account = { _id: 'a1', account: '2020001', name: '测试学生' };
  const unchanged = await notifier.notifyIfNeeded({ settings, account, previous: null, updated: { thesisStatus: '审核中' }, result: { thesisStatus: '审核中', platformFeedback: [] } });
  const rejected = await notifier.notifyIfNeeded({ settings, account, previous: { thesisStatus: '审核中' }, updated: { thesisStatus: '驳回' }, result: { thesisStatus: '驳回', platformFeedback: [{ instruction: '请补充公开来源' }] } });
  const duplicate = await notifier.notifyIfNeeded({ settings, account, previous: { thesisStatus: '审核中' }, updated: { thesisStatus: '驳回' }, result: { thesisStatus: '驳回', platformFeedback: [{ instruction: '请补充公开来源' }] } });
  assert.equal(unchanged.sent, false);
  assert.equal(rejected.sent, true);
  assert.equal(duplicate.sent, false);
  assert.equal(sent.length, 1);
  assert.equal(JSON.stringify(sent).includes('AUTH-CODE-PRIVATE'), false);
});

test('SMTP 发送失败不伪造成功状态，下一次可重试', async (t) => {
  let attempts = 0;
  const original = nodemailer.createTransport;
  nodemailer.createTransport = () => ({ sendMail: async () => { attempts += 1; throw new Error('模拟 SMTP 失败'); } });
  t.after(() => { nodemailer.createTransport = original; });
  const { root, notifier } = await buildNotifier();
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const args = { settings, account: { _id: 'a2', account: '2020002', name: '重试学生' }, previous: { thesisStatus: '审核中' }, updated: { thesisStatus: '驳回' }, result: { thesisStatus: '驳回', platformFeedback: [{ instruction: '请修改摘要' }] } };
  await assert.rejects(() => notifier.notifyIfNeeded(args), /模拟 SMTP 失败/);
  await assert.rejects(() => notifier.notifyIfNeeded(args), /模拟 SMTP 失败/);
  assert.equal(attempts, 2);
});
