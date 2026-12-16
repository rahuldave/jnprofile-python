"""Install the parallel option and exercise real xdist workers, coverage merging and stale-shard cleanup."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET


REPO = Path(__file__).resolve().parents[1]
STEPS = REPO / '.agents/just/python/steps.py'
PROJECT = '''[project]
name = "parallel-lab"
version = "1.0.0"
requires-python = ">=3.11"

[tool.pytest.ini_options]
addopts = '-q --cov-append'
'''
CODE = '''"""Arithmetic for the parallel coverage lab."""

def add(a, b):
    return a + b

def mul(a, b):
    return a * b

def sub(a, b):
    return a - b
'''
TRACE = '''import json
import os
from pathlib import Path

def record(file):
    worker = os.environ['PYTEST_XDIST_WORKER']
    with Path('.jnprofile-python/workers.jsonl').open('a') as log:
        log.write(json.dumps({'file': file, 'worker': worker}) + '\\n')
'''


class CoverageShardTests(unittest.TestCase):
    """Beginning a suite removes only that suite's coverage data and worker shards."""

    def test_begin_clears_the_base_and_all_worker_shards_of_each_suite(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            work = root / '.jnprofile-python'
            work.mkdir()
            env = {key: value for key, value in os.environ.items() if key != 'JLOG_RUN'}
            for suite, base in (('test', '.coverage'), ('integration', '.coverage-integration')):
                with self.subTest(suite=suite):
                    current = [work / base, work / (base + '.host.123.abc'), work / (base + '.host.456.def')]
                    for path in current:
                        path.write_text('stale data')
                    other = work / ('.coverage-integration.keep' if suite == 'test' else '.coverage.keep')
                    other.write_text('the other suite')
                    directory = work / (base + '.directory')
                    directory.mkdir(exist_ok=True)
                    result = subprocess.run([sys.executable, '-B', str(STEPS), 'begin', suite], cwd=root,
                                            env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(all(not path.exists() for path in current))
                    self.assertTrue(other.exists())
                    self.assertTrue(directory.is_dir())

    def test_begin_does_not_clean_through_a_linked_work_directory(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / 'project'
            project.mkdir()
            external = root / 'external'
            external.mkdir()
            sentinel = external / '.coverage.host.123.abc'
            sentinel.write_text('keep')
            (project / '.jnprofile-python').symlink_to(external, target_is_directory=True)
            result = subprocess.run([sys.executable, '-B', str(STEPS), 'begin', 'test'], cwd=project,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('symbolic link', result.stderr)
            self.assertEqual(sentinel.read_text(), 'keep')


class ParallelInstallTests(unittest.TestCase):
    """Run the real installer and recipes in disposable projects, never in a user's checkout."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix='parallel-profile-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project with spaces'
        self.root.mkdir()
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(('GIT_', 'GITHUB_')) and key not in (
                        'CI', 'JLOG_RUN', 'VIRTUAL_ENV', 'UV_PROJECT_ENVIRONMENT', 'PYTEST_ADDOPTS',
                        'PYTEST_PLUGINS', 'PYTEST_CURRENT_TEST', 'CLAUDECODE', 'CLAUDE_CODE_SESSION_ID',
                        'CODEX_THREAD_ID', 'CLAUDE_PROJECT_DIR')}
        self.env.update(GIT_AUTHOR_NAME='parallel lab', GIT_AUTHOR_EMAIL='parallel@example.invalid',
                        GIT_COMMITTER_NAME='parallel lab', GIT_COMMITTER_EMAIL='parallel@example.invalid',
                        PYTEST_XDIST_AUTO_NUM_WORKERS='2', JLOG_RUN='parallel-lab')
        packages = Path(os.environ.get('SKILL_PACKAGES_DIR', str(REPO.parent)))
        self.installer = Path(os.environ.get('JNTERFACES_INSTALLER',
                                            str(packages / 'jnterfaces/scripts/install_stack.py')))
        self.assertTrue(self.installer.is_file(), 'the parallel lab requires the jnterfaces installer')
        self.env['JNTERFACES_DIR'] = str(self.installer.parents[1])
        self.env['SKILL_PACKAGES_DIR'] = str(packages)
        self.run_command('git', 'init', '-q', '-b', 'main')
        self.write('pyproject.toml', PROJECT)

    def write(self, name: str, content: str) -> Path:
        """Write one fixture input."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def run_command(self, *command: str) -> subprocess.CompletedProcess:
        """Run a real command with the fixture environment and report a useful failure."""
        result = subprocess.run(command, cwd=self.root, env=self.env, capture_output=True, text=True, timeout=240)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def install(self, answer: str | None = None, profile: Path = REPO) -> None:
        """Install only test tools, with an optional answer to the profile's question."""
        command = ['uv', 'run', '--quiet', '--script', str(self.installer), '--target', str(self.root),
                   '--defaults', '--profile', 'python', '--without', 'tasker,prose,lint,docstring,api,typecheck',
                   '--clone', f'jnterfaces={self.installer.parents[1]}', '--clone', f'jnprofile-python={profile}']
        if answer is not None:
            command += ['--answer', f'parallel-tests={answer}']
        self.run_command(*command)

    def test_default_is_serial_and_the_answer_enables_and_disables_only_owned_options(self) -> None:
        self.install()
        manifest = tomllib.loads((self.root / 'pyproject.toml').read_text())
        self.assertFalse(any(dep.startswith('pytest-xdist') for dep in manifest['dependency-groups']['test']))
        self.assertEqual(manifest['tool']['pytest']['ini_options']['addopts'], '-q --cov-append')
        record = json.loads((self.root / '.agents/stack.json').read_text())
        self.assertEqual(record['answers']['parallel-tests'], 'no')
        self.install('yes')
        manifest = tomllib.loads((self.root / 'pyproject.toml').read_text())
        self.assertTrue(any(dep.startswith('pytest-xdist') for dep in manifest['dependency-groups']['test']))
        self.assertEqual(manifest['tool']['pytest']['ini_options']['addopts'],
                         '-q --cov-append -n auto --dist=loadfile')
        self.install('no')
        manifest = tomllib.loads((self.root / 'pyproject.toml').read_text())
        self.assertFalse(any(dep.startswith('pytest-xdist') for dep in manifest['dependency-groups']['test']))
        self.assertEqual(manifest['tool']['pytest']['ini_options']['addopts'], '-q --cov-append')

    def test_update_replaces_the_old_owned_distribution_and_remains_removable(self) -> None:
        previous = Path(self.temp.name) / 'previous-profile'
        self.run_command('git', 'clone', '--quiet', '--no-hardlinks', str(REPO), str(previous))
        declaration = previous / 'profile.json'
        profile = json.loads(declaration.read_text())
        profile['tools']['parallel-tests']['arguments']['pyproject.toml']['tool.pytest.ini_options.addopts'] = [
            '-n', 'auto', '--dist=loadgroup']
        declaration.write_text(json.dumps(profile))
        self.install('yes', profile=previous)
        project = self.root / 'pyproject.toml'
        self.assertEqual(tomllib.loads(project.read_text())['tool']['pytest']['ini_options']['addopts'],
                         '-q --cov-append -n auto --dist=loadgroup')
        for _ in range(2):
            self.install()
            self.assertEqual(tomllib.loads(project.read_text())['tool']['pytest']['ini_options']['addopts'],
                             '-q --cov-append -n auto --dist=loadfile')
        self.install('no')
        self.assertEqual(tomllib.loads(project.read_text())['tool']['pytest']['ini_options']['addopts'],
                         '-q --cov-append')

    def test_update_preserves_a_previously_edited_and_declined_worker_choice(self) -> None:
        previous = Path(self.temp.name) / 'previous-profile'
        self.run_command('git', 'clone', '--quiet', '--no-hardlinks', str(REPO), str(previous))
        declaration = previous / 'profile.json'
        profile = json.loads(declaration.read_text())
        profile['tools']['parallel-tests']['arguments']['pyproject.toml']['tool.pytest.ini_options.addopts'] = [
            '-n', 'auto', '--dist=loadgroup']
        declaration.write_text(json.dumps(profile))
        self.install('yes', profile=previous)
        project = self.root / 'pyproject.toml'
        project.write_text(project.read_text().replace('-n auto', '-n 0'))
        self.install(profile=previous)
        before = tomllib.loads(project.read_text())['tool']['pytest']['ini_options']['addopts']
        self.install()
        self.assertEqual(tomllib.loads(project.read_text())['tool']['pytest']['ini_options']['addopts'], before)

    def test_parallel_test_and_coverage_check_merge_workers_and_integration_without_stale_shards(self) -> None:
        self.write('m.py', CODE)
        self.write('tests/trace.py', TRACE)
        self.write('tests/__init__.py', '')
        self.write('tests/test_service.py', '''import pytest
from m import add
from tests.trace import record

state = []

@pytest.fixture(scope="module", autouse=True)
def setup_once():
    state.append("setup")

def test_a():
    assert state == ["setup"]
    state.append("first")
    record("service")
    assert add(1, 2) == 3

def test_b():
    assert state == ["setup", "first"]
    record("service")
    assert add(2, 3) == 5
''')
        for name in ('c', 'd'):
            self.write(f'tests/test_{name}.py', 'from m import mul\nfrom tests.trace import record\n\n'
                       f'def test_{name}():\n    record("{name}")\n    assert mul(2, 3) == 6\n')
        self.write('tests/integration/test_sub.py', 'from m import sub\n\ndef test_sub():\n    assert sub(4, 1) == 3\n')
        self.install('yes')
        self.run_command('just', 'install', 'integration', '--defaults', '--clone', f'jnprofile-python={REPO}')
        self.run_command('git', 'add', '.')
        self.run_command('git', '-c', 'commit.gpgsign=false', 'commit', '-qm', 'parallel fixture')
        work = self.root / '.jnprofile-python'
        work.mkdir(exist_ok=True)
        stale_unit = self.write('.jnprofile-python/.coverage.dead-host.123.unit', 'not a coverage database')
        self.run_command('just', 'test')
        self.assertFalse(stale_unit.exists())
        events = [json.loads(line) for line in (work / 'workers.jsonl').read_text().splitlines()]
        self.assertEqual({event['worker'] for event in events}, {'gw0', 'gw1'})
        service = [event for event in events if event['file'] == 'service']
        self.assertEqual(len(service), 2)
        self.assertEqual(len({event['worker'] for event in service}), 1)
        unit_report = ET.parse(work / 'coverage.xml')
        hit_lines = {int(line.attrib['number']) for item in unit_report.findall('.//class')
                     if item.attrib.get('filename') == 'm.py' for line in item.findall('./lines/line')
                     if int(line.attrib['hits']) > 0}
        self.assertTrue({4, 7} <= hit_lines, hit_lines)
        stale_integration = self.write('.jnprofile-python/.coverage-integration.dead-host.456.int',
                                       'not a coverage database')
        self.run_command('just', 'coverage-check')
        self.assertFalse(stale_integration.exists())
        self.assertTrue((work / 'integration.xml').is_file())
        self.assertFalse(list(work.glob('.coverage.*')))
        self.assertFalse(list(work.glob('.coverage-integration.*')))
