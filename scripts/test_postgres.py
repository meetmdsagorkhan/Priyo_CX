#!/usr/bin/env python3
"""Run bridge tests with the official role-init hook in disposable PostgreSQL."""
import importlib.machinery
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('priyo_test_ops', str(ROOT / 'scripts/priyo'))
spec = importlib.util.spec_from_loader(loader.name, loader)
ops = importlib.util.module_from_spec(spec)
loader.exec_module(ops)
name = 'priyo-test-' + secrets.token_hex(6)
password = secrets.token_hex(32)
created = False
failed = False
scratch = tempfile.TemporaryDirectory()
try:
    try:
        folder = Path(scratch.name)
        env_file = folder / 'postgres.env'
        descriptor = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w') as handle:
            handle.write(f'POSTGRES_USER=postgres\nPOSTGRES_DB=postgres\nPOSTGRES_PASSWORD={secrets.token_hex(32)}\nPRIYO_DB=priyo_test\nPRIYO_DB_USER=priyo_test\nPRIYO_DB_PASS={password}\nPOSTGRES_INITDB_ARGS=--auth-host=scram-sha-256\n')
        compose_env = folder / 'compose.env'
        compose_env.write_text((ROOT / '.env.example').read_text().replace('GENERATE_WITH_PRIYO_INIT', secrets.token_hex(32)))
        print('Resolving disposable PostgreSQL configuration...', flush=True)
        config = json.loads(ops.compose(['config', '--format', 'json'], env_file=compose_env, capture_output=True, text=True, timeout=120).stdout)
        init_script = folder / '10-create-role.sh'
        # Compose config output re-escapes dollar signs for round-trip serialization.
        # This file is mounted directly with docker run, so perform Compose's final unescape.
        init_script.write_text(config['configs']['priyo-db-init']['content'].replace('$$', '$'), encoding='utf-8', newline='\n')
        init_script.chmod(0o555)
        image = json.loads((ROOT / 'deploy/images.lock.json').read_text())['images']['postgresql']['locked']
        print('Starting disposable PostgreSQL container...', flush=True)
        subprocess.run(['docker', 'run', '--detach', '--name', name, '--memory', '256m', '--publish', '127.0.0.1::5432', '--env-file', str(env_file), '--volume', str(init_script) + ':/docker-entrypoint-initdb.d/10-create-role.sh:ro', image], check=True, capture_output=True, timeout=600)
        created = True
        # Test the actual application role over TCP; pg_isready alone does not prove it exists.
        check = 'PGPASSWORD="$PRIYO_DB_PASS" psql --host 127.0.0.1 --username "$PRIYO_DB_USER" --dbname "$PRIYO_DB" --no-password --quiet --command "SELECT 1"'
        print('Waiting for disposable PostgreSQL role to become ready...', flush=True)
        for _ in range(60):
            result = subprocess.run(['docker', 'exec', name, 'sh', '-c', check], capture_output=True, timeout=30)
            if result.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError('Disposable application database/role did not become ready.')
        result = subprocess.run(['docker', 'inspect', name], capture_output=True, text=True, check=True, timeout=30)
        port = json.loads(result.stdout)[0]['NetworkSettings']['Ports']['5432/tcp'][0]['HostPort']
        print(f'Disposable PostgreSQL ready on 127.0.0.1:{port}.', flush=True)
        env = {**os.environ, 'PRIYO_TEST_DATABASE_URL': f'postgresql+psycopg://priyo_test:{password}@127.0.0.1:{port}/priyo_test'}
        python = [sys.executable, '-E'] if sys.flags.ignore_environment else [sys.executable]
        print('Running bridge tests against disposable PostgreSQL...', flush=True)
        result = subprocess.run([*python, '-m', 'pytest', *(sys.argv[1:] or ['services/bridge/tests']), '-v'], cwd=ROOT, env=env, timeout=900)  # optional: test paths
        failed = result.returncode != 0
        raise SystemExit(result.returncode)
    except SystemExit:
        raise
    except BaseException:
        failed = True
        raise
finally:
    if created:
        if failed:
            print('Diagnostics: dumping container logs and PostgreSQL activity before cleanup...', flush=True)
            try:
                logs = subprocess.run(['docker', 'logs', name], check=False, capture_output=True, text=True, timeout=60)
                print(logs.stdout, flush=True)
                print(logs.stderr, flush=True)
                inspect = subprocess.run(['docker', 'inspect', name], check=False, capture_output=True, text=True, timeout=30)
                print(inspect.stdout, flush=True)
                activity = "PGPASSWORD=\"$PRIYO_DB_PASS\" psql --host 127.0.0.1 --username \"$PRIYO_DB_USER\" --dbname \"$PRIYO_DB\" --no-password --quiet --command \"SELECT pid, state, wait_event_type, wait_event, left(query, 200) FROM pg_stat_activity WHERE datname = 'priyo_test'\""
                stat = subprocess.run(['docker', 'exec', name, 'sh', '-c', activity], check=False, capture_output=True, text=True, timeout=30)
                print(stat.stdout, flush=True)
                print(stat.stderr, flush=True)
            except Exception as exc:
                print(f'Diagnostics dump failed (ignored): {exc}', flush=True)
        subprocess.run(['docker', 'rm', '--force', '--volumes', name], check=False, capture_output=True, timeout=60)
    scratch.cleanup()
