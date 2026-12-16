"""Tests for finance: run with `python3 hosts/boxdesk/bin/test_finance.py`.

A fake xdg-open records the URL; a local socket stands in for the dashboard.
"""
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
FINANCE = HERE / "finance"

FAKE_OPEN = r'''#!PYTHON
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"open": sys.argv[1:]}) + "\n")
'''


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Finance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.log = self.dir / "log"
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        path = self.bin / "xdg-open"
        path.write_text(FAKE_OPEN.replace("#!PYTHON", f"#!{sys.executable}", 1))
        path.chmod(0o755)
        self.port = free_port()

    def tearDown(self):
        self.tmp.cleanup()

    def env(self):
        return dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_LOG=str(self.log),
                    FINANCE_PORT=str(self.port))

    def events(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_should_open_the_local_dashboard_when_it_runs(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", self.port))
            s.listen()
            run = subprocess.run(["bash", str(FINANCE)], env=self.env(), capture_output=True, text=True,
                                 timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        url = f"http://localhost:{self.port}/dashboard"
        self.assertIn(url, run.stdout)
        deadline = time.time() + 5
        while time.time() < deadline and not self.events():
            time.sleep(0.05)
        self.assertEqual(self.events(), [{"open": [url]}])

    def test_should_fail_without_opening_the_browser_when_the_dashboard_is_down(self):
        run = subprocess.run(["bash", str(FINANCE)], env=self.env(), capture_output=True, text=True,
                             timeout=30)
        self.assertEqual(run.returncode, 1)
        self.assertIn("isn't running", run.stderr)
        self.assertEqual(self.events(), [])

    def test_should_print_usage_when_given_arguments(self):
        run = subprocess.run(["bash", str(FINANCE), "--help"], env=self.env(), capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(self.events(), [])


if __name__ == "__main__":
    unittest.main()
