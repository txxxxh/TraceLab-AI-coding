const $ = id => document.getElementById(id);
const API = '/api';
let sessions = [];
let selectedId = null;
let selected = null;
let filter = 'all';
let refreshing = false;
let tasks = [];
let allTasks = [];

function escapeHTML(value){return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function csrfToken(){return decodeURIComponent(document.cookie.split('; ').find(x=>x.startsWith('tracelab_csrf='))?.split('=').slice(1).join('=')||'');}
async function api(path,options={}){const response=await fetch(API+path,{...options,headers:{'Content-Type':'application/json','X-CSRF-Token':csrfToken(),...(options.headers||{})}});let body={};try{body=await response.json();}catch(e){}if(response.status===401){location.href='/login';throw new Error('请先登录');}if(response.status===403&&body.detail!=='请求安全校验失败，请刷新页面后重试'){location.href='/';throw new Error(body.detail||'无权访问');}if(!response.ok)throw new Error(body.detail||`请求失败：${response.status}`);return body;}
function formatTime(iso){const d=new Date(iso);return Number.isNaN(d.getTime())?iso:d.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});}
function durationText(start,end){const seconds=Math.max(0,Math.floor((new Date(end||Date.now())-new Date(start))/1000));return `${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;}
function eventInfo(event){const d=event.detail||{};switch(event.type){case'exam_started':return['考试开始',d.candidate_name||d.title,'▶'];case'code_edited':return[d.restored?'代码已回退':'代码已更新',`${d.path} · +${d.added} / -${d.removed} 行`,'±'];case'analysis_updated':return['分析记录更新',`${d.chars} 字 · ${d.preview||''}`,'✎'];case'agent_prompt':return['向 AI 提问',d.prompt,'✦'];case'agent_reply':return['AI 已回复',`${d.mode==='demo'?'模拟':'真实模型'} · ${(d.answer||'').slice(0,180)}`,'↳'];case'tests_ran':return['执行测试',d.summary,'▷'];case'exam_submitted':return['提交考试',`自动评分小计：${d.auto_subtotal} 分`,'✓'];default:return[event.type,JSON.stringify(d),'○'];}}

function renderList(){
  const visible=sessions.filter(s=>filter==='all'||s.status===filter);
  $('sessionCount').textContent=sessions.length;
  if(!visible.length){$('candidateList').innerHTML='<div class="examiner-empty">当前筛选下没有考试会话</div>';return;}
  $('candidateList').innerHTML=visible.map(s=>{const result=s.last_result;const resultText=s.status==='waiting'?`共享考试入口 · 考试码 ${s.exam_code} · ${s.duration_minutes} 分钟 · AI ${s.ai_limit} 次`:result?.total?`${result.passed}/${result.total} 测试通过`:'尚无有效测试';const statusText=s.status==='waiting'?'考试入口':s.status==='active'?'进行中':'已提交';const displayName=s.status==='waiting'?`考试入口 · ${s.exam_code}`:s.candidate_name;return `<button class="candidate-item ${s.id===selectedId?'active':''}" data-id="${escapeHTML(s.id)}"><span class="candidate-row"><strong>${escapeHTML(displayName)}</strong><span class="candidate-status ${s.status}">${statusText}</span></span><p>${formatTime(s.created_at)} · ${s.event_count} 条记录</p><p class="candidate-result">${escapeHTML(resultText)}</p></button>`;}).join('');
  document.querySelectorAll('.candidate-item').forEach(button=>button.onclick=()=>selectSession(button.dataset.id));
}

function renderChat(events){const messages=events.filter(e=>e.type==='agent_prompt'||e.type==='agent_reply');if(!messages.length)return '<div class="examiner-empty">候选人尚未使用 AI 助手</div>';return messages.map(e=>{const user=e.type==='agent_prompt';const text=user?e.detail.prompt:e.detail.answer;return `<div class="bubble ${user?'user':''}"><div class="bubble-label">${user?'候选人':e.detail.mode==='demo'?'DEMO AGENT':`千问 · ${escapeHTML(e.detail.model||'Qwen')}`}</div><div class="bubble-body">${escapeHTML(text)}</div></div>`;}).join('');}
function renderTimeline(events){if(!events.length)return '<div class="examiner-empty">暂无操作记录</div>';return [...events].reverse().map(e=>{const[title,detail,symbol]=eventInfo(e);return `<div class="event-item"><div class="event-symbol">${escapeHTML(symbol)}</div><div><h4>${escapeHTML(title)}</h4><p>${escapeHTML(detail)}</p><time>${formatTime(e.at)}</time></div></div>`;}).join('');}
function renderDiff(diff){return diff?diff.split('\n').map(line=>{const cls=line.startsWith('+++')||line.startsWith('---')||line.startsWith('@@')?'meta':line.startsWith('+')?'plus':line.startsWith('-')?'minus':'';return `<span class="${cls}">${escapeHTML(line)}</span>`;}).join('\n'):'尚未修改代码';}
function renderReport(session){if(!session.submission)return '<div class="report-empty card-base"><div class="empty-art">▥</div><h3>考试尚未提交</h3><p>提交后将在此显示规则评分报告。</p></div>';const score=session.submission.score;const integrity=session.audit_integrity&&session.submission_integrity&&session.manual_grade_integrity!==false;const warning=integrity?'':`<div class="integrity-warning">安全警告：成绩签名或操作日志校验失败，请勿直接采用该成绩。</div>`;const graded=score.quality!==null&&score.quality!==undefined;const total=graded?score.total:score.auto_subtotal;const totalMax=graded?100:score.max_auto;const items=[['正确性',score.result,50,'公开 20 + 隐藏 30'],['过程方法',score.process,20,'时序证据'],['AI 协作',score.agent,15,'真实模型'],['工程质量',score.quality,15,'人工复核']];const checklist=(score.checklist||[]).map(c=>`<span class="chip">${escapeHTML(c)}</span>`).join('')||'<span class="chip">该题未定义踩分点</span>';const gradeForm=session.status==='submitted'?`<div class="grade-form card-base"><h4>工程质量人工复核（0–15 分）</h4><p>对照题目踩分点与代码 Diff，评定可维护性、边界处理与代码规范。</p><div class="grade-inputs"><input id="qualityInput" type="number" min="0" max="15" step="1" value="${graded?score.quality:''}" placeholder="0–15"><input id="qualityComment" type="text" maxlength="2000" placeholder="评语（可选）" value="${escapeHTML(score.quality_comment||'')}"><button id="gradeSubmit">${graded?'更新评分':'保存评分'}</button></div>${graded?`<p class="grade-meta">已由 ${escapeHTML(score.quality_grader||'考官')} 评定${score.quality_at?' · '+formatTime(score.quality_at):''}</p>`:''}</div>`:'';return `<div class="examiner-report">${warning}<div class="report-summary card-base"><div><div class="score-big">${total===null?'—':total}<small> / ${totalMax}</small></div><div class="score-caption">${integrity?'完整性校验通过':'完整性异常'}</div></div><div><h2>${escapeHTML(session.candidate_name)} · 已提交</h2><p>${score.result_note?escapeHTML(score.result_note)+'。':''}提交时间 ${formatTime(session.submission.at)}。</p></div></div><div class="report-grid">${items.map(([name,value,max,sub])=>`<div class="score-card card-base"><small>${name}<em>${sub}</em></small><h3>${value===null?'待评':value}<span> / ${max}</span></h3><div class="score-track"><div class="score-fill" style="width:${value===null?0:Math.min(100,value/max*100)}%"></div></div></div>`).join('')}</div><div class="rubric-card card-base"><h3>评分依据 · 题目踩分点</h3><div class="preview-chips">${checklist}</div><p class="rubric-note">${escapeHTML(score.remark)}</p></div>${gradeForm}</div>`;}
function gradeQuality(){const input=$('qualityInput');if(!input)return;const quality=Number(input.value);if(!Number.isInteger(quality)||quality<0||quality>15){alert('工程质量分须为 0–15 的整数');return;}const comment=$('qualityComment')?.value||'';api(`/sessions/${encodeURIComponent(selectedId)}/grade`,{method:'POST',body:JSON.stringify({quality,comment})}).then(updated=>{selected=updated;renderDetail();}).catch(e=>alert(e.message));}

function renderDetail(){
  if(!selected){$('noSelection').classList.remove('hidden');$('sessionDetail').classList.add('hidden');return;}
  $('noSelection').classList.add('hidden');$('sessionDetail').classList.remove('hidden');
  const events=selected.events||[];const submitted=selected.status==='submitted';const waiting=selected.status==='waiting';
  $('candidateTitle').textContent=waiting?`考试入口 · ${selected.exam_code}`:selected.candidate_name;
  $('sessionMeta').textContent=`${selected.task.title} · 考试码 ${selected.exam_code||'历史会话'} · ${selected.duration_minutes} 分钟 · AI 上限 ${selected.ai_limit} 次`;
  $('elapsedTime').textContent=waiting?'等待加入':durationText(selected.started_at,submitted?selected.submission?.at:null);
  $('detailStatus').textContent=waiting?'待加入':submitted?'已提交':'进行中';$('detailStatus').classList.toggle('submitted',submitted||waiting);
  const controls=$('examControls');controls.innerHTML=waiting?'<button data-action="revoke" class="danger">撤销考试码</button>':selected.status==='active'?'<button data-action="pause">暂停</button><button data-action="extend">延时 10 分钟</button><button data-action="end" class="danger">结束考试</button>':selected.status==='paused'?'<button data-action="resume">继续</button><button data-action="extend">延时 10 分钟</button><button data-action="end" class="danger">结束考试</button>':'';
  controls.querySelectorAll('button').forEach(button=>button.onclick=()=>controlExam(button.dataset.action));
  $('metricEvents').textContent=events.length;$('metricEdits').textContent=events.filter(e=>e.type==='code_edited').length;$('metricAI').textContent=`${selected.ai_used}/${selected.ai_limit}`;
  $('metricTests').textContent=selected.last_result?.total?`${selected.last_result.passed}/${selected.last_result.total}`:'未运行';
  $('liveCode').textContent=selected.files[selected.task.editable[0]]||'';$('codeFileLabel').textContent=`${selected.task.editable[0]} · 只读实时镜像`;$('liveNotes').textContent=selected.notes||'尚未填写分析笔记';$('liveChat').innerHTML=renderChat(events);
  const test=selected.last_result;$('liveTest').innerHTML=test?`<div class="test-result-title">${escapeHTML(test.summary)}</div>${escapeHTML(test.output||'没有详细输出')}`:'尚未运行测试';
  $('examinerTimeline').innerHTML=renderTimeline(events);$('examinerDiff').innerHTML=renderDiff(selected.diff);$('examinerReport').innerHTML=renderReport(selected);
  const gradeBtn=$('gradeSubmit');if(gradeBtn)gradeBtn.onclick=gradeQuality;
  $('codeSync').textContent=`已同步 · ${new Date().toLocaleTimeString('zh-CN',{hour12:false})}`;
}

async function selectSession(id){selectedId=id;renderList();try{selected=await api('/sessions/'+encodeURIComponent(id));renderDetail();}catch(e){setSyncError(e.message);}}
function closeCreateDialog(){$('createExamOverlay').classList.add('hidden');}
function renderTaskPreview(task){
  if(!task){$('taskPreview').textContent='题库暂无题目';return;}
  const typeLabel=task.type==='bug-fix'?'Bug 修复':task.type==='feature'?'功能实现':task.type==='algorithm'?'算法':task.type;
  $('taskPreview').innerHTML=`<div class="preview-head"><strong>${escapeHTML(task.title)}</strong><span>${escapeHTML(task.level)} · ${escapeHTML(typeLabel)} · ${escapeHTML(task.role)}</span></div><p>${escapeHTML(task.description)}</p><div class="preview-chips">${(task.checklist||[]).map(c=>`<span class="chip">${escapeHTML(c)}</span>`).join('')}</div>`;
}
function fillTaskSelect(list,recommended){
  $('taskSelect').innerHTML=list.length?list.map(t=>`<option value="${escapeHTML(t.id)}">${escapeHTML(t.title)}${recommended?' · 岗位匹配':''}</option>`).join(''):'<option value="">该岗位暂无题目</option>';
  renderTaskPreview(list[0]);
}
function fillRoleSelect(list){
  const roles=[...new Set(list.map(t=>t.role).filter(Boolean))];
  $('roleSelect').innerHTML='<option value="">全部岗位</option>'+roles.map(role=>`<option value="${escapeHTML(role)}">${escapeHTML(role)}</option>`).join('');
}
async function applyRoleRecommendation(){
  const role=$('roleSelect').value;
  try{
    if(role){
      const recs=await api('/tasks/recommend?role='+encodeURIComponent(role));
      tasks=recs.map(r=>r.task);
      $('taskSelect').innerHTML=recs.length?recs.map(r=>`<option value="${escapeHTML(r.task.id)}">${escapeHTML(r.task.title)} · 岗位匹配</option>`).join(''):'<option value="">该岗位暂无题目</option>';
      renderTaskPreview(recs[0]?recs[0].task:null);
    }else{
      tasks=await api('/tasks');
      fillTaskSelect(tasks,false);
    }
  }catch(e){setSyncError('推荐加载失败');}
}
async function openCreateDialog(){
  try{if(!allTasks.length){allTasks=await api('/tasks');fillRoleSelect(allTasks);}tasks=allTasks;$('roleSelect').value='';fillTaskSelect(tasks,false);const candidates=await api('/candidates');$('candidateSelect').innerHTML=candidates.map(c=>`<option value="${escapeHTML(c.id)}">${escapeHTML(c.display_name)} (@${escapeHTML(c.username)})</option>`).join('');$('createExamOverlay').classList.remove('hidden');}catch(e){setSyncError('题库或考生加载失败');}
}
async function createExam(){const taskId=$('taskSelect').value;const selectedTask=tasks.find(task=>task.id===taskId);const duration=Number($('durationMinutes').value);const aiLimit=Number($('aiLimit').value);const candidateIds=[...$('candidateSelect').selectedOptions].map(o=>o.value);const validFrom=$('validFrom').value?new Date($('validFrom').value).toISOString():null;const validUntil=$('validUntil').value?new Date($('validUntil').value).toISOString():null;const maxAttempts=Number($('maxAttempts').value);const button=$('createExam');button.disabled=true;try{const exam=await api('/exams',{method:'POST',body:JSON.stringify({task_id:taskId,task_version:selectedTask?.version,duration_minutes:duration,ai_limit:aiLimit,candidate_user_ids:candidateIds,valid_from:validFrom,valid_until:validUntil,max_attempts:maxAttempts})});closeCreateDialog();$('createdExamCode').textContent=exam.exam_code;$('createdExamSummary').textContent=`${exam.task.title} · ${exam.duration_minutes} 分钟 · AI 最多 ${exam.ai_limit} 次`;$('examCreatedOverlay').classList.remove('hidden');selectedId=exam.id;await refresh();}catch(e){alert(e.message);}finally{button.disabled=false;}}
async function controlExam(action){if(!selected)return;const labels={pause:'暂停',resume:'继续',revoke:'撤销',end:'结束',extend:'延时'};if(!confirm(`确认${labels[action]}该考试？`))return;try{selected=await api(`/exams/${selected.id}/control`,{method:'POST',body:JSON.stringify({action,minutes:action==='extend'?10:null})});await refresh();}catch(e){alert(e.message);}}
function setSyncError(message){document.querySelector('.sync-state').classList.add('error');$('syncState').textContent=message||'同步失败';}
async function openCandidateRecords(){
  $('candidateRecordsOverlay').classList.remove('hidden');$('candidateRecords').innerHTML='<div class="examiner-empty">正在加载考生档案…</div>';
  try{const users=await api('/candidates');$('candidateRecords').innerHTML=users.length?users.map(u=>`<section class="record-person"><div class="record-person-head"><span>${escapeHTML(u.display_name.slice(0,1))}</span><div><strong>${escapeHTML(u.display_name)}</strong><small>@${escapeHTML(u.username)} · ${u.attended?`参加 ${u.exam_count} 场考试`:'尚未参加考试'}</small></div></div><div class="record-exams">${u.exams.length?u.exams.map(e=>`<div><p><b>${escapeHTML(e.task_title)}</b><span>${escapeHTML(e.task_role)}</span></p><p><span>考试码 ${escapeHTML(e.exam_code||'—')}</span><em class="record-status ${e.status}">${e.status==='submitted'?'已提交':e.status==='active'?'进行中':'待开始'}</em></p></div>`).join(''):'<div class="record-empty">暂无考试记录</div>'}</div></section>`).join(''):'<div class="examiner-empty">暂无已注册考生</div>';}catch(e){$('candidateRecords').innerHTML=`<div class="examiner-empty">${escapeHTML(e.message)}</div>`;}
}
async function refresh(){
  if(refreshing)return;refreshing=true;
  try{sessions=await api('/sessions');document.querySelector('.sync-state').classList.remove('error');$('syncState').textContent='实时同步中';if(!selectedId&&sessions.length)selectedId=sessions[0].id;renderList();if(selectedId){const exists=sessions.some(s=>s.id===selectedId);if(!exists){selectedId=null;selected=null;}else selected=await api('/sessions/'+encodeURIComponent(selectedId));}renderDetail();}
  catch(e){setSyncError('同步失败');}finally{refreshing=false;}
}
function setup(){document.querySelectorAll('.candidate-filters button').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;document.querySelectorAll('.candidate-filters button').forEach(x=>x.classList.toggle('active',x===b));renderList();});document.querySelectorAll('.monitor-tabs button').forEach(b=>b.onclick=()=>{document.querySelectorAll('.monitor-tabs button').forEach(x=>x.classList.toggle('active',x===b));['live','evidence','report'].forEach(name=>$(name+'Tab').classList.toggle('hidden',name!==b.dataset.tab));});$('openCreateExam').onclick=openCreateDialog;$('closeCreateExam').onclick=closeCreateDialog;$('cancelCreateExam').onclick=closeCreateDialog;$('createExam').onclick=createExam;$('roleSelect').onchange=applyRoleRecommendation;$('taskSelect').onchange=()=>{const id=$('taskSelect').value;const task=tasks.find(t=>t.id===id);renderTaskPreview(task);};$('finishCreateExam').onclick=()=>$('examCreatedOverlay').classList.add('hidden');$('copyExamCode').onclick=async()=>{try{await navigator.clipboard.writeText($('createdExamCode').textContent);$('copyExamCode').textContent='已复制';}catch(e){$('copyExamCode').textContent='请手动复制';}};$('openCandidates').onclick=openCandidateRecords;$('closeCandidates').onclick=()=>$('candidateRecordsOverlay').classList.add('hidden');$('examinerLogout').onclick=async()=>{await api('/auth/logout',{method:'POST'});location.href='/login';};setInterval(refresh,2000);setInterval(()=>{if(selected)renderDetail();},1000);refresh();}
async function boot(){const user=await api('/auth/me');await window.TraceI18n?.setLocale(user.locale,false);$('examinerName').textContent=user.display_name;$('examinerUsername').textContent='@'+user.username;setup();}
boot();
