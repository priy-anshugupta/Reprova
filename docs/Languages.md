# Language runners

Use the same `reproduce`, `verify`, `replay` and `inspect` commands for every language. A case selects one language and one test framework. Omitting the language selects Python. The first framework in each row is the default.

| Case language | Framework values | Default Docker image | Example |
| --- | --- | --- | --- |
| `python` | `pytest` | `reprova-runner:local` | [Keyword arguments](examples/keyword/case.json) |
| `typescript` | `vitest`, `jest`, `node` | `reprova-node:local` | [Typed function](examples/languages/typescript/case.json) |
| `javascript` | `node`, `jest`, `vitest` | `reprova-node:local` | [Named export](examples/languages/javascript/case.json) |
| `go` | `go` | `reprova-go:local` | [Package function](examples/languages/go/case.json) |
| `java` | `junit` | `reprova-java:local` | [Static method](examples/languages/java/case.json) |

[Open the offline comparison](examples/languages/index.html) to see the eight verification decisions and their recorded evidence.

## Build the runners

Run these from the project root with Linux containers enabled. Build the base first, then the profiles you need. The build downloads tools. Each trial runs offline with a read-only case mount, a fresh scratch directory and an unprivileged user. Go uses a separate executable scratch mount for compiled test binaries. The new profiles require Docker. Use reviewed repositories and trusted runtime images.

~~~sh
uv sync --locked
docker build -t reprova-runner:local runner
docker build -t reprova-node:local runner/node
docker build -t reprova-go:local runner/go
docker build -t reprova-java:local runner/java
~~~

## Try a complete review

~~~sh
uv run reprova doctor --case docs/examples/languages/typescript/case.json
uv run reprova reproduce --case docs/examples/languages/typescript/case.json
uv run reprova verify --case docs/examples/languages/typescript/case.json --patch docs/examples/languages/typescript/correct.diff
uv run reprova verify --case docs/examples/languages/go/case.json --patch docs/examples/languages/go/partial.diff
uv run reprova verify --case docs/examples/languages/java/case.json --patch docs/examples/languages/java/broken.diff
uv run reprova verify --case docs/examples/languages/javascript/case.json --patch docs/examples/languages/javascript/correct.diff
~~~

Every directory contains the same three variants. The original function ignores the fee. The correct patch adds it exactly once and exits 0. The partial patch passes the reported example but fails the companion check and exits 1. The broken patch contains a syntax error and exits 3. Run the commands separately if your shell stops on a nonzero exit.

For replay, use the run ID printed by the successful TypeScript verification.

~~~sh
uv run reprova export RUN_ID --out typescript-evidence
uv run reprova replay typescript-evidence --repo docs/examples/languages/typescript --patch docs/examples/languages/typescript/correct.diff
~~~

Reprova seals the checks, worker bytes, source hashes, image ID and generated test bytes. Rebuilding an image can change its ID. Preserve the original image for replay. The runner rejects missing or unexpected test names. A skip, failed build or unrelated exception cannot establish reproduction.

## Bring your own tests

List every required source, test and supported companion file in `files`. Limit `source` to editable production code. For an existing test, replace a generated call with a `node` and a specific failure-message substring. Include a separate passing control.

~~~json
{
  "id": "fee",
  "role": "primary",
  "node": "billing.test.ts::adds fee",
  "failure": "fee missing",
  "rule": "Adding a fee increases the bill"
}
~~~

| Framework | Tested selector and scope |
| --- | --- |
| Node Test | `billing.test.js::TestFee` with top-level tests and Node assertions |
| Jest and Vitest | `billing.test.ts::TestFee` with exact full titles. Register every test in each selected file. |
| Go | `billing_test.go::TestFee` with top-level test functions and test-file diagnostics |
| JUnit Jupiter | `BillingTest.java::testFee` with ordinary no-argument test methods and JUnit assertions |

Use JS and TS filenames ending in `.test.js`, `.spec.js`, `.test.ts` or `.spec.ts`. Avoid duplicate titles, dynamic tests, nested Node suites, parameterized JUnit methods and custom test configuration. Reprova runs selected files with fixed commands. Java uses javac and the JUnit Platform console. Go uses `go test -json` with module downloads disabled. The Node image includes Node 22, TypeScript, Jest and Vitest. Jest and Node Test use CommonJS output for TypeScript. Vitest runs a separate TypeScript check first.

For projects relying on strict TypeScript inference, set `"typescript_strict": true` in the case. This adds `--strict` to the fixed compiler command for Node Test, Jest or Vitest. The default remains unchanged. Reprova records this choice in the case seal. It does not load project plugins or arbitrary tsconfig files.

Base images target self-contained modules. To use packages, [prepare a dependency image](Dependencies.md) with npm, Go modules, a flat Maven POM or a Gradle lockfile. Declare the manifests in `files` and keep them out of `source`. Run `reprova doctor --case prepared.json` to check the image and manifest fingerprint before verification. Custom build scripts and arbitrary framework configs are outside these profiles.

## Generate checks and inspect impact

Reviewed JSON calls support positional arguments in each native language. Use a dotted path to a named JS or TS export, a root Go package function, or a Java static method.

Since 1.0, every generated native call records its actual return value in a per-check file. The coordinator requires the recorded comparison and framework outcome to agree. Missing, malformed or oversized observations block the comparison. The limit is 65,536 bytes per encoded value. The runner and tested code share a process, so use trusted code and disposable runners.

| Profile | Generated values |
| --- | --- |
| JS and TS | JSON values with safe integer identity. Unsupported results include undefined, NaN, infinities, negative zero, sparse arrays and objects that lose information when encoded. |
| Go | The Linux profile uses 64-bit `int`, `float64`, UTF-8 strings and booleans. Floating-point observations retain their type and sign of zero. |
| Java | Integer literals must fit the signed 32-bit range. Results support `Integer`, finite `Double`, `String` and `Boolean`, including corresponding primitives. Java method invocation conversions still apply. |

Use supplied tests for narrower numeric parameters, overload-sensitive calls, structured Go or Java types, exceptions and external dependencies. Preserve the original package and runner for pre-1.0 native evidence. New worker and generated test digests can prevent cross-version replay.

To exercise all five profiles in one run, see the [suite example](Compatibility.md#multi-language-suites).

~~~sh
uv run reprova draft --language typescript --framework vitest --repo docs/examples/languages/typescript --file billing.ts --issue issue.md --model qwen3:1.7b --out proposal.json
~~~

Supply an issue with concrete actual, expected, control and companion values. Drafting looks for simple named exports, exported Go functions and public static Java methods using Tree-sitter syntax trees. Review each proposal before approval. Native drafting checks the image and defers compilation to the isolated trial. Python-only features include keyword arguments, local execution and automatic selection of existing follow-up tests.

Use `reprova strength --case CASE.json --patch CHANGE.diff --limit 5` to run a bounded mutation screen. Each trial changes one supported operator on the patched code. Inspect surviving mutants for missing assertions. A surviving change can also be equivalent. The diagnostic leaves the original verdict unchanged.

Built-in impact hints follow relative JS imports, same-directory Go tests and Java class-name references. Native comparisons report changed line ranges. Optional CodeAtlas retrieval and impact planning depend on its installed parsers. Neither search results nor impact hints change the decision.

## Run the integration suite

Build all three profile images first. In PowerShell run the following commands.

~~~powershell
$env:REPROVA_TEST_LANGUAGES = "1"
uv run pytest tests/test_languages.py -q
~~~

The GitHub workflow builds one profile per matrix job. The coordinator also supports existing Python cases and keeps their prior seal format.
