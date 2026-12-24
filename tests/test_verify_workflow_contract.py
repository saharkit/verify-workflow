"""Pin the public protocol wiring without pretending to issue certificates locally."""
import os
from pathlib import Path
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_reusable_protocol_contract():
    """Catch lost input, head binding, failure evidence, or permission wiring (L1)."""
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    call = workflow[True]['workflow_call']
    assert set(call['inputs']) == {'head_sha', 'runner', 'container', 'setup_uv', 'python_version', 'command', 'scope', 'gcp_workload_identity_provider', 'gcp_service_account', 'install_command', 'install_token_env'}
    assert workflow['permissions'] == {'contents': 'read'}
    job = workflow['jobs']['verify']
    assert job['runs-on'] == '${{ inputs.runner }}'
    assert job['container'] == '${{ inputs.container || null }}'
    steps = job['steps']
    checkout = next(step for step in steps if step.get('uses', '').startswith('actions/checkout@'))
    assert checkout['with']['ref'] == '${{ needs.resolve.outputs.head_sha }}'
    assert checkout['with']['persist-credentials'] is False
    command = next(step for step in steps if step.get('id') == 'command')
    assert 'continue-on-error' not in command
    assert job['permissions'] == {'contents': 'read'}
    assert job['if'] == "${{ inputs.install_command == '' }}"
    authenticated = workflow['jobs']['verify_install']
    assert authenticated['if'] == "${{ inputs.install_command != '' }}"
    assert authenticated['permissions'] == {'contents': 'read', 'id-token': 'write'}
    assert authenticated['needs'] == job['needs'] == 'resolve'
    assert authenticated['runs-on'] == job['runs-on']
    assert authenticated['container'] == job['container']
    assert authenticated['timeout-minutes'] == job['timeout-minutes'] == 60
    assert [step for step in authenticated['steps'] if step.get('name') not in
            ('Authenticate installation', 'Install dependencies')] == steps
    assert not any(step.get('id') == 'install_auth' for step in steps)
    assert '$VERIFY_COMMAND' in command['run']
    assert 'inputs.command' not in command['run']
    evidence = workflow['jobs']['evidence']
    assert evidence['needs'] == ['resolve', 'verify', 'verify_install']
    assert evidence['runs-on'] == 'ubuntu-latest'
    assert evidence['permissions'] == {'checks': 'write', 'id-token': 'write', 'attestations': 'write'}
    assert 'always()' in evidence['if']
    steps = evidence['steps']
    assert all('run' not in step for step in steps)
    assert not any('checkout' in step.get('uses', '') for step in steps)
    verdict = next(step for step in steps if step.get('id') == 'verdict')
    assert verdict['env']['VERIFY_OUTCOME'] == "${{ inputs.install_command == '' && needs.verify.result || needs.verify_install.result }}"
    assert "inputs.install_command == '' &&" in evidence['if']
    assert "inputs.install_command != '' &&" in evidence['if']
    for execution in ('verify', 'verify_install'):
        assert f"contains(fromJSON('[\"success\", \"failure\"]'), needs.{execution}.result)" in evidence['if']
    for field in ('repository:', 'pull_request:', 'head_sha:', 'command_sha256:', 'scope:', 'result,'):
        assert field in verdict['with']['script']
    assert any(step.get('uses') == 'actions/attest@v4' and step['with']['subject-path'] == '${{ steps.verdict.outputs.path }}' for step in steps)
    check = next(step for step in steps if step.get('name') == 'Publish fixed check')
    assert "name: 'verify'" in check['with']['script']
    assert 'conclusion: verdict.result' in check['with']['script']


@pytest.mark.parametrize('execution', ['verify', 'verify_install'])
def test_optional_uv_python_setup_contract(execution):
    """Catch enabled-by-default, unpinned, misplaced, or unwired setup (L2).

    Args:
        execution: Execution job under test.
    """
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    inputs = workflow[True]['workflow_call']['inputs']
    assert inputs['setup_uv']['type'] == 'boolean'
    assert inputs['setup_uv']['default'] is False
    assert inputs['python_version']['type'] == 'string'
    assert inputs['python_version']['default'] == ''
    assert not inputs['setup_uv'].get('required', False)
    assert not inputs['python_version'].get('required', False)
    steps = workflow['jobs'][execution]['steps']
    setup, = [step for step in steps if step.get('uses', '').startswith('astral-sh/setup-uv@')]
    assert setup['uses'] == 'astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951'
    assert setup['if'] == '${{ inputs.setup_uv }}'
    assert setup['with']['python-version'] == '${{ inputs.python_version }}'
    identity = next(step for step in steps if step.get('name') == 'Assert checkout identity')
    command = next(step for step in steps if step.get('id') == 'command')
    install = next(step for step in steps if step.get('name') == 'Install requested Python')
    probe = next(step for step in steps if step.get('name') == 'Probe requested Python')
    assert steps.index(identity) < steps.index(setup) < steps.index(install) < steps.index(probe) < steps.index(command)
    assert install['if'] == probe['if'] == '${{ inputs.setup_uv }}'
    assert install['shell'] == probe['shell'] == 'bash'
    assert install['env'] == {
        'UV_PYTHON_DOWNLOADS': 'automatic',
        'UV_PYTHON_INSTALL_DIR': '${{ runner.temp }}/uv-python',
        'UV_PYTHON': '${{ inputs.python_version }}',
    }
    assert 'uv python install "$UV_PYTHON"' in install['run']
    for variable in install['env']:
        assert f'"{variable}=${variable}"' in install['run']
    assert '>> "$GITHUB_ENV"' in install['run']
    assert probe['run'] == 'uv run --no-project python -c "import sys; print(sys.version)"'


def test_self_test_identity_and_draft_composition():
    """Catch omitted real identity/check inspection or draft event coverage (L6)."""
    workflow = yaml.safe_load((ROOT / '.github/workflows/self-test.yml').read_text())
    assert 'converted_to_draft' in workflow[True]['pull_request']['types']
    assert workflow['jobs']['verify']['uses'] == './.github/workflows/verify.yml'
    text = (ROOT / '.github/workflows/self-test.yml').read_text()
    for required in ('--signer-workflow', '--signer-digest', 'certificate.buildConfigURI === expectedCaller', 'certificate.buildSignerURI === expectedSigner', 'checks.listForRef', 'check.conclusion === verdict.result'):
        assert required in text
    for required in ('item?.verificationResult?.signature?.certificate',
                     'Missing verified signature certificate',
                     'Missing certificate buildConfigURI',
                     'Missing certificate buildSignerURI'):
        assert required in text
    assert 'draft ==' not in text and '!github.event.pull_request.draft' not in text


@pytest.mark.parametrize('execution_name', ['verify', 'verify_install'])
@pytest.mark.parametrize('exit_code,result', [(1, 'failure'), (0, 'success')])
def test_failed_command_publishes_failure_evidence(tmp_path, exit_code, result, execution_name):
    """Exercise success and failure verdicts and check publication without GitHub.

    Args:
        execution_name: Execution job under test.
        tmp_path: Temporary evidence directory.
        exit_code: Verification command exit status.
        result: Expected verdict conclusion.
    """
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    execution = workflow['jobs'][execution_name]
    command = next(step for step in execution['steps'] if step.get('id') == 'command')
    failed = subprocess.run(['/bin/bash', '-c', command['run']], timeout=10,
                            env={**os.environ, 'VERIFY_COMMAND': f'exit {exit_code}'}, check=False)
    assert failed.returncode == exit_code
    assert 'continue-on-error' not in execution
    evidence = workflow['jobs']['evidence']
    assert '"failure"' in evidence['if']
    steps = evidence['steps']
    verdict = next(step for step in steps if step.get('id') == 'verdict')
    check = next(step for step in steps if step.get('name') == 'Publish fixed check')
    harness = """
const assert = require('assert');
const fs = require('fs');
const outputs = {};
const core = {setOutput: (key, value) => outputs[key] = value};
const context = {repo: {owner: 'owner', repo: 'repo'}, runId: 123,
  serverUrl: 'https://github.com', payload: {pull_request: {number: 7, head: {sha: 'head'}}}};
(async () => {
  await (async () => {VERDICT_SCRIPT})();
  const verdict = JSON.parse(fs.readFileSync(outputs.path, 'utf8'));
  assert.equal(verdict.result, process.env.EXPECTED_RESULT);
  assert.equal(verdict.head_sha, 'head');
  assert.equal(verdict.repository, 'owner/repo');
  assert.equal(verdict.pull_request, 7);
  assert.equal(outputs.result, process.env.EXPECTED_RESULT);
  process.env.VERDICT_PATH = outputs.path;
  let published;
  const github = {rest: {checks: {create: async value => published = value}}};
  await (async () => {CHECK_SCRIPT})();
  assert.equal(published.name, 'verify');
  assert.equal(published.head_sha, verdict.head_sha);
  assert.equal(published.conclusion, verdict.result);
  assert.equal(published.external_id, '123:2');
})().catch(error => {console.error(error); process.exitCode = 1;});
""".replace('VERDICT_SCRIPT', verdict['with']['script']).replace('CHECK_SCRIPT', check['with']['script'])
    completed = subprocess.run(['node', '-e', harness], capture_output=True, timeout=10, check=False, env={
        **os.environ, 'RUNNER_TEMP': str(tmp_path), 'VERIFY_COMMAND': f'exit {exit_code}',
        'VERIFY_SCOPE': 'protocol-contract', 'VERIFY_OUTCOME': result,
        'EXPECTED_RESULT': result,
        'GITHUB_RUN_ATTEMPT': '2', 'VERIFIED_HEAD': 'head', 'VERIFIED_PR': '7',
    })
    assert completed.returncode == 0, completed.stderr
    for action in ('actions/attest@v4', 'actions/upload-artifact@v4'):
        step = next(step for step in steps if step.get('uses') == action)
        assert "steps.verdict.outcome == 'success'" in step['if']
        assert '${{ steps.verdict.outputs.path }}' in step['with'].values()
    caller = yaml.safe_load((ROOT / '.github/workflows/self-test.yml').read_text())
    assert 'failure-canary' not in caller['jobs']
    assert caller['jobs']['inspect']['needs'] == 'verify'


@pytest.mark.parametrize('case', ['open', 'draft', 'foreign', 'stale', 'malformed', 'retargeted', 'malformed-base'])
def test_dispatch_head_binding(tmp_path, case):
    """Catch dispatch payload dependence or verification of an unassociated head (L3).

    Args:
        tmp_path: Isolated verdict directory.
        case: PR association scenario.
    """
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    jobs = workflow['jobs']
    resolve = jobs['resolve']
    assert resolve['permissions'] == {'contents': 'read', 'pull-requests': 'read'}
    assert jobs['verify']['needs'] == 'resolve'
    assert "needs.resolve.result == 'success'" in jobs['evidence']['if']
    assert jobs['verify']['steps'][1]['run'] == 'test "$(git rev-parse HEAD)" = "$EXPECTED_HEAD"'
    verdict = next(s for s in jobs['evidence']['steps'] if s.get('id') == 'verdict')
    assert verdict['env']['VERIFIED_HEAD'] == '${{ needs.resolve.outputs.head_sha }}'
    assert verdict['env']['VERIFIED_PR'] == '${{ needs.resolve.outputs.pull_request }}'
    harness = r"""
const assert = require('assert');
const fs = require('fs');
const outputs = {};
const core = {setOutput: (key, value) => outputs[key] = value};
const context = {repo: {owner: 'owner', repo: 'repo'}, ref: 'refs/heads/main',
  runId: 123, payload: {}};
const sha = 'a'.repeat(40);
const scenario = process.env.CASE;
process.env.REQUESTED_HEAD = scenario === 'malformed' ? 'main' : sha;
const pr = {number: 7, state: 'open', draft: scenario === 'draft',
  base: {repo: {full_name: scenario === 'foreign' ? 'other/repo' : 'owner/repo'},
    ref: scenario === 'retargeted' ? 'feature' : 'main',
    sha: scenario === 'malformed-base' ? 'main' : 'c'.repeat(40)},
  head: {sha: scenario === 'stale' ? 'b'.repeat(40) : sha}};
const github = {rest: {repos: {listPullRequestsAssociatedWithCommit: {},
    get: async args => ({data: {default_branch: 'main', full_name: `${args.owner}/${args.repo}`}})}},
  paginate: async (_, args) => {
    assert.equal(args.commit_sha, sha);
    assert.equal(args.owner, 'owner');
    assert.equal(args.repo, 'repo');
    return [pr];
  }};
(async () => {
  let refused = false;
  try { await (async () => {RESOLVE})(); } catch (error) { refused = true; }
  if (!['open', 'draft'].includes(scenario)) {
    assert(refused, 'invalid head must be refused before verification');
    assert.deepEqual(outputs, {});
    return;
  }
  assert(!refused, 'open and draft PR heads must resolve');
  assert.equal(outputs.head_sha, sha);
  assert.equal(outputs.base_sha, 'c'.repeat(40));
  process.env.VERIFIED_HEAD = outputs.head_sha;
  process.env.VERIFIED_PR = outputs.pull_request;
  await (async () => {VERDICT})();
  const verdict = JSON.parse(fs.readFileSync(outputs.path, 'utf8'));
  assert.equal(verdict.head_sha, sha);
  assert.equal(verdict.pull_request, 7);
})().catch(error => {console.error(error); process.exitCode = 1;});
""".replace('RESOLVE', resolve['steps'][0]['with']['script']).replace('VERDICT', verdict['with']['script'])
    completed = subprocess.run(['node', '-e', harness], capture_output=True,
                               check=False, timeout=10, env={
        'PATH': os.environ['PATH'], 'CASE': case, 'RUNNER_TEMP': str(tmp_path),
        'VERIFY_COMMAND': 'true', 'VERIFY_SCOPE': 'dispatch',
        'VERIFY_OUTCOME': 'success', 'GITHUB_RUN_ATTEMPT': '1',
    })
    assert completed.returncode == 0, completed.stderr


def test_optional_authenticated_install_contract():
    """Catch unconditional auth, credential files, or lost install ordering (L2)."""
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    inputs = workflow[True]['workflow_call']['inputs']
    for name in ('gcp_workload_identity_provider', 'gcp_service_account', 'install_command', 'install_token_env'):
        assert inputs[name]['type'] == 'string'
        assert inputs[name]['default'] == ('INSTALL_TOKEN' if name == 'install_token_env' else '')
        assert not inputs[name].get('required', False)
    steps = workflow['jobs']['verify_install']['steps']
    auth = next(step for step in steps if step.get('id') == 'install_auth')
    install = next(step for step in steps if step.get('name') == 'Install dependencies')
    command = next(step for step in steps if step.get('id') == 'command')
    assert steps.index(auth) < steps.index(install) < steps.index(command)
    assert steps.index(next(step for step in steps if step.get('name') == 'Probe requested Python')) < steps.index(auth)
    assert auth['if'] == install['if'] == "${{ inputs.install_command != '' }}"
    assert auth['uses'] == 'google-github-actions/auth@9f7340860df7cdfaba9f643d21e26ff0024a5e77'
    assert auth['with'] == {
        'workload_identity_provider': '${{ inputs.gcp_workload_identity_provider }}',
        'service_account': '${{ inputs.gcp_service_account }}',
        'token_format': 'access_token', 'create_credentials_file': False,
        'export_environment_variables': False,
    }
    assert install['env'] == {
        'INSTALL_COMMAND': '${{ inputs.install_command }}',
        'INSTALL_TOKEN_ENV': '${{ inputs.install_token_env }}',
        'INSTALL_ACCESS_TOKEN': '${{ steps.install_auth.outputs.access_token }}',
    }
    assert 'continue-on-error' not in install
    assert 'GITHUB_ENV' not in install['run']


@pytest.mark.parametrize('variable,command,expected', [
    ('INSTALL_TOKEN', 'test "$INSTALL_TOKEN" = sample', 0),
    ('PRIVATE_PASSWORD', 'test "$PRIVATE_PASSWORD" = sample', 0),
    ('INSTALL_TOKEN', 'exit 7', 7),
    ('BAD-NAME', 'exit 0', 1),
])
def test_install_command_token_environment(variable, command, expected):
    """Catch broken token naming, swallowed failure, or invalid env names (L2).

    Args:
        variable: Requested token environment name.
        command: Installation command.
        expected: Expected command status.
    """
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    install = next(step for step in workflow['jobs']['verify_install']['steps'] if step.get('name') == 'Install dependencies')
    completed = subprocess.run(['/bin/bash', '-c', install['run']], capture_output=True,
                               check=False, timeout=10, env={
        'PATH': os.environ['PATH'], 'INSTALL_TOKEN_ENV': variable,
        'INSTALL_ACCESS_TOKEN': 'sample', 'INSTALL_COMMAND': command,
    })
    assert completed.returncode == expected, completed.stderr


def test_verification_steps_receive_the_pull_request_base():
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    jobs = workflow['jobs']
    assert jobs['resolve']['outputs']['base_sha'] == '${{ steps.head.outputs.base_sha }}'
    assert "core.setOutput('base_sha', base);" in jobs['resolve']['steps'][0]['with']['script']
    for name in ('verify', 'verify_install'):
        steps = jobs[name]['steps']
        checkout = next(step for step in steps if step.get('uses', '').startswith('actions/checkout@'))
        assert checkout['with']['fetch-depth'] == 0
        assert checkout['with']['persist-credentials'] is False
        command = next(step for step in steps if step.get('id') == 'command')
        assert command['env']['CI_BASE_SHA'] == '${{ needs.resolve.outputs.base_sha }}'


def test_the_base_is_pinned_to_the_default_branch_and_asserted_before_verification():
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    jobs = workflow['jobs']
    script = jobs['resolve']['steps'][0]['with']['script']
    assert 'matches[0].base.ref !== repository.data.default_branch' in script
    assert "/^[0-9a-f]{40}$/.test(base)" in script
    for name in ('verify', 'verify_install'):
        steps = jobs[name]['steps']
        names = [step.get('name') for step in steps]
        assert names.index('Assert base identity') < names.index('Run full verification')
        guard = steps[names.index('Assert base identity')]
        assert guard['env']['EXPECTED_BASE'] == '${{ needs.resolve.outputs.base_sha }}'
        assert 'git cat-file -e "$EXPECTED_BASE^{commit}"' in guard['run']
