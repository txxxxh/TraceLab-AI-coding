const $ = id => document.getElementById(id);
const API = '/api';
let sessions = [];
let selectedId = null;
let selected = null;
let filter = 'all';
let refreshing = false;
let tasks = [];
let allTasks = [];
let permissions = new Set();
const allowed = name => permissions.has(name);
let lastReportSessionId = null;
let lastReportHtml = '';

const escapeHTML = window.TraceLabUtils.escapeHTML;
function csrfToken(){return window.TraceLabUtils.parseCsrfToken(document.cookie);}
async function api(path,options={}){const response=await fetch(API+path,{...options,headers:{'Content-Type':'application/json','X-CSRF-Token':csrfToken(),...(options.headers||{})}});let body={};try{body=await response.json();}catch(e){}if(response.status===401){location.href='/login';throw new Error('请先登录');}if(!response.ok)throw new Error(body.detail||`请求失败：${response.status}`);return body;}
const formatTime = window.TraceLabUtils.formatTime;
function durationText(start,end){return window.TraceLabUtils.formatDuration(start, end);}
const eventInfo = window.TraceLabRenderData.eventInfo;
const renderChat = window.TraceLabRenderData.renderChat;
const renderTimeline = window.TraceLabRenderData.renderTimeline;
const renderDiff = window.TraceLabRenderData.renderDiff;
const renderReport = window.TraceLabRenderData.renderReport;
const parseQualityScore = window.TraceLabRenderData.parseQualityScore;
const shouldUpdateReport = window.TraceLabRenderData.shouldUpdateReport;

function renderList(){
  const visible=sessions.filter(s=>filter==='all'||s.status===filter);
  $('sessionCount').textContent=sessions.length;
  if(!visible.length){$('candidateList').innerHTML='<div class="examiner-empty">当前筛选下没有考试会话</div>';return;}
  $('candidateList').innerHTML=visible.map(s=>{const result=s.last_result;const resultText=s.status==='waiting'?`共享考试入口 · 考试码 ${s.exam_code} · ${s.duration_minutes} 分钟 · AI ${s.ai_limit} 次`:result?.total?`${result.passed}/${result.total} 测试通过`:'尚无有效测试';const statusText=window.TraceLabRenderData.statusText(s.status);const displayName=s.status==='waiting'?`考试入口 · ${s.exam_code}`:s.candidate_name;return `<button class="candidate-item ${s.id===selectedId?'active':''}" data-id="${escapeHTML(s.id)}"><span class="candidate-row"><strong>${escapeHTML(displayName)}</strong><span class="candidate-status ${s.status}">${statusText}</span></span><p>${formatTime(s.created_at)} · ${s.event_count} 条记录</p><p class="candidate-result">${escapeHTML(resultText)}</p></button>`;}).join('');
  document.querySelectorAll('.candidate-item').forEach(button=>button.onclick=()=>selectSession(button.dataset.id));
}

function isEditingGradeForm(){
  const input=$('qualityInput'),comment=$('qualityComment');
  if(!input&&!comment)return false;
  const active=document.activeElement;
  if(active&&(active===input||active===comment))return true;
  return Boolean((input&&input.value!==input.defaultValue)||(comment&&comment.value!==comment.defaultValue));
}

function gradeQuality(){
  const input=$('qualityInput');
  if(!input)return;
  const quality=parseQualityScore(input.value, Number(input.max));
  if(quality===null){alert(`人工评分须为 0–${input.max} 的整数`);return;}
  const comment=$('qualityComment')?.value||'';
  const btn=$('gradeSubmit');
  if(btn)btn.disabled=true;
  api(`/sessions/${encodeURIComponent(selectedId)}/grade`,{method:'POST',body:JSON.stringify({quality,comment})})
    .then(updated=>{selected=updated;renderDetail(true);})
    .catch(e=>{if(btn)btn.disabled=false;alert(e.message);});
}

function updateElapsedTime(){
  if(!selected)return;
  const submitted=selected.status==='submitted',waiting=selected.status==='waiting';
  $('elapsedTime').textContent=waiting?'等待加入':durationText(selected.started_at,submitted?selected.submission?.at:null);
}

function renderDetail(forceReport=false){
  if(!selected){lastReportSessionId=null;lastReportHtml='';$('noSelection').classList.remove('hidden');$('sessionDetail').classList.add('hidden');return;}
  $('noSelection').classList.add('hidden');$('sessionDetail').classList.remove('hidden');
  const events=selected.events||[];const submitted=selected.status==='submitted';const waiting=selected.status==='waiting';
  $('candidateTitle').textContent=waiting?`考试入口 · ${selected.exam_code}`:selected.candidate_name;
  $('sessionMeta').textContent=`${selected.task.title} · 考试码 ${selected.exam_code||'历史会话'} · ${selected.duration_minutes} 分钟 · AI 上限 ${selected.ai_limit} 次`;
  updateElapsedTime();
  $('detailStatus').textContent=window.TraceLabRenderData.detailStatusText(selected.status);$('detailStatus').classList.toggle('submitted',submitted||waiting);
  const controls=$('examControls');controls.innerHTML=waiting?'<button data-action="revoke" class="danger">撤销考试码</button>':selected.status==='active'?'<button data-action="pause">暂停</button><button data-action="extend">延时 10 分钟</button><button data-action="end" class="danger">结束考试</button>':selected.status==='paused'?'<button data-action="resume">继续</button><button data-action="extend">延时 10 分钟</button><button data-action="end" class="danger">结束考试</button>':'';
  controls.querySelectorAll('button').forEach(button=>button.onclick=()=>controlExam(button.dataset.action));
  if(!allowed('manage_exams')) controls.replaceChildren();
  $('metricEvents').textContent=events.length;$('metricEdits').textContent=events.filter(e=>e.type==='code_edited').length;$('metricAI').textContent=`${selected.ai_used}/${selected.ai_limit}`;
  $('metricTests').textContent=selected.last_result?.total?`${selected.last_result.passed}/${selected.last_result.total}`:'未运行';
  const picker=$('liveFile');
  const previous=picker.dataset.session===selected.id?picker.value:'';
  picker.dataset.session=selected.id;
  picker.hidden=Object.keys(selected.files).length <= 1;
  const paths=Object.keys(selected.files);
  picker.replaceChildren(...paths.map(path=>new Option(path,path)));
  picker.value=paths.includes(previous)?previous:selected.task.editable[0];
  picker.onchange=()=>{
    $('liveCode').textContent=selected.files[picker.value]||'';
    $('codeFileLabel').textContent=picker.value+' · 只读实时镜像';
  };
  picker.onchange();
  $('liveNotes').textContent=selected.notes||'尚未填写分析笔记';$('liveChat').innerHTML=renderChat(events);
  const test=selected.last_result;$('liveTest').innerHTML=test?`<div class="test-result-title">${escapeHTML(test.summary)}</div>${escapeHTML(test.output||'没有详细输出')}`:'尚未运行测试';
  $('trainingCard').classList.toggle('hidden',!selected.task.training);
  const training=selected.training_summary;
  const trainState={queued:'排队中',running:'运行中',completed:'已完成',failed:'失败',cancelled:'已取消',timeout:'超时'};
  const verified=training?.evaluation?Object.entries(training.evaluation).map(([k,v])=>`${escapeHTML(k)}: ${escapeHTML(v)}`).join(' · '):'尚无隐藏评估指标';
  const target=training?.target_passed===null||training?.target_passed===undefined?'':training.target_passed?' · 达到目标':' · 未达到目标';
  const files=(training?.artifacts||[]).map(name=>`<a href="/api/sessions/${encodeURIComponent(selected.id)}/training/${encodeURIComponent(training.id)}/artifacts/${encodeURIComponent(name)}">下载 ${escapeHTML(name)}</a>`).join(' · ');
  $('liveTraining').innerHTML=training?`${escapeHTML(trainState[training.state]||training.state)} · ${escapeHTML(training.backend.toUpperCase())}<br>${verified}${target}<br>${files}`:'尚未运行训练';
  $('examinerTimeline').innerHTML=renderTimeline(events);$('examinerDiff').innerHTML=renderDiff(selected.diff);
  const reportHtml=renderReport(selected);
  if(shouldUpdateReport({prevSessionId:lastReportSessionId,nextSessionId:selected.id,prevHtml:lastReportHtml,nextHtml:reportHtml,editing:isEditingGradeForm(),force:forceReport})){
    $('examinerReport').innerHTML=reportHtml;
    lastReportSessionId=selected.id;
    lastReportHtml=reportHtml;
    const gradeBtn=$('gradeSubmit');if(gradeBtn){gradeBtn.onclick=gradeQuality;gradeBtn.disabled=!allowed('grade_exams');}
  }
  $('codeSync').textContent=`已同步 · ${new Date().toLocaleTimeString('zh-CN',{hour12:false})}`;
}

async function selectSession(id){selectedId=id;renderList();try{selected=await api('/sessions/'+encodeURIComponent(id));renderDetail();}catch(e){setSyncError(e.message);}}
function closeCreateDialog(){$('createExamOverlay').classList.add('hidden');}
function renderTaskPreview(task){
  $('createExam').disabled=!task;
  if(!task){$('taskPreview').textContent='该分类下无匹配题目，请切换岗位。';return;}
  const duration=$('durationMinutes');
  if(task.level==='专家级') {
    if(!duration.dataset.previous)duration.dataset.previous=duration.value;
    duration.value=String(task.duration_minutes);
  } else if(duration.dataset.previous){
    duration.value=duration.dataset.previous;
    delete duration.dataset.previous;
  }
  const projectInfo=task.level==='专家级'
    ? `离线工程 · ${task.file_count} 个工作区文件 · ${task.id==='expert-liger'?'CUDA · 4 GB 容器内存':'CPU · 3 GB 容器内存'} · 每组测试上限 180 秒`
    :task.repository?'工程题 · '+task.file_count+' 个文件 · 建议 '+task.duration_minutes+' 分钟':'';
  const typeLabel=task.type==='bug-fix'?'Bug 修复':task.type==='feature'?'功能实现':task.type==='algorithm'?'算法':task.type;
  $('taskPreview').innerHTML=`<div class="preview-head"><strong>${escapeHTML(task.title)}</strong><span>${escapeHTML(task.level)} ${TraceLabUtils.gpuBadge(task)} · ${escapeHTML(typeLabel)} · ${escapeHTML(task.role)}</span></div><p>${escapeHTML(projectInfo)}</p><p>${escapeHTML(task.description)}</p><div class="preview-chips">${(task.checklist||[]).map(c=>`<span class="chip">${escapeHTML(c)}</span>`).join('')}</div>`;
}
function fillTaskSelect(list,recommended){
  const group=$('projectCategory').value;
  list=list.filter(t=>group==='all'||TraceLabUtils.projectCategory(t)===group);
  $('taskSelect').innerHTML=list.length?list.map(t=>`<option value="${escapeHTML(t.id)}">【${escapeHTML(t.level)}${TraceLabUtils.gpuSupport(t)?' · GPUsupport':''}】${escapeHTML(t.title.replace(/^【专家级大型工程】/,''))}${recommended?' · 岗位匹配':''}</option>`).join(''):'<option value="">该岗位暂无题目</option>';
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
      fillTaskSelect(tasks,true);
    }else{
      tasks=await api('/tasks');
      fillTaskSelect(tasks,false);
    }
  }catch(e){setSyncError('推荐加载失败');}
}
async function openCreateDialog(){
  try{if(!allTasks.length){allTasks=await api('/tasks');fillRoleSelect(allTasks);}tasks=allTasks;$('projectCategory').value='all';$('roleSelect').value='';fillTaskSelect(tasks,false);const candidates=await api('/candidates/eligible');$('candidateSelect').innerHTML=candidates.map(c=>`<option value="${escapeHTML(c.id)}">${escapeHTML(c.display_name)} (@${escapeHTML(c.username)})</option>`).join('');$('createExamOverlay').classList.remove('hidden');}catch(e){setSyncError('题库或考生加载失败');}
}
async function createExam(){const taskId=$('taskSelect').value;const selectedTask=tasks.find(task=>task.id===taskId);const duration=Number($('durationMinutes').value);const aiLimit=Number($('aiLimit').value);const candidateIds=[...$('candidateSelect').selectedOptions].map(o=>o.value);const validFrom=$('validFrom').value?new Date($('validFrom').value).toISOString():null;const validUntil=$('validUntil').value?new Date($('validUntil').value).toISOString():null;const maxAttempts=Number($('maxAttempts').value);const button=$('createExam');button.disabled=true;try{const exam=await api('/exams',{method:'POST',body:JSON.stringify({task_id:taskId,task_version:selectedTask?.version,duration_minutes:duration,ai_limit:aiLimit,candidate_user_ids:candidateIds,valid_from:validFrom,valid_until:validUntil,max_attempts:maxAttempts})});closeCreateDialog();$('createdExamCode').textContent=exam.exam_code;$('createdExamSummary').textContent=`${exam.task.title} · ${exam.duration_minutes} 分钟 · AI 最多 ${exam.ai_limit} 次`;$('examCreatedOverlay').classList.remove('hidden');selectedId=exam.id;await refresh();}catch(e){alert(e.message);}finally{button.disabled=!$('taskSelect').value;}}
async function controlExam(action){if(!selected)return;const labels={pause:'暂停',resume:'继续',revoke:'撤销',end:'结束',extend:'延时'};if(!confirm(`确认${labels[action]}该考试？`))return;try{selected=await api(`/exams/${selected.id}/control`,{method:'POST',body:JSON.stringify({action,minutes:action==='extend'?10:null})});await refresh();}catch(e){alert(e.message);}}
function setSyncError(message){document.querySelector('.sync-state').classList.add('error');$('syncState').textContent=message||'同步失败';}
async function openCandidateRecords(){
  $('candidateRecordsOverlay').classList.remove('hidden');$('candidateRecords').innerHTML='<div class="examiner-empty">正在加载考生档案…</div>';
  try{const users=await api('/candidates');$('candidateRecords').innerHTML=users.length?users.map(u=>`<section class="record-person"><div class="record-person-head"><span>${escapeHTML(u.display_name.slice(0,1))}</span><div><strong>${escapeHTML(u.display_name)}</strong><small>@${escapeHTML(u.username)} · ${u.attended?`参加 ${u.exam_count} 场考试`:'尚未参加考试'}</small></div></div><div class="record-exams">${u.exams.length?u.exams.map(e=>`<div><p><b>${escapeHTML(e.task_title)}</b><span>${escapeHTML(e.task_role)}</span></p><p><span>考试码 ${escapeHTML(e.exam_code||'—')}</span><em class="record-status ${e.status}">${e.status==='submitted'?'已提交':e.status==='active'?'进行中':'待开始'}</em></p></div>`).join(''):'<div class="record-empty">暂无考试记录</div>'}</div></section>`).join(''):'<div class="examiner-empty">暂无已注册考生</div>';}catch(e){$('candidateRecords').innerHTML=`<div class="examiner-empty">${escapeHTML(e.message)}</div>`;}
}
async function refresh(){
  if(!allowed('manage_exams')&&!allowed('grade_exams'))return;
  if(refreshing)return;refreshing=true;
  try{sessions=await api('/sessions');document.querySelector('.sync-state').classList.remove('error');$('syncState').textContent='实时同步中';if(!selectedId&&sessions.length)selectedId=sessions[0].id;renderList();if(selectedId){const exists=sessions.some(s=>s.id===selectedId);if(!exists){selectedId=null;selected=null;}else selected=await api('/sessions/'+encodeURIComponent(selectedId));}renderDetail();}
  catch(e){setSyncError('同步失败');}finally{refreshing=false;}
}
function setup(){document.querySelectorAll('.candidate-filters button').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;document.querySelectorAll('.candidate-filters button').forEach(x=>x.classList.toggle('active',x===b));renderList();});document.querySelectorAll('.monitor-tabs button').forEach(b=>b.onclick=()=>{document.querySelectorAll('.monitor-tabs button').forEach(x=>x.classList.toggle('active',x===b));['live','evidence','report'].forEach(name=>$(name+'Tab').classList.toggle('hidden',name!==b.dataset.tab));});$('openCreateExam').onclick=openCreateDialog;$('closeCreateExam').onclick=closeCreateDialog;$('cancelCreateExam').onclick=closeCreateDialog;$('createExam').onclick=createExam;$('roleSelect').onchange=applyRoleRecommendation;$('projectCategory').onchange=()=>fillTaskSelect(tasks,Boolean($('roleSelect').value));$('taskSelect').onchange=()=>{const id=$('taskSelect').value;const task=tasks.find(t=>t.id===id);renderTaskPreview(task);};$('finishCreateExam').onclick=()=>$('examCreatedOverlay').classList.add('hidden');$('copyExamCode').onclick=async()=>{try{await navigator.clipboard.writeText($('createdExamCode').textContent);$('copyExamCode').textContent='已复制';}catch(e){$('copyExamCode').textContent='请手动复制';}};$('openCandidates').onclick=openCandidateRecords;$('closeCandidates').onclick=()=>$('candidateRecordsOverlay').classList.add('hidden');$('examinerLogout').onclick=async()=>{await api('/auth/logout',{method:'POST'});location.href='/login';};setInterval(refresh,2000);setInterval(updateElapsedTime,1000);refresh();}
async function boot(){const user=await api('/auth/me');$('sshAdmin').classList.toggle('hidden',!user.ssh_admin);await window.TraceI18n?.setLocale(user.locale,false);permissions=new Set(user.permissions);$('examinerName').textContent=user.display_name;$('examinerUsername').textContent='@'+user.username;$('adminHome').classList.toggle('hidden',user.role!=='admin');$('openCandidates').classList.toggle('hidden',!allowed('view_candidates'));$('bankLink').classList.toggle('hidden',!allowed('manage_tasks'));$('openCreateExam').classList.toggle('hidden',!allowed('manage_exams'));if(!allowed('manage_exams')&&!allowed('grade_exams')){$('candidateList').textContent='当前账号未获考试查看权限';$('noSelection').querySelector('h2').textContent='暂无考试访问权限';$('noSelection').querySelector('p').textContent='请使用已授权的功能，或联系管理员。';$('syncState').textContent='已连接';}setup();}
boot();
