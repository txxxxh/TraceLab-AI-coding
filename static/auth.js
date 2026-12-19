const $ = id => document.getElementById(id);
let mode = 'login';
const passwordRule = '密码须为 8–128 位，包含英文字母和数字';

function showError(message) {
  $('authError').textContent = message;
  $('authError').classList.remove('success');
  $('authError').classList.remove('hidden');
}

function switchMode(next) {
  mode = next;
  document.querySelectorAll('.auth-tabs button').forEach(button => {
    button.classList.toggle('active', button.dataset.mode === mode);
  });
  $('registerFields').classList.toggle('hidden', mode !== 'register');
  $('submitAuth').textContent = mode === 'login' ? '登录' : '创建账号';
  $('password').placeholder = mode === 'login' ? '请输入密码' : passwordRule;
  $('password').autocomplete = mode === 'login' ? 'current-password' : 'new-password';
  $('switchHint').innerHTML = mode === 'login'
    ? '还没有账号？<button data-switch="register">立即注册</button>'
    : '已经有账号？<button data-switch="login">返回登录</button>';
  $('authError').classList.add('hidden');
  document.querySelector('[data-switch]')?.addEventListener('click', event => {
    switchMode(event.target.dataset.switch);
  });
}

function validationError(result, status) {
  if (typeof result.detail === 'string') return result.detail;
  if (status === 422 && Array.isArray(result.detail)) {
    const field = result.detail[0]?.loc?.at(-1);
    const messages = {
      username: '用户名须为 3–32 位英文字母、数字、下划线或连字符',
      password: mode === 'register' ? passwordRule : '请输入密码',
      display_name: '姓名不能为空，且不能超过 60 个字符',
      role: '请选择注册身份',
      locale: '语言设置无效，请刷新页面重试',
    };
    return messages[field] || '输入内容不符合要求，请检查后重试';
  }
  return `请求失败（${status}），请稍后重试`;
}

document.querySelectorAll('.auth-tabs button').forEach(button => {
  button.addEventListener('click', () => switchMode(button.dataset.mode));
});

$('authForm').addEventListener('submit', async event => {
  event.preventDefault();
  const username = $('username').value.trim();
  const password = $('password').value;
  const body = { username, password };
  if (mode === 'register') {
    body.display_name = $('displayName').value.trim();
    body.role = document.querySelector('[name=role]:checked')?.value;
    body.locale = window.TraceI18n?.getLocale() || 'zh-CN';
    if (!body.display_name) return showError('请填写姓名');
    if (!/^[A-Za-z0-9_-]{3,32}$/.test(username)) {
      return showError('用户名须为 3–32 位英文字母、数字、下划线或连字符');
    }
    const length = Array.from(password).length;
    if (length < 8 || length > 128 || !/[A-Za-z]/.test(password) || !/[0-9]/.test(password)) {
      return showError(passwordRule);
    }
  }

  $('submitAuth').disabled = true;
  $('authError').classList.add('hidden');
  try {
    const response = await fetch('/api/auth/' + mode, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    let result = {};
    try { result = await response.json(); } catch (_) {}
    if (!response.ok) throw new Error(validationError(result, response.status));
    if (result.status === 'pending') {
      switchMode('login');
      $('password').value = '';
      $('authError').textContent = result.message;
      $('authError').classList.add('success');
      $('authError').classList.remove('hidden');
      return;
    }
    location.href = result.redirect;
  } catch (error) {
    showError(error instanceof TypeError ? '无法连接服务器，请稍后重试' : error.message);
  } finally {
    $('submitAuth').disabled = false;
  }
});

document.querySelector('[data-switch]')?.addEventListener('click', event => {
  switchMode(event.target.dataset.switch);
});
