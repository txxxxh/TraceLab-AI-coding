'use strict';
const $ = id => document.getElementById(id);
const form = $('connect');
const fields = form.elements;
const states = {connecting:'预检中', idle:'空闲', busy:'训练中', offline:'已掉线'};
const api = async (path='', options={}) => {
  const response = await fetch('/api/admin/ssh'+path, {
    ...options, headers:{'Content-Type':'application/json',
      'X-CSRF-Token':TraceLabUtils.parseCsrfToken(document.cookie)}
  });
  if (response.status===401) location.replace('/login');
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail==='string'?body.detail:'请求失败，请检查配置');
  return body;
};
function element(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
function message(text, error=false) {
  $('message').classList.toggle('error', error);
  $('message').textContent = text;
}
function card(node) {
  const article = document.createElement('article');
  const title = document.createElement('div');
  title.className = 'title';
  title.append(element('strong',node.alias+' · '+states[node.status]));
  const disconnect = element('button',node.status==='offline'?'移除':'断开');
  disconnect.disabled = ['busy','connecting'].includes(node.status);
  disconnect.onclick = async () => {
    disconnect.disabled=true;
    try {
      await api('/'+node.id,{method:'DELETE'});
      message('已移除 '+node.alias);
      await refresh();
    } catch (e) {message(e.message,true); disconnect.disabled=false;}
  };
  title.append(disconnect);
  const device = node.backend==='gpu'?'GPU '+node.device:'CPU';
  article.append(title,element('p',node.host+':'+node.port+' · '+device+(node.qwen?' · Qwen':'')));
  if(node.devices && node.status!=='offline'){
    article.append(element('small','编号、显卡、已用显存 / 总显存（MiB）、利用率（%）'),
                   element('pre',node.devices));
  }
  return article;
}
let refreshing=false;
async function refresh() {
  if(refreshing)return;
  refreshing=true;
  try {
    const nodes=await api();
    $('nodes').replaceChildren(...nodes.map(card));
    $('hint').className='';
    $('hint').textContent=nodes.length?'每 5 秒刷新。训练中的节点须先取消或完成任务。':'暂无节点。验证通过后，考生可在训练后端列表选择 SSH 节点。';
  } catch(e) {
    $('hint').className='error';
    $('hint').textContent=e.message;
  } finally {refreshing=false;}
}
$('auth').onchange=()=>{
  const useKey=$('auth').value==='key';
  $('keyRow').hidden=!useKey;
  $('key').required=useKey;
  $('key').value='';
  fields.password.required=!useKey;
  fields.password.value='';
  $('passwordTitle').textContent=useKey?'私钥口令 · 可选':'SSH 密码';
};
fields.backend.onchange=()=>{
  const cpu=fields.backend.value==='cpu';
  fields.image.value=cpu?'tracelab-python-runner:3.12-v1':'pytorch/pytorch:2.6.0-cuda12.6-cudnn9-runtime';
  fields.device.disabled=cpu;
  $('qwen').hidden=cpu;
  if(cpu)fields.qwen_root.value='';
};
form.onsubmit=async event=>{
  event.preventDefault();
  if (!window.isSecureContext) {
    message('请通过 HTTPS 或本机回环地址打开此页面。',true);
    return;
  }
  const button=form.querySelector('button[type=submit]');
  button.disabled=true;
  message('正在校验主机指纹、登录并检查 Docker 环境…');
  try {
    const payload=Object.fromEntries(new FormData(form));
    if($('auth').value==='key'){
      const file=$('key').files[0];
      if(!file || file.size>65536)throw new Error('请选择不超过 64 KiB 的 SSH 私钥');
      payload.private_key=await file.text();
    }
    await api('',{method:'POST',body:JSON.stringify(payload)});
    message('SSH 连接和镜像预检通过，等待节点心跳。');
    await refresh();
  } catch(e){message(e.message,true);}
  finally {button.disabled=false; fields.password.value=''; $('key').value='';}
};
$('refresh').onclick=refresh;
refresh();
setInterval(refresh,5000);
