#!/usr/bin/env python3
"""Create a reviewable development source bundle from explicit public-source roots."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

ROOT=Path(__file__).resolve().parents[1]
ROOTS=['apps/workspace','services/bridge','scripts','deploy','config','docs','tests','third_party','.github/workflows']
FILES=['AGENTS.md','README.md','PRODUCT.md','DESIGN.md','LICENSE','.env.example','.dockerignore','.gitignore','pytest.ini']
EXCLUDED={'node_modules','dist','__pycache__','.pytest_cache','.venv'}
# Operator notes name the production host, staff and backup paths: they are not source code and the download is
# public, so they stay out of it (CONTINUE.md is simply not listed above).
PRIVATE_NOTES={'docs/WORK_LOG.md','docs/CONVERSATION_CHECKPOINT.md'}


def main():
    paths=[ROOT/name for name in FILES if (ROOT/name).is_file()]
    for name in ROOTS:
        paths.extend(path for path in (ROOT/name).rglob('*') if path.is_file() and not path.is_symlink() and '.db-' not in path.name and not set(path.relative_to(ROOT).parts).intersection(EXCLUDED) and path.suffix not in ('.pyc','.db','.tsbuildinfo') and not path.name.startswith('.env') and str(path.relative_to(ROOT)) not in PRIVATE_NOTES)
    paths=sorted(set(paths))
    manifest={'version':'0.3.0-dev','status':'Priyo Helpdesk 0.3.0 source, as served by the running build.','files':{str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}}
    output=ROOT/'artifacts';output.mkdir(exist_ok=True);archive=output/'priyo-cx-0.3.0-dev-source.tar.gz'
    with archive.open('wb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as compressed,tarfile.open(fileobj=compressed,mode='w|') as bundle:
        for path in paths:
            data=path.read_bytes();info=tarfile.TarInfo('priyo-cx/'+str(path.relative_to(ROOT)));info.size=len(data);info.mode=0o755 if path.name=='priyo' or path.suffix=='.py' and path.parent.name=='scripts' else 0o644;bundle.addfile(info,io.BytesIO(data))
        data=(json.dumps(manifest,indent=2)+'\n').encode();info=tarfile.TarInfo('priyo-cx/SOURCE_MANIFEST.json');info.size=len(data);info.mode=0o644;bundle.addfile(info,io.BytesIO(data))
    digest=hashlib.sha256(archive.read_bytes()).hexdigest();(output/(archive.name+'.sha256')).write_text(digest+'  '+archive.name+'\n')
    print(f'{archive}\n{len(paths)} source files; no environment secrets, customer databases, node_modules or local upstream checkouts included.')


if __name__=='__main__':main()
