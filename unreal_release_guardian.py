"""Compare Unreal Automation index.json exports without importing engine modules."""

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path


STATES = {"Success", "Fail", "Skipped", "NotRun", "InProcess"}
INCOMPLETE = {"NotRun", "InProcess"}
LABELS = {
    "new_failures": "New failures",
    "known_failures": "Known failures",
    "recovered": "Recovered",
    "missing": "Missing",
    "newly_skipped": "Newly skipped",
    "incomplete": "Incomplete",
    "more_warnings": "More warnings",
    "slower": "Slower",
}
STRICT = {"missing", "newly_skipped", "more_warnings", "slower"}


@dataclass(frozen=True)
class Case:
    state: str
    warnings: int
    seconds: float | None


def read_case(row):
    """Return the stable UE test path and the few fields used for comparison."""
    if not isinstance(row, dict):
        raise ValueError("expected a test object")
    name = row.get("fullTestPath")
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError("expected a printable, nonempty fullTestPath")
    state = row.get("state")
    if not isinstance(state, str) or state not in STATES:
        raise ValueError("missing or unknown state")
    errors = row.get("errors", 0)
    warnings = row.get("warnings", 0)
    if any(type(n) is not int or n < 0 for n in (errors, warnings)):
        raise ValueError("expected nonnegative integer warning and error counts")
    if errors and state == "Success":
        raise ValueError("Success conflicts with recorded errors")
    seconds = row.get("duration")
    if "duration" in row:
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
            raise ValueError("expected a finite, nonnegative duration in seconds")
    return name, Case(state, warnings, seconds)


def load_reports(paths):
    cases = {}
    for path in paths:
        if path.is_dir():
            path = path / "index.json"
        report = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = report.get("tests") if isinstance(report, dict) else None
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{path.name} needs a nonempty tests array")
        for i, row in enumerate(rows):
            try:
                key, case = read_case(row)
                if key in cases:
                    raise ValueError("duplicate fullTestPath, compare retries and platforms separately")
            except ValueError as exc:
                raise ValueError(f"{path.name} tests[{i}] {exc}") from exc
            cases[key] = case
    return cases


def compare(before, after, *, strict=False, factor=2.0, min_added=1.0):
    findings = {key: [] for key in LABELS}
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        entry = {"path": name, "before": old.state if old else None, "after": new.state if new else None}
        if new is None:
            findings["missing"].append(entry)
            continue
        if new.state == "Fail":
            category = "known_failures" if old and old.state == "Fail" else "new_failures"
            findings[category].append(entry)
        elif new.state in INCOMPLETE:
            findings["incomplete"].append(entry)
        elif new.state == "Skipped" and (not old or old.state != "Skipped"):
            findings["newly_skipped"].append(entry)
        elif new.state == "Success" and old and old.state == "Fail":
            findings["recovered"].append(entry)

        previous_warnings = old.warnings if old else 0
        if new.warnings > previous_warnings:
            findings["more_warnings"].append(dict(entry, from_count=previous_warnings, to_count=new.warnings))
        if (old and old.state == new.state == "Success"
                and old.seconds is not None and old.seconds > 0 and new.seconds is not None
                and new.seconds >= old.seconds * factor and new.seconds - old.seconds >= min_added):
            findings["slower"].append(dict(entry, from_seconds=old.seconds, to_seconds=new.seconds))

    blocking = {"new_failures", "incomplete"}
    if strict:
        blocking |= STRICT
    blockers = [key for key, rows in findings.items() if rows and key in blocking]
    return {
        "schema": 1, "baseline_tests": len(before), "candidate_tests": len(after),
        "added_tests": sorted(after.keys() - before.keys()),
        "strict": strict, "factor": factor, "min_added": min_added,
        "blocked_by": blockers, "findings": findings,
    }


def summary(report):
    yield f"Baseline {report['baseline_tests']} | Candidate {report['candidate_tests']} | Added {len(report['added_tests'])}"
    for key, rows in report["findings"].items():
        if rows:
            yield f"{LABELS[key]} ({len(rows)})"
        for row in rows:
            detail = f"{row['before'] or 'Absent'} -> {row['after'] or 'Absent'}"
            if key == "slower":
                detail = f"{row['from_seconds']:g}s -> {row['to_seconds']:g}s"
            elif key == "more_warnings":
                detail = f"{row['from_count']} -> {row['to_count']}"
            yield f"  {row['path']}  [{detail}]"
    if report["blocked_by"]:
        yield "BLOCK | " + ", ".join(LABELS[key] for key in report["blocked_by"])
    else:
        yield "PASS | No blocking changes"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="earlier index.json file or report directory")
    parser.add_argument("candidate", type=Path, help="later index.json file or report directory")
    for side in ("baseline", "candidate"):
        parser.add_argument("--" + side + "-shard", type=Path, action="append", default=[],
                            help=f"add another disjoint {side} report (repeatable)")
    parser.add_argument("--strict", action="store_true", help="also block lost coverage, more warnings and slowdowns")
    parser.add_argument("--factor", type=float, default=2.0, help="minimum candidate/baseline duration ratio (default 2)")
    parser.add_argument("--min-added", type=float, default=1.0, help="minimum added seconds (default 1)")
    parser.add_argument("--json", action="store_true", help="write one JSON object instead of text")
    args = parser.parse_args(argv)
    if not math.isfinite(args.factor) or args.factor <= 1:
        parser.error("--factor must be finite and greater than 1")
    if not math.isfinite(args.min_added) or args.min_added < 0:
        parser.error("--min-added must be finite and nonnegative")
    try:
        before = load_reports([args.baseline, *args.baseline_shard])
        after = load_reports([args.candidate, *args.candidate_shard])
        report = compare(before, after, strict=args.strict, factor=args.factor, min_added=args.min_added)
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        print(f"Cannot compare reports. {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False) if args.json else "\n".join(summary(report)))
    return int(bool(report["blocked_by"]))


if __name__ == "__main__":
    sys.exit(main())
