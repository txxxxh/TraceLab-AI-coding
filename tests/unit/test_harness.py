import threading,time
from pathlib import Path
import pytest
from harness import Action,HarnessRunner,RunStatus,ScriptedModelController,WorkspaceTools
def test_action_and_path_validation():
    assert Action.from_value('{"action":"list_files"}').name=="list_files"
    with pytest.raises(ValueError): Action.from_value({"action":"bad"})
    with pytest.raises(ValueError): WorkspaceTools(Path('.')).read_file('../x')
def test_runner_edit_and_finish(tmp_path):
    r=HarnessRunner(tmp_path,ScriptedModelController([{"action":"write_file","arguments":{"path":"x.txt","content":"ok"}},{"action":"finish_task","arguments":{"summary":"done"}}])); result=r.run(); assert r.status is RunStatus.COMPLETED and result['summary']=='done'
def test_runner_abort(tmp_path):
    r=HarnessRunner(tmp_path,ScriptedModelController([{"action":"run_command","arguments":{"command":["python","-c","import time;time.sleep(5)"]}}]),command_timeout=10); t=threading.Thread(target=r.run); t.start(); deadline=time.time()+2
    while r.status is not RunStatus.EXECUTING_TOOL and time.time()<deadline: time.sleep(.01)
    r.abort(); t.join(3); assert r.status is RunStatus.ABORTED
