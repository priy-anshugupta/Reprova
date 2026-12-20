# Preparing dependencies for offline verification

A case has one language, an explicit list of files, and a smaller list of production files that a patch may change. Keep the dependency manifests in `files` only. Reprova rejects a patch that changes them. Python projects can continue using an existing reviewed image.

## Run an example

From the project root, build the base and the Node profile once. Use [the other profile commands](Languages.md) for Go and Java.

~~~sh
uv sync --locked
docker build -t reprova-runner:local runner
docker build -t reprova-node:local runner/node
uv run reprova prepare --case docs/examples/dependencies/npm/case.json
uv run reprova prepare --case docs/examples/dependencies/npm/case.json --build --out npm-ready.json
uv run reprova doctor --case npm-ready.json
uv run reprova verify --case npm-ready.json --patch docs/examples/dependencies/npm/correct.diff
uv run reprova strength --case npm-ready.json --patch docs/examples/dependencies/npm/correct.diff --limit 3
~~~

The first `prepare` previews the exact manifest hashes, profile key and image tag locally. The second builds a local Docker image and writes a new case file pointing to the original repository. Choose a fresh output path. The original case and checkout stay unchanged. Reusing a prepared case requires the matching image in Docker.

Only the explicit build step needs package registry access. Docker receives a temporary build context with the selected manifests or generated dependency declarations. Source and test files stay out of that context. Review package names and versions before requesting a build. This process contacts public registries and can disclose package coordinates. Do not use it for private projects that require credentials or confidential package names.

## Supported profiles

| Example | Declare in files | How the profile works |
| --- | --- | --- |
| [npm](examples/dependencies/npm/case.json) | package.json and package-lock.json | One package with a v2 or v3 lockfile. Public registry tarballs must have integrity values. npm ci skips lifecycle scripts. The example imports ms. |
| [Go](examples/dependencies/go/case.json) | go.mod and go.sum | Downloads modules through the Go proxy, verifies the module cache, and rejects changes to the two input files. The example uses google/uuid. |
| [Maven](examples/dependencies/maven/case.json) | pom.xml | Reads a flat dependency list with fixed versions, including simple project version properties. Generates a separate POM for the dependency plugin. The example imports Commons Lang. |
| [Gradle](examples/dependencies/gradle/case.json) | gradle.lockfile | Reads locked coordinates and resolves exactly the listed artifacts from Maven Central via a generated Gradle task. Include the whole runtime dependency closure. The example imports Commons Lang. |

Maven and Gradle use the same Java runner. Both run Java tests with javac and JUnit Jupiter. Repository-provided build scripts and wrappers are not executed. Multi-module builds, workspace links, alternate registries, code generation, Android, native npm install scripts and Go replace directives are outside these profiles. Use a reviewed custom image and a source-only case for projects with additional setup.

## Reproducibility and troubleshooting

- The profile key binds the manifest bytes, dependency recipe and build inputs. A changed lockfile, including a newline change, requires a new preparation. Changing source alone does not invalidate the dependency profile.
- Each comparison checks the profile label and seals the actual Docker image ID. Preserve that image for replay. A tag or dependency coordinate alone cannot guarantee a byte-identical rebuild.
- If preparation fails, inspect the package manager output. Correct the reviewed manifest or install the required base profile before retrying. Do not generate a new lockfile during verification.
- Run the four integration tests with `REPROVA_TEST_DEPENDENCIES=1` after building the four example profiles. See [the validation notes](Validation.md) for the tested scope.
