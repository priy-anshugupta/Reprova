# Release Reprova CLI

**Only a new version tag requests publication.** Pushing a branch runs CI. Manually running [Publish Reprova CLI](../.github/workflows/publish.yml) tests the distribution and skips both publishing jobs, even when the selected ref is a tag.

The initial [0.1.0a1 alpha](https://github.com/priy-anshugupta/Reprova/releases/tag/v0.1.0a1) is featured as Latest on GitHub for sidebar visibility. Its PyPI version is still an alpha. Future alpha, beta and release candidate tags use the normal prerelease flag. GitHub groups generated notes using [pull request labels](../.github/release.yml).

## Prepare and rehearse

1. Choose a new PyPI version. Use three numbers with an optional numbered `a`, `b` or `rc` suffix. Examples include `0.1.0a2`, `0.1.0b1`, `0.1.0rc1` and `0.1.0`. The first three create GitHub prereleases.
2. Update the version and the documentation URL in `pyproject.toml`. Check the development status classifier. Update install pins and tag links in `PACKAGE.md` and `README.md`, including the badge and release stage. Keep historical results labeled with the version actually tested.
3. Run `uv lock` and `uv run --locked pytest -q tests/test_release_metadata.py`. Review the changes, merge into `main` and wait for CI.
4. Rehearse from the repository with the GitHub CLI. This creates a workflow artifact only.

```sh
gh workflow run publish.yml --ref main
gh run list --workflow publish.yml --limit 3
```

Open the rehearsal on GitHub. Check the commit, version, hashes and test results. The `publish` and `release` jobs must show as skipped.

## Publish intentionally

**The tag push below publishes publicly.** Replace `VERSION` with the exact version in the reviewed commit. Verify the commit on `origin/main` before tagging. Never move or reuse a published tag.

```sh
git fetch origin --tags
git log -1 origin/main
git tag -a vVERSION origin/main -m "Reprova VERSION"
git push origin refs/tags/vVERSION
```

The workflow checks that the tagged commit belongs to the history of `main` and that the tag matches the distribution metadata. It runs the [CI suite](../.github/workflows/test.yml), audits the Python lockfile and bundled Node runner, builds the wheel from the source distribution, checks both files with Twine and tests the installed CLI in Docker. High or critical npm findings block the build. Inspect lower-severity findings as part of the release review.

Only the isolated upload job gets an OIDC token. The GitHub `pypi` environment allows matching version tags, with no branch deployments. PyPI trusts `priy-anshugupta/Reprova`, workflow `publish.yml`, environment `pypi`. Keep tag creation restricted to trusted maintainers. No PyPI API key is required.

After upload, a separate job checks both file digests against PyPI and attaches the same files to a GitHub release with generated notes. Check the public files and install the exact version in a fresh environment.

## Recovery

Run `python scripts/check_distributions.py dist` on the reviewed build. The checker compares the release inventory, package name, version, classifiers and packaged source bytes. For a local version-specific directory, substitute `dist/1.0.0`. To compare a saved response from the registry's version JSON endpoint, add `--registry-json PATH`. Use the exact original build artifacts. The checker has no upload capability.

| Result | Next step |
| --- | --- |
| `MATCH` | Both digests match. If the GitHub release is missing, recover that job separately. |
| `PARTIAL` | Inspect the one uploaded file and keep the original archive pair. Resolve the missing artifact with the release maintainer. |
| `NO_FILES` | Confirm the project, version and registry state before considering an upload. |
| `CONFLICT` or `WRONG_RELEASE` | Stop. Reconcile the version, file inventory and checksums. Never overwrite a published artifact. |

- If validation fails, inspect the tag, version, lockfile, links and test logs. Correct the source on `main` and choose a fresh version for corrected builds.
- If an upload fails, inspect PyPI before retrying. Published filenames cannot be overwritten. Never substitute a rebuilt artifact for an uploaded file.
- If PyPI succeeded and the GitHub release failed, check for an existing draft or release. If none exists, rerun only the failed job with the original artifacts. If a draft exists, reconcile its downloads with the verified PyPI files before completing it. Do not republish to PyPI.
