# verify-workflow

Public client-side verification protocol. Call `.github/workflows/verify.yml`
from a `pull_request` workflow using a reviewed full commit SHA:

```yaml
permissions:
  contents: read
  checks: write
  id-token: write
  attestations: write
jobs:
  verify:
    uses: saharkit/verify-workflow/.github/workflows/verify.yml@<full-commit-sha>
    with:
      runner: ubuntu-latest
      command: make verify
      scope: full
```

Inputs: `runner` is a Linux runner label; `container` is an optional image;
`command` is a bash command; `scope` is a caller-defined string. Runners need
bash and the prerequisites for JavaScript actions; containers must provide them.
The command runs against the exact PR head, including for draft PRs, with a
60-minute job limit. The command is intentionally executable caller input.

The `result` output is `success` or `failure`. `verify-verdict.json` in the
`verify-verdict` artifact contains schema version, repository, PR number, head
SHA, SHA256 of the exact UTF-8 command, scope, result, run ID and attempt.
A failed command still produces evidence and a failing fixed check named
`verify`, then fails the job. Setup/cancellation/infrastructure failures do not
promise a verdict. Require the workflow job as well as the fixed check.

The verdict is attested inside the reusable workflow using OIDC. Consumers must
verify its digest, signer workflow and signer commit, caller build config,
repository, scope, command digest and exact PR head. Attestation is provenance,
not a guarantee that a caller-selected command is meaningful. See
[GitHub artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations).

The self-test caller verifies the certificate signer at the workflow commit,
caller build config and matching check through GitHub. It runs full verification
on draft PRs. Fork PR tokens normally lack write/OIDC permissions: these runs
fail closed; use an appropriately authorized caller venue. Do not use
`pull_request_target` to execute untrusted PR code with privileged credentials.
This repository holds no engine code, client registry or credentials.

Local contract check: `pytest tests/test_verify_workflow_contract.py` (pytest and
PyYAML required). This checks wiring; live certificate evidence comes from the
self-test caller, not local tests.
