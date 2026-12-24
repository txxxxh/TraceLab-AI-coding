const $=id=>document.getElementById(id);
let catalog=[];
let selected=null;
let creating=false;
let dirty=false;

function escapeHTML(value){return String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));}
function csrfToken(){return decodeURIComponent(document.cookie.split('; ').find(x=>x.startsWith('tracelab_csrf='))?.split('=').slice(1).join('=')||'');}
async function api(path,options={}){
  const response=await fetch('/api'+path,{...options,headers:{'Content-Type':'application/json','X-CSRF-Token':csrfToken(),...(options.headers||{})}});
  let body={};try{body=await response.json();}catch(_){}
  if(response.status===401){location.href='/login';throw new Error('请先登录');}
  if(response.status===403){throw new Error(body.detail||'无权访问');}
  if(!response.ok)throw new Error(typeof body.detail==='string'?body.detail:`请求失败：${response.status}`);
  return body;
}
function setMessage(message,success=false){$('bankMessage').textContent=message;$('bankMessage').classList.toggle('success',success);}
function setDirty(value){dirty=value;$('saveState').textContent=value?'有未保存修改':'未修改';$('saveTask').disabled=!(value||creating)||!selected;$('saveTask').textContent=creating?'创建题目':'保存新版本';}
function renderList(){
  const query=$('taskSearch').value.trim().toLocaleLowerCase();
  const group=$('projectCategory').value;
  const visible=catalog.filter(task=>group==='all'||TraceLabUtils.projectCategory(task)===group).filter(task=>`${task.title} ${task.role} ${task.id} ${TraceLabUtils.gpuSupport(task)}`.toLocaleLowerCase().includes(query));
  $('taskCount').textContent=String(visible.length);
  $('taskList').innerHTML=visible.length?visible.map(task=>`<button class="bank-task-item ${task.id===selected?.id&&!creating?'selected':''} ${task.active?'':'archived'}" data-id="${escapeHTML(task.id)}"><span class="bank-task-title"><strong>${escapeHTML(task.title)}</strong>${task.active?'':'<span class="bank-task-archived">已归档</span>'}</span><span class="bank-task-meta"><span>${escapeHTML(task.role)}</span><span>${task.level==='初级'?'模拟':'正式'} · ${escapeHTML(task.level)}</span>${TraceLabUtils.gpuBadge(task)}<span class="bank-task-version">v${task.version}</span></span></button>`).join(''):'<p class="bank-empty">没有匹配的题目</p>';
  $('taskList').querySelectorAll('[data-id]').forEach(button=>button.addEventListener('click',()=>selectTask(button.dataset.id)));
}
function renderEditor(task,isNew=false){
  selected=task;creating=isNew;
  $('taskDefinition').disabled=false;
  $('taskDefinition').value=JSON.stringify(task,null,2);
  $('editorState').textContent=isNew?'新建题目':task.active?'当前版本':'已归档';
  $('editorTitle').textContent=task.title||task.id;
  $('versionBadge').textContent=isNew?'首次保存将创建 v1':`当前版本 v${task.version}`;
  $('archiveTask').disabled=isNew;
  $('archiveTask').textContent=task.active?'归档':'恢复题目';
  $('downloadTask').disabled=false;
  $('newTask').disabled=false;
  setDirty(false);setMessage('');renderList();
}
async function loadCatalog(selectId=null){
  catalog=await api('/admin/tasks');renderList();
  if(selectId){const task=catalog.find(item=>item.id===selectId);if(task)renderEditor(task);}
  else if(!selected&&catalog.length)renderEditor(catalog.find(task=>task.active)||catalog[0]);
}
function newTask(){
  if(dirty&&!confirm('放弃当前未保存的修改？'))return;
  const task={
    id:`new-task-${Date.now().toString(36)}`,order:999,role:'后端工程师',title:'新题目',level:'中级',type:'feature',
    tags:['python'],duration_minutes:45,description:'描述题目目标和输入输出要求。',
    checklist:['完成核心实现','覆盖边界情况'],
    starter:{'README.md':'# 新题目\n\n请完成题目要求。\n','app/solution.py':'def solve(value):\n    raise NotImplementedError\n','tests/test_solution.py':'import unittest\nfrom app.solution import solve\n\nclass SolutionTest(unittest.TestCase):\n    def test_example(self):\n        self.assertEqual(solve(1), 1)\n'},
    editable:['app/solution.py'],hidden_tests:'import unittest\nfrom app.solution import solve\n\nclass HiddenTests(unittest.TestCase):\n    def test_hidden_case(self):\n        self.assertEqual(solve(2), 2)\n',
    entry:{file:'app/solution.py',function:'solve'},runtime:'python'
  };
  renderEditor(task,true);$('taskDefinition').focus();
}
function selectTask(id){
  if(dirty&&!confirm('放弃当前未保存的修改？'))return;
  const task=catalog.find(item=>item.id===id);if(task)renderEditor(task);
}
async function saveTask(){
  let definition;
  try{definition=JSON.parse($('taskDefinition').value);}catch(error){setMessage(`JSON 格式错误：${error.message}`);return;}
  $('saveTask').disabled=true;setMessage('正在保存…');
  try{
    const path=creating?'/admin/tasks':`/admin/tasks/${encodeURIComponent(selected.id)}`;
    const saved=await api(path,{method:creating?'POST':'PUT',body:JSON.stringify(definition)});
    await loadCatalog(saved.id);setMessage(`已保存为 v${saved.version}`,true);
  }catch(error){setMessage(error.message);$('saveTask').disabled=false;}
}
async function archiveTask(){
  if(!selected||creating)return;
  const action=selected.active?'archive':'restore';
  if(!confirm(`${selected.active?'归档':'恢复'}「${selected.title}」？已创建的考试仍会保留此版本。`))return;
  try{await api(`/admin/tasks/${encodeURIComponent(selected.id)}/${action}`,{method:'POST'});await loadCatalog(selected.id);setMessage(action==='archive'?'题目已归档':'题目已恢复',true);}
  catch(error){setMessage(error.message);}
}
function downloadTask(){
  if(!selected)return;
  const content=JSON.stringify(selected,null,2);const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([content],{type:'application/json'}));
  link.download=`${selected.id}-v${selected.version||1}.json`;link.click();URL.revokeObjectURL(link.href);
}

$('taskSearch').addEventListener('input',renderList);
$('projectCategory').addEventListener('change',renderList);
$('taskDefinition').addEventListener('input',()=>{setDirty(true);try{const data=JSON.parse($('taskDefinition').value);$('editorTitle').textContent=data.title||data.id||'题目定义';}catch(_){}});
$('newTask').addEventListener('click',newTask);
$('saveTask').addEventListener('click',saveTask);
$('archiveTask').addEventListener('click',archiveTask);
$('downloadTask').addEventListener('click',downloadTask);
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
api('/auth/me').then(user=>{if(user.role==='admin'){$('bankHome').href='/admin';$('bankHome').textContent='管理员控制台';}}).then(()=>loadCatalog()).catch(error=>setMessage(error.message));
