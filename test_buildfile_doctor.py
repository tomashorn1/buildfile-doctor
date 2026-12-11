import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buildfile_doctor as doctor

HERE = os.path.dirname(os.path.abspath(__file__))


def codes(issues):
    return [issue.code for issue in issues]


class AnalyzeTest(unittest.TestCase):
    def test_valid_example_has_no_errors(self):
        with open(os.path.join(HERE, "examples", "valid.build")) as handle:
            entries, scripts, issues = doctor.analyze(handle.read())
        errors = [issue for issue in issues if issue.severity == "error"]
        self.assertEqual(errors, [])
        self.assertEqual(scripts, 1)
        targets = [entry.target for entry in entries]
        self.assertIn("/procnto-smp-instr", targets)
        self.assertIn("/bin/sh", targets)

    def test_broken_example_reports_each_error(self):
        with open(os.path.join(HERE, "examples", "broken.build")) as handle:
            _, _, issues = doctor.analyze(handle.read())
        found = codes(issues)
        self.assertIn("E004", found)
        self.assertIn("E005", found)
        self.assertIn("E003", found)
        self.assertIn("E002", found)
        self.assertIn("E006", found)
        self.assertIn("W001", found)

    def test_duplicate_target_names_first_line(self):
        _, _, issues = doctor.analyze("/a = x\n/a = y\n/procnto = p\n")
        duplicates = [issue for issue in issues if issue.code == "E002"]
        self.assertEqual(len(duplicates), 1)
        self.assertIn("line 1", duplicates[0].message)

    def test_stray_closing_brace_is_an_error(self):
        _, _, issues = doctor.analyze("/procnto = p\n}\n")
        self.assertIn("E006", codes(issues))

    def test_missing_source_warns_only_with_root(self):
        text = "/procnto = procnto\n/data = gone.bin\n"
        _, _, without_root = doctor.analyze(text)
        self.assertNotIn("W002", codes(without_root))
        with tempfile.TemporaryDirectory() as root:
            _, _, with_root = doctor.analyze(text, source_root=root)
        self.assertIn("W002", codes(with_root))

    def test_link_entry_needs_no_source(self):
        entries, _, issues = doctor.analyze(
            "[type=link] /bin/sh = /bin/ksh\n/procnto = p\n")
        errors = [issue for issue in issues if issue.severity == "error"]
        self.assertEqual(errors, [])
        self.assertEqual(entries[0].attributes.get("type"), "link")


class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "buildfile_doctor.py"), *args],
            capture_output=True, text=True)

    def test_valid_example_exits_zero(self):
        result = self.run_cli(os.path.join(HERE, "examples", "valid.build"),
                              "--no-source-check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 error(s)", result.stdout)

    def test_broken_example_exits_one(self):
        result = self.run_cli(os.path.join(HERE, "examples", "broken.build"),
                              "--no-source-check")
        self.assertEqual(result.returncode, 1)

    def test_json_report_parses(self):
        result = self.run_cli(os.path.join(HERE, "examples", "valid.build"),
                              "--no-source-check", "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertGreaterEqual(report["summary"]["files"], 5)

    def test_missing_file_exits_two(self):
        result = self.run_cli(os.path.join(HERE, "examples", "nope.build"))
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
