# Why try four runs?

[Bluefin's proposal](https://github.com/ublue-os/bluefin/discussions/4726) asks whether CI can demonstrate that a reproducer fails on the original system. [SWE-bench issue 684](https://github.com/SWE-bench/SWE-bench/issues/684) describes the different problem of a skipped test being treated as a failed one. These are examples of review problems, not evidence of demand for a particular implementation.

Several tools already compare revisions. [PatchProof](https://github.com/JayadityaVetsa/PatchProof) documents per-test evidence and full-suite checks. [testdelta](https://github.com/mertdotdev/testdelta) tests patched tests on two Git worktrees. [delivery-verifier](https://github.com/clean99/delivery-verifier) documents fail-closed runners. [goalline](https://github.com/intikhab49/goalline) explicitly replays old tests on new code. PatchCross tries a small, pytest-specific design. It presents both directions and their controls on a single offline page, and calls out ambiguity.

## Pilot runs

These are development observations from local Git snapshots. Each cell ran twice on Linux with Python 3.12 and pytest 8.4.2. The host projects did not evaluate or endorse this tool.

| Change | Scope | What the replay showed |
| --- | --- | --- |
| [Linkguard #86](https://github.com/Aws-Abdulsattar/Linkguard/pull/86) | All 75 original and 79 proposed tests | Four assertions failed on base and passed on head. All original tests still passed. |
| [Genealogy Engine #311](https://github.com/pavelzbornik/genealogy-engine/pull/311) | Only `tests/test_engine_merge.py` | Two cases caught a relationship ordering bug. Two more new cases passed on both versions. All 44 original cases in this file still passed. |
| [Earthlapse #37](https://github.com/supremeinferno/earthlapse/pull/37) | Only `tests/test_place.py` | The date-line case reproduced. Two cache fixtures use version-specific keys. Cross-running them triggered outbound lookup attempts, so the protected replay reports insufficient evidence. |

The Earthlapse example changed the design. In the first prototype, swapping the fixtures caused two synthetic place names to reach the public geocoder on cache misses. The Python audit hook in this release intercepted the same attempts on replay. It covers common Python socket operations. Subprocesses and native code can still make requests.

## What would make the next release worthwhile?

Try the report on one fix you already understand. Did the old suite uncover something your current CI missed? Was any warning misleading? Would you ask the next contributor for the same report? A repeat request from a maintainer would be a better reason to add more runners than simply counting generated reports.
