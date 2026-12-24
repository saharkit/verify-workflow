# verify-workflow

Public client-side verification protocol. Call `.github/workflows/verify.yml`
from a workflow dispatched on the caller default branch using a reviewed full commit SHA:

```yaml
permissions:
  contents: read
  pull-requests: read
  checks: write
  id-token: write
  attestations: write
jobs:
  verify:
    uses: saharkit/verify-workflow/.github/workflows/verify.yml@<full-commit-sha>
    with:
      head_sha: ${{ inputs.head_sha }}
      runner: ubuntu-latest
      command: make verify
      scope: full
```

Inputs: required `head_sha` is an immutable 40-hex SHA identifying exactly one
open PR head in the caller repository (drafts included). Unassociated, stale,
closed and ambiguous heads are refused before checkout or verification.
The PR must target the repository's default branch; a PR into any other branch
is refused, so its base cannot be chosen by retargeting. The checkout carries
full history (`fetch-depth: 0`), and the verification command receives
`CI_BASE_SHA`: the 40-hex PR base SHA GitHub reports for that PR, which is the
default-branch commit the PR was last compared against, not the merge base. A
command that needs the merge base computes it with
`git merge-base "$CI_BASE_SHA" HEAD`. The base is asserted present in the
checkout before the command runs. The attested verdict does not record the
base: its schema is version 1 and consumers decode its fields exactly.
`runner` is a Linux runner label; `container` is an optional image;
`command` is a bash command; `scope` is a caller-defined string. Runners need
bash and the prerequisites for JavaScript actions; containers must provide them.
`setup_uv` is an optional boolean (default `false`); enabling it installs uv
after checkout and before the verification command. `python_version` is an
optional string (default empty), passed to setup-uv's `python-version` input
when `setup_uv` is enabled. For example, pass `setup_uv: true` and
`python_version: "3.14"` to install uv and Python 3.14. With neither input,
the setup step is skipped; `python_version` alone does not enable setup.
When enabled, the job explicitly allows Python downloads, installs the interpreter
under `runner.temp/uv-python`, and exports `UV_PYTHON_DOWNLOADS`,
`UV_PYTHON_INSTALL_DIR`, and `UV_PYTHON` for the verification command. A probe
prints the selected interpreter's version before verification runs.
`install_command` optionally runs a bash installation command after Python setup
and before verification. When empty (the default), authentication and installation
are skipped and the `verify` execution job retains only `contents: read`.
When set, the mutually exclusive `verify_install` execution job runs instead; supply `gcp_workload_identity_provider` and
`gcp_service_account` (strings defaulting to empty) and grant `id-token: write`
in the caller. The pinned Google auth action uses Workload Identity Federation
to mint an access token without creating a credentials file or exporting Google
environment variables. `install_token_env` defaults to `INSTALL_TOKEN` and must
be a shell environment variable name. Only the install step receives the token
under that name; it is not written to `GITHUB_ENV`. For example:

```yaml
      gcp_workload_identity_provider: projects/123/locations/global/workloadIdentityPools/pool/providers/github
      gcp_service_account: installer@example.iam.gserviceaccount.com
      install_token_env: UV_INDEX_PRIVATE_PASSWORD
      install_command: uv sync --frozen
```

The caller selects the provider, account, and command; configure the GCP trust
policy to authorize only intended callers and reviewed code. Installation failure
fails verification and prevents the verification command from running.

The command runs against the exact PR head, including for draft PRs, with a
60-minute job limit. The command is intentionally executable caller input.

The `result` output is `success` or `failure`. `verify-verdict.json` in the
`verify-verdict-<scope>` artifact contains schema version, repository, PR number, head
SHA, SHA256 of the exact UTF-8 command, scope, result, run ID and attempt.
A failed command still produces evidence and a failing fixed check named
`verify`; the execution job remains failed. Setup/cancellation/infrastructure failures do not
promise a verdict. Require the workflow job as well as the fixed check.

Only the authenticated execution path has `id-token: write`; the default execution
path has only `contents: read`, even when the caller grants OIDC for evidence.
Evidence uses the selected execution job result, including failures; the skipped
path does not suppress publication. The caller still grants OIDC and attestation
permissions for the separate evidence job. A separate
GitHub-hosted evidence job never checks out or executes PR code. It constructs
metadata from a separate read-only PR-association job and takes the result from the completed execution job,
without consuming execution-job files or outputs. Checkout uses the validated
SHA and asserts HEAD before executing the command. The caller default-branch
ref remains the certificate build-config identity even when testing a PR head. Use ephemeral caller runners
to prevent PR code persisting into later jobs on caller infrastructure.

The verdict is attested inside the reusable workflow using OIDC. Consumers must
verify its digest, signer workflow and signer commit, caller build config,
repository, scope, command digest and exact PR head. Attestation is provenance,
not a guarantee that a caller-selected command is meaningful. See
[GitHub artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations).

The self-test caller verifies the certificate signer at the workflow commit,
caller build config and matching check through GitHub. It runs full verification
on draft PRs. A local behavioral test executes the evidence scripts with success
and failure execution-job statuses and checks the verdict, attestation subject,
artifact and fixed check publication. The PR caller publishes only its full
verification verdict, so a canary cannot overwrite its fixed check. Fork PR tokens normally lack write/OIDC permissions: these runs
fail closed; use an appropriately authorized caller venue. Do not use
`pull_request_target` to execute untrusted PR code with privileged credentials.
This repository holds no engine code, client registry or credentials.

Local contract check: `pytest tests/test_verify_workflow_contract.py` (pytest and
PyYAML required). This checks wiring; live certificate evidence comes from the
self-test caller, not local tests.
