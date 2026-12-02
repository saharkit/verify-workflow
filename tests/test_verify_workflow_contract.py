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
    assert set(call['inputs']) == {'runner', 'container', 'command', 'scope'}
    assert workflow['permissions'] == {'contents': 'read'}
    job = workflow['jobs']['verify']
    assert job['runs-on'] == '${{ inputs.runner }}'
    assert job['container'] == '${{ inputs.container || null }}'
    steps = job['steps']
    checkout = next(step for step in steps if step.get('uses', '').startswith('actions/checkout@'))
    assert checkout['with']['ref'] == '${{ github.event.pull_request.head.sha }}'
    assert checkout['with']['persist-credentials'] is False
    command = next(step for step in steps if step.get('id') == 'command')
    assert 'continue-on-error' not in command
    assert job['permissions'] == {'contents': 'read'}
    assert '$VERIFY_COMMAND' in command['run']
    assert 'inputs.command' not in command['run']
    evidence = workflow['jobs']['evidence']
    assert evidence['needs'] == 'verify'
    assert evidence['runs-on'] == 'ubuntu-latest'
    assert evidence['permissions'] == {'checks': 'write', 'id-token': 'write', 'attestations': 'write'}
    assert 'always()' in evidence['if']
    steps = evidence['steps']
    assert all('run' not in step for step in steps)
    assert not any('checkout' in step.get('uses', '') for step in steps)
    verdict = next(step for step in steps if step.get('id') == 'verdict')
    assert verdict['env']['VERIFY_OUTCOME'] == '${{ needs.verify.result }}'
    for field in ('repository:', 'pull_request:', 'head_sha:', 'command_sha256:', 'scope:', 'result,'):
        assert field in verdict['with']['script']
    assert any(step.get('uses') == 'actions/attest@v4' and step['with']['subject-path'] == '${{ steps.verdict.outputs.path }}' for step in steps)
    check = next(step for step in steps if step.get('name') == 'Publish fixed check')
    assert "name: 'verify'" in check['with']['script']
    assert 'conclusion: verdict.result' in check['with']['script']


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


@pytest.mark.parametrize('exit_code,result', [(1, 'failure'), (0, 'success')])
def test_failed_command_publishes_failure_evidence(tmp_path, exit_code, result):
    """Exercise success and failure verdicts and check publication without GitHub.

    Args:
        tmp_path: Temporary evidence directory.
        exit_code: Verification command exit status.
        result: Expected verdict conclusion.
    """
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    execution = workflow['jobs']['verify']
    command = next(step for step in execution['steps'] if step.get('id') == 'command')
    failed = subprocess.run(command['run'], shell=True, executable='/bin/bash',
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
    subprocess.run(['node', '-e', harness], check=True, env={
        **os.environ, 'RUNNER_TEMP': str(tmp_path), 'VERIFY_COMMAND': f'exit {exit_code}',
        'VERIFY_SCOPE': 'protocol-contract', 'VERIFY_OUTCOME': result,
        'EXPECTED_RESULT': result,
        'GITHUB_RUN_ATTEMPT': '2',
    })
    for action in ('actions/attest@v4', 'actions/upload-artifact@v4'):
        step = next(step for step in steps if step.get('uses') == action)
        assert "steps.verdict.outcome == 'success'" in step['if']
        assert '${{ steps.verdict.outputs.path }}' in step['with'].values()
    caller = yaml.safe_load((ROOT / '.github/workflows/self-test.yml').read_text())
    assert 'failure-canary' not in caller['jobs']
    assert caller['jobs']['inspect']['needs'] == 'verify'
