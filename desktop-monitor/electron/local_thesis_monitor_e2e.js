/* 本地论文真实状态的 Electron 端到端验收：通过 preload IPC 而非直接调用内部函数。 */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { _electron: electron } = require('playwright');
const { AccountManager } = require('../src/services/account_manager');

async function writeArtifact(studentDir, stem, filename, payload) {
  const artifactDir = path.join(studentDir, '_artifacts', stem);
  await fs.mkdir(artifactDir, { recursive: true });
  await fs.writeFile(path.join(artifactDir, filename), JSON.stringify(payload), 'utf-8');
}

async function createFixture() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'thesis_monitor_e2e_'));
  const readyDir = path.join(root, '可提交学生');
  const reviseDir = path.join(root, '待改学生');
  const failedDir = path.join(root, '失败学生');
  const pendingDir = path.join(root, '待验学生');
  const topicDir = path.join(root, '待选题学生');
  for (const directory of [readyDir, reviseDir, failedDir, pendingDir, topicDir]) await fs.mkdir(directory, { recursive: true });

  await fs.writeFile(path.join(readyDir, '可提交终稿.docx'), 'fixture');
  await writeArtifact(readyDir, '可提交终稿', 'quality_gate_report.json', { delivery_status: 'final_eligible' });
  await writeArtifact(readyDir, '可提交终稿', 'docx_verification.json', { overall_result: 'PASS', checks: [] });
  await writeArtifact(readyDir, '可提交终稿', 'render_validation.json', { available: true, passed: true });

  await fs.writeFile(path.join(reviseDir, '可提交终稿.docx'), 'fixture');
  await writeArtifact(reviseDir, '可提交终稿', 'quality_gate_report.json', { delivery_status: 'final_eligible' });
  await writeArtifact(reviseDir, '可提交终稿', 'docx_verification.json', { overall_result: 'PASS', checks: [] });
  await writeArtifact(reviseDir, '可提交终稿', 'render_validation.json', { available: true, passed: true });
  await writeArtifact(reviseDir, '可提交终稿', 'advisor_feedback_closure.json', { available: true, unresolved_count: 2 });

  await fs.writeFile(path.join(failedDir, '可提交终稿.docx'), 'fixture');
  await writeArtifact(failedDir, '可提交终稿', 'quality_gate_report.json', { delivery_status: 'final_eligible' });
  await writeArtifact(failedDir, '可提交终稿', 'docx_verification.json', { overall_result: 'FAIL', checks: [{ name: 'toc', status: 'FAIL' }] });
  await writeArtifact(failedDir, '可提交终稿', 'render_validation.json', { available: true, passed: false });

  await fs.writeFile(path.join(pendingDir, '历史稿.docx'), 'fixture');
  await fs.mkdir(path.join(topicDir, '_artifacts'), { recursive: true });
  await fs.writeFile(path.join(topicDir, '_artifacts', 'monitor_status.json'), JSON.stringify({
    student_name: '待选题学生', student_id: 'demo-100', local_stage: '选题确认', local_status: '待确认论文题目',
    last_local_update_at: new Date().toISOString(), blocking_reasons: ['尚未确认正式选题']
  }), 'utf-8');
  return root;
}

(async () => {
  const fixtureRoot = await createFixture();
  const userDataRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'thesis_monitor_user_data_'));
  const accountManager = new AccountManager({ dbPath: path.join(userDataRoot, 'db', 'accounts.db') });
  await accountManager.init();
  await accountManager.upsertAccount({ account: 'demo-100', studentId: 'demo-100', name: '待选题学生', password: 'fixture-password', thesisStatus: '待审', lastPlatformRefreshAt: new Date().toISOString() });
  const electronApp = await electron.launch({ args: ['.'], env: { ...process.env, THESIS_MONITOR_USER_DATA: userDataRoot } });
  try {
    const window = await electronApp.firstWindow();
    await window.waitForLoadState('domcontentloaded');
    const previousSettings = await window.evaluate(() => window.monitorApi.getSettings());
    await window.evaluate((root) => window.monitorApi.saveSettings({ localOutputRoot: root }), fixtureRoot);
    const report = await window.evaluate(() => window.monitorApi.listLocalTheses());
    const statusByName = Object.fromEntries(report.students.map((item) => [item.studentName, item.status.label]));
    assert.equal(statusByName['可提交学生'], '可提交');
    assert.equal(statusByName['待改学生'], '待按导师意见修改');
    assert.equal(statusByName['失败学生'], '验收失败');
    assert.equal(statusByName['待验学生'], '已有论文，尚不可提交');
    assert.equal(statusByName['待选题学生'], '待确认论文题目');
    const topicStudent = report.students.find((item) => item.studentName === '待选题学生');
    assert.equal(topicStudent.platform.status, '待审');
    assert.equal(topicStudent.platform.stale, false);

    await window.getByText('本地论文', { exact: true }).click();
    await window.getByText('本地论文真实状态', { exact: true }).waitFor();
    await window.getByText('刷新本地状态', { exact: true }).click();
    await window.getByText('可提交学生', { exact: true }).waitFor();
    await window.getByText('待按导师意见修改', { exact: true }).waitFor();
    await window.getByText('验收失败', { exact: true }).waitFor();
    await window.getByText('已有论文，尚不可提交', { exact: true }).waitFor();
    await window.getByText('待确认论文题目', { exact: true }).waitFor();
    await window.getByText('学校平台：待审', { exact: false }).waitFor();
    await window.evaluate((settings) => window.monitorApi.saveSettings({ localOutputRoot: settings.localOutputRoot }), previousSettings);
    console.log('local_thesis_monitor_e2e: PASS');
  } finally {
    await electronApp.close();
    await fs.rm(fixtureRoot, { recursive: true, force: true });
    await fs.rm(userDataRoot, { recursive: true, force: true });
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
