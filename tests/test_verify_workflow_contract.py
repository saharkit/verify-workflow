"""Pin the public protocol wiring without pretending to issue certificates locally."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_reusable_protocol_contract():
    """Catch lost input, head binding, failure evidence, or permission wiring (L1)."""
    workflow = yaml.safe_load((ROOT / '.github/workflows/verify.yml').read_text())
    call = workflow[True]['workflow_call']
    assert set(call['inputs']) == {'runner', 'container', 'command', 'scope'}
    assert workflow['permissions'] == {'contents': 'read', 'checks': 'write', 'id-token': 'write', 'attestations': 'write'}
    job = workflow['jobs']['verify']
    assert job['runs-on'] == '${{ inputs.runner }}'
    assert job['container'] == '${{ inputs.container || null }}'
    steps = job['steps']
    checkout = next(step for step in steps if step.get('uses', '').startswith('actions/checkout@'))
    assert checkout['with']['ref'] == '${{ github.event.pull_request.head.sha }}'
    assert checkout['with']['persist-credentials'] is False
    command = next(step for step in steps if step.get('id') == 'command')
    assert command['continue-on-error'] is True
    assert '$VERIFY_COMMAND' in command['run']
    assert 'inputs.command' not in command['run']
    verdict = next(step for step in steps if step.get('id') == 'verdict')
    for field in ('repository:', 'pull_request:', 'head_sha:', 'command_sha256:', 'scope:', 'result,'):
        assert field in verdict['with']['script']
    assert any(step.get('uses') == 'actions/attest@v4' and step['with']['subject-path'] == '${{ steps.verdict.outputs.path }}' for step in steps)
    check = next(step for step in steps if step.get('name') == 'Publish fixed check')
    assert "name: 'verify'" in check['with']['script']
    assert 'conclusion: verdict.result' in check['with']['script']
    assert steps[-1]['run'] == 'exit 1'


def test_self_test_identity_and_draft_composition():
    """Catch omitted real identity/check inspection or draft event coverage (L6)."""
    workflow = yaml.safe_load((ROOT / '.github/workflows/self-test.yml').read_text())
    assert 'converted_to_draft' in workflow[True]['pull_request']['types']
    assert workflow['jobs']['verify']['uses'] == './.github/workflows/verify.yml'
    text = (ROOT / '.github/workflows/self-test.yml').read_text()
    for required in ('--signer-workflow', '--signer-digest', 'buildConfigUri', 'checks.listForRef', 'check.conclusion === verdict.result'):
        assert required in text
    assert 'draft ==' not in text and '!github.event.pull_request.draft' not in text
