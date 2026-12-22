/*
 * 供 Codex 聊天在后台调用的账号登记桥接。
 * 凭据仅经标准输入进入，并只写入既有的应用账号库；标准输出绝不包含口令。
 */
const path = require('node:path');
const fs = require('node:fs/promises');
const { AccountManager } = require('../src/services/account_manager');
const { resolveMonitorUserDataPath } = require('./monitor_runtime_paths');

const MAX_INPUT_BYTES = 64 * 1024;

function readPayload() {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    process.stdin.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_INPUT_BYTES) {
        reject(new Error('登记数据过大。'));
        process.stdin.destroy();
        return;
      }
      chunks.push(chunk);
    });
    process.stdin.on('end', () => {
      try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf-8'))); } catch (_error) { reject(new Error('登记数据必须是 JSON 对象。')); }
    });
    process.stdin.on('error', reject);
  });
}

function requireText(payload, key, limit = 160) {
  const value = String(payload?.[key] || '').trim();
  if (!value) throw new Error(`${key} 不能为空。`);
  if (value.length > limit) throw new Error(`${key} 长度不合法。`);
  return value;
}

async function writeRefreshEvent(userDataPath, account) {
  const directory = path.join(userDataPath, 'bridge-events');
  await fs.mkdir(directory, { recursive: true });
  const eventPath = path.join(directory, `refresh-${Date.now()}-${process.pid}.json`);
  // 事件仅用于唤醒已启动的桌面程序，不携带口令或任何论文内容。
  await fs.writeFile(eventPath, JSON.stringify({ type: 'account_registered', account, requestedAt: new Date().toISOString() }), { encoding: 'utf-8', mode: 0o600 });
}

async function main() {
  const payload = await readPayload();
  const account = requireText(payload, 'account');
  const password = requireText(payload, 'password', 512);
  const name = requireText(payload, 'name');
  const userDataPath = resolveMonitorUserDataPath();
  const manager = new AccountManager({ dbPath: path.join(userDataPath, 'db', 'accounts.db'), maxAccounts: 500 });
  await manager.init();
  await manager.upsertAccount({
    account,
    password,
    name,
    studentId: String(payload.studentId || account).trim(),
    major: String(payload.major || '').trim(),
    notes: String(payload.notes || '由 Codex 论文工作流登记').trim(),
    thesisStatus: '未抓取',
    platformRefreshRequestedAt: new Date().toISOString(),
  });
  await writeRefreshEvent(userDataPath, account);
  process.stdout.write(`${JSON.stringify({ success: true, account, platformStatus: '未抓取', refreshRequested: true })}\n`);
}

main().catch((error) => {
  process.stderr.write(`账号登记失败：${error.message}\n`);
  process.exitCode = 1;
});
