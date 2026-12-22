const test = require('node:test');
const assert = require('node:assert/strict');
const { AutomationService, DEFAULT_SELECTORS, parseApprovalLogEntry } = require('../src/services/auth_logic');

function buildService() {
  return new AutomationService({
    profileRoot: 'F:/CodexData/Temp/monitor-auth-test',
    loginUrl: 'https://iam.pt.ouchn.cn/',
    portalUrl: 'https://menhu.pt.ouchn.cn/site/ouchnPc/index',
    practicePlatformUrl: 'https://zhsj.ouc-online.com.cn/#/home',
    detailPageUrl: 'https://zhsj.ouc-online.com.cn/#/myDissertation/thesisDefense'
  });
}

test('包含当前统一身份认证平台的真实登录字段', () => {
  assert.ok(DEFAULT_SELECTORS.accountInput.includes('input[name="name"]'));
  assert.ok(DEFAULT_SELECTORS.passwordInput.includes('input[name="pwd"]'));
  assert.ok(DEFAULT_SELECTORS.privacyAgreementCheckbox.includes('#agreeCheckBox'));
});

test('保留论文阶段的具体待评审状态', () => {
  const service = buildService();
  const detailText = '学生论文详情 初稿待评审 论文申请与指导 终稿指导通过后进入下一步';
  assert.equal(service._extractStatusCandidate(detailText), '初稿待评审');
  assert.equal(service._normalizeStatus('开题报告待评审'), '开题报告待评审');
  assert.equal(service._normalizeStatus('指导状态：评审通过'), '已通过');
});

test('登录页不能被通用文字误判为个人空间', async () => {
  const service = buildService();
  const fakeLoginPage = { url: () => 'https://iam.pt.ouchn.cn/am/oauth2/authorize' };
  assert.equal(await service._isPortalPage(fakeLoginPage), false);
});

test('能够解析审批日志中的老师意见、时间和下载入口', () => {
  const entry = parseApprovalLogEntry({
    text: '指导老师审批 论文题目：桂平市罗贤水库除险加固工程施工管理研究 指导状态：评审通过 指导意见：通过，可上传论文初稿 指导批注：请按要求提交 指导时间：2026-08-30 22:32:05',
    links: [{ text: '批注下载', href: 'https://example.test/feedback.docx' }]
  }, 0, 'https://example.test/detail');
  assert.equal(entry.role, '指导老师');
  assert.equal(entry.status, '评审通过');
  assert.equal(entry.instruction, '通过，可上传论文初稿');
  assert.equal(entry.annotation, '请按要求提交');
  assert.equal(entry.time, '2026-08-30 22:32:05');
  assert.equal(entry.downloadUrl, 'https://example.test/feedback.docx');
});
