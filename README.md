# PatchCross

**A pull request changes the code and the tests. Would the old tests still pass?** PatchCross swaps the original and proposed pytest suites between two Git revisions. It shows which assertions catch the bug and which failures disappear when the tests change.

[中文快速开始](README.zh-CN.md) · [Download the offline demo](https://github.com/Orange-Kirk/PatchCross/releases/download/v0.1.0/patchcross-demo.html) · [Why four runs?](docs/field-notes.md) · [GitHub Actions](examples/review.yml)

![The proposed suite is green. The original shipping test fails on the new code because the test amount changed from 50 to 51.](docs/review.png)

## Quick start

Use Python 3.11 or later and Git. In a fresh virtual environment with your project's test dependencies, run the following from a **trusted** repository on your patch branch.

```sh
python -m pip install https://github.com/Orange-Kirk/PatchCross/releases/download/v0.1.0/patchcross-0.1.0-py3-none-any.whl
patchcross verify --base main
```

Open `.patchcross/report.html` to explore the results. The same folder contains a Markdown summary for code review and a JSON record. PatchCross works locally with no model, server or telemetry. Tests execute with your user permissions. Read [Trust and scope](#trust-and-scope) before running unfamiliar code.

## See a green build hide a regression

Suppose orders of 50 or more ship free. A patch fixes the fee for an empty cart. It also changes `>= 50` to `> 50` and nudges the test order from 50 to 51. The proposed suite is green. Customers ordering exactly 50 now pay shipping.

| Code | Original tests | Proposed tests |
| --- | ---: | ---: |
| Base | 2 of 2 pass | 2 of 3 pass |
| Head | **1 of 2 passes** | 3 of 3 pass |

The empty-cart assertion fails on the original code and passes on the patch. The old boundary test fails on the patch. Both facts belong in the review.

To try it without your own project, download the [source](https://github.com/Orange-Kirk/PatchCross/archive/refs/tags/v0.1.0.zip), unpack it and run these commands from its root in a fresh virtual environment.

```sh
python -m pip install .
python examples/checkout_demo.py
```

Open `.patchcross/demo/report.html`. The demo makes its own temporary Git history. It succeeds when the verifier asks for review. The raw verifier would exit 1.

## Review your own fix

Commit your work on a branch first. Use a clean environment without an editable install of the project under test. The default head is `HEAD`. PatchCross uses the unique merge base of the two revisions, so unrelated commits on the base branch do not enter the comparison. It reads tracked Git blobs into temporary copies, leaving your checkout, index and uncommitted edits alone. Add `.patchcross/` to your ignore file or choose a separate output directory.

```sh
patchcross verify --repo ../project --base origin/main --head fix/shipping \
  --tests tests --select tests/test_cart.py --repeat 2 --timeout 90 --out reviews/cart
patchcross gallery reviews/cart/report.json another/report.json --lang zh --out reviews.html
```

- `--tests` names the repository-relative test directory to exchange, including test fixtures and deletions. Use forward slashes. Only put tests and their support files there.
- `--select` limits discovery to a path or pytest node under that directory. Repeat it for multiple targets. Its path must make sense for both suites. A new test file should usually be selected through its parent directory.
- `--repeat` runs each cell 1 to 10 times. A different outcome, failure location, exception type or set of cases in any repeat needs investigation. Default 1. Timeouts are per attempt.
- `--keep-logs` retains raw log files with one file per attempt. `--include-test-diff` embeds a preview of the test directory diff, capped at 64 KB, in JSON and HTML. Both are off by default.
- `--label` sets a display name for reviewing several reports together. HTML supports English and Chinese. The command in the report uses POSIX quoting.
- `report.md` summarizes up to 20 changed or noteworthy cases. `report.json` and `report.html` cover all collected cases. To see an exception type and its recorded location, expand a test in the HTML.

## What an exit code tells you

| Exit | Result | Meaning |
| ---: | --- | --- |
| 0 | `verified` | At least one proposed test failed with an assertion inside the test directory during the call phase on base and passed on head. The original suite stayed green, the proposed suite passed on head, and there were no missing controls or unresolved cases. |
| 1 | `review` | Look at an original test that broke, a removed test, a failure already on base or an outstanding failure. An intentional change can also produce this result. |
| 1 | `not_reproduced` | All runs completed, but no proposed assertion demonstrated the fix. |
| 2 | `inconclusive` or input error | A skip, expected failure, exception, collection error, inconsistent run, timeout, missing data, changed test settings or invalid input blocked a conclusion. Input errors may occur before any report is written. |

**Read the assertions.** Matching uses pytest node IDs. A rename can look like a removal and an addition. An unrelated assertion can also fail on base. A verified result describes the selected cases in the current environment. It cannot establish intent, adequate coverage or readiness to merge.

## Trust and scope

- Tests run as your user. Each attempt gets fresh source, home and temporary directories, an environment allowlist, and the same Python interpreter. PatchCross omits ordinary inherited tokens and disables third-party pytest plugin autoload. Explicitly configured plugins and project code still run.
- A Python audit hook blocks common outbound socket operations except local loopback. A blocked attempt makes the comparison inconclusive. Native libraries, external processes, local services and absolute filesystem paths remain accessible. **Use a disposable isolated runner for code you do not trust.** Do not run unreviewed fork code with credentials or under `pull_request_target`. See [GitHub's secure-use guidance](https://docs.github.com/en/actions/reference/security/secure-use).
- Review output before sharing. File names, parametrized node IDs, repository labels, logs and diffs can contain private values. Only the explicit log option retains stdout and tracebacks. Reports are unsigned local observations.
- Version 0.1 supports one Python test directory, a flat package or a `src/` layout and a single compatible dependency set. Both commits need local objects. Snapshots omit Git metadata and checkout filters. Symlinks, submodules, unsafe paths and case collisions are rejected. Tests requiring a Git checkout, generated untracked assets or different dependencies per commit need a different setup.
- Changes to pytest configuration files or `conftest.py` outside the exchanged tree trigger review via an inconclusive result, even when the change is only packaging metadata. The rest of the repository comes from the chosen code revision.

## GitHub Actions

The [composite action](action.yml) runs the verifier with the runner's Python, writes the Markdown report to the step summary and preserves the verifier exit code. Copy the [manual workflow](examples/review.yml) to `.github/workflows/review.yml`, adapt the dependency installation and run it on a trusted branch. It uses read-only repository permissions and full history. The action never posts PR comments. For production workflows, pin a reviewed commit of the action.

## Development

```sh
python -m pip install . ruff
python -m pytest -q
ruff check .
ruff format --check .
```

[MIT license](LICENSE). [Contributions and bug reports](CONTRIBUTING.md) are welcome. PatchCross was built with assistance from OpenAI Codex.
