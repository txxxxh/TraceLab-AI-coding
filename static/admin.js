const $ = id => document.getElementById(id);
const { escapeHTML, parseCsrfToken } = window.TraceLabUtils;
const roles = { candidate: '考生', examiner: '考官', admin: '管理员' };
const states = { active: '已启用', pending: '待审批', rejected: '已拒绝', disabled: '已停用' };
let accounts = [];
let permissionLabels = {};
let currentUser;
let editing;
let resetting;

async function api(path, options = {}) {
  const response = await fetch('/api' + path, {
    ...options,
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': parseCsrfToken(document.cookie), ...options.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (response.status === 401) location.href = '/login';
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `请求失败（${response.status}）`);
  return body;
}

function notify(text, error = false) {
  $('message').textContent = text;
  $('message').classList.toggle('error', error);
  $('message').hidden = false;
}

function dateText(value) {
  return value ? new Date(value).toLocaleString('zh-CN', {hour12: false}) : '—';
}

function renderAccounts() {
  const query = $('search').value.trim().toLowerCase();
  const role = $('roleFilter').value;
  const status = $('statusFilter').value;
  const visible = accounts.filter(account =>
    (role === 'all' || account.role === role) && (status === 'all' || account.status === status) &&
    `${account.username} ${account.display_name}`.toLowerCase().includes(query));
  $('accountRows').innerHTML = visible.map(account => {
    const self = account.id === currentUser.id;
    const quick = account.status === 'pending' ? '<button class="text-action" data-action="approve">通过</button><button class="text-action danger" data-action="reject">拒绝</button>' : '';
    const actions = self ? '<span>当前账号</span>' : `${quick}<button class="text-action" data-action="edit">管理</button><button class="text-action" data-action="password">重置密码</button>`;
    const permission = account.role === 'admin' ? '全部管理权限' : account.role === 'examiner' ? `${account.permissions.length} 项授权` : '考生权限';
    return `<tr data-id="${escapeHTML(account.id)}"><td><b>${escapeHTML(account.display_name)}</b><small>@${escapeHTML(account.username)}</small></td><td>${roles[account.role]}</td><td><span class="badge ${account.status}">${states[account.status]}</span></td><td>${permission}</td><td>${escapeHTML(dateText(account.created_at))}</td><td>${actions}</td></tr>`;
  }).join('');
  $('accountEmpty').hidden = visible.length > 0;
  $('totalCount').textContent = accounts.length;
  $('pendingCount').textContent = accounts.filter(a => a.role === 'examiner' && a.status === 'pending').length;
  $('candidateCount').textContent = accounts.filter(a => a.role === 'candidate').length;
  $('examinerCount').textContent = accounts.filter(a => a.role === 'examiner').length;
}

async function refresh() {
  const data = await api('/admin/users');
  accounts = data.users;
  permissionLabels = data.permissions;
  renderAccounts();
}

function configureEditor() {
  const examiner = $('editRole').value === 'examiner';
  $('permissionEditor').hidden = !examiner;
  for (const option of $('editStatus').options) {
    if (['pending', 'rejected'].includes(option.value)) option.disabled = !examiner;
  }
  if (!examiner && ['pending', 'rejected'].includes($('editStatus').value)) $('editStatus').value = 'active';
}

function openEditor(account) {
  editing = account;
  $('editAccount').textContent = `${account.display_name} (@${account.username})`;
  $('editRole').value = account.role;
  $('editStatus').value = account.status;
  $('permissionChecks').replaceChildren(...Object.entries(permissionLabels).map(([key, label]) => {
    const row = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.value = key;
    checkbox.checked = account.role !== 'examiner' || account.permissions.includes(key);
    row.append(checkbox, document.createTextNode(label));
    return row;
  }));
  $('editError').hidden = true;
  configureEditor();
  $('editDialog').showModal();
}

async function changeAccount(account, payload) {
  await api(`/admin/users/${encodeURIComponent(account.id)}`, {method: 'PATCH', body: JSON.stringify(payload)});
  await refresh();
  notify('账号已更新');
}

$('accountRows').addEventListener('click', async event => {
  const button = event.target.closest('[data-action]');
  if (!button) return;
  const account = accounts.find(item => item.id === button.closest('tr').dataset.id);
  if (!account) return;
  if (button.dataset.action === 'edit') return openEditor(account);
  if (button.dataset.action === 'password') {
    resetting = account;
    $('passwordAccount').textContent = `${account.display_name} (@${account.username})`;
    $('newPassword').value = '';
    $('passwordError').hidden = true;
    $('passwordDialog').showModal();
    return;
  }
  if (button.dataset.action === 'approve') {
    openEditor(account);
    $('editStatus').value = 'active';
    return;
  }
  if (!confirm(`拒绝 ${account.display_name} 的考官注册申请？`)) return;
  try { await changeAccount(account, {status: 'rejected'}); } catch (error) { notify(error.message, true); }
});

$('editRole').addEventListener('change', configureEditor);
$('editForm').addEventListener('submit', async event => {
  event.preventDefault();
  const role = $('editRole').value;
  const status = $('editStatus').value;
  const payload = {role, status};
  if (role === 'examiner') payload.permissions = [...$('permissionChecks').querySelectorAll('input:checked')].map(input => input.value);
  if (role === 'admin' && editing.role !== 'admin' && !confirm('授予此账号完整管理员权限？')) return;
  const submit = event.submitter;
  submit.disabled = true;
  try { await changeAccount(editing, payload); $('editDialog').close(); }
  catch (error) { $('editError').textContent = error.message; $('editError').hidden = false; }
  finally { submit.disabled = false; }
});

$('passwordForm').addEventListener('submit', async event => {
  event.preventDefault();
  const submit = event.submitter;
  submit.disabled = true;
  try {
    await api(`/admin/users/${encodeURIComponent(resetting.id)}/reset-password`, {method: 'POST', body: JSON.stringify({password: $('newPassword').value})});
    $('newPassword').value = '';
    $('passwordDialog').close();
    notify('密码已重置，旧登录会话已失效');
  } catch (error) { $('passwordError').textContent = error.message; $('passwordError').hidden = false; }
  finally { submit.disabled = false; }
});

async function refreshAudit() {
  const logs = await api('/admin/audit');
  $('auditRows').innerHTML = logs.map(log => {
    const {before, after} = log.detail;
    const detail = before && after ? `${roles[before.role]}／${states[before.status]} → ${roles[after.role]}／${states[after.status]}；${after.permissions.map(p => permissionLabels[p] || p).join('、') || '无单项授权'}` : '旧登录会话已撤销';
    return `<tr><td>${escapeHTML(dateText(log.at))}</td><td>${escapeHTML(log.actor_username || log.actor_id)}</td><td>${escapeHTML(log.target_username || log.target_id)}</td><td>${log.action === 'password_reset' ? '重置密码' : '修改账号'}</td><td>${escapeHTML(detail)}</td></tr>`;
  }).join('');
  $('auditEmpty').hidden = logs.length > 0;
}

for (const id of ['search', 'roleFilter', 'statusFilter']) $(id).addEventListener(id === 'search' ? 'input' : 'change', renderAccounts);
document.querySelectorAll('[data-filter-role]').forEach(button => button.addEventListener('click', () => {
  $('roleFilter').value = button.dataset.filterRole;
  $('statusFilter').value = button.dataset.filterStatus;
  renderAccounts();
}));
document.querySelectorAll('[data-panel]').forEach(button => button.addEventListener('click', () => {
  document.querySelectorAll('[data-panel]').forEach(item => item.classList.toggle('active', item === button));
  $('accountsPanel').hidden = button.dataset.panel !== 'accounts';
  $('auditPanel').hidden = button.dataset.panel !== 'audit';
  if (button.dataset.panel === 'audit') refreshAudit().catch(error => notify(error.message, true));
}));
$('refresh').onclick = () => refresh().catch(error => notify(error.message, true));
$('refreshAudit').onclick = () => refreshAudit().catch(error => notify(error.message, true));
$('closeEdit').onclick = $('cancelEdit').onclick = () => $('editDialog').close();
$('closePassword').onclick = () => { $('newPassword').value = ''; $('passwordDialog').close(); };
$('backupAction').onclick = async () => {
  try { const result = await api('/admin/backup', {method: 'POST'}); notify(`备份已创建：${result.file}`); }
  catch (error) { notify(error.message, true); }
};
$('logout').onclick = async () => {
  try { await api('/auth/logout', {method: 'POST'}); location.href = '/login'; }
  catch (error) { notify(error.message, true); }
};

async function boot() {
  currentUser = await api('/auth/me');
  if (currentUser.role !== 'admin') { location.href = '/'; return; }
  $('adminName').textContent = `${currentUser.display_name} · 管理员`;
  await refresh();
}
boot().catch(error => notify(error.message, true));
