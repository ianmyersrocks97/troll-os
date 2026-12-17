"""Prove reversibility on a detached disposable clone under this track."""
from pathlib import Path
import subprocess as sp,tempfile
root=Path(__file__).resolve().parents[1]
assert Path.cwd()==root and root==Path('D:/hive-work/hexgenie-tasks/a2/01')
with tempfile.TemporaryDirectory(dir=root/'artifacts') as tmp:
    dst=Path(tmp)/'trial'
    def git(where,*args):
        def call(*a):
            return sp.check_output(['git','-c','core.autocrlf=false','-c','user.name=Codex','-c','user.email=codex@localhost',*a],cwd=where,text=True).strip()
        assert where in (root,dst) and Path(call('rev-parse','--show-toplevel'))==where
        return call(*args)
    rev=git(root,'rev-parse','HEAD')
    git(root,'clone','--quiet','--single-branch','--no-hardlinks','--local',str(root),str(dst))
    assert git(dst,'rev-parse','HEAD')==rev and not git(dst,'status','--porcelain')
    expected=git(dst,'rev-parse','HEAD~1^{tree}')
    git(dst,'revert','--no-edit','HEAD')
    assert git(dst,'rev-parse','HEAD^{tree}')==expected and not git(dst,'status','--porcelain')
    print('rollback verified',rev,expected)

