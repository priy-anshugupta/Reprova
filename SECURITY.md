# Security policy

[Report a vulnerability privately on GitHub](https://github.com/priy-anshugupta/Reprova/security/advisories/new)

Use this private channel if Reprova could expose data, execute code outside the intended environment or let someone tamper with verification results. Please keep details out of public issues, pull requests and workflow logs while the report is under review.

## What to send

- The affected `reprova-cli` version or commit, operating system and runner type.
- Which command or integration you used and what permissions it had. Mention Docker, `--trusted-local`, GitHub Actions, HTTP or MCP when relevant.
- What you expected Reprova to protect, what happened and who could be affected.
- A minimal example using synthetic data, if available. Omit tokens, credentials, personal data and private source, even in a private report.

Sign in to GitHub and use **Security → Report a vulnerability**. If the form is unavailable, [request a private contact](https://github.com/priy-anshugupta/Reprova/issues/new?template=question.yml) with only a request to establish a private channel. Leave out technical details and attachments.

For an incorrect verdict on ordinary inputs, use the [verification issue form](https://github.com/priy-anshugupta/Reprova/issues/new?template=verification.yml). If a malicious change could forge evidence or bypass a trust boundary, use the private channel instead.

## Versions

Include the output of `reprova --version` and identify the affected release from [GitHub](https://github.com/priy-anshugupta/Reprova/releases) or [PyPI](https://pypi.org/project/reprova-cli/). For unpublished builds include the source revision. See the [1.x support policy](docs/Compatibility.md).

## Run comparisons safely

- Treat repositories, patches, test fixtures and runner images as executable code. Use disposable environments without secrets for unfamiliar changes. Docker trials share a kernel with the host. Image builds may download dependencies.
- Use `--trusted-local` only for code you trust with your own account permissions.
- Keep `.reprova/`, report files and API tokens private. Reports can contain source, inputs, outputs and local paths. Share a short, redacted excerpt when reporting a public issue.
- Keep credentials out of jobs that run PR code. Review the base case, selected files and workflow before enabling a CI integration.
- Set `REPROVA_HOME` to a private directory outside unfamiliar checkouts. Use trusted, immutable copies of exported bundles and obtain the manifest digest independently. Keep your own project tests and code review in place. In-process instrumentation cannot establish that hostile code reported its behavior honestly.

See [architecture and trust boundaries](docs/Architecture-review.md) and the [local API guide](docs/Local-API.md) for implementation details.
