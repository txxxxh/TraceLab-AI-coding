'use strict';
const $ = id => document.getElementById(id);
const form = $('profile');
const fields = form.elements;
let state, selected = null, dirty = false, busy = false;

function notice(text='', error=false) {
  $('notice').textContent = text;
  $('notice').classList.toggle('error', error);
}

async function api(url, method='GET', data) {
  const response = await fetch(url, {
    method, headers:{'Content-Type':'application/json','X-CSRF-Token':TraceLabUtils.parseCsrfToken(document.cookie)},
    body: data ? JSON.stringify(data) : undefined, redirect:'error', cache:'no-store',
  });
  if (response.status===401) location.replace('/login');
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail==='string' ? result.detail : '请求失败，请检查输入。');
  return result;
}

function text(tag, value, cls='') {
  const el = document.createElement(tag);
  el.textContent = value;
  el.className = cls;
  return el;
}

function renderList() {
  const list = $('profiles');
  list.replaceChildren();
  if (!state.profiles.length) list.append(text('p','暂无已保存的模型。可先试用清华预设。'));
  for (const profile of state.profiles) {
    const button = text('button','',profile.id===selected?.id?'item selected':'item');
    const heading = text('div','','line');
    heading.append(text('strong',profile.name));
    if (profile.id===state.active_id) heading.append(text('span','使用中','badge'));
    button.append(heading,text('small',profile.model));
    button.onclick = () => edit(profile);
    list.append(button);
  }
  $('defaultModel').textContent = state.default_model || '模拟模式 · 未配置环境令牌';
  $('envBadge').hidden = Boolean(state.active_id);
  $('restore').hidden = !state.active_id;
}

function tokenHint() {
  const url = fields.base_url.value.trim().replace(/\/+$/,'').replace(/\/chat\/completions$/,'');
  const keep = selected && url===selected.base_url;
  fields.api_key.required = !keep;
  fields.api_key.placeholder = keep ? '••••••••　留空保留当前令牌' : '只填令牌，不带 Bearer';
  $('tokenState').textContent = keep ? '已加密保存' : '必填';
  $('urlHint').textContent = url===state.campus.base_url
    ? '清华接口将使用 HTTPS 直连，不跟随统一登录跳转。'
    : '可填 HTTPS 基础地址或完整的 /chat/completions 地址。';
}

function edit(profile, prefill=false, force=false) {
  if (!force && (busy || (dirty && !confirm('放弃尚未保存的修改？')))) return;
  selected = profile;
  const values = profile || (prefill ? state.campus : {});
  for (const name of ['name','model','base_url','temperature','repetition_penalty']) {
    fields[name].value = values[name] ?? '';
  }
  fields.api_key.value = '';
  const active = profile && profile.id===state.active_id;
  $('title').textContent = profile ? '编辑配置' : '新增配置';
  $('delete').hidden = !profile || active;
  $('save').hidden = Boolean(active);
  $('activate').textContent = active ? '保存修改' : '保存并启用';
  $('results').replaceChildren();
  dirty = false;
  notice();
  tokenHint();
  renderList();
}

async function reload(id) {
  state = await api('/api/admin/models');
  const profile = state.profiles.find(p=>p.id===(id ?? state.active_id)) || state.profiles[0] || null;
  edit(profile, !profile, true);
  $('workspace').hidden = false;
}

async function run(operation) {
  if (busy) return;
  busy = true;
  $('fields').disabled = true;
  notice();
  try { await operation(); }
  catch (error) { notice(error.message,true); }
  finally { busy=false; $('fields').disabled=false; }
}

function readForm() {
  const values = Object.fromEntries(new FormData(form));
  for (const key of ['temperature','repetition_penalty']) {
    values[key] = values[key] === '' ? null : Number(values[key]);
  }
  if (selected) values.id = selected.id;
  return values;
}

form.oninput = () => {
  dirty=true;
  tokenHint();
  $('results').replaceChildren();
  notice();
};
$('add').onclick = () => edit(null);
$('preset').onclick = () => edit(null,true);
$('check').onclick = () => {
  if (!form.reportValidity()) return;
  const data = readForm();
  run(async()=>{
    notice('正在检测普通对话、流式输出和编程助手动作…');
    $('results').replaceChildren();
    const result = await api('/api/admin/models/check','POST',data);
    const labels = {chat:'普通对话',stream:'流式输出',agent:'助手动作'};
    for (const check of result.checks) {
      const row = document.createElement('div');
      row.append(text('strong',labels[check.kind]),text('span',check.ok?'通过 · '+check.ms+' ms':check.error,
                                                       check.ok?'ok':'bad'));
      $('results').append(row);
    }
    notice(result.ok?'全部通过。检测不会更改当前配置。':'连接检测未全部通过，请查看分项结果。',!result.ok);
  });
};
form.onsubmit = event => {
  event.preventDefault();
  const data = readForm();
  data.activate = event.submitter===$('activate') || Boolean(selected && selected.id===state.active_id);
  if (data.activate && !confirm('确认全站使用 '+data.model+'？后续 AI 请求会把相关代码和对话发送给所选服务。')) return;
  run(async()=>{
    const saved = await api('/api/admin/models','POST',data);
    fields.api_key.value='';
    await reload(saved.id);
    notice(data.activate?'已保存并启用，新请求立即生效。':'已保存。当前使用的模型保持不变。');
  });
};
$('restore').onclick = () => {
  if (!confirm('恢复服务器环境配置？若未设置环境令牌，将切换到模拟模式。')) return;
  run(async()=>{
    await api('/api/admin/models/select','POST',{id:''});
    await reload();
    notice('已恢复环境配置。');
  });
};
$('delete').onclick = () => {
  if (!selected || !confirm('删除配置“'+selected.name+'”和已保存的令牌？')) return;
  run(async()=>{
    await api('/api/admin/models/'+selected.id,'DELETE');
    await reload();
    notice('已删除。');
  });
};

async function init() {
  const user=await api('/api/auth/me');
  $('account').textContent=user.display_name;
  if (!user.model_admin) {
    $('accountId').textContent=user.id;
    $('access').hidden=false;
    return;
  }
  if (!window.isSecureContext) throw new Error('请通过 HTTPS 或本机回环地址访问模型管理。');
  await reload();
}
init().catch(error=>notice(error.message,true));
