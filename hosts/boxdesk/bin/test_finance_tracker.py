"""Tests for finance-tracker: run with `python3 hosts/boxdesk/bin/test_finance_tracker.py`.

A fake CLI in a temporary repo prints the folder and the arguments it got.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
LAUNCHER = HERE / "finance-tracker"

FAKE_CLI = r'''#!PYTHON
import json, os, sys
print(json.dumps({"cwd": os.getcwd(), "args": sys.argv[1:]}))
sys.exit(3)
'''


class FinanceTracker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = pathlib.Path(self.tmp.name).resolve() / "repo"
        (self.repo / ".venv/bin").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_launcher(self, *args):
        return subprocess.run(["bash", str(LAUNCHER), *args], cwd="/", capture_output=True, text=True,
                              env=dict(os.environ, FINANCE_REPO=str(self.repo)), timeout=30)

    def test_should_run_the_cli_in_the_repo_with_its_arguments_and_exit_code(self):
        cli = self.repo / ".venv/bin/finance-tracker"
        cli.write_text(FAKE_CLI.replace("#!PYTHON", f"#!{sys.executable}", 1))
        cli.chmod(0o755)
        run = self.run_launcher("bank", "link", "two words")
        self.assertEqual(json.loads(run.stdout),
                         {"cwd": str(self.repo), "args": ["bank", "link", "two words"]})
        self.assertEqual(run.returncode, 3)

    def test_should_say_how_to_install_when_the_environment_is_missing(self):
        run = self.run_launcher("sync", "status")
        self.assertEqual(run.returncode, 1)
        self.assertIn("make install", run.stderr)


if __name__ == "__main__":
    unittest.main()
