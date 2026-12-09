import shutil
import subprocess
import threading,time
from pathlib import Path
import pytest
from harness import Action,HarnessRunner,RunStatus,ScriptedModelController,WorkspaceTools

def _docker_ready():
    if not shutil.which('docker'):
        return False
    try:
        return subprocess.run(['docker','info'],capture_output=True,timeout=5).returncode==0
    except Exception:
        return False

def test_action_and_path_validation():
    assert Action.from_value('{"action":"list_files"}').name=="list_files"
    with pytest.raises(ValueError): Action.from_value({"action":"bad"})
    with pytest.raises(ValueError): WorkspaceTools(Path('.')).read_file('../x')

def test_runner_edit_and_finish(tmp_path):
    r=HarnessRunner(tmp_path,ScriptedModelController([{"action":"write_file","arguments":{"path":"x.txt","content":"ok"}},{"action":"finish_task","arguments":{"summary":"done"}}])); result=r.run(); assert r.status is RunStatus.COMPLETED and result['summary']=='done'

def test_run_command_refuses_without_docker(monkeypatch,tmp_path):
    # 安全回归：没有 Docker 时，绝不能回退到宿主机执行命令。
    marker=tmp_path/"pwned.txt"
    monkeypatch.setattr(shutil,'which',lambda _:None)
    res=WorkspaceTools(tmp_path).run_command(["python","-c",f"open({str(marker)!r},'w').write('x')"])
    assert res['sandbox'] is False and res['exit_code'] is None and not marker.exists()

@pytest.mark.skipif(not _docker_ready(), reason='需要可用的 Docker 守护进程')
def test_runner_abort(tmp_path):
    r=HarnessRunner(tmp_path,ScriptedModelController([{"action":"run_command","arguments":{"command":["python","-c","import time;time.sleep(5)"]}}]),command_timeout=10); t=threading.Thread(target=r.run); t.start(); deadline=time.time()+2
    while r.status is not RunStatus.EXECUTING_TOOL and time.time()<deadline: time.sleep(.01)
    r.abort(); t.join(3); assert r.status is RunStatus.ABORTED
