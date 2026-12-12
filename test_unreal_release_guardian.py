import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import unreal_release_guardian as guard


def case(name, state="Success", **kwargs):
    return {"fullTestPath": name, "state": state, **kwargs}


class GuardianTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.write("index.json", case("A"), case("B", "Fail"))

    def write(self, name, *rows):
        file = self.root / name
        file.write_text(json.dumps({"tests": rows}), encoding="utf-8-sig")
        return file

    def run_cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = guard.main(list(map(str, args)))
        self.assertEqual(expected, code, err.getvalue() or out.getvalue())
        if expected == 2:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue())
        return out.getvalue()

    def test_directory_and_bom(self):
        result = json.loads(self.run_cli(self.root, self.base, "--json", "--strict"))
        self.assertEqual(result["blocked_by"], [])
        self.assertEqual(result["findings"]["known_failures"][0]["path"], "B")

    def test_equal_failure_counts_can_hide_a_regression(self):
        new = self.write("new", case("B"), case("A", "Fail"))
        data = json.loads(self.run_cli(self.base, new, "--json", expected=1))
        self.assertEqual(data["blocked_by"], ["new_failures"])
        self.assertEqual(data["findings"]["recovered"][0]["path"], "B")

    def test_new_failure_blocks_without_baseline_entry(self):
        new = self.write("new", case("A"), case("C", "Fail"))
        self.assertIn("[Absent -> Fail]", self.run_cli(self.base, new, expected=1))

    def test_newly_skipped_failure_is_not_a_recovery(self):
        new = self.write("new", case("B", "Skipped"))
        self.assertNotIn("Recovered", self.run_cli(self.base, new))
        data = json.loads(self.run_cli(self.base, new, "--strict", "--json", expected=1))
        self.assertEqual(data["blocked_by"], ["missing", "newly_skipped"])

    def test_still_skipped(self):
        new = self.write("new", case("B", "Skipped"))
        self.run_cli(new, new, "--strict")

    def test_incomplete_never_passes(self):
        for state in ["NotRun", "InProcess"]:
            new = self.write("new", case("A", state))
            self.assertIn("Incomplete", self.run_cli(self.base, new, expected=1))

    def test_warning_change(self):
        new = self.write("new", case("A", warnings=2), case("B"))
        self.assertIn("[0 -> 2]", self.run_cli(self.base, new))
        self.run_cli(self.base, new, "--strict", expected=1)
        self.run_cli(new, new, "--strict")

    def test_both_duration_thresholds_and_success_required(self):
        old = self.write("old", case("A", duration=1), case("B", duration=0.1),
                         case("C", duration=20), case("D", duration=0), case("E", "Fail", duration=1))
        new = self.write("new", case("A", duration=2), case("B", duration=0.5),
                         case("C", duration=21), case("D", duration=10), case("E", duration=4))
        data = json.loads(self.run_cli(old, new, "--strict", "--json", expected=1))
        self.assertEqual([row["path"] for row in data["findings"]["slower"]], ["A"])
        self.run_cli(old, new, "--min-added", 1.01, "--strict")
        self.run_cli(old, new, "--factor", 2.01, "--strict")

    def test_disjoint_shards(self):
        extra = self.write("extra", case("C"))
        self.assertIn("Candidate 3", self.run_cli(self.base, extra, "--baseline-shard", extra,
                                                  "--candidate-shard", self.base, "--strict"))

    def test_reject_ambiguous_identity(self):
        for rows in [(case("A"), case("A")), (case(" "),), (case("A\nB"),)]:
            self.run_cli(self.base, self.write("new", *rows), expected=2)
        self.run_cli(self.base, self.base, "--candidate-shard", self.base, expected=2)

    def test_invalid_inputs(self):
        self.run_cli(self.base, self.root / "absent", expected=2)
        self.run_cli(self.base, self.write("empty"), expected=2)
        for row in (case("A", "Invalid"), case("A", duration=-1), case("A", duration=float("nan")),
                    case("B", errors=1), case("C", warnings=True), {}, None):
            self.run_cli(self.base, self.write("new", row), expected=2)
        self.base.write_text("{", encoding="utf-8")
        self.run_cli(self.base, self.base, expected=2)

    def test_does_not_export_logs_or_devices(self):
        new = self.write("new", case("A", deviceInstance=["secret"], entries=["secret"]))
        self.assertNotIn("secret", self.run_cli(self.base, new, "--json"))

    def test_documented_example(self):
        samples = Path(__file__).parent / "examples"
        output = self.run_cli(samples / "baseline.json", samples / "candidate.json", "--strict", expected=1)
        self.assertIn(output.strip(), (samples.parent / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
