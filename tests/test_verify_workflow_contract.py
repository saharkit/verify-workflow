"""Pin the public protocol wiring without pretending to issue certificates locally."""
from pathlib import Path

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
    assert 'draft ==' not in text and '!github.event.pull_request.draft' not in text


def test_failed_command_publishes_failure_evidence():
    """Pin the live failing-command canary and its evidence inspection."""
    workflow = yaml.safe_load((ROOT / '.github/workflows/self-test.yml').read_text())
    canary = workflow['jobs']['failure-canary']
    assert canary['uses'] == './.github/workflows/verify.yml'
    assert canary['with']['command'] == 'exit 1'
    inspect = workflow['jobs']['inspect']
    assert inspect['needs'] == ['verify', 'failure-canary']
    assert 'always()' in inspect['if']
    assert {'scope': 'failure-canary', 'result': 'failure'} in inspect['strategy']['matrix']['include']
    script = inspect['steps'][-1]['with']['script']
    assert "process.env.CANARY_JOB_RESULT !== 'failure'" in script
    assert 'verdict.result !== process.env.EXPECTED_RESULT' in script
    assert 'check.conclusion === verdict.result' in script
    assert 'certificate.buildConfigURI === expectedCaller' in script
    assert 'certificate.buildSignerURI === expectedSigner' in script
