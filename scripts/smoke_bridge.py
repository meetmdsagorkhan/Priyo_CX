#!/usr/bin/env python3
"""Smoke-test the actual unprivileged image without network access or production data."""
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

CODE = r'''
import hashlib,hmac,json,os,subprocess,time,urllib.request,urllib.error,io,tarfile
from priyo_bridge.settings import settings
from priyo_bridge.db import connect
from priyo_bridge.migrate import migrate
from priyo_bridge.worker import run_once
assert os.getuid() == 10001
assert __import__('pathlib').Path('/app/priyo_bridge/static/index.html').is_file()
assert __import__('pathlib').Path('/app/priyo_bridge/static/source.tar.gz').is_file()
config=settings()
engine,sessions=connect(config.database_url.get_secret_value())
migrate(engine)
server=subprocess.Popen(['uvicorn','priyo_bridge.api:app','--host','127.0.0.1','--port','8100','--no-access-log'],stdout=subprocess.DEVNULL)
try:
 for attempt in range(60):
  try:
   with urllib.request.urlopen('http://127.0.0.1:8100/health/ready',timeout=1) as response:
    assert json.load(response)['status']=='ready'
   break
  except (urllib.error.URLError,TimeoutError): time.sleep(0.1)
 else: raise RuntimeError('Packaged API did not become ready.')
 with urllib.request.urlopen('http://127.0.0.1:8100/workspace/') as response:
  assert b'Priyo Helpdesk' in response.read()
 for asset in ('widget.html','widget.js'):
  with urllib.request.urlopen('http://127.0.0.1:8100/workspace/'+asset) as response:
   assert response.status==200 and response.read()
   assert response.headers['Cross-Origin-Resource-Policy']=='cross-origin'
   if asset=='widget.html':
    assert "frame-ancestors 'self'" in response.headers['Content-Security-Policy']
 with urllib.request.urlopen('http://127.0.0.1:8100/workspace/source.tar.gz') as response:
  with tarfile.open(fileobj=io.BytesIO(response.read()),mode='r:gz') as bundle:
   manifest=json.load(bundle.extractfile('priyo-cx/SOURCE_MANIFEST.json'))
   assert '.env' not in manifest['files'] and '.env.example' in manifest['files']
   for path,digest in manifest['files'].items():
    assert hashlib.sha256(bundle.extractfile('priyo-cx/'+path).read()).hexdigest()==digest
   runtime=__import__('pathlib').Path('/app/priyo_bridge')
   for code in runtime.rglob('*.py'):
    source='priyo-cx/services/bridge/priyo_bridge/'+str(code.relative_to(runtime))
    assert bundle.extractfile(source).read()==code.read_bytes(), source
 raw=json.dumps({'ticket':{'id':7,'updated_at':'2026-11-25T10:00:00Z','state_id':2}}).encode()
 signature='sha256='+hmac.new(config.webhook_secret.get_secret_value().encode(),raw,hashlib.sha256).hexdigest()
 request=urllib.request.Request('http://127.0.0.1:8100/webhooks/zammad',data=raw,headers={'X-Hub-Signature-256':signature,'Content-Type':'application/json'},method='POST')
 with urllib.request.urlopen(request) as response:
  assert response.status==202 and json.load(response)['duplicate'] is False
 assert run_once(sessions,config)
 request=urllib.request.Request('http://127.0.0.1:8100/ops/queue',headers={'Authorization':'Bearer '+config.operator_token.get_secret_value()})
 with urllib.request.urlopen(request) as response:
  assert json.load(response)['counts']=={'processed':1}
 print('PASS: packaged Python runtime, uid 10001, explicit migration, HTTP readiness, workspace/source download and manifest, signed ingress and worker projection.')
finally:
 server.terminate()
 server.wait(timeout=10)
 engine.dispose()
'''

with tempfile.TemporaryDirectory() as folder:
    env = Path(folder) / '.env'
    descriptor = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as target:
        target.write('BRIDGE_DATABASE_URL=sqlite:////tmp/bridge.db\n')
        target.write('BRIDGE_WEBHOOK_SECRET=' + secrets.token_hex(32) + '\n')
        target.write('BRIDGE_OPERATOR_TOKEN=' + secrets.token_hex(32) + '\n')
    subprocess.run(['docker','run','--rm','--network','none','--read-only','--tmpfs','/tmp','--memory','256m','--cap-drop','ALL','--security-opt','no-new-privileges:true','--env-file',str(env),'--entrypoint','python','priyo-cx/bridge:0.3.0','-c',CODE],check=True)
