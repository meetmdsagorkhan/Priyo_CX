#!/usr/bin/env python3
"""Export a committed checkpoint which can be cloned on another computer.

Requires a clean Git worktree. Does not publish, upload, include ignored files,
or infer that an origin is an accessible/private remote.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git',*args],cwd=cwd,text=True,stderr=subprocess.PIPE).strip()


def main():
    dirty=git('status','--porcelain')
    if dirty:raise SystemExit('Commit reviewed project changes before exporting a checkpoint. Ignored files are not included.')
    commit=git('rev-parse','HEAD');branch=git('branch','--show-current')
    now=datetime.now(timezone.utc);local=now.astimezone(ZoneInfo('Asia/Dhaka'))
    tag='office-checkpoint-'+local.strftime('%Y%m%d-%H%M%S')
    git('tag',tag,commit)
    output=ROOT/'artifacts';output.mkdir(exist_ok=True)
    bundle=output/'priyo-cx-office-checkpoint.bundle';archive=output/'priyo-cx-office-checkpoint.zip'
    git('bundle','create',str(bundle),'--all')
    git('bundle','verify',str(bundle))
    git('archive','--format=zip','--prefix=Priyo_CX/','--output='+str(archive),commit)
    # Verify the portable history independently, without a remote/network.
    with tempfile.TemporaryDirectory(prefix='priyo-checkpoint-verify-') as temp:
        clone=Path(temp)/'clone'
        git('clone','--no-checkout',str(bundle),str(clone))
        if git('rev-parse','HEAD',cwd=clone)!=commit:raise SystemExit('Bundle verification failed: commit differs.')
        if not git('show','HEAD:CONTINUE.md',cwd=clone):raise SystemExit('Resume guide missing from portable clone.')
    files={path.name:{'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size} for path in (bundle,archive)}
    manifest={'schema':1,'created_at':now.isoformat(),'timezone':'Asia/Dhaka','commit':commit,'branch':branch,'tag':tag,'resume_file':'CONTINUE.md','status':'Development checkpoint; not a production release','files':files}
    (output/'office-checkpoint.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (output/'office-checkpoint.sha256').write_text(''.join(row['sha256']+'  '+name+'\n' for name,row in files.items()))
    print(json.dumps({'commit':commit,'tag':tag,'bundle':str(bundle),'source_zip':str(archive),'verified_clone':True,'uploaded':False},indent=2))


if __name__=='__main__':main()
