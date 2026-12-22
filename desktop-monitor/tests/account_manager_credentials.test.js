const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { AccountManager } = require('../src/services/account_manager');

test('账号口令使用凭据存储加密落盘并可供自动化读取', async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'account-credentials-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const credentialStore = {
    encrypt: (value) => `enc:v1:${Buffer.from(value, 'utf8').toString('base64')}`,
    decrypt: (value) => Buffer.from(value, 'base64').toString('utf8')
  };
  const manager = new AccountManager({ dbPath: path.join(root, 'accounts.db'), credentialStore });
  await manager.init();
  await manager.upsertAccount({ account: 'a-1', name: '测试学生', password: 'secret-password' });
  const raw = await fs.readFile(path.join(root, 'accounts.db'), 'utf8');
  assert.equal(raw.includes('secret-password'), false);
  assert.equal((await manager.getAccountByAccount('a-1')).password, 'secret-password');
});

test('旧版明文口令仍可读取，避免升级后账号失效', async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'account-legacy-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const manager = new AccountManager({ dbPath: path.join(root, 'accounts.db') });
  await manager.init();
  await manager.upsertAccount({ account: 'legacy', name: '旧账号', password: 'legacy-password' });
  assert.equal((await manager.getAccountByAccount('legacy')).password, 'legacy-password');
});
