"""Measure local report loading and comparison using synthetic, repeatable data."""

import json
import statistics
import tempfile
import time
from pathlib import Path

from unreal_release_guardian import compare, load_reports


def run(count=10000, repeats=7):
    with tempfile.TemporaryDirectory() as folder:
        old, new = [Path(folder) / name for name in ("old.json", "new.json")]
        rows = [{"fullTestPath": f"Demo.Suite.Test{i:05}", "state": "Success", "duration": 1}
                for i in range(count)]
        old.write_text(json.dumps({"tests": rows}), encoding="utf-8")
        for row in rows[::100]:
            row["state"] = "Fail"
        new.write_text(json.dumps({"tests": rows}), encoding="utf-8")
        times = []
        for _ in range(repeats):
            start = time.perf_counter()
            result = compare(load_reports([old]), load_reports([new]), strict=True)
            times.append(time.perf_counter() - start)
            if len(result["findings"]["new_failures"]) != len(rows[::100]):
                raise RuntimeError("Unexpected failure count")
        print(f"{count:,} tests per report | {len(rows[::100])} regressions | "
              f"{repeats} runs | median {statistics.median(times) * 1000:.1f} ms")


if __name__ == "__main__":
    run()
