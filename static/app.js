/* TraceLab MVP: no external dependencies, no user code is executed in-browser. */
const $ = (id) => document.getElementById(id);
const API = '/api';
let session = null;
let currentFile = null;
let currentPage = 'workspace';
let codeTimer = null;
let notesTimer = null;
let lastSavedCode = null;
let lastSavedNotes = null;
let pending = Promise.resolve();
let submitConfirmAction = null;
let toastTimer = null;

function escapeHTML(v) { return String(v ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
async function api(path, options={}) {
  const resp = await fetch(API+path, {...options, headers:{'Content-Type':'application/json',...(options.headers||{})}});
  let body;
  try { body = await resp.json(); } catch(e) { body = {}; }
  if (!resp.ok) throw new Error(typeof body.detail==='string'?body.detail:`请求失败：${resp.status}`);
  return body;
}
function notify(text) { clearTimeout(toastTimer); $('toast').textContent=text; $('toast').classList.add('show'); toastTimer=setTimeout(()=>$('toast').classList.remove('show'),3500); }
function displayOverlay(show) { $('welcomeOverlay').classList.toggle('hidden',!show); }
function pad(n) { return String(Math.max(0,n)).padStart(2,'0'); }
function timeIsUp(){if(!session||session.status!=='active')return false;const elapsed=(Date.now()-new Date(session.started_at||session.created_at).getTime())/1000;return elapsed>=session.duration_minutes*60;}
function clock() {
  if (!session) return;
  if (session.status === 'submitted') {
    $('timer').textContent = '已结束';
    $('timer').title = '考试已提交，计时已停止';
    return;
  }
  const elapsed = Math.floor((Date.now()-new Date(session.started_at||session.created_at).getTime())/1000);
  const left = Math.max(0, session.duration_minutes*60-elapsed);
  $('timer').textContent = `${pad(Math.floor(left/60))}:${pad(left%60)}`;
  $('timer').title = left===0?'考试时间已结束，请提交答卷':'考试剩余时间';
  if(left===0){$('sendPrompt').disabled=true;$('agentPrompt').disabled=true;$('analysisNotes').readOnly=true;$('runTestsBtn').disabled=true;document.querySelectorAll('.prompt-suggestions button').forEach(b=>b.disabled=true);}
}
function updateHeader() {
  $('sessionLabel').textContent = session? `${session.candidate_name || '候选人'} · ${session.id.slice(0,8).toUpperCase()}` : '尚未开始';
  $('stateBadge').textContent = session?(session.status==='submitted'?'已提交':'进行中'):'未开始';
  $('stateBadge').classList.toggle('done',Boolean(session && session.status==='submitted'));
  if(session){const typeLabel=session.task.type==='bug-fix'?'BUG FIX':session.task.type==='feature'?'FEATURE':session.task.type==='algorithm'?'ALGORITHM':String(session.task.type||'').toUpperCase();$('taskDifficulty').textContent=`${typeLabel} · ${session.task.level} · ${session.duration_minutes} MIN`;}
  $('modeIndicator').textContent = session?.agent_mode==='live'?'LIVE MODEL':'DEMO MODE';
  $('agentModeTag').textContent = session?`${session.agent_mode==='live'?(session.agent_model||'千问'):'模拟'} · AI ${session.ai_used}/${session.ai_limit}`:'模拟模式';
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
}
function renderFileTree(){
  if(!session)return;
  const files=session.files||{};
  const keys=Object.keys(files);
  const tree=$('fileTree');
  tree.innerHTML='<div class="tree-title">EXPLORER <span>⌄</span></div>';
  const fileEntry=(path,label)=>{const md=path.endsWith('.md');const cls=md?'markdown':'python';const icon=md?'M↓':'Py';const active=path===currentFile?' active':'';return `<button class="file-entry${active}" data-file="${escapeHTML(path)}"><span class="file-icon ${cls}">${icon}</span>${escapeHTML(label)}</button>`;};
  const top=keys.filter(k=>!k.includes('/'));
  const dirs={};
  keys.filter(k=>k.includes('/')).forEach(k=>{const d=k.split('/')[0];(dirs[d]=dirs[d]||[]).push(k);});
  top.forEach(k=>tree.insertAdjacentHTML('beforeend',fileEntry(k,k)));
  Object.keys(dirs).forEach(d=>{tree.insertAdjacentHTML('beforeend',`<div class="tree-folder">⌄ <span>${escapeHTML(d)}</span></div>`);dirs[d].forEach(k=>tree.insertAdjacentHTML('beforeend',fileEntry(k,k.split('/').slice(1).join('/'))));});
  tree.querySelectorAll('.file-entry').forEach(el=>el.addEventListener('click',()=>changeFile(el.dataset.file)));
}
function renderFile() {
  if(!session)return;
  const editable = session.task.editable.includes(currentFile) && session.status==='active';
  $('codeEditor').value=session.files[currentFile] || '';
  $('codeEditor').readOnly=!editable;
  $('fileTabTitle').textContent=currentFile.split('/').at(-1);
  const md=currentFile.endsWith('.md');
  $('fileTabIcon').textContent=md?'M↓':'Py';
  $('fileTabIcon').className='file-icon '+(md?'markdown':'python');
  $('readOnlyFlag').textContent=editable?'可编辑':'只读';
  $('editorFoot').textContent=md?'Markdown · 只读':editable?'UTF-8 · 自动保存':'UTF-8 · 只读';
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
  if (!messages.length) {$('agentChat').innerHTML='<div class="chat-start"><div class="assistant-avatar">✦</div><strong>你好，我是你的 AI 助手。</strong><p>你可以让我解释代码、分析报错或建议测试策略。<br />请记得验证我的建议。</p></div>';return;}
  $('agentChat').innerHTML=messages.map(ev=>{
    const isUser=ev.type==='agent_prompt';
    return `<div class="bubble ${isUser?'user':'bot'}"><div class="bubble-label">${isUser?'YOU':ev.detail.mode==='demo'?'✦ DEMO AGENT':`✦ 千问 · ${escapeHTML(ev.detail.model || 'qwen-flash')}`}</div><div class="bubble-body">${escapeHTML(isUser?ev.detail.prompt:ev.detail.answer)}</div></div>`;
  }).join('');
  $('agentChat').scrollTop=$('agentChat').scrollHeight;
}
function formatWhen(iso){const d=new Date(iso);return Number.isNaN(d.getTime())?iso:d.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});}
function eventDetail(e){switch(e.type){
  case 'exam_started':return ['考试开始',`已加载任务：${e.detail.title}`,'▶'];
  case 'code_edited':return ['代码文件已更新',`${e.detail.path} · +${e.detail.added} / -${e.detail.removed} 行`,'±'];
  case 'analysis_updated':return ['分析记录已更新',`${e.detail.chars} 字 · ${e.detail.preview||''}`,'✎'];
  case 'agent_prompt':return ['向 AI Agent 提问',e.detail.prompt,'✦'];
  case 'agent_reply':return ['Agent 已响应',`${e.detail.mode==='demo'?'模拟':'真实模型'} · ${e.detail.answer.slice(0,180)}`,'↳'];
  case 'tests_ran':return ['执行测试 / 检查',e.detail.summary,'▷'];
  case 'exam_submitted':return ['考试已提交',`规则自动小计：${e.detail.auto_subtotal} 分（其他项待评估）`,'✓'];
  default:return [e.type,JSON.stringify(e.detail),'○'];
}}
function drawTimeline(){
  if(!session)return;
  $('eventCount').textContent=`${session.events.length} 条记录`;
  $('eventList').innerHTML=[...session.events].reverse().map(ev=>{
    const [title,detail,symbol]=eventDetail(ev);
    return `<div class="event-item"><div class="event-symbol">${escapeHTML(symbol)}</div><div><h4>${escapeHTML(title)}</h4><p>${escapeHTML(detail)}</p><time>${formatWhen(ev.at)}</time></div></div>`;
  }).join('')||'<div class="rubric-note">暂无操作记录</div>';
  const diff=session.diff||'';
  $('codeDiff').innerHTML=diff?diff.split('\n').map(l=>{
    let cls=l.startsWith('+++')||l.startsWith('---')||l.startsWith('@@')?'meta':l.startsWith('+')?'plus':l.startsWith('-')?'minus':'';
    return `<span class="${cls}">${escapeHTML(l)}</span>`;
  }).join('\n'):'尚未修改代码';
}
function drawReport(){
  if(!session?.submission){
    $('reportContent').className='report-empty card-base';
    $('reportContent').innerHTML='<div class="empty-art">▥</div><h3>考试尚未提交</h3><p>完成编辑、验证和分析后，点击「提交并生成报告」即可查看初评。</p><button class="action-btn primary" id="backToWork">返回考试工作台</button>';
    $('backToWork').onclick=()=>switchPage('workspace');
    return;
  }
  const score=session.submission.score;
  const result=score.result;
  const records=[
    {title:'最终代码 / 测试',score:result,max:40,desc:result===null?'尚未在 Docker 内完成有效测试':'按通过的单元测试比例计分',cls:''},
    {title:'分析与验证过程',score:score.process,max:30,desc:'分析笔记、前置复现、改动后验证',cls:''},
    {title:'AI 协作能力',score:score.agent,max:20,desc:score.agent===null?'模拟 Agent 不计入 AI 协作评分':'真实 Prompt 使用及后续验证',cls:'purple'},
    {title:'工程质量',score:null,max:10,desc:'代码可读性、健壮性与设计需人工复核',cls:'amber'},
  ];
  $('reportContent').className='';
  $('reportContent').innerHTML=`
    <div class="card-base report-summary"><div><div class="score-big">${score.auto_subtotal}<small> / ${score.max_auto}*</small></div><div class="score-caption">已自动评估项目小计</div></div><div><h2>提交成功 · 评分证据已生成</h2><p>提交时间：${escapeHTML(formatWhen(session.submission.at))}。*仅代表可获取证据的规则分数小计，不是正式总分。结果分缺失时更不能用于候选人横向排名。</p></div></div>
    <div class="report-grid">${records.map(r=>`<div class="score-card card-base"><small>${r.title}</small><h3>${r.score===null?'待评':r.score}<span> / ${r.max}</span></h3><div class="score-track"><div class="score-fill ${r.cls}" style="width:${r.score===null?0:Math.min(100,(r.score/r.max)*100)}%"></div></div><p>${r.desc}</p></div>`).join('')}</div>
    <div class="rubric-card card-base"><h3>证据规则明细</h3>${[
      ['有一定长度的问题分析记录',score.details.problem_analysis,10],
      ['修改代码前执行过有效测试',score.details.reproduction,10],
      ['修改代码后执行过有效测试',score.details.iterative_validation,10],
      ['使用真实 Agent 并收到回复',score.agent===null?null:score.details.ai_use,8],
      ['真实 Agent 回复后再次执行有效测试',score.agent===null?null:score.details.ai_verification,12],
    ].map(r=>`<div class="rubric-line"><span>${escapeHTML(r[0])}</span><span>${r[1]===null?'待评':r[1]} / ${r[2]}</span></div>`).join('')}<p class="rubric-note">${escapeHTML(score.remark)}</p><button class="action-btn secondary" id="goEvidence">查看完整操作证据 →</button></div>`;
  $('goEvidence').onclick=()=>switchPage('timeline');
}
function switchPage(page){
  currentPage=page;
  const labels={workspace:'考试工作台',timeline:'操作轨迹',report:'评分报告'};
  ['workspace','timeline','report'].forEach(p=>$(p+'Page').classList.toggle('hidden',p!==page));
  document.querySelectorAll('.nav-link').forEach(x=>x.classList.toggle('active',x.dataset.page===page));
  $('breadcrumbCurrent').textContent=labels[page];
  if(page==='timeline')drawTimeline();
  if(page==='report')drawReport();
}
async function refresh(){ if(!session)return;session=await api('/sessions/'+session.id);updateHeader();updateMiniTest(); }
async function start(){
  const examCode=$('examCode').value.trim().toUpperCase();
  const candidateName=$('candidateName').value.trim();
  if(!examCode){notify('请填写考官提供的考试码');$('examCode').focus();return;}
  if(!candidateName){notify('请先填写候选人姓名');$('candidateName').focus();return;}
  $('startSession').disabled=true;
  try{
    session=await api('/exams/join',{method:'POST',body:JSON.stringify({exam_code:examCode,candidate_name:candidateName})});
    localStorage.setItem('tracelabSession',session.id);
    displayOverlay(false);currentFile=session.task.editable[0];lastSavedNotes=session.notes;
    renderTask();renderFileTree();renderFile();$('analysisNotes').value=session.notes;updateMiniTest();drawChat();updateHeader();switchPage('workspace');
    notify('考试开始：所有操作将自动留痕');
  }catch(e){notify(e.message);}finally{$('startSession').disabled=false;}
}
function queueSave(promiseFn){ pending=pending.catch(()=>{}).then(promiseFn);return pending; }
function scheduleCodeSave(){
  if(!session||session.status!=='active'||!session.task.editable.includes(currentFile))return;
  setSaveState('◌ 正在编辑...');
  clearTimeout(codeTimer);
  codeTimer=setTimeout(()=>saveCode(),650);
}
function saveCode(){
  clearTimeout(codeTimer);codeTimer=null;
  if(!session||session.status!=='active')return pending;
  const code=$('codeEditor').value;
  if(code===lastSavedCode)return pending;
  lastSavedCode=code;session.files[currentFile]=code;
  setSaveState('◌ 保存中...');
  return queueSave(async()=>{
    await api(`/sessions/${session.id}/file`,{method:'PUT',body:JSON.stringify({path:currentFile,content:code})});
    setSaveState('● 已自动保存');
  }).catch(e=>{setSaveState('! 保存失败');notify(e.message);});
}
function scheduleNoteSave(){
  if(!session||session.status!=='active')return;
  $('noteCount').textContent=`${$('analysisNotes').value.length} 字`;
  clearTimeout(notesTimer);notesTimer=setTimeout(()=>saveNotes(),650);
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
  $('testSummary').textContent=r.summary;
  $('testOutput').textContent=r.output|| (r.status==='structural'?'未运行候选人代码。安装 Docker 并预先拉取 python:3.12-slim 镜像，即可执行隔离测试。':r.status==='syntax_error'?'请先修复语法错误。':'（未产生详细输出）');
  updateMiniTest();
}
async function runTests(){
  if(!session||session.status!=='active')return;
  const button=$('runTestsBtn');button.disabled=true;button.textContent='正在执行...';
  try{await flushAll();const result=await api(`/sessions/${session.id}/tests`,{method:'POST'});await refresh();showConsole(result);notify(result.summary);}
  catch(e){notify('测试失败：'+e.message)}finally{button.textContent='▷ 运行测试';updateHeader();}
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
  try{await flushAll();session=await api(`/sessions/${session.id}/submit`,{method:'POST'});updateHeader();drawChat();switchPage('report');notify('提交成功，评分证据已生成');}
  catch(e){notify('提交失败：'+e.message);updateHeader();}
}
function setup(){
  document.querySelectorAll('.nav-link').forEach(x=>x.addEventListener('click',()=>switchPage(x.dataset.page)));
  document.querySelectorAll('.file-entry').forEach(x=>x.addEventListener('click',()=>changeFile(x.dataset.file)));
  $('codeEditor').addEventListener('input',()=>{countLines();scheduleCodeSave();});
  $('codeEditor').addEventListener('scroll',()=>{$('lineGutter').scrollTop=$('codeEditor').scrollTop;});
  $('codeEditor').addEventListener('keydown',(e)=>{if(e.key==='Tab'&&!e.shiftKey&&!$('codeEditor').readOnly){e.preventDefault();const t=e.target;const s=t.selectionStart;const end=t.selectionEnd;t.setRangeText('    ',s,end,'end');t.dispatchEvent(new Event('input'));}});
  $('analysisNotes').addEventListener('input',scheduleNoteSave);
  $('runTestsBtn').addEventListener('click',runTests);
  $('closeConsole').addEventListener('click',()=>$('testConsole').classList.add('hidden'));
  $('viewDiffBtn').addEventListener('click',async()=>{await flushAll();await refresh();switchPage('timeline');});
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
  $('startSession').addEventListener('click',start);
  $('examCode').addEventListener('input',e=>{e.target.value=e.target.value.toUpperCase().replace(/[^A-Z0-9]/g,'');});
  $('examCode').addEventListener('keydown',e=>{if(e.key==='Enter')$('candidateName').focus();});
  $('candidateName').addEventListener('keydown',e=>{if(e.key==='Enter')start();});
  $('submitBtn').addEventListener('click',()=>confirmDialog('确认提交考试？','提交后不能再修改代码或分析笔记。规则评分会保留待人工复核的项目。',submit));
  $('newSession').addEventListener('click',()=>confirmDialog('退出当前考试？','本机将退出当前页面，但考试记录仍保留在考官端。',()=>{localStorage.removeItem('tracelabSession');session=null;displayOverlay(true);switchPage('workspace');}));
  $('cancelConfirm').addEventListener('click',()=>$('confirmOverlay').classList.add('hidden'));
  $('acceptConfirm').addEventListener('click',()=>{$('confirmOverlay').classList.add('hidden');const fn=submitConfirmAction;submitConfirmAction=null;if(fn)fn();});
  setInterval(clock,1000);
}
async function boot(){
  setup();const sid=localStorage.getItem('tracelabSession');
  if(sid){try{session=await api('/sessions/'+encodeURIComponent(sid));}catch(e){localStorage.removeItem('tracelabSession');}}
  if(!session){displayOverlay(true);return;}
  displayOverlay(false);lastSavedNotes=session.notes;
  if(!currentFile||!session.task.editable.includes(currentFile))currentFile=session.task.editable[0];
  renderTask();renderFileTree();renderFile();$('analysisNotes').value=session.notes;$('noteCount').textContent=`${session.notes.length} 字`;
  drawChat();updateMiniTest();updateHeader();switchPage(session.status==='submitted'?'report':'workspace');
}
boot();
