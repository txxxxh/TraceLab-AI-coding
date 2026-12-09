"""Self-owned coding harness: structured model actions executed in an isolated workspace."""
from __future__ import annotations
import difflib, json, os, shutil, subprocess, threading, time, uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

class RunStatus(str, Enum):
    CREATED="created"; RUNNING="running"; WAITING_MODEL="waiting_model"; EXECUTING_TOOL="executing_tool"; COMPLETED="completed"; FAILED="failed"; ABORTED="aborted"; TIMEOUT="timeout"
TERMINAL_STATES={RunStatus.COMPLETED,RunStatus.FAILED,RunStatus.ABORTED,RunStatus.TIMEOUT}
ALLOWED_ACTIONS={"list_files","read_file","write_file","run_command","run_tests","finish_task"}
@dataclass(frozen=True)
class Action:
    name:str; arguments:dict[str,Any]=field(default_factory=dict)
    @classmethod
    def from_value(cls,value):
        if isinstance(value,str):
            value=json.loads(value.strip().strip('`').removeprefix('json').strip())
        if not isinstance(value,dict) or not isinstance(value.get('action'),str): raise ValueError('model action must contain an action string')
        name=value['action'].strip()
        if name not in ALLOWED_ACTIONS: raise ValueError(f'unsupported action: {name}')
        args=value.get('arguments',{})
        if not isinstance(args,dict): raise ValueError('action arguments must be an object')
        return cls(name,args)
@dataclass(frozen=True)
class HarnessEvent:
    sequence:int; type:str; detail:dict[str,Any]; at:float=field(default_factory=time.time)
class ModelController(Protocol):
    def next_action(self,context,history): ...
class WorkspaceTools:
    def __init__(self,root,stop_event=None,image=None):
        self.root=Path(root).resolve(); self.root.mkdir(parents=True,exist_ok=True); self.stop_event=stop_event or threading.Event()
        self.image=image or os.environ.get("PYTHON_RUNNER_IMAGE") or "python:3.12-slim"
    def _path(self,value):
        if not isinstance(value,str) or not value.strip(): raise ValueError('path is required')
        path=(self.root/value).resolve()
        try: path.relative_to(self.root)
        except ValueError as exc: raise ValueError('path escapes workspace') from exc
        return path
    def list_files(self,limit=100): return {'files':sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob('*') if p.is_file())[:max(1,min(limit,500))]}
    def read_file(self,path,max_chars=12000):
        target=self._path(path)
        if not target.is_file(): raise FileNotFoundError(path)
        return {'path':path,'content':target.read_text(encoding='utf-8',errors='replace')[:max_chars]}
    def write_file(self,path,content):
        if not isinstance(content,str): raise ValueError('content must be a string')
        target=self._path(path); old=target.read_text(encoding='utf-8',errors='replace') if target.exists() else ''; target.parent.mkdir(parents=True,exist_ok=True); target.write_text(content,encoding='utf-8')
        return {'path':path,'changed':old!=content,'diff':'\n'.join(difflib.unified_diff(old.splitlines(),content.splitlines(),fromfile=path,tofile=path))[:12000]}
    def run_command(self,command,timeout=30,max_output=12000):
        if not isinstance(command,list) or not command or not all(isinstance(x,str) for x in command): raise ValueError('command must be a non-empty list of strings')
        if self.stop_event.is_set(): raise InterruptedError('run aborted')
        if not shutil.which('docker'):
            # 安全底线：不可信命令绝不回退到宿主机执行。
            return {'command':command,'exit_code':None,'timed_out':False,'sandbox':False,
                    'stdout':'','stderr':'Docker 不可用，出于安全原因未在宿主机执行命令。'}
        self.root.chmod(0o755)  # 容器内非特权 uid 需要目录可遍历
        name=f"tracelab-harness-{uuid.uuid4().hex}"
        cmd=["docker","run","--rm","--name",name,"--pull=never","--network=none",
             "--read-only","--cap-drop=ALL","--security-opt=no-new-privileges",
             "--memory=128m","--memory-swap=128m","--cpus=0.5","--pids-limit=64",
             "--user=65534:65534","--tmpfs=/tmp:rw,nosuid,noexec,size=16m",
             "--mount",f"type=bind,src={self.root},dst=/workspace,readonly",
             "--workdir","/workspace","-e","PYTHONDONTWRITEBYTECODE=1",
             self.image,*command]
        process=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
        output={}
        def _drain():
            out,err=process.communicate(); output['stdout']=out; output['stderr']=err
        reader=threading.Thread(target=_drain,daemon=True); reader.start()
        started=time.monotonic()
        try:
            while reader.is_alive():
                if self.stop_event.is_set(): self._kill_container(name); raise InterruptedError('run aborted')
                if time.monotonic()-started>=timeout:
                    self._kill_container(name); reader.join(timeout=2)
                    out=output.get('stdout',''); err=output.get('stderr','')
                    return {'command':command,'exit_code':None,'timed_out':True,'sandbox':True,'stdout':out[-max_output:],'stderr':err[-max_output:]}
                time.sleep(.02)
        except InterruptedError:
            reader.join(timeout=2); raise
        out=output.get('stdout',''); err=output.get('stderr','')
        return {'command':command,'exit_code':process.returncode,'timed_out':False,'sandbox':True,'stdout':out[-max_output:],'stderr':err[-max_output:]}
    def _kill_container(self,name):
        try: subprocess.run(["docker","rm","-f",name],capture_output=True,timeout=5,check=False)
        except (OSError,subprocess.TimeoutExpired): pass
class ScriptedModelController:
    def __init__(self,actions): self.actions=list(actions); self.index=0
    def next_action(self,context,history):
        if self.index>=len(self.actions): return {'action':'finish_task','arguments':{'summary':'script completed'}}
        value=self.actions[self.index]; self.index+=1; return value
class HarnessRunner:
    def __init__(self,workspace,controller,*,task='',max_steps=20,command_timeout=30,test_command=None,max_errors=3,image=None):
        self.run_id=str(uuid.uuid4()); self.workspace=Path(workspace); self.controller=controller; self.task=task; self.max_steps=max_steps; self.command_timeout=command_timeout; self.test_command=test_command or ["python","-m","pytest","-q"]; self.max_errors=max_errors; self.status=RunStatus.CREATED; self.error=None; self.result=None; self.score=None; self.finished_at=None; self.events=[]; self._lock=threading.RLock(); self._stop_event=threading.Event(); self.tools=WorkspaceTools(self.workspace,self._stop_event,image=image)
    def emit(self,kind,detail):
        with self._lock: self.events.append(HarnessEvent(len(self.events)+1,kind,detail))
    def abort(self):
        with self._lock:
            if self.status in TERMINAL_STATES:return False
            self._stop_event.set(); self.emit('abort_requested',{}); return True
    def context(self): return {'task':self.task,'workspace':str(self.workspace),'files':self.tools.list_files()['files']}
    def snapshot(self):
        with self._lock:
            return {"run_id":self.run_id,"status":self.status.value,"error":self.error,
                    "result":self.result,"score":self.score,
                    "events":[{"sequence":e.sequence,"type":e.type,"detail":e.detail,"at":e.at} for e in self.events]}
    def execute(self,a):
        x=a.arguments
        if a.name=='list_files':return self.tools.list_files(x.get('limit',100))
        if a.name=='read_file':return self.tools.read_file(x.get('path',''),x.get('max_chars',12000))
        if a.name=='write_file':return self.tools.write_file(x.get('path',''),x.get('content',''))
        if a.name=='run_command':return self.tools.run_command(x.get('command',[]),x.get('timeout',self.command_timeout))
        if a.name=='run_tests':return self.tools.run_command(self.test_command,x.get('timeout',self.command_timeout))
        return {'summary':x.get('summary','completed')}
    def run(self):
        self.status=RunStatus.RUNNING; self.emit('run_started',{'run_id':self.run_id,'task':self.task}); errors=0
        try:
            for step in range(1,self.max_steps+1):
                if self._stop_event.is_set():raise InterruptedError('run aborted')
                self.status=RunStatus.WAITING_MODEL; self.emit('model_request',{'step':step}); a=Action.from_value(self.controller.next_action(self.context(),self.events)); self.emit('model_action',{'step':step,'action':a.name,'arguments':a.arguments})
                if a.name=='finish_task': self.result={'summary':a.arguments.get('summary','completed'),'steps':step}; self.status=RunStatus.COMPLETED; self.emit('run_completed',self.result); return self.result
                self.status=RunStatus.EXECUTING_TOOL; self.emit('tool_started',{'step':step,'tool':a.name})
                try:self.emit('tool_finished',{'step':step,'tool':a.name,'result':self.execute(a)}); errors=0
                except InterruptedError:raise
                except Exception as exc:
                    errors+=1; self.emit('tool_error',{'step':step,'tool':a.name,'error':str(exc)})
                    if errors>=self.max_errors:raise RuntimeError(f'tool error limit reached: {exc}')
            self.status=RunStatus.TIMEOUT; self.error=f'maximum steps exceeded ({self.max_steps})'; self.emit('run_timeout',{'error':self.error})
        except InterruptedError:self.status=RunStatus.ABORTED; self.error='run aborted'; self.emit('run_aborted',{'error':self.error})
        except Exception as exc:self.status=RunStatus.FAILED; self.error=str(exc); self.emit('run_failed',{'error':self.error})
        return {'status':self.status.value,'error':self.error,'steps':len(self.events)}
