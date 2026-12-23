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
let selectedFolder = null;
let terminalCwd = '';
let terminalHistory = [];
let terminalHistoryIndex = 0;
let terminalBusy = false;
let agentStreaming = false;
let activeAgentRunId = null;
let agentStopping = false;
const aiFileDiffs = new Map();

function computeLineDiff(oldText, newText){
  const a=oldText===''?[]:oldText.split(/\r?\n/);
  const b=newText===''?[]:newText.split(/\r?\n/);
  // Trim common prefix & suffix for speed
  let prefix=0;
  while(prefix<a.length&&prefix<b.length&&a[prefix]===b[prefix]) prefix++;
  let suffix=0;
  while(suffix<a.length-prefix&&suffix<b.length-prefix&&a[a.length-1-suffix]===b[b.length-1-suffix]) suffix++;
  const ma=a.slice(prefix, a.length-suffix);
  const mb=b.slice(prefix, b.length-suffix);
  const ops=[];
  for(let i=0;i<prefix;i++) ops.push({type:'context', oldLine:i+1, newLine:i+1, text:a[i]});
  if(ma.length*mb.length>400000){
    // Fallback for huge files
    ma.forEach((line,i)=>ops.push({type:'del', oldLine:prefix+i+1, newLine:null, text:line}));
    mb.forEach((line,j)=>ops.push({type:'add', oldLine:null, newLine:prefix+j+1, text:line}));
  }else{
    const n=ma.length, m=mb.length;
    const dp=Array.from({length:n+1},()=>new Int32Array(m+1));
    for(let i=n-1;i>=0;i--){
      for(let j=m-1;j>=0;j--){
        dp[i][j]=ma[i]===mb[j]?dp[i+1][j+1]+1:Math.max(dp[i+1][j],dp[i][j+1]);
      }
    }
    let i=0,j=0;
    while(i<n||j<m){
      if(i<n&&j<m&&ma[i]===mb[j]){
        ops.push({type:'context', oldLine:prefix+i+1, newLine:prefix+j+1, text:ma[i]});
        i++;j++;
      }else if(i<n&&(j===m||dp[i+1][j]>=dp[i][j+1])){
        ops.push({type:'del', oldLine:prefix+i+1, newLine:null, text:ma[i]});
        i++;
      }else{
        ops.push({type:'add', oldLine:null, newLine:prefix+j+1, text:mb[j]});
        j++;
      }
    }
  }
  for(let k=0;k<suffix;k++){
    const oi=a.length-suffix+k, ni=b.length-suffix+k;
    ops.push({type:'context', oldLine:oi+1, newLine:ni+1, text:a[oi]});
  }
  return ops;
}

function renderAiDiffView(){
  const banner=$('aiDiffBanner');
  const codeSurface=$('codeSurface');
  const diffSurface=$('diffSurface');
  if(!banner||!codeSurface||!diffSurface) return;
  const entry=currentFile?aiFileDiffs.get(currentFile):null;
  if(!entry){
    banner.classList.add('hidden');
    diffSurface.classList.add('hidden');
    codeSurface.classList.remove('hidden');
    return;
  }
  banner.classList.remove('hidden');
  $('aiDiffStats').innerHTML=`<span class="stat-add">+${entry.added}</span><span class="stat-del">-${entry.removed}</span>`;
  $('toggleDiffViewBtn').textContent=entry.showDiff?'编辑代码':'查看红绿对比';
  if(!entry.showDiff){
    diffSurface.classList.add('hidden');
    codeSurface.classList.remove('hidden');
    return;
  }
  const rows=computeLineDiff(entry.oldContent, entry.newContent);
  diffSurface.innerHTML=rows.map(r=>{
    const sign=r.type==='add'?'+':r.type==='del'?'-':' ';
    const oldN=r.oldLine??'';
    const newN=r.newLine??'';
    return `<div class="diff-line ${r.type}"><span class="diff-num">${oldN}</span><span class="diff-num">${newN}</span><span class="diff-sign">${sign}</span><span class="diff-code">${escapeHTML(r.text)||' '}</span></div>`;
  }).join('');
  codeSurface.classList.add('hidden');
  diffSurface.classList.remove('hidden');
  const firstChange=diffSurface.querySelector('.diff-line.add, .diff-line.del');
  if(firstChange) firstChange.scrollIntoView({block:'center'});
}

function formatAgentStepLine(ev){
  const d=ev.detail||{};
  if(ev.type==='model_action'){
    const act=d.action||'';
    const args=d.arguments||{};
    if(act==='search_files')return {kind:'action', text:'搜索仓库 · '+args.query};
    if(act==='read_file') return {kind:'action', text:`读取 ${args.path||''}`};
    if(act==='edit_file') return {kind:'action', text:`编辑 ${args.path||''}`};
    if(act==='write_file') return {kind:'action', text:`写入 ${args.path||''}`};
    if(act==='list_files') return {kind:'action', text:'查看工作区文件'};
    if(act==='run_tests') return {kind:'action', text:'运行测试套件'};
    if(act==='run_command') return {kind:'action', text:`执行命令 ${(args.command||[]).join(' ')}`};
    if(act==='finish_task') return {kind:'action', text:'整理最终结果'};
    return {kind:'action', text:`调用 ${act}`};
  }
  if(ev.type==='tool_finished'){
    const r=d.result||{};
    if(d.tool==='list_files') return {kind:'ok', text:`共 ${(r.files||[]).length} 个文件`};
    if(d.tool==='search_files') return {kind:'ok', text:`搜索返回 ${(r.hits||[]).length} 条结果`};
    if(d.tool==='read_file') return {kind:'ok', text:`已读取 ${r.path||''} (${r.chars ?? (r.content||'').length} 字符)`};
    if(d.tool==='write_file'||d.tool==='edit_file'){
      const delta=(r.added||r.removed)?` (+${r.added||0}/-${r.removed||0})`:'';
      return {kind:'write', path:r.path||'', text:`已修改 ${r.path||''}${delta}`};
    }
    if(d.tool==='run_tests'||d.tool==='run_command'){
      const ok=r.exit_code===0&&!r.timed_out;
      const status=r.timed_out?'超时':r.exit_code===null?'未在沙箱执行':`exit ${r.exit_code}`;
      return {kind:ok?'ok':'warn', text:`${d.tool==='run_tests'?'测试':'命令'}完成（${status}）`};
    }
    return {kind:'ok', text:`${d.tool} 完成`};
  }
  if(ev.type==='tool_error') return {kind:'err', text:`工具错误 (${d.tool||''})：${d.error||''}`};
  if(ev.type==='model_error') return {kind:'err', text:`模型输出格式重试：${d.error||''}`};
  if(ev.type==='abort_requested') return {kind:'warn', text:'正在停止 Agent Loop…'};
  return null;
}

function renderSavedStepsHtml(detail){
  const steps=Array.isArray(detail?.steps)?detail.steps:[];
  const changed=Array.isArray(detail?.changed_files)?detail.changed_files:[];
  if(!steps.length&&!changed.length) return '';
  const items=steps.map(s=>{
    if(s.type==='action'){
      return `<div class="agent-step-item action">▸ ${escapeHTML(s.action)}${s.target?' '+escapeHTML(s.target):''}</div>`;
    }
    if(s.type==='tool_result'){
      const info=s.info||{};
      if(s.tool==='write_file'||s.tool==='edit_file') return `<div class="agent-step-item write">✎ 已修改 ${escapeHTML(info.path||'')} (+${info.added||0}/-${info.removed||0})</div>`;
      if(s.tool==='run_tests'||s.tool==='run_command') return `<div class="agent-step-item ${info.exit_code===0?'ok':'warn'}">${info.exit_code===0?'✓':'!'} ${escapeHTML(s.tool)} (exit ${info.exit_code ?? 'N/A'})</div>`;
      if(s.tool==='search_files') return `<div class="agent-step-item ok">✓ 搜索返回 ${Number(info.count)||0} 条结果</div>`;
      if(s.tool==='read_file') return `<div class="agent-step-item ok">✓ 读取 ${escapeHTML(info.path||'')}</div>`;
      if(s.tool==='list_files') return `<div class="agent-step-item ok">✓ 列出 ${info.count||0} 个文件</div>`;
    }
    if(s.type==='tool_error'||s.type==='model_error'){
      return `<div class="agent-step-item err">! ${escapeHTML(s.error||'')}</div>`;
    }
    return '';
  }).filter(Boolean).join('');
  const chips=changed.map(p=>`<button type="button" class="agent-file-chip" data-open-file="${escapeHTML(p)}">✎ ${escapeHTML(p)}</button>`).join('');
  const verdict={passed:'公开测试通过',failed:'公开测试失败',timeout:'测试超时',unavailable:'测试环境不可用',unverified:'改动尚未复测',not_run:'未运行测试'}[detail.verification];
  const summaryLabel=changed.length?`执行过程 · 修改 ${changed.length} 个文件`:`执行过程 · ${steps.length} 条记录`;
  return `<details class="agent-steps-history"><summary>${escapeHTML(summaryLabel)}${verdict?' · '+verdict:''}</summary><div class="agent-loop-steps">${items}</div>${chips?`<div class="agent-changed-files">${chips}</div>`:''}</details>`;
}
let selectedVersionCommit = null;

const escapeHTML = window.TraceLabUtils.escapeHTML;
function csrfToken(){return window.TraceLabUtils.parseCsrfToken(document.cookie);}
async function api(path, options={}) {
  const resp = await fetch(API+path, {...options, headers:{'Content-Type':'application/json','X-CSRF-Token':csrfToken(),...(options.headers||{})}});
  let body;
  try { body = await resp.json(); } catch(e) { body = {}; }
  if (resp.status===401){location.href='/login';throw new Error('请先登录');}
  if (resp.status===403){throw new Error(typeof body.detail==='string'?body.detail:'无权访问');}
  if (!resp.ok) throw new Error(typeof body.detail==='string'?body.detail:`请求失败：${resp.status}`);
  return body;
}
function notify(text) { clearTimeout(toastTimer); $('toast').textContent=text; $('toast').classList.add('show'); toastTimer=setTimeout(()=>$('toast').classList.remove('show'),3500); }
function displayOverlay(show) { $('welcomeOverlay').classList.toggle('hidden',!show); $('ideShell').classList.toggle('hidden',show); }
function scoreText(result) {
  return result.final ? `最终成绩 ${result.score} 分` : `自动评分 ${result.score} 分 · 待人工复核`;
}
function finishExam() {
  clearLocalDraft();
  localStorage.removeItem('tracelabSession');
  sessionStorage.setItem('finishedExam', session.id);
  location.replace('/');
}
function showEnded(result) {
  $('joinCard').classList.add('hidden');
  $('examEnded').classList.remove('hidden');
  $('endedScore').textContent=result.is_mock ? '' : scoreText(result);
  if(result.is_mock){
    document.querySelector('#examEnded h1').textContent='模拟考试已完成';
    document.querySelector('#examEnded .entry-copy').textContent='本次练习不计入正式成绩。';
  }
  displayOverlay(true);
}
const pad = window.TraceLabUtils.pad;
function draftKey(){return window.TraceLabUtils.draftKey(session ? session.id : null);}
function saveLocalDraft(){
  if(!session)return;
  const files=Object.fromEntries(Object.entries(session.files).filter(([path,text])=>
    isEditableFile(path)&&text!==session.task.starter?.[path]));
  try{
    localStorage.setItem(draftKey(),JSON.stringify({files,notes:session.notes,revision:session.revision||0,at:Date.now()}));
  }catch{notify('本机草稿空间不足，请确认服务器保存状态');}
}
function clearLocalDraft(){if(session)localStorage.removeItem(draftKey());}
function timeIsUp(){return Boolean(session&&session.status==='active'&&remainingTime()<=0);}
function remainingTime(){return window.TraceLabUtils.remainingSeconds(session);}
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
  if(left===0&&!deadlineRefreshBusy){deadlineRefreshBusy=true;refresh().finally(()=>deadlineRefreshBusy=false);}
}
async function refreshModel() {
  if (!session || agentStreaming || document.hidden) return;
  const id = session.id;
  try {
    const {agent_mode,agent_model} = await api('/health');
    if (session?.id===id && (session.agent_mode!==agent_mode || session.agent_model!==agent_model)) {
      Object.assign(session,{agent_mode,agent_model});
      updateHeader();
    }
  } catch { /* Retry on the next poll without interrupting the editor. */ }
}
function updateHeader() {
  $('sessionLabel').textContent = session? `${session.candidate_name || '候选人'} · ${session.id.slice(0,8).toUpperCase()}` : '尚未开始';
  $('stateBadge').textContent = session?(session.status==='submitted'?'已提交':session.status==='paused'?'已暂停':'进行中'):'未开始';
  $('stateBadge').classList.toggle('done',Boolean(session && session.status==='submitted'));
  if(session){const typeLabel=session.task.type==='bug-fix'?'Bug 修复':session.task.type==='feature'?'功能实现':session.task.type==='algorithm'?'算法':String(session.task.type||'');$('taskDifficulty').textContent=`${session.task.role} · ${typeLabel} · ${session.task.level}${TraceLabUtils.gpuSupport(session.task)?' · GPUsupport':''}`;}
  $('modeIndicator').textContent = session?.agent_mode==='live'?'AI 已连接':'AI 模拟';
  $('agentModeTag').textContent = session?`${session.agent_mode==='live'?(session.agent_model||'模型'):'模拟模式'} · ${session.ai_used}/${session.ai_limit}`:'—';
  $('checkLLM').disabled = session?.agent_mode!=='live';
  const currentModel = session?.agent_model || 'demo';
  if ($('llmCheckResult').dataset.mode !== currentModel) {
    $('llmCheckResult').textContent = session?.agent_mode==='live'?'已配置（尚未验证）':'未填写 API Key，当前是模拟模式';
    $('llmCheckResult').dataset.mode = currentModel;
  }
  $('newSession').disabled=agentStreaming;
  $('agentIntent').disabled=agentStreaming||session?.agent_mode!=='live';
  $('submitBtn').disabled = agentStreaming||!session||session.status==='submitted';
  const locked=!session||session.status!=='active'||timeIsUp();
  const sendBtn=$('sendPrompt');
  if(agentStreaming){
    sendBtn.textContent=agentStopping?'停止中…':'停止';
    sendBtn.classList.add('stop-mode');
    sendBtn.disabled=!activeAgentRunId||agentStopping;
  }else{
    sendBtn.textContent='发送';
    sendBtn.classList.remove('stop-mode');
    sendBtn.disabled=locked||session.ai_used>=session.ai_limit;
  }
  $('agentPrompt').disabled = locked||agentStreaming||session.ai_used>=session.ai_limit;
  $('analysisNotes').readOnly = locked;
  $('runTestsBtn').disabled = locked;
  renderTraining();
  $('terminalInput').disabled = locked || terminalBusy;
  $('terminalRunBtn').disabled = locked || terminalBusy;
  if(currentFile){
    const editable=isEditableFile(currentFile);
    $('codeEditor').readOnly=agentStreaming||!editable;
    $('readOnlyFlag').textContent=agentStreaming?'AI 执行中':editable?'可编辑':'只读';
    $('editorFoot').textContent=editable?'UTF-8 · 自动保存':currentFile.endsWith('.md')?'Markdown · 只读':'UTF-8 · 只读';
  }
  $('newFolderBtn').disabled=locked||session?.task?.level==='专家级';
  $('newFileBtn').disabled=locked||session?.task?.level==='专家级';
  document.querySelectorAll('.prompt-suggestions button').forEach(b=>b.disabled=locked||agentStreaming||session.ai_used>=session.ai_limit);
  clock();
}
function countLines(){const editor=$('codeEditor'); const n=editor.value.split('\n').length;$('lineGutter').textContent=Array.from({length:n},(_,i)=>i+1).join('\n');}
function setSaveState(message){ $('saveState').textContent=message; }
function fileAppearance(path){
  if(path.endsWith('.md'))return {label:'M',kind:'markdown'};
  if(path.endsWith('.csv'))return {label:'CSV',kind:'data'};
  if(/\.(js|json|ts)$/.test(path))return {label:'JS',kind:'javascript'};
  if(/\.(cpp|cc|hpp)$/.test(path))return {label:'C++',kind:'cpp'};
  if(/\.(c|h)$/.test(path))return {label:'C',kind:'c'};
  return {label:'Py',kind:'python'};
}
function syncPaneButtons(){
  const shell=$('ideShell');
  const explorerOpen=!shell.classList.contains('explorer-collapsed');
  const agentOpen=window.matchMedia('(max-width: 1100px)').matches
    ? shell.classList.contains('agent-open') : !shell.classList.contains('agent-collapsed');
  $('toggleExplorer').classList.toggle('active',explorerOpen);
  $('toggleExplorer').setAttribute('aria-expanded',String(explorerOpen));
  $('toggleAgent').classList.toggle('active',agentOpen);
  $('toggleAgent').setAttribute('aria-expanded',String(agentOpen));
}
const foldedFolders=new Set();
function resetWorkbench(){
  $('repoSearch').value='';
  $('repoSearch').classList.toggle('hidden',!session.task.repository);
  foldedFolders.clear();
  if(session.task.repository){
    for(const name of Object.keys(session.files)){
      const parts=name.split('/');
      for(let i=2;i<parts.length;i++){
        const dir=parts.slice(0,i).join('/');
        if(!currentFile.startsWith(dir+'/'))foldedFolders.add(dir);
      }
    }
  }
  $('ideShell').classList.remove('explorer-collapsed','agent-open','agent-collapsed');
  selectedFolder=sourceRoot();
  terminalCwd='';terminalHistory=[];terminalHistoryIndex=0;terminalBusy=false;
  $('terminalPrompt').textContent='/workspace $';
  $('terminalOutput').textContent='可输入 ls、python app/factors.py 或 python -m unittest discover -s tests -v。每条命令在独立容器中运行，文件改动请在左侧编辑器保存。';
  $('terminalPanel').classList.add('hidden');
  syncPaneButtons();
}
function renderTask(){
  if(!session||!session.task)return;
  $('taskTitle').textContent=(session.is_mock?'【模拟考试】':'')+session.task.title;
  $('mockGuide').classList.toggle('hidden',!session.is_mock);
  $('submitBtn').textContent=session.is_mock?'提交模拟考试':'提交考试';
  $('taskDesc').textContent=session.task.description;
  $('taskRequirements').innerHTML='<span>考核重点</span>'+(session.task.checklist||[]).map(c=>`<span class="chip">${escapeHTML(c)}</span>`).join('');
  $('taskBriefTitle').textContent=session.task.title;
  $('taskDialogTitle').textContent=session.task.title;
  const support=TraceLabUtils.gpuSupport(session.task);
  $('taskRole').textContent=[session.task.role,session.task.level,support].filter(Boolean).join(' · ');
  const guide=$('trainingGuide');
  const readme=session.files?.['README.md'] || session.task.starter?.['README.md'];
  const expert=session.task.level==='专家级';
  guide.hidden=!((session.task.training || expert) && readme);
  guide.querySelector('summary').textContent=expert?'工程范围、依赖与验收要求':'数据来源、获取方式与参考方法';
  guide.open=false;
  $('trainingReadme').textContent=guide.hidden?'':readme+(expert?'\n'+(session.files['docs/scope.md']||''):'');
}
function renderFileTree(){
  if(!session)return;
  const query=$('repoSearch').value.trim().toLowerCase();
  const files=query?Object.fromEntries(Object.entries(session.files).filter(([path,text])=>
    path.toLowerCase().includes(query)||text.toLowerCase().includes(query))):session.files;
  const tree=$('fileTree');
  $('workspaceFileCount').textContent=String(Object.keys(files).length);
  $('workspaceHint').textContent=session.task.level==='专家级'?'仅开放指定源码与报告，详见 docs/scope.md':`只能在 ${sourceRoot()}/ 下新建文件或文件夹`;
  const root={folders:new Map(),files:[]};
  const folderPaths=new Set(query?[]:(session.directories||[]));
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
  const fileEntry=path=>{const name=path.split('/').at(-1);const icon=fileAppearance(path);const active=path===currentFile?' active':'';const depth=path.split('/').length-1;const diffInfo=aiFileDiffs.get(path);const badge=diffInfo?`<span class="file-diff-dot">+${diffInfo.added}/-${diffInfo.removed}</span>`:'';return `<button class="file-entry${active}" style="padding-left:${22+depth*12}px" data-file="${escapeHTML(path)}"><span class="file-icon ${icon.kind}">${icon.label}</span>${escapeHTML(name)}${badge}</button>`;};
  const folderEntry=node=>`<div class="tree-node"><button class="tree-folder${node.path===selectedFolder?' selected':''}" style="padding-left:${12+(node.path.split('/').length-1)*12}px" data-folder="${escapeHTML(node.path)}"><span class="folder-caret">▾</span><span>${escapeHTML(node.path.split('/').at(-1))}</span></button><div class="tree-children">${[...node.folders.values()].map(folderEntry).join('')}${node.files.map(fileEntry).join('')}</div></div>`;
  tree.innerHTML=`${root.files.map(fileEntry).join('')}${[...root.folders.values()].map(folderEntry).join('')}`;
  tree.querySelectorAll('.file-entry').forEach(el=>{
    el.title=el.dataset.file;
    el.addEventListener('click',()=>{
      if(query){
        $('repoSearch').value='';
        for(const dir of foldedFolders)if(el.dataset.file.startsWith(dir+'/'))foldedFolders.delete(dir);
        renderFileTree();
      }
      changeFile(el.dataset.file);
      tree.querySelector('.active')?.scrollIntoView({block:'nearest'});
    });
  });
  if(!query)tree.querySelectorAll('.tree-folder').forEach(button=>{
    if(foldedFolders.has(button.dataset.folder)){
      button.nextElementSibling.classList.add('collapsed');
      button.querySelector('.folder-caret').textContent='▸';
    }
  });
  tree.querySelectorAll('.tree-folder').forEach(button=>button.addEventListener('click',()=>{
    selectedFolder=button.dataset.folder;
    tree.querySelectorAll('.tree-folder').forEach(folder=>folder.classList.toggle('selected',folder===button));
    const children=button.nextElementSibling;const collapsed=children.classList.toggle('collapsed');
    if(collapsed)foldedFolders.add(selectedFolder);else foldedFolders.delete(selectedFolder);
    button.querySelector('.folder-caret').textContent=collapsed?'▸':'▾';
  }));
  $('newFolderBtn').disabled=session.status!=='active'||session.task.level==='专家级';
  $('newFileBtn').disabled=session.status!=='active'||session.task.level==='专家级';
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
  const resource = session.task.assets?.[currentFile];
  $('assetLink').classList.toggle('hidden',!resource);
  if(resource)$('assetLink').href=API+'/sessions/'+session.id+'/asset?path='+encodeURIComponent(currentFile);
  const editable = isEditableFile(currentFile);
  $('codeEditor').value=session.files[currentFile] || '';
  $('codeEditor').readOnly=agentStreaming||!editable;
  $('fileTabTitle').textContent=currentFile.split('/').at(-1);
  const md=currentFile.endsWith('.md');const icon=fileAppearance(currentFile);
  $('fileTabIcon').textContent=icon.label;
  $('fileTabIcon').className='file-icon '+icon.kind;
  $('fileBreadcrumb').textContent=currentFile;
  $('workspaceStatus').textContent=currentFile;
  $('readOnlyFlag').textContent=agentStreaming?'AI 执行中':editable?'可编辑':'只读';
  $('editorFoot').textContent=editable?'UTF-8 · 自动保存':md?'Markdown · 只读':'UTF-8 · 只读';
  document.querySelectorAll('.file-entry').forEach(el=>el.classList.toggle('active',el.dataset.file===currentFile));
  lastSavedCode=session.files[currentFile];
  countLines();
  renderAiDiffView();
}
function updateMiniTest(){
  const r=session?.last_result;
  if (!r){$('testMiniState').textContent='尚未执行测试';return;}
  const text=r.status==='timeout'?'测试超时':r.status==='runner_error'?'评测环境异常':r.passed===null?'仅结构校验':`${r.passed}/${r.total} 测试通过`;
  $('testMiniState').textContent=text;
}
function drawChat(){
  const e=session?.events||[];
  const messages=e.filter(x=>x.type==='agent_prompt'||x.type==='agent_reply');
  if (!messages.length) {$('agentChat').innerHTML='<div class="chat-start"><strong>AI 助手</strong><p>可直接读取项目文件、修改源码并运行测试。输入指令后将自动执行 Agent Loop 直到完成。</p></div>';return;}
  $('agentChat').innerHTML=messages.map(ev=>{
    const isUser=ev.type==='agent_prompt';
    const label=isUser?'YOU':ev.detail.mode==='demo'?'✦ DEMO AGENT':`✦ Agent · ${escapeHTML(ev.detail.model || 'AI 助手')}`;
    const traceHtml=isUser?'':renderSavedStepsHtml(ev.detail);
    return `<div class="bubble ${isUser?'user':'bot'}"><div class="bubble-label">${label}</div>${traceHtml}<div class="bubble-body">${escapeHTML(isUser?ev.detail.prompt:ev.detail.answer)}</div></div>`;
  }).join('');
  $('agentChat').querySelectorAll('[data-open-file]').forEach(btn=>{
    btn.addEventListener('click',()=>{if(session?.files&&Object.prototype.hasOwnProperty.call(session.files,btn.dataset.openFile))changeFile(btn.dataset.openFile);});
  });
  $('agentChat').scrollTop=$('agentChat').scrollHeight;
}
async function refresh(){
  if(!session)return;
  const result=await api('/sessions/'+session.id);
  if(result.status==='submitted'){finishExam();return;}
  session=result;updateHeader();updateMiniTest();
}
let scheduleChoice=null;
function chooseExam(row){
  scheduleChoice=row;
  $('historyOverlay').classList.add('hidden');
  $('scheduleChoice').classList.toggle('hidden',!row);
  $('scheduleChoice').querySelector('span').textContent=row?examLabel(row):'';
  $('startSession').textContent=row?.status==='active'?'继续考试':'开始考试';
  $('examCode').value='';
  $('examCode').focus();
}
async function enterExam(mock=false){
  if($('startSession').disabled)return;
  const examCode=$('examCode').value.trim().toUpperCase();
  if(!mock&&!examCode){notify('请填写考官提供的考试码');$('examCode').focus();return;}
  $('agentIntent').value='auto';
  $('startMock').disabled=$('startSession').disabled=true;
  try{
    session=mock?await api('/mock-exams',{method:'POST'}):await api('/exams/join',{method:'POST',body:JSON.stringify({exam_code:examCode,schedule_id:scheduleChoice?.id})});
    if(session.status==='submitted'){location.replace('/');return;}
    $('examCode').value='';
    trainingState=null;
    localStorage.setItem('tracelabSession',session.id);
    currentFile=session.task.editable[0];lastSavedNotes=session.notes;
    aiFileDiffs.clear();
    resetWorkbench();
    displayOverlay(false);renderTask();renderFileTree();renderFile();
    $('analysisNotes').value=session.notes;$('noteCount').textContent=`${session.notes.length} 字`;
    updateMiniTest();drawChat();updateHeader();refreshTraining();
    if(session.is_mock)$('taskOverlay').classList.remove('hidden');
    else notify(scheduleChoice?.status==='active'?'已继续原考试':'考试已开始');
  }catch(e){notify(e.message);}finally{$('startMock').disabled=$('startSession').disabled=false;}
}

function hideNewItem(){
  $('newItemRow').classList.add('hidden');
  $('newItemPath').value='';
}
function showNewItem(kind){
  if(!session||session.status!=='active')return;
  const root=sourceRoot();
  const parent=selectedFolder===root||selectedFolder?.startsWith(`${root}/`) ? selectedFolder : root;
  const extension=({node:'.js',cpp:'.cpp',c:'.c'})[session.task.runtime]||'.py';
  const name=kind==='file'?`new_file${extension}`:'new_folder';
  $('newItemRow').dataset.kind=kind;
  $('newItemIcon').textContent=kind==='file'?'＋':'▱';
  $('newItemPath').value=`${parent}/${name}`;
  $('newItemRow').classList.remove('hidden');
  $('newItemPath').focus();
  $('newItemPath').setSelectionRange(parent.length+1,$('newItemPath').value.length);
}
async function commitNewItem(){
  const path=$('newItemPath').value.trim();
  if(!path)return;
  if($('newItemRow').dataset.kind==='file')await createWorkspaceFile(path);
  else await createWorkspaceFolder(path);
}
async function createWorkspaceFile(path){
  if(!session||session.status!=='active')return;
  if(Object.prototype.hasOwnProperty.call(session.files,path)){notify('文件已存在');return;}
  try{
    await flushAll();
    const result=await api(`/sessions/${session.id}/file`,{method:'PUT',body:JSON.stringify({path,content:'',revision:session.revision})});
    session.files[path]='';session.directories=result.directories;session.revision=result.revision;
    saveLocalDraft();
    hideNewItem();
    currentFile=path;lastSavedCode='';renderFileTree();renderFile();updateHeader();$('codeEditor').focus();
    if(window.matchMedia('(max-width: 700px)').matches){$('ideShell').classList.add('explorer-collapsed');syncPaneButtons();}
  }catch(e){notify('新建文件失败：'+e.message);}
}

async function createWorkspaceFolder(path){
  if(!session||session.status!=='active')return;
  try{
    await flushAll();
    const result=await api(`/sessions/${session.id}/folders`,{method:'POST',body:JSON.stringify({path})});
    session.directories=result.directories;session.revision=result.revision;selectedFolder=path;
    saveLocalDraft();hideNewItem();renderFileTree();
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
  if(window.matchMedia('(max-width: 700px)').matches){$('ideShell').classList.add('explorer-collapsed');syncPaneButtons();}
}
function showConsole(r){
  $('terminalPanel').classList.add('hidden');
  $('testConsole').classList.remove('hidden');
  $('trainingPanel').classList.add('compact');
  $('testSummary').textContent=r.summary;
  $('testOutput').textContent=r.output|| (r.status==='structural'?'当前未执行容器测试，请确认 Docker 已启动并已拉取题目所需镜像。':r.status==='syntax_error'?'请先修复语法错误。':'（未产生详细输出）');
  updateMiniTest();
}
function appendTerminal(text){
  const output=$('terminalOutput');
  output.textContent+=text;
  output.scrollTop=output.scrollHeight;
}
async function runTerminal(event){
  event.preventDefault();
  if(!session||session.status!=='active'||terminalBusy)return;
  const input=$('terminalInput');
  const command=input.value.trim();
  if(!command)return;
  input.value='';
  terminalHistory.push(command);
  terminalHistoryIndex=terminalHistory.length;
  appendTerminal(`\n${$('terminalPrompt').textContent} ${command}\n`);
  terminalBusy=true;
  updateHeader();
  try{
    await flushAll();
    const result=await api(`/sessions/${session.id}/terminal`,{
      method:'POST',body:JSON.stringify({command,cwd:terminalCwd}),
    });
    terminalCwd=result.cwd;
    $('terminalPrompt').textContent=`/workspace${terminalCwd?'/'+terminalCwd:''} $`;
    if(result.output)appendTerminal(result.output.replace(/\n?$/,'\n'));
    if(result.exit_code!==0)appendTerminal(`[退出码 ${result.exit_code}]\n`);
  }catch(error){appendTerminal(`命令执行失败：${error.message}\n`);}
  finally{terminalBusy=false;updateHeader();input.focus();}
}
const delay = ms => new Promise(resolve=>setTimeout(resolve,ms));
async function monitorTestQueue(button,token){
  while(token===testQueueMonitorToken&&session){
    try{
      const state=await api(`/sessions/${session.id}/test-queue`);
      if(token!==testQueueMonitorToken)return;
      const display=window.TraceLabQueue.queueDisplay(state);
      button.textContent=display.buttonText;
      if(display.miniText)$('testMiniState').textContent=display.miniText;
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
  const nodes=trainingState?.ssh_nodes||[];
  for(const node of nodes)select.add(new Option(`${node.backend.toUpperCase()} · SSH · ${node.alias}`,node.id));
  if(selected.startsWith('ssh-')&&!nodes.some(n=>n.id===selected)){
    select.add(new Option('SSH · 已离线',selected));
  }
  if(selected)select.value=selected;
  const job=trainingState?.jobs?.[0];
  const active=job&&['queued','running'].includes(job.state);
  const labels={queued:'排队中',running:'运行中',completed:'已完成',failed:'失败',cancelled:'已取消',timeout:'超时'};
  $('trainState').textContent=job?`${labels[job.state]||job.state} · ${job.backend.toUpperCase()}${job.ssh_alias?' · SSH '+job.ssh_alias:''} · 代码版本 ${job.revision}`:`尚未运行 · 最多 ${config.max_runs} 次`;
  $('trainStartBtn').disabled=!session||session.status!=='active'||timeIsUp()||active||!(available.includes(select.value)||nodes.some(n=>n.id===select.value));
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
  try{
    const choice=$('trainBackend').value;
    const node=trainingState?.ssh_nodes?.find(n=>n.id===choice);
    const payload=node?{backend:node.backend,ssh_node:node.id}:{backend:choice};
    await flushAll();
    await api(`/sessions/${session.id}/training`,{method:'POST',body:JSON.stringify(payload)});
    await refreshTraining();notify('训练任务已提交');
  }catch(e){notify('训练启动失败：'+e.message);renderTraining();}
}
async function cancelTraining(){
  const job=trainingState?.jobs?.[0];if(!job)return;
  try{await api(`/sessions/${session.id}/training/${job.id}/cancel`,{method:'POST'});
    await refreshTraining();notify('已请求取消训练');}
  catch(e){notify('取消失败：'+e.message);}
}
function agentBubbleLabel(mode, model){
  return mode==='demo'?'✦ DEMO AGENT':`✦ Agent · ${model || 'AI 助手'}`;
}
function appendStreamingBubbles(prompt){
  const chat=$('agentChat');
  const starter=chat.querySelector('.chat-start');
  if(starter)starter.remove();
  const userBubble=document.createElement('div');
  userBubble.className='bubble user';
  const userLabel=document.createElement('div');
  userLabel.className='bubble-label';
  userLabel.textContent='YOU';
  const userBody=document.createElement('div');
  userBody.className='bubble-body';
  userBody.textContent=prompt;
  userBubble.append(userLabel,userBody);

  const botBubble=document.createElement('div');
  botBubble.className='bubble bot streaming';
  const botLabel=document.createElement('div');
  botLabel.className='bubble-label';
  botLabel.textContent=agentBubbleLabel(session?.agent_mode||'demo',session?.agent_model);
  const statusEl=document.createElement('div');
  statusEl.className='agent-loop-status hidden';
  const stepsEl=document.createElement('div');
  stepsEl.className='agent-loop-steps hidden';
  const botBody=document.createElement('div');
  botBody.className='bubble-body';
  botBubble.append(botLabel,statusEl,stepsEl,botBody);

  chat.append(userBubble,botBubble);
  chat.scrollTop=chat.scrollHeight;
  return {bubbleEl:botBubble,labelEl:botLabel,statusEl,stepsEl,bodyEl:botBody};
}
function parseSseBlock(block){
  let eventName='message';
  const dataLines=[];
  for(const rawLine of block.split(/\r?\n/)){
    if(!rawLine||rawLine.startsWith(':'))continue;
    if(rawLine.startsWith('event:'))eventName=rawLine.slice(6).trim();
    else if(rawLine.startsWith('data:'))dataLines.push(rawLine.slice(5).trimStart());
  }
  if(!dataLines.length)return null;
  return {event:eventName,data:JSON.parse(dataLines.join('\n'))};
}
async function consumeAgentStream(path, payload, handlers){
  const resp=await fetch(API+path,{
    method:'POST',
    headers:{'Content-Type':'application/json','X-CSRF-Token':csrfToken(),'Accept':'text/event-stream'},
    body:JSON.stringify(payload),
  });
  if(!resp.ok){
    let body={};
    try{body=await resp.json();}catch(e){body={};}
    if(resp.status===401){location.href='/login';throw new Error('请先登录');}
    if(resp.status===403){location.href='/examiner';throw new Error(typeof body.detail==='string'?body.detail:'无权访问');}
    throw new Error(typeof body.detail==='string'?body.detail:`请求失败：${resp.status}`);
  }
  let finished=false;
  const dispatch=(block)=>{
    const parsed=parseSseBlock(block);
    if(!parsed)return;
    if(parsed.event==='start')handlers.onStart?.(parsed.data);
    else if(parsed.event==='agent_event')handlers.onAgentEvent?.(parsed.data);
    else if(parsed.event==='file_updated')handlers.onFileUpdated?.(parsed.data);
    else if(parsed.event==='code_delta')handlers.onCodeDelta?.(parsed.data);
    else if(parsed.event==='delta')handlers.onDelta?.(parsed.data);
    else if(parsed.event==='done'){finished=true;handlers.onDone?.(parsed.data);}
    else if(parsed.event==='error')throw new Error(parsed.data?.detail||'Agent 流式输出失败');
  };
  if(!resp.body){
    const text=await resp.text();
    for(const block of text.split(/\r?\n\r?\n/))dispatch(block);
    if(!finished)throw new Error('连接已中断，未收到完整回复');
    return;
  }
  const reader=resp.body.getReader();
  const decoder=new TextDecoder('utf-8');
  let buffer='';
  while(true){
    const {value,done}=await reader.read();
    buffer+=decoder.decode(value||new Uint8Array(),{stream:!done});
    const parts=buffer.split(/\r?\n\r?\n/);
    buffer=parts.pop()||'';
    for(const part of parts)dispatch(part);
    if(done)break;
  }
  if(buffer.trim())dispatch(buffer);
  if(!finished)throw new Error('连接已中断，未收到完整回复');
}
async function stopAgentLoop(){
  if(!activeAgentRunId||agentStopping)return;
  agentStopping=true;
  updateHeader();
  try{
    await api(`/harness/runs/${activeAgentRunId}/abort`,{method:'POST'});
  }catch(e){
    notify('停止失败：'+e.message);
  }
}
async function sendPrompt(){
  if(agentStreaming){await stopAgentLoop();return;}
  if(!session||session.status!=='active')return;
  const field=$('agentPrompt');const prompt=field.value.trim();if(!prompt)return;
  const intent=$('agentIntent').value;
  if(intent==='edit'&&session.agent_mode!=='live'){notify('直接改码需要配置模型 API Key');return;}
  field.value='';agentStreaming=true;activeAgentRunId=null;agentStopping=false;updateHeader();
  const streamUI=appendStreamingBubbles(prompt);
  const preview=document.createElement('pre');
  preview.className='agent-code-preview hidden';
  streamUI.bodyEl.before(preview);
  const turnBaseline={...(session.files||{})};
  try{
    await flushAll();
    Object.assign(turnBaseline, session.files||{});
    const stepLimit = session.task.repository ? 100 : 12;
    await consumeAgentStream(`/sessions/${session.id}/agent/loop`,{prompt,intent,max_steps:stepLimit},{
      onStart:(data)=>{
        streamUI.labelEl.textContent=data.mode==='demo'?'✦ DEMO AGENT':`✦ Agent · ${data.model||'AI 助手'}`;
        activeAgentRunId=data.run_id||null;
        if(data.mode==='live'){
          streamUI.statusEl.classList.remove('hidden');
          streamUI.statusEl.textContent='Agent Loop 启动中…';
        }
        updateHeader();
      },
      onCodeDelta:({content})=>{
        preview.classList.remove('hidden');
        preview.append(document.createTextNode(content));
        preview.scrollTop=preview.scrollHeight;
        $('agentChat').scrollTop=$('agentChat').scrollHeight;
      },
      onAgentEvent:(ev)=>{
        if(ev.type==='model_request'){
          preview.textContent='';
          preview.classList.add('hidden');
          streamUI.bodyEl.textContent='';
        }
        streamUI.statusEl.classList.remove('hidden');
        const stepPart=ev.step?`步骤 ${ev.step}/${ev.max_steps||stepLimit}`:'执行中';
        const tokPart=ev.token_usage?.total_tokens?` · ${ev.token_usage.total_tokens} tokens`:'';
        if(ev.type==='model_request') streamUI.statusEl.textContent=`思考中 · ${stepPart}${tokPart}`;
        else if(ev.type==='tool_started') streamUI.statusEl.textContent=`执行 ${ev.detail?.tool||''} · ${stepPart}${tokPart}`;
        else if(ev.type==='tool_finished') streamUI.statusEl.textContent=`完成 ${ev.detail?.tool||''} · ${stepPart}${tokPart}`;
        const formatted=formatAgentStepLine(ev);
        if(formatted){
          streamUI.stepsEl.classList.remove('hidden');
          const row=document.createElement('div');
          row.className=`agent-step-item ${formatted.kind}`;
          row.textContent=(formatted.kind==='action'?'▸ ':formatted.kind==='write'?'✎ ':formatted.kind==='err'?'! ':'✓ ')+formatted.text;
          streamUI.stepsEl.appendChild(row);
          $('agentChat').scrollTop=$('agentChat').scrollHeight;
        }
      },
      onFileUpdated:(upd)=>{
        if(!session||!upd?.path)return;
        const oldContent=Object.prototype.hasOwnProperty.call(turnBaseline,upd.path)?turnBaseline[upd.path]:(session.files[upd.path]??'');
        const diffOps=computeLineDiff(oldContent, upd.content);
        const added=diffOps.filter(x=>x.type==='add').length;
        const removed=diffOps.filter(x=>x.type==='del').length;
        aiFileDiffs.set(upd.path,{oldContent,newContent:upd.content,added,removed,showDiff:true});
        session.files[upd.path]=upd.content;
        session.revision=upd.revision;
        if(Array.isArray(upd.directories)) session.directories=upd.directories;
        renderFileTree();
        if(upd.path===currentFile){
          $('codeEditor').value=upd.content;
          lastSavedCode=upd.content;
          countLines();
          setSaveState('● AI 已修改');
          renderAiDiffView();
        }else{
          notify(`AI 已${upd.created?'新建':'修改'} ${upd.path} (+${added}/-${removed})`);
        }
        saveLocalDraft();
      },
      onDelta:(data)=>{
        if(data.content){
          streamUI.bodyEl.textContent+=data.content;
          $('agentChat').scrollTop=$('agentChat').scrollHeight;
        }
      },
      onDone:(data)=>{
        streamUI.bubbleEl.classList.remove('streaming');
        if(data.answer){
          streamUI.bodyEl.textContent=data.answer;
        }
        if(data.mode==='live'){
          const changedCount=(data.changed_files||[]).length;
          const tokPart=data.usage?.total_tokens?` · ${data.usage.total_tokens} tokens`:'';
          const stateLabel=data.status==='completed'?'已完成':data.status==='aborted'?'已停止':data.status==='timeout'?'已达步数上限':'执行结束';
          streamUI.statusEl.textContent=`${stateLabel}${changedCount?` · 修改 ${changedCount} 个文件`:''}${tokPart}`;
        }
      },
    });
    await refresh();renderFileTree();renderFile();drawChat();
  }
  catch(e){notify('Agent 请求失败：'+e.message);await refresh();renderFileTree();renderFile();drawChat();}
  finally{agentStreaming=false;activeAgentRunId=null;agentStopping=false;updateHeader();}
}
function confirmDialog(title,msg,action){
  submitConfirmAction=action;$('confirmTitle').textContent=title;$('confirmMessage').textContent=msg;$('confirmOverlay').classList.remove('hidden');
}
async function submit(){
  if(!session||session.status!=='active')return;
  $('submitBtn').disabled=true;
  try{await flushAll();await api(`/sessions/${session.id}/submit`,{method:'POST'});finishExam();}
  catch(e){notify('提交失败：'+e.message);updateHeader();}
}
function setup(){
  $('repoSearch').addEventListener('input',renderFileTree);
  document.querySelectorAll('.file-entry').forEach(x=>x.addEventListener('click',()=>changeFile(x.dataset.file)));
  $('codeEditor').addEventListener('input',()=>{countLines();scheduleCodeSave();});
  $('toggleDiffViewBtn').addEventListener('click',()=>{
    const entry=aiFileDiffs.get(currentFile);
    if(!entry)return;
    entry.showDiff=!entry.showDiff;
    renderAiDiffView();
    if(!entry.showDiff)$('codeEditor').focus();
  });
  $('acceptAiDiffBtn').addEventListener('click',()=>{
    if(!currentFile)return;
    aiFileDiffs.delete(currentFile);
    renderFileTree();
    renderAiDiffView();
    $('codeEditor').focus();
  });
  $('undoAiDiffBtn').addEventListener('click',async()=>{
    const entry=aiFileDiffs.get(currentFile);
    if(!entry||!session||session.status!=='active')return;
    $('codeEditor').value=entry.oldContent;
    session.files[currentFile]=entry.oldContent;
    aiFileDiffs.delete(currentFile);
    renderFileTree();
    renderAiDiffView();
    countLines();
    await saveCode();
    notify(`已撤销 AI 对 ${currentFile} 的修改`);
  });
  $('codeEditor').addEventListener('scroll',()=>{$('lineGutter').scrollTop=$('codeEditor').scrollTop;});
  $('codeEditor').addEventListener('keydown',(e)=>{if(e.key==='Tab'&&!e.shiftKey&&!$('codeEditor').readOnly){e.preventDefault();const t=e.target;const s=t.selectionStart;const end=t.selectionEnd;t.setRangeText('    ',s,end,'end');t.dispatchEvent(new Event('input'));}});
  $('analysisNotes').addEventListener('input',scheduleNoteSave);
  $('runTestsBtn').addEventListener('click',runTests);
  $('trainBackend').addEventListener('change',renderTraining);
  $('trainStartBtn').addEventListener('click',startTraining);
  $('trainCancelBtn').addEventListener('click',cancelTraining);
  $('closeConsole').addEventListener('click',()=>{$('testConsole').classList.add('hidden');$('trainingPanel').classList.remove('compact');});
  $('viewDiffBtn').addEventListener('click',async()=>{await flushAll();await refresh();$('terminalPanel').classList.add('hidden');$('testConsole').classList.remove('hidden');$('testSummary').textContent='当前代码 Diff';$('testOutput').textContent=session.diff||'尚未修改代码';});
  $('viewVersionsBtn').addEventListener('click',async()=>{await flushAll();await showVersions();});
  $('closeVersions').addEventListener('click',()=>$('versionsOverlay').classList.add('hidden'));
  $('restoreVersionBtn').addEventListener('click',restoreVersion);
  $('toggleTerminalBtn').addEventListener('click',()=>{
    const opening=$('terminalPanel').classList.contains('hidden');
    $('terminalPanel').classList.toggle('hidden',!opening);
    if(opening){$('testConsole').classList.add('hidden');$('terminalInput').focus();}
  });
  $('closeTerminal').addEventListener('click',()=>$('terminalPanel').classList.add('hidden'));
  $('clearTerminal').addEventListener('click',()=>$('terminalOutput').textContent='');
  $('terminalForm').addEventListener('submit',runTerminal);
  $('terminalInput').addEventListener('keydown',event=>{
    if(event.key==='ArrowUp'&&terminalHistoryIndex>0){
      event.preventDefault();terminalHistoryIndex--;
      event.target.value=terminalHistory[terminalHistoryIndex];
    }else if(event.key==='ArrowDown'&&terminalHistoryIndex<terminalHistory.length){
      event.preventDefault();terminalHistoryIndex++;
      event.target.value=terminalHistory[terminalHistoryIndex]||'';
    }else if(event.key.toLowerCase()==='l'&&event.ctrlKey){
      event.preventDefault();$('terminalOutput').textContent='';
    }
  });
  $('agentPrompt').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendPrompt();}});
  $('sendPrompt').addEventListener('click',sendPrompt);
  $('checkLLM').addEventListener('click',async()=>{
    const button=$('checkLLM');button.disabled=true;
    $('llmCheckResult').textContent='正在验证实际 API 调用...';
    try{
      const result=await api('/llm/check',{method:'POST'});
      const tokens=result.usage?.total_tokens;
      $('llmCheckResult').textContent=`连接成功 · ${result.model}${Number.isInteger(tokens)?` · ${tokens} tokens`:''}`;
      notify('模型已连通，可以开始提问');
    }catch(e){$('llmCheckResult').textContent='连接失败：'+e.message;notify('连接失败，请检查配置');}
    finally{button.disabled=session?.agent_mode!=='live';}
  });
  document.querySelectorAll('.prompt-suggestions button').forEach(x=>x.addEventListener('click',()=>{$('agentIntent').value=x.dataset.intent||'auto';$('agentPrompt').value=x.dataset.prompt;$('agentPrompt').focus();}));
  $('startSession').addEventListener('click',()=>enterExam());
  $('startMock').addEventListener('click',()=>enterExam(true));
  $('newFolderBtn').addEventListener('click',()=>showNewItem('folder'));
  $('newFileBtn').addEventListener('click',()=>showNewItem('file'));
  $('cancelNewItem').addEventListener('click',hideNewItem);
  $('newItemPath').addEventListener('keydown',event=>{
    if(event.key==='Enter'){event.preventDefault();commitNewItem();}
    if(event.key==='Escape'){event.preventDefault();hideNewItem();}
  });
  $('toggleExplorer').addEventListener('click',()=>{
    $('ideShell').classList.toggle('explorer-collapsed');
    syncPaneButtons();
  });
  $('toggleAgent').addEventListener('click',()=>{
    const narrow=window.matchMedia('(max-width: 1100px)').matches;
    $('ideShell').classList.toggle(narrow?'agent-open':'agent-collapsed');
    $('ideShell').classList.remove(narrow?'agent-collapsed':'agent-open');
    syncPaneButtons();
  });
  window.addEventListener('resize',syncPaneButtons);
  $('leaveEnded').addEventListener('click',()=>location.replace('/'));
  $('cancelChoice').addEventListener('click',()=>chooseExam(null));
  $('historyFilters').addEventListener('click',e=>{
    if(e.target.dataset.filter)renderHistory(e.target.dataset.filter);
  });
  const showTask=()=>$('taskOverlay').classList.remove('hidden');$('showTask').addEventListener('click',showTask);$('openTaskDetail').addEventListener('click',showTask);$('closeTask').addEventListener('click',()=>$('taskOverlay').classList.add('hidden'));
  $('examCode').addEventListener('input',e=>{e.target.value=e.target.value.toUpperCase().replace(/[^A-Z0-9]/g,'');});
  $('examCode').addEventListener('keydown',e=>{if(e.key==='Enter')enterExam();});
  $('logoutBtn').addEventListener('click',async()=>{await api('/auth/logout',{method:'POST'});localStorage.removeItem('tracelabSession');location.href='/login';});
  $('showHistory').addEventListener('click',showHistory);
  $('closeHistory').addEventListener('click',()=>$('historyOverlay').classList.add('hidden'));
  $('submitBtn').addEventListener('click',()=>session?.is_mock
    ?confirmDialog('提交模拟考试？','本次练习将结束，不计入正式成绩。',submit)
    :confirmDialog('确认提交考试？','提交后不能再修改代码或分析笔记。规则评分会保留待人工复核的项目。',submit));
  $('newSession').addEventListener('click',()=>session?.is_mock
    ?confirmDialog('结束这次模拟考试？','将提交本次练习，返回入口后可重新抽题。',submit)
    :confirmDialog('退出当前考试？','计时不会暂停。请在入场时间内从“我的考试”输入考试码继续。',async()=>{
      try{
        await flushAll();
        await api(`/my/exams/${session.id}/leave`,{method:'POST'});
        clearLocalDraft();
        localStorage.removeItem('tracelabSession');
        location.replace('/');
      }catch(error){notify(error.message);}
    }));
  $('cancelConfirm').addEventListener('click',()=>$('confirmOverlay').classList.add('hidden'));
  $('acceptConfirm').addEventListener('click',()=>{$('confirmOverlay').classList.add('hidden');const fn=submitConfirmAction;submitConfirmAction=null;if(fn)fn();});
  setInterval(clock,1000);
  setInterval(refreshTraining,3000);
  setInterval(refreshModel,15000);
  window.addEventListener('focus',refreshModel);
}
async function boot(){
  setup();authUser=await api('/auth/me');
  await window.TraceI18n?.setLocale(authUser.locale,false);
  $('currentUserName').textContent=authUser.display_name;$('currentUsername').textContent='@'+authUser.username;
  $('accountName').textContent=authUser.display_name;$('accountUsername').textContent='@'+authUser.username;$('accountAvatar').textContent=authUser.display_name.slice(0,1);
  const finished=sessionStorage.getItem('finishedExam');
  sessionStorage.removeItem('finishedExam');
  const sid=finished||localStorage.getItem('tracelabSession');
  if(sid){try{session=await api('/sessions/'+encodeURIComponent(sid));}catch(e){localStorage.removeItem('tracelabSession');}}
  if(!session){displayOverlay(true);return;}
  if(session.status==='submitted'){
    localStorage.removeItem('tracelabSession');
    localStorage.removeItem(window.TraceLabUtils.draftKey(sid));
    showEnded(session);session=null;return;
  }
  displayOverlay(false);serverSyncAt=Date.now();let restored=false;
  try{const draft=JSON.parse(localStorage.getItem(draftKey())||'null');if(draft&&draft.revision===session.revision&&draft.at>serverSyncAt-86400000){session.files={...session.files,...draft.files};session.notes=draft.notes??session.notes;restored=true;notify('已恢复本机未同步草稿');}}catch(e){clearLocalDraft();}
  lastSavedNotes=restored?null:session.notes;
  if(!currentFile||!session.task.editable.includes(currentFile))currentFile=session.task.editable[0];
  resetWorkbench();
  renderTask();renderFileTree();renderFile();$('analysisNotes').value=session.notes;$('noteCount').textContent=`${session.notes.length} 字`;
  drawChat();updateMiniTest();updateHeader();refreshTraining();if(restored)setTimeout(()=>{lastSavedCode=null;flushAll();},100);
}
let schedules=[];
const examStates={available:'未完成',upcoming:'未开始',active:'进行中',paused:'已暂停',
  submitted:'已完成',expired:'已过期',revoked:'已撤销',standalone:'个人练习'};
const examLabel=r=>`考试 ${r.exam_id.slice(0,8).toUpperCase()} · 第 ${r.attempt} 次`;
const examTime=t=>new Date(t).toLocaleString('zh-CN',{hour12:false});
function renderHistory(filter){
  const list=$('historyList');
  list.replaceChildren();
  document.querySelectorAll('#historyFilters button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===filter)));
  for(const r of schedules){
    const group=['expired','revoked'].includes(r.status)?'expired':r.status==='submitted'?'submitted':'open';
    if(filter!=='all'&&filter!==group)continue;
    const row=document.createElement('div');
    row.className='history-row';
    const windowText=r.valid_from && r.valid_until ? `${examTime(r.valid_from)} 至 ${examTime(r.valid_until)}`
      :r.valid_from ? `${examTime(r.valid_from)} 起` : r.valid_until ? `${examTime(r.valid_until)} 前` : '不限';
    const detail=r.status==='submitted'?`参加时间 ${examTime(r.started_at||r.created_at)}`:
      `入场时间：${windowText}${r.deadline_at?' · 答题截止 '+examTime(r.deadline_at):''}`;
    row.innerHTML=`<div><strong>${escapeHTML(examLabel(r))}</strong><span>${escapeHTML(detail)}</span><span>时长 ${Number(r.duration_minutes)} 分钟</span></div>
      <div><b class="history-status ${r.status}">${examStates[r.status]}</b></div>`;
    if(['available','active','submitted'].includes(r.status)){
      const button=document.createElement('button');
      button.textContent=r.status==='submitted'?'查看分数':r.status==='active'?'继续考试':'输入考试码';
      button.onclick=async()=>{
        if(r.status!=='submitted'){
          $('examEnded').classList.add('hidden');$('joinCard').classList.remove('hidden');
          chooseExam(r);return;
        }
        try{
          const result=await api('/my/exams/'+r.id+'/score');
          const score=document.createElement('strong');
          score.textContent=scoreText(result);
          button.replaceWith(score);
        }catch(e){notify(e.message);}
      };
      row.lastElementChild.append(button);
    }
    list.append(row);
  }
  if(!list.children.length)list.innerHTML='<p class="history-empty">暂无对应考试安排</p>';
}
async function showHistory(){
  $('historyOverlay').classList.remove('hidden');
  $('historyList').textContent='正在加载…';
  schedules=[];
  try{schedules=await api('/my/exams');renderHistory('all');}
  catch(e){$('historyList').textContent=e.message;}
}
async function showVersions(){
  if(!session)return;selectedVersionCommit=null;$('versionsOverlay').classList.remove('hidden');$('versionList').innerHTML='<div class="version-empty">正在加载…</div>';$('versionCode').textContent='选择一个版本查看代码';
  const targetPath=isEditableFile(currentFile)?currentFile:(session.task.editable[0]||currentFile);$("restoreVersionBtn").disabled=targetPath!==currentFile;
  try{const rows=await api(`/sessions/${session.id}/versions`);if(!rows.length){$('versionList').innerHTML='<div class="version-empty">尚无 Git 版本记录</div>';return;}$('versionList').innerHTML=rows.map((r,i)=>`<button class="version-item" data-commit="${r.commit}"><strong>${escapeHTML(r.message)}</strong><span>${escapeHTML(r.short)}</span><time>${new Date(r.at).toLocaleString(authUser?.locale==='en'?'en-US':'zh-CN')}</time></button>`).join('');document.querySelectorAll('.version-item').forEach(button=>button.addEventListener('click',async()=>{document.querySelectorAll('.version-item').forEach(x=>x.classList.toggle('active',x===button));selectedVersionCommit=button.dataset.commit;$('versionCode').textContent='正在加载…';try{const version=await api(`/sessions/${session.id}/versions/${button.dataset.commit}?path=${encodeURIComponent(targetPath)}`);$('versionCode').textContent=version.content;}catch(e){$('versionCode').textContent=e.message;}}));document.querySelector('.version-item')?.click();}catch(e){$('versionList').innerHTML=`<div class="version-empty">${escapeHTML(e.message)}</div>`;}
}
function restoreVersion(){
  if(agentStreaming){notify('请先停止 AI 再回退版本');return;}
  if(!session||session.status!=='active')return;
  if(!selectedVersionCommit){notify('请先在左侧选择一个版本');return;}
  confirmDialog('确认回退该文件？','当前文件将恢复到所选版本，当前内容会被覆盖。',async()=>{
    const btn=$('restoreVersionBtn');btn.disabled=true;btn.textContent='回退中…';
    try{
      await flushAll();
      const result=await api(`/sessions/${session.id}/versions/${selectedVersionCommit}/restore`,{method:'POST',body:JSON.stringify({path:currentFile})});
      await refresh();renderFile();saveLocalDraft();
      notify(result.unchanged?'该版本与当前内容一致，无需回退':'已回退到所选版本');
      await showVersions();
    }catch(e){notify('回退失败：'+e.message);}
    finally{btn.disabled=false;btn.textContent='恢复此版本';}
  });
}
boot();
