import importlib.util
import importlib.machinery
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from catalogue import generate


def test_every_original_catalogue_bullet_is_traceable():
    actual = json.loads((ROOT / 'docs/REQUIREMENTS.json').read_text())
    assert actual == generate()
    assert len(actual['modules']) == 34
    assert len(actual['requirements']) == 568
    assert len({row['id'] for row in actual['requirements']}) == 568
    for row in actual['requirements']:
        source_line = (ROOT / actual['source']).read_text().splitlines()[row['catalogue_line'] - 1]
        assert source_line == '- ' + row['requirement']
        assert row['status'] != 'accepted' or row['evidence']


def test_initialization_generates_independent_private_secrets_and_refuses_overwrite(tmp_path):
    loader = importlib.machinery.SourceFileLoader('test_priyo_ops', str(ROOT / 'scripts/priyo'))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    ops = importlib.util.module_from_spec(spec)
    loader.exec_module(ops)
    ops.ENV = tmp_path / '.env'
    args = SimpleNamespace(domain='cx.company.test', email='ops@company.test')
    ops.initialize(args)
    values = dict(line.split('=', 1) for line in ops.ENV.read_text().splitlines() if '=' in line and not line.startswith('#'))
    secrets = [value for key, value in values.items() if key.endswith('_PASS') or key in ('BRIDGE_OPERATOR_TOKEN', 'BRIDGE_WEBHOOK_SECRET', 'BRIDGE_CORE_SECRET_KEY')]
    assert len(secrets) == len(set(secrets)) == 5
    assert all(len(value) == 64 for value in secrets)
    if os.name == 'posix':
        assert ops.ENV.stat().st_mode & 0o777 == 0o600
    with pytest.raises(SystemExit, match='already exists'):
        ops.initialize(args)


@pytest.mark.parametrize('domain', ['https://example.org', 'foo/bar', 'support.example.com', 'x.test\nEVIL=value', 'foo.com:443', '-foo.test'])
def test_initializer_rejects_invalid_or_example_hosts(tmp_path, domain):
    loader = importlib.machinery.SourceFileLoader('test_priyo_badhost', str(ROOT / 'scripts/priyo'))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    ops = importlib.util.module_from_spec(spec)
    loader.exec_module(ops)
    ops.ENV = tmp_path / '.env'
    with pytest.raises(SystemExit):
        ops.initialize(SimpleNamespace(domain=domain, email='ops@company.test'))


def test_compose_exposes_only_edge_and_retains_unprivileged_roles(tmp_path):
    if not __import__('shutil').which('docker'):
        pytest.skip('Docker unavailable.')
    env = tmp_path / '.env'
    env.write_text((ROOT / '.env.example').read_text().replace('GENERATE_WITH_PRIYO_INIT', 'testonly' * 8))
    command = ['docker', 'compose', '--project-directory', str(ROOT), '--env-file', str(env), '-f', str(ROOT / 'deploy/compose.priyo.yml'), 'config', '--format', 'json']
    config = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)
    services = config['services']
    assert {name for name, service in services.items() if service.get('ports')} == {'priyo-edge'}
    assert services['priyo-bridge']['read_only'] is True
    assert services['priyo-worker']['read_only'] is True
    assert 'ALL' in services['priyo-bridge']['cap_drop']
    assert services['priyo-db']['environment']['POSTGRES_USER'] != services['priyo-db']['environment']['PRIYO_DB_USER']
    assert set(services) == {'priyo-db', 'priyo-migrate', 'priyo-bridge', 'priyo-worker', 'priyo-edge'}
    assert services['priyo-bridge']['environment']['BRIDGE_CORE_BACKEND'] == 'local'
    assert 'priyo-db-init' in config['configs']
    assert services['priyo-bridge']['depends_on']['priyo-migrate']['condition'] == 'service_completed_successfully'
    assert services['priyo-worker']['healthcheck']['test']
    assert all(':latest' not in service.get('image', '') for service in services.values())


def test_deployment_image_references_match_recorded_manifest_digests():
    images = json.loads((ROOT / 'deploy/images.lock.json').read_text())['images']
    env = dict(line.split('=', 1) for line in (ROOT / '.env.example').read_text().splitlines() if '=' in line and not line.startswith('#'))
    assert env['CADDY_IMAGE'] == images['caddy']['locked']
    assert env['POSTGRES_VERSION'].endswith('@' + images['postgresql']['digest'])
    assert images['python']['locked'] in (ROOT / 'services/bridge/Dockerfile').read_text()


def test_private_scanner_profile_retains_limits_without_publishing_socket(tmp_path):
    if not __import__('shutil').which('docker'):
        pytest.skip('Docker unavailable.')
    env = tmp_path / 'scanner.env'
    env.write_text((ROOT / '.env.example').read_text().replace('GENERATE_WITH_PRIYO_INIT', 'testonly' * 8).replace('BRIDGE_CLAMD_HOST=', 'BRIDGE_CLAMD_HOST=priyo-clamd'))
    command = ['docker', 'compose', '--profile', 'attachment-scan', '--project-directory', str(ROOT), '--env-file', str(env), '-f', str(ROOT / 'deploy/compose.priyo.yml'), 'config', '--format', 'json']
    config = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)
    scanner = config['services']['priyo-clamd']
    assert not scanner.get('ports')
    assert scanner['environment']['TZ'] == 'UTC'
    assert scanner['environment']['CLAMD_CONF_AlertExceedsMax'] == 'yes'
    assert scanner['environment']['CLAMD_CONF_StreamMaxLength'] == '25M'
    assert config['services']['priyo-bridge']['environment']['BRIDGE_CLAMD_HOST'] == 'priyo-clamd'
    assert scanner['image'] == json.loads((ROOT / 'deploy/images.lock.json').read_text())['images']['clamav']['locked']
