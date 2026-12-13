/* TraceLab MVP: no external dependencies, no user code is executed in-browser. */
const $ = (id) => document.getElementById(id);
const API = '/api';
let session = null;
let currentFile = null;
let codeTimer = null;
let notesTimer = null;
let lastSavedCode = null;
let lastSavedNotes = null;
let pending = Promise.resolve();
let submitConfirmAction = null;
let toastTimer = null;
let testQueueMonitorToken = 0;
let authUser = null;
let serverSyncAt = 0;
let deadlineRefreshBusy = false;
let trainingState = null;

function escapeHTML(v) { return String(v ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function csrfToken(){return decodeURIComponent(document.cookie.split('; ').find(x=>x.startsWith('tracelab_csrf='))?.split('=').slice(1).join('=')||'');}
async function api(path, options={}) {
  const resp = await fetch(API+path, {...options, headers:{'Content-Type':'application/json','X-CSRF-Token':csrfToken(),...(options.headers||{})}});
  let body;
  try { body = await resp.json(); } catch(e) { body = {}; }
  if (resp.status===401){location.href='/login';throw new Error('请先登录');}
  if (resp.status===403){location.href='/examiner';throw new Error(typeof body.detail==='string'?body.detail:'无权访问');}
  if (!resp.ok) throw new Error(typeof body.detail==='string'?body.detail:`请求失败：${resp.status}`);
  return body;
}
function notify(text) { clearTimeout(toastTimer); $('toast').textContent=text; $('toast').classList.add('show'); toastTimer=setTimeout(()=>$('toast').classList.remove('show'),3500); }
function displayOverlay(show) { $('welcomeOverlay').classList.toggle('hidden',!show); $('ideShell').classList.toggle('hidden',show); }
function showEnded(){
  $('joinCard').classList.add('hidden');$('examEnded').classList.remove('hidden');
  $('endedName').textContent=session?.candidate_name||'候选人';$('endedTask').textContent=session?.task?.title||'编程考试';displayOverlay(true);
}
function pad(n) { return String(Math.max(0,n)).padStart(2,'0'); }
function draftKey(){return session?`tracelabDraft:${session.id}`:null;}
function saveLocalDraft(){if(!session)return;localStorage.setItem(draftKey(),JSON.stringify({files:session.files,notes:session.notes,revision:session.revision||0,at:Date.now()}));}
function clearLocalDraft(){if(session)localStorage.removeItem(draftKey());}
function timeIsUp(){return Boolean(session&&session.status==='active'&&remainingTime()<=0);}
function remainingTime(){if(!session)return 0;if(session.status==='paused')return session.remaining_seconds||0;return Math.max(0,Math.floor((new Date(session.deadline_at).getTime()-Date.now())/1000));}
function clock() {
  if (!session) return;
  if (session.status === 'submitted') {
    $('timer').textContent = '已结束';
    $('timer').title = '考试已提交，计时已停止';
    return;
  }
  const left = remainingTime();
  $('timer').textContent = `${pad(Math.floor(left/60))}:${pad(left%60)}`;
  $('timer').title = session.status==='paused'?'考试已暂停':left===0?'正在自动交卷':'考试剩余时间';
  if(session.status==='paused'||left===0){$('sendPrompt').disabled=true;$('agentPrompt').disabled=true;$('analysisNotes').readOnly=true;$('runTestsBtn').disabled=true;$('trainStartBtn').disabled=true;document.querySelectorAll('.prompt-suggestions button').forEach(b=>b.disabled=true);}
  if(left===0&&!deadlineRefreshBusy){deadlineRefreshBusy=true;refresh().then(()=>{if(session?.status==='submitted'){clearLocalDraft();showEnded();}}).finally(()=>deadlineRefreshBusy=false);}
}
function updateHeader() {
  $('sessionLabel').textContent = session? `${session.candidate_name || '候选人'} · ${session.id.slice(0,8).toUpperCase()}` : '尚未开始';
  $('stateBadge').textContent = session?(session.status==='submitted'?'已提交':session.status==='paused'?'已暂停':'进行中'):'未开始';
  $('stateBadge').classList.toggle('done',Boolean(session && session.status==='submitted'));
  if(session){const typeLabel=session.task.type==='bug-fix'?'Bug 修复':session.task.type==='feature'?'功能实现':session.task.type==='algorithm'?'算法':String(session.task.type||'');$('taskDifficulty').textContent=`${session.task.role} · ${typeLabel} · ${session.task.level}`;}
  $('modeIndicator').textContent = session?.agent_mode==='live'?'AI 已连接':'AI 模拟';
  $('agentModeTag').textContent = session?`${session.agent_mode==='live'?(session.agent_model||'千问'):'模拟模式'} · ${session.ai_used}/${session.ai_limit}`:'—';
  $('checkLLM').disabled = session?.agent_mode!=='live';
  if ($('llmCheckResult').dataset.mode !== session?.agent_mode) {
    $('llmCheckResult').textContent = session?.agent_mode==='live'?'已配置（尚未验证）':'未填写 API Key，当前是模拟模式';
    $('llmCheckResult').dataset.mode = session?.agent_mode || 'demo';
  }
  $('submitBtn').disabled = !session||session.status==='submitted';
  const locked=!session||session.status!=='active'||timeIsUp();
  $('sendPrompt').disabled = locked||session.ai_used>=session.ai_limit;
  $('agentPrompt').disabled = locked||session.ai_used>=session.ai_limit;
  $('analysisNotes').readOnly = locked;
  $('runTestsBtn').disabled = locked;
  renderTraining();
  if(currentFile){
    const editable=isEditableFile(currentFile);
    $('codeEditor').readOnly=!editable;
    $('readOnlyFlag').textContent=editable?'可编辑':'只读';
    $('editorFoot').textContent=editable?'UTF-8 · 自动保存':currentFile.endsWith('.md')?'Markdown · 只读':'UTF-8 · 只读';
  }
  $('newFolderBtn').disabled=locked;
  $('newFileBtn').disabled=locked;
  document.querySelectorAll('.prompt-suggestions button').forEach(b=>b.disabled=locked||session.ai_used>=session.ai_limit);
  clock();
}
function countLines(){const editor=$('codeEditor'); const n=editor.value.split('\n').length;$('lineGutter').textContent=Array.from({length:n},(_,i)=>i+1).join('\n');}
function setSaveState(message){ $('saveState').textContent=message; }
function renderTask(){
  if(!session||!session.task)return;
  $('taskTitle').textContent=session.task.title;
  $('taskDesc').textContent=session.task.description;
  $('taskRequirements').innerHTML='<span>考核重点</span>'+(session.task.checklist||[]).map(c=>`<span class="chip">${escapeHTML(c)}</span>`).join('');
  $('taskBriefTitle').textContent=session.task.title;
  $('taskDialogTitle').textContent=session.task.title;
  $('taskRole').textContent=`${session.task.role} · ${session.task.level}`;
}
function renderFileTree(){
  if(!session)return;
  const files=session.files||{};
  const tree=$('fileTree');
  const root={folders:new Map(),files:[]};
  const folderPaths=new Set(session.directories||[]);
  Object.keys(files).forEach(path=>{
    const parts=path.split('/');
    for(let i=1;i<parts.length;i++)folderPaths.add(parts.slice(0,i).join('/'));
  });
  [...folderPaths].sort().forEach(path=>{
    let node=root;let current='';
    path.split('/').forEach(part=>{
      current=current?`${current}/${part}`:part;
      if(!node.folders.has(part))node.folders.set(part,{path:current,folders:new Map(),files:[]});
      node=node.folders.get(part);
    });
  });
  Object.keys(files).sort().forEach(path=>{
    const parts=path.split('/');let node=root;
    parts.slice(0,-1).forEach(part=>node=node.folders.get(part));
    node.files.push(path);
  });
  const fileEntry=path=>{const name=path.split('/').at(-1);const md=name.endsWith('.md');const js=/\.(js|json|ts)$/.test(name);const cls=md?'markdown':js?'javascript':'python';const icon=md?'M':js?'JS':'Py';const active=path===currentFile?' active':'';const depth=path.split('/').length-1;return `<button class="file-entry${active}" style="padding-left:${22+depth*12}px" data-file="${escapeHTML(path)}"><span class="file-icon ${cls}">${icon}</span>${escapeHTML(name)}</button>`;};
  const folderEntry=node=>`<div class="tree-node"><button class="tree-folder" style="padding-left:${12+(node.path.split('/').length-1)*12}px" data-folder="${escapeHTML(node.path)}"><span class="folder-caret">▾</span><span>${escapeHTML(node.path.split('/').at(-1))}</span></button><div class="tree-children">${[...node.folders.values()].map(folderEntry).join('')}${node.files.map(fileEntry).join('')}</div></div>`;
  tree.innerHTML=`${root.files.map(fileEntry).join('')}${[...root.folders.values()].map(folderEntry).join('')}`;
  tree.querySelectorAll('.file-entry').forEach(el=>el.addEventListener('click',()=>changeFile(el.dataset.file)));
  tree.querySelectorAll('.tree-folder').forEach(button=>button.addEventListener('click',()=>{
    const children=button.nextElementSibling;const collapsed=children.classList.toggle('collapsed');
    button.querySelector('.folder-caret').textContent=collapsed?'▸':'▾';
  }));
  $('newFolderBtn').disabled=session.status!=='active';
  $('newFileBtn').disabled=session.status!=='active';
}
function sourceRoot(){return session?.task?.editable?.[0]?.split('/')[0]||'app';}
function isEditableFile(path){
  if(!session||session.status!=='active')return false;
  if(session.task.editable.includes(path))return true;
  return path.startsWith(`${sourceRoot()}/`)
    && Object.prototype.hasOwnProperty.call(session.files,path)
    && !Object.prototype.hasOwnProperty.call(session.task.starter||{},path);
}
function renderFile() {
  if(!session)return;
  const editable = isEditableFile(currentFile);
  $('codeEditor').value=session.files[currentFile] || '';
  $('codeEditor').readOnly=!editable;
  $('fileTabTitle').textContent=currentFile.split('/').at(-1);
  const md=currentFile.endsWith('.md');const js=/\.(js|json|ts)$/.test(currentFile);
  $('fileTabIcon').textContent=md?'M':js?'JS':'Py';
  $('fileTabIcon').className='file-icon '+(md?'markdown':js?'javascript':'python');
  $('readOnlyFlag').textContent=editable?'可编辑':'只读';
  $('editorFoot').textContent=editable?'UTF-8 · 自动保存':md?'Markdown · 只读':'UTF-8 · 只读';
  document.querySelectorAll('.file-entry').forEach(el=>el.classList.toggle('active',el.dataset.file===currentFile));
  lastSavedCode=session.files[currentFile];
  countLines();
}
function updateMiniTest(){
  const r=session?.last_result;
  if (!r){$('testMiniState').textContent='尚未执行测试';return;}
  const text=r.passed===null?'仅结构校验':`${r.passed}/${r.total} 测试通过`;
  $('testMiniState').textContent=text;
}
function drawChat(){
  const e=session?.events||[];
  const messages=e.filter(x=>x.type==='agent_prompt'||x.type==='agent_reply');
  if (!messages.length) {$('agentChat').innerHTML='<div class="chat-start"><strong>AI 助手</strong><p>可用于解释代码、分析报错和讨论测试方法。</p></div>';return;}
  $('agentChat').innerHTML=messages.map(ev=>{
    const isUser=ev.type==='agent_prompt';
    return `<div class="bubble ${isUser?'user':'bot'}"><div class="bubble-label">${isUser?'YOU':ev.detail.mode==='demo'?'✦ DEMO AGENT':`✦ 千问 · ${escapeHTML(ev.detail.model || 'qwen-flash')}`}</div><div class="bubble-body">${escapeHTML(isUser?ev.detail.prompt:ev.detail.answer)}</div></div>`;
  }).join('');
  $('agentChat').scrollTop=$('agentChat').scrollHeight;
}
async function refresh(){ if(!session)return;session=await api('/sessions/'+session.id);updateHeader();updateMiniTest(); }
async function enterExam(){
  const examCode=$('examCode').value.trim().toUpperCase();
  if(!examCode){notify('请填写考官提供的考试码');$('examCode').focus();return;}
  $('startSession').disabled=true;
  try{
    session=await api('/exams/join',{method:'POST',body:JSON.stringify({exam_code:examCode})});
    trainingState=null;
    localStorage.setItem('tracelabSession',session.id);
    currentFile=session.task.editable[0];lastSavedNotes=session.notes;
    displayOverlay(false);renderTask();renderFileTree();renderFile();
    $('analysisNotes').value=session.notes;$('noteCount').textContent=`${session.notes.length} 字`;
    updateMiniTest();drawChat();updateHeader();refreshTraining();
    notify('考试已开始');
  }catch(e){notify(e.message);}finally{$('startSession').disabled=false;}
}

async function createWorkspaceFile(){
  if(!session||session.status!=='active')return;
  const root=sourceRoot();const extension=session.task.runtime==='node'?'.js':'.py';
  const path=prompt('输入新文件路径',`${root}/new_file${extension}`)?.trim();
  if(!path)return;
  if(Object.prototype.hasOwnProperty.call(session.files,path)){notify('文件已存在');return;}
  try{
    await flushAll();
    const result=await api(`/sessions/${session.id}/file`,{method:'PUT',body:JSON.stringify({path,content:'',revision:session.revision})});
    session.files[path]='';session.directories=result.directories;session.revision=result.revision;
    saveLocalDraft();
    currentFile=path;lastSavedCode='';renderFileTree();renderFile();updateHeader();$('codeEditor').focus();
  }catch(e){notify('新建文件失败：'+e.message);}
}

async function createWorkspaceFolder(){
  if(!session||session.status!=='active')return;
  const root=sourceRoot();const path=prompt('输入新文件夹路径',`${root}/new_folder`)?.trim();
  if(!path)return;
  try{
    await flushAll();
    const result=await api(`/sessions/${session.id}/folders`,{method:'POST',body:JSON.stringify({path})});
    session.directories=result.directories;session.revision=result.revision;saveLocalDraft();renderFileTree();
  }catch(e){notify('新建文件夹失败：'+e.message);}
}
function queueSave(promiseFn){ pending=pending.catch(()=>{}).then(promiseFn);return pending; }
function scheduleCodeSave(){
  if(!isEditableFile(currentFile))return;
  session.files[currentFile]=$('codeEditor').value;saveLocalDraft();setSaveState('◌ 正在编辑...');
  clearTimeout(codeTimer);
  codeTimer=setTimeout(()=>saveCode(),650);
}
function saveCode(){
  clearTimeout(codeTimer);codeTimer=null;
  if(!isEditableFile(currentFile))return pending;
  const code=$('codeEditor').value;
  if(code===lastSavedCode)return pending;
  lastSavedCode=code;session.files[currentFile]=code;
  setSaveState('◌ 保存中...');
  return queueSave(async()=>{
    const saved=await api(`/sessions/${session.id}/file`,{method:'PUT',body:JSON.stringify({path:currentFile,content:code,revision:session.revision})});session.revision=saved.revision;
    saveLocalDraft();
    setSaveState('● 已自动保存');
  }).catch(e=>{setSaveState('! 保存失败');notify(e.message);});
}
function scheduleNoteSave(){
  if(!session||session.status!=='active')return;
  $('noteCount').textContent=`${$('analysisNotes').value.length} 字`;
  session.notes=$('analysisNotes').value;saveLocalDraft();clearTimeout(notesTimer);notesTimer=setTimeout(()=>saveNotes(),650);
}
function saveNotes(){
  clearTimeout(notesTimer);notesTimer=null;
  if(!session||session.status!=='active')return pending;
  const notes=$('analysisNotes').value;
  if(notes===lastSavedNotes)return pending;
  lastSavedNotes=notes;session.notes=notes;
  return queueSave(async()=>await api(`/sessions/${session.id}/notes`,{method:'PUT',body:JSON.stringify({text:notes})})).catch(e=>notify(e.message));
}
async function flushAll(){await saveCode();await saveNotes();await pending;}
async function changeFile(path){
  if(path===currentFile||!session)return;
  await flushAll();currentFile=path;renderFile();
}
function showConsole(r){
  $('testConsole').classList.remove('hidden');
  $('trainingPanel').classList.add('compact');
  $('testSummary').textContent=r.summary;
  $('testOutput').textContent=r.output|| (r.status==='structural'?'当前未执行容器测试，请确认 Docker 已启动并已拉取题目所需镜像。':r.status==='syntax_error'?'请先修复语法错误。':'（未产生详细输出）');
  updateMiniTest();
}
const delay = ms => new Promise(resolve=>setTimeout(resolve,ms));
async function monitorTestQueue(button,token){
  while(token===testQueueMonitorToken&&session){
    try{
      const state=await api(`/sessions/${session.id}/test-queue`);
      if(token!==testQueueMonitorToken)return;
      if(state.state==='queued'){
        const ahead=Math.max(0,state.position-1);
        button.textContent=ahead?`排队中 · 前面 ${ahead} 人`:'排队中 · 即将执行';
        $('testMiniState').textContent=`测试排队中 · ${state.active}/${state.max_concurrent} 个容器运行中`;
      }else if(state.state==='running'){
        button.textContent=`正在执行 · ${state.active}/${state.max_concurrent}`;
        $('testMiniState').textContent='Docker 隔离测试执行中';
      }else{
        button.textContent='正在进入测试队列...';
      }
    }catch(e){/* 主测试请求会显示最终错误。 */}
    await delay(400);
  }
}
async function runTests(){
  if(!session||session.status!=='active')return;
  const button=$('runTestsBtn');button.disabled=true;button.textContent='正在进入测试队列...';
  const monitorToken=++testQueueMonitorToken;
  try{await flushAll();const request=api(`/sessions/${session.id}/tests`,{method:'POST'});monitorTestQueue(button,monitorToken);const result=await request;await refresh();showConsole(result);const waited=result.queue_wait_seconds>0.1?`（排队 ${result.queue_wait_seconds}s）`:'';notify(result.summary+waited);}
  catch(e){notify('测试失败：'+e.message)}finally{testQueueMonitorToken++;button.textContent='运行测试';updateHeader();}
}
function renderTraining(){
  const panel=$('trainingPanel');
  if(!panel)return;
  const config=session?.task?.training;
  panel.classList.toggle('hidden',!config);
  if(!config)return;
  const select=$('trainBackend');
  const selected=select.value;
  const available=trainingState?.available_backends||[];
  select.innerHTML=config.backends.map(backend=>`<option value="${backend}">${backend.toUpperCase()}${available.includes(backend)?' · 在线':' · 离线'}</option>`).join('');
  if(config.backends.includes(selected))select.value=selected;
  const job=trainingState?.jobs?.[0];
  const active=job&&['queued','running'].includes(job.state);
  const labels={queued:'排队中',running:'运行中',completed:'已完成',failed:'失败',cancelled:'已取消',timeout:'超时'};
  $('trainState').textContent=job?`${labels[job.state]||job.state} · ${job.backend.toUpperCase()} · 代码版本 ${job.revision}`:`尚未运行 · 最多 ${config.max_runs} 次`;
  $('trainStartBtn').disabled=!session||session.status!=='active'||timeIsUp()||active||!available.includes(select.value);
  $('trainCancelBtn').classList.toggle('hidden',!active);
  $('trainCancelBtn').disabled=Boolean(job?.cancel_requested);
  $('trainLogs').textContent=job?.logs||job?.error||'';
  const reported=job?.metrics?Object.entries(job.metrics).map(([key,value])=>`<span>脚本 ${escapeHTML(key)}: ${escapeHTML(value)}</span>`).join(''):'';
  const verified=job?.evaluation?Object.entries(job.evaluation).map(([key,value])=>`<span>评估 ${escapeHTML(key)}: ${escapeHTML(value)}</span>`).join(''):'';
  const target=job?.target_passed===null||job?.target_passed===undefined?'':`<strong>${job.target_passed?'达到目标':'未达到目标'}</strong>`;
  $('trainMetrics').innerHTML=reported+verified+target;
  $('trainArtifacts').innerHTML=(job?.artifacts||[]).map(name=>`<a href="/api/sessions/${encodeURIComponent(session.id)}/training/${encodeURIComponent(job.id)}/artifacts/${encodeURIComponent(name)}">下载 ${escapeHTML(name)}</a>`).join('');
}
async function refreshTraining(){
  if(!session?.task?.training)return;
  try{trainingState=await api(`/sessions/${session.id}/training`);renderTraining();}
  catch(e){$('trainState').textContent='训练状态读取失败：'+e.message;}
}
async function startTraining(){
  if(!session?.task?.training)return;
  const button=$('trainStartBtn');button.disabled=true;
  try{await flushAll();const backend=$('trainBackend').value;
    await api(`/sessions/${session.id}/training`,{method:'POST',body:JSON.stringify({backend})});
    await refreshTraining();notify('训练任务已提交');
  }catch(e){notify('训练启动失败：'+e.message);renderTraining();}
}
async function cancelTraining(){
  const job=trainingState?.jobs?.[0];if(!job)return;
  try{await api(`/sessions/${session.id}/training/${job.id}/cancel`,{method:'POST'});
    await refreshTraining();notify('已请求取消训练');}
  catch(e){notify('取消失败：'+e.message);}
}
async function sendPrompt(){
  if(!session||session.status!=='active')return;
  const field=$('agentPrompt');const prompt=field.value.trim();if(!prompt)return;
  field.value='';$('sendPrompt').disabled=true;
  try{await flushAll();await api(`/sessions/${session.id}/agent`,{method:'POST',body:JSON.stringify({prompt})});await refresh();drawChat();}
  catch(e){notify('Agent 请求失败：'+e.message);await refresh();drawChat();}
  finally{updateHeader();}
}
function confirmDialog(title,msg,action){
  submitConfirmAction=action;$('confirmTitle').textContent=title;$('confirmMessage').textContent=msg;$('confirmOverlay').classList.remove('hidden');
}
async function submit(){
  if(!session||session.status!=='active')return;
  $('submitBtn').disabled=true;
  try{await flushAll();session=await api(`/sessions/${session.id}/submit`,{method:'POST'});clearLocalDraft();updateHeader();drawChat();showEnded();notify('考试已提交');}
  catch(e){notify('提交失败：'+e.message);updateHeader();}
}
function setup(){
  document.querySelectorAll('.file-entry').forEach(x=>x.addEventListener('click',()=>changeFile(x.dataset.file)));
  $('codeEditor').addEventListener('input',()=>{countLines();scheduleCodeSave();});
  $('codeEditor').addEventListener('scroll',()=>{$('lineGutter').scrollTop=$('codeEditor').scrollTop;});
  $('codeEditor').addEventListener('keydown',(e)=>{if(e.key==='Tab'&&!e.shiftKey&&!$('codeEditor').readOnly){e.preventDefault();const t=e.target;const s=t.selectionStart;const end=t.selectionEnd;t.setRangeText('    ',s,end,'end');t.dispatchEvent(new Event('input'));}});
  $('analysisNotes').addEventListener('input',scheduleNoteSave);
  $('runTestsBtn').addEventListener('click',runTests);
  $('trainBackend').addEventListener('change',renderTraining);
  $('trainStartBtn').addEventListener('click',startTraining);
  $('trainCancelBtn').addEventListener('click',cancelTraining);
  $('closeConsole').addEventListener('click',()=>{$('testConsole').classList.add('hidden');$('trainingPanel').classList.remove('compact');});
  $('viewDiffBtn').addEventListener('click',async()=>{await flushAll();await refresh();$('testConsole').classList.remove('hidden');$('trainingPanel').classList.add('compact');$('testSummary').textContent='当前代码 Diff';$('testOutput').textContent=session.diff||'尚未修改代码';});
  $('viewVersionsBtn').addEventListener('click',async()=>{await flushAll();await showVersions();});
  $('closeVersions').addEventListener('click',()=>$('versionsOverlay').classList.add('hidden'));
  $('agentPrompt').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendPrompt();}});
  $('sendPrompt').addEventListener('click',sendPrompt);
  $('checkLLM').addEventListener('click',async()=>{
    const button=$('checkLLM');button.disabled=true;
    $('llmCheckResult').textContent='正在验证实际 API 调用...';
    try{
      const result=await api('/llm/check',{method:'POST'});
      const tokens=result.usage?.total_tokens;
      $('llmCheckResult').textContent=`连接成功 · ${result.model}${Number.isInteger(tokens)?` · ${tokens} tokens`:''}`;
      notify('千问已真实连通，可以开始提问');
    }catch(e){$('llmCheckResult').textContent='连接失败：'+e.message;notify('连接失败，请检查配置');}
    finally{button.disabled=session?.agent_mode!=='live';}
  });
  document.querySelectorAll('.prompt-suggestions button').forEach(x=>x.addEventListener('click',()=>{$('agentPrompt').value=x.dataset.prompt;$('agentPrompt').focus();}));
  $('startSession').addEventListener('click',enterExam);
  $('newFolderBtn').addEventListener('click',createWorkspaceFolder);
  $('newFileBtn').addEventListener('click',createWorkspaceFile);
  $('leaveEnded').addEventListener('click',()=>{localStorage.removeItem('tracelabSession');session=null;$('examEnded').classList.add('hidden');$('joinCard').classList.remove('hidden');$('examCode').value='';displayOverlay(true);});
  const showTask=()=>$('taskOverlay').classList.remove('hidden');$('showTask').addEventListener('click',showTask);$('openTaskDetail').addEventListener('click',showTask);$('closeTask').addEventListener('click',()=>$('taskOverlay').classList.add('hidden'));
  $('examCode').addEventListener('input',e=>{e.target.value=e.target.value.toUpperCase().replace(/[^A-Z0-9]/g,'');});
  $('examCode').addEventListener('keydown',e=>{if(e.key==='Enter')enterExam();});
  $('logoutBtn').addEventListener('click',async()=>{await api('/auth/logout',{method:'POST'});localStorage.removeItem('tracelabSession');location.href='/login';});
  $('showHistory').addEventListener('click',showHistory);
  $('closeHistory').addEventListener('click',()=>$('historyOverlay').classList.add('hidden'));
  $('submitBtn').addEventListener('click',()=>confirmDialog('确认提交考试？','提交后不能再修改代码或分析笔记。规则评分会保留待人工复核的项目。',submit));
  $('newSession').addEventListener('click',()=>confirmDialog('退出当前考试？','考试记录仍会保留在考官端。',()=>{localStorage.removeItem('tracelabSession');session=null;$('joinCard').classList.remove('hidden');displayOverlay(true);}));
  $('cancelConfirm').addEventListener('click',()=>$('confirmOverlay').classList.add('hidden'));
  $('acceptConfirm').addEventListener('click',()=>{$('confirmOverlay').classList.add('hidden');const fn=submitConfirmAction;submitConfirmAction=null;if(fn)fn();});
  setInterval(clock,1000);
  setInterval(refreshTraining,3000);
}
async function boot(){
  setup();authUser=await api('/auth/me');
  await window.TraceI18n?.setLocale(authUser.locale,false);
  $('currentUserName').textContent=authUser.display_name;$('currentUsername').textContent='@'+authUser.username;
  $('accountName').textContent=authUser.display_name;$('accountUsername').textContent='@'+authUser.username;$('accountAvatar').textContent=authUser.display_name.slice(0,1);
  const sid=localStorage.getItem('tracelabSession');
  if(sid){try{session=await api('/sessions/'+encodeURIComponent(sid));}catch(e){localStorage.removeItem('tracelabSession');}}
  if(!session){displayOverlay(true);return;}
  if(session.status==='submitted'){showEnded();return;}
  displayOverlay(false);serverSyncAt=Date.now();let restored=false;
  try{const draft=JSON.parse(localStorage.getItem(draftKey())||'null');if(draft&&draft.revision===session.revision&&draft.at>serverSyncAt-86400000){session.files={...session.files,...draft.files};session.notes=draft.notes??session.notes;restored=true;notify('已恢复本机未同步草稿');}}catch(e){clearLocalDraft();}
  lastSavedNotes=restored?null:session.notes;
  if(!currentFile||!session.task.editable.includes(currentFile))currentFile=session.task.editable[0];
  renderTask();renderFileTree();renderFile();$('analysisNotes').value=session.notes;$('noteCount').textContent=`${session.notes.length} 字`;
  drawChat();updateMiniTest();updateHeader();refreshTraining();if(restored)setTimeout(()=>{lastSavedCode=null;flushAll();},100);
}
async function showHistory(){
  $('historyOverlay').classList.remove('hidden');$('historyList').innerHTML='<p class="history-empty">正在加载…</p>';
  try{const rows=await api('/my/exams');$('historyList').innerHTML=rows.length?rows.map(r=>`<div class="history-row"><div><strong>${escapeHTML(r.task_title)}</strong><span>${escapeHTML(r.task_role)} · 考试码 ${escapeHTML(r.exam_code||'—')}</span></div><div><b class="history-status ${r.status}">${r.status==='submitted'?'已提交':r.status==='active'?'进行中':'待开始'}</b><time>${new Date(r.started_at||r.created_at).toLocaleString('zh-CN')}</time></div></div>`).join(''):'<p class="history-empty">尚未参加过考试</p>';}catch(e){$('historyList').innerHTML=`<p class="history-empty">${escapeHTML(e.message)}</p>`;}
}
async function showVersions(){
  if(!session)return;$('versionsOverlay').classList.remove('hidden');$('versionList').innerHTML='<div class="version-empty">正在加载…</div>';$('versionCode').textContent='选择一个版本查看代码';
  try{const rows=await api(`/sessions/${session.id}/versions`);if(!rows.length){$('versionList').innerHTML='<div class="version-empty">尚无 Git 版本记录</div>';return;}$('versionList').innerHTML=rows.map((r,i)=>`<button class="version-item" data-commit="${r.commit}"><strong>${escapeHTML(r.message)}</strong><span>${escapeHTML(r.short)}</span><time>${new Date(r.at).toLocaleString(authUser?.locale==='en'?'en-US':'zh-CN')}</time></button>`).join('');document.querySelectorAll('.version-item').forEach(button=>button.addEventListener('click',async()=>{document.querySelectorAll('.version-item').forEach(x=>x.classList.toggle('active',x===button));$('versionCode').textContent='正在加载…';try{const version=await api(`/sessions/${session.id}/versions/${button.dataset.commit}?path=${encodeURIComponent(currentFile)}`);$('versionCode').textContent=version.content;}catch(e){$('versionCode').textContent=e.message;}}));document.querySelector('.version-item')?.click();}catch(e){$('versionList').innerHTML=`<div class="version-empty">${escapeHTML(e.message)}</div>`;}
}
boot();
