# Unreal Release Guardian

Compare two Unreal Engine Automation reports before a release. Find new failures, tests that stopped running, extra warnings and slower passing tests. No engine install or third-party packages required. Runs offline with Python 3.10 or later.

## Try the sample

Both sample builds have five tests and one failure. A failure count alone would miss the broken boarding test and the missing storage test.

~~~sh
python unreal_release_guardian.py examples/baseline.json examples/candidate.json --strict
~~~

~~~text
Baseline 5 | Candidate 5 | Added 1
New failures (1)
  Harbor.Dock.Board  [Success -> Fail]
Recovered (1)
  Harbor.Dock.Exit  [Fail -> Success]
Missing (1)
  Harbor.Storage.Save  [Success -> Absent]
Newly skipped (1)
  Harbor.Sailing.Steer  [Success -> Skipped]
More warnings (1)
  Harbor.Storage.Load  [0 -> 2]
Slower (1)
  Harbor.Sailing.Rejoin  [2s -> 5s]
BLOCK | New failures, Missing, Newly skipped, More warnings, Slower
~~~

The sample deliberately exits with **1**. To see a passing comparison, use the baseline for both arguments.

## Compare your own runs

Use the output directory from an Unreal Automation run with the [report export option](https://dev.epicgames.com/documentation/en-us/unreal-engine/run-automation-tests-in-unreal-engine). Give the tool each directory or its index.json file, earlier run first. Compare the same platform, configuration and filter.

~~~sh
python unreal_release_guardian.py reports/last-good reports/candidate --strict --json > changes.json
~~~

For a test suite split across workers, add as many disjoint reports per side as needed. A test may move between workers.

~~~sh
python unreal_release_guardian.py old/group1 new/group1 --baseline-shard old/group2 --candidate-shard new/group2 --strict
~~~

| Exit | Meaning |
| --- | --- |
| 0 | No blocking changes. Both modes allow a previously failing test to fail again. |
| 1 | A new failure or an incomplete candidate test. Strict mode also blocks missing or newly skipped tests, increased warning counts and slowdowns. |
| 2 | Bad arguments, an unreadable report, ambiguous test identities or unsupported data. |

Use strict mode for coverage checks. The default mode allows a smaller candidate suite. For an absolute zero-failure policy, also require an empty known_failures list in the JSON findings.

## What counts as a change?

- Each input needs a nonempty tests array. Identity is the exact fullTestPath. Duplicate paths within either side are rejected. Keep retries and platform runs separate.
- Supported states are Success, Fail, Skipped, NotRun and InProcess. The last two indicate incomplete tests. Only a Fail followed by Success counts as a recovery.
- The comparison uses individual results, ignoring top-level totals. A successful test reporting errors is rejected. Omitted error and warning counts default to zero.
- A slower test must pass twice, take at least twice as long and add at least one second. Change both thresholds with e.g. --factor 1.5 --min-added 3. Missing durations and zero baseline durations are excluded. Recheck outliers on comparable hardware before drawing conclusions.
- JSON includes sorted paths for additions, the blocking categories and per-category findings. Tests can appear in multiple categories. It omits logs, screenshots and device records. Test names may still be private.

## Reproduce the benchmark

~~~sh
python benchmark.py
python -m unittest -v
~~~

The benchmark writes two synthetic reports with 10,000 tests each and introduces 100 failures in the second. It times file reads, parsing and comparison over seven runs. A Windows 11 run on Python 3.14.2 recorded a median of **53.3 ms**. Fixture generation and output rendering are excluded. Local timing depends on hardware, cache and system load.

The examples are synthetic. The reader has also been checked against a UE6 editor automation export. For JUnit XML, see [Release Test Diff](https://github.com/Yidini/release-test-diff).

[MIT license](LICENSE)
