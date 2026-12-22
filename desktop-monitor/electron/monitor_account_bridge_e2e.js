/* 账号桥接验收：仅使用虚拟账号，验证口令不会被回显或写入唤醒事件。 */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { AccountManager } = require('../src/services/account_manager');

async function runBridge(userDataRoot, payload) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [path.join(__dirname, 'monitor_account_bridge.js')], {
      env: { ...process.env, THESIS_MONITOR_USER_DATA: userDataRoot },
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe']
    });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (chunk) => { stdout += chunk; });
    child.stderr.on('data', (chunk) => { stderr += chunk; });
    child.on('error', reject);
    child.on('close', (code) => code === 0 ? resolve({ stdout, stderr }) : reject(new Error(`bridge exit=${code}: ${stderr}`)));
    child.stdin.end(JSON.stringify(payload));
  });
}

(async () => {
  const userDataRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'thesis_monitor_bridge_'));
  const password = 'fixture-password-not-for-output';
  try {
    const result = await runBridge(userDataRoot, { account: 'bridge-100', password, name: '桥接测试学生', studentId: 'bridge-100', major: '行政管理' });
    assert.equal(result.stdout.includes(password), false);
    const output = JSON.parse(result.stdout.trim());
    assert.deepEqual(output, { success: true, account: 'bridge-100', platformStatus: '未抓取', refreshRequested: true });

    const accountManager = new AccountManager({ dbPath: path.join(userDataRoot, 'db', 'accounts.db') });
    await accountManager.init();
    const account = await accountManager.getAccountByAccount('bridge-100');
    assert.equal(account.name, '桥接测试学生');
    assert.equal(account.major, '行政管理');
    assert.ok(account.platformRefreshRequestedAt);

    const events = await fs.readdir(path.join(userDataRoot, 'bridge-events'));
    assert.equal(events.length, 1);
    const eventText = await fs.readFile(path.join(userDataRoot, 'bridge-events', events[0]), 'utf-8');
    assert.equal(eventText.includes(password), false);
    console.log('monitor_account_bridge_e2e: PASS');
  } finally {
    await fs.rm(userDataRoot, { recursive: true, force: true });
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
