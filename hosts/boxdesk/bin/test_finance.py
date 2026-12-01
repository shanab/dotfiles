"""Tests for finance: run with `python3 hosts/boxdesk/bin/test_finance.py`.

A fake ssh records its arguments and listens where the tunnel would (127.0.0.1 only);
a fake xdg-open records the URL. Nothing connects to boxai.
"""
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
FINANCE = HERE / "finance"

FAKE_SSH = r'''#!PYTHON
import json, os, signal, socket, sys
args = sys.argv[1:]
log = os.environ["FAKE_LOG"]
def record(event):
    with open(log, "a") as f:
        f.write(json.dumps(event) + "\n")
record({"ssh": args})
if os.environ.get("FAKE_SSH_FAIL"):
    sys.exit(255)
local = args[args.index("-L") + 1].split(":")
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind((local[0], int(local[1])))
s.listen()
def stop(*_):
    record({"ssh": "terminated"})
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
while True:
    conn, _ = s.accept()
    conn.close()
'''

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
        for name, text in (("ssh", FAKE_SSH), ("xdg-open", FAKE_OPEN)):
            path = self.bin / name
            path.write_text(text.replace("#!PYTHON", f"#!{sys.executable}", 1))
            path.chmod(0o755)
        self.port = free_port()

    def tearDown(self):
        self.tmp.cleanup()

    def env(self, **extra):
        return dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_LOG=str(self.log),
                    FINANCE_PORT=str(self.port), **extra)

    def events(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def wait_for(self, predicate, seconds=10):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if predicate():
                return True
            time.sleep(0.05)
        return False

    def test_should_tunnel_to_boxai_loopback_and_open_the_dashboard(self):
        proc = subprocess.Popen(["bash", str(FINANCE)], env=self.env(), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        try:
            self.assertTrue(self.wait_for(lambda: any("open" in e for e in self.events())), self.events())
        finally:
            proc.send_signal(signal.SIGINT)
            out, err = proc.communicate(timeout=10)
        ssh = next(e["ssh"] for e in self.events() if isinstance(e.get("ssh"), list))
        self.assertEqual(ssh[:1], ["-N"])
        self.assertIn("ExitOnForwardFailure=yes", ssh)
        self.assertEqual(ssh[ssh.index("-L") + 1], f"127.0.0.1:{self.port}:127.0.0.1:3000")
        self.assertEqual(ssh[-1], "boxai")
        self.assertNotIn("-R", ssh)
        self.assertIn({"open": [f"http://localhost:{self.port}/dashboard"]}, self.events())
        self.assertIn(f"http://localhost:{self.port}/dashboard", out)
        self.assertTrue(self.wait_for(lambda: {"ssh": "terminated"} in self.events()),
                        "Ctrl-C must close the tunnel")

    def test_should_refuse_when_the_local_port_is_taken(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", self.port))
            s.listen()
            run = subprocess.run(["bash", str(FINANCE)], env=self.env(), capture_output=True, text=True,
                                 timeout=30)
        self.assertEqual(run.returncode, 1)
        self.assertIn("already listens", run.stderr)
        self.assertEqual(self.events(), [])

    def test_should_fail_without_opening_the_browser_when_ssh_fails(self):
        run = subprocess.run(["bash", str(FINANCE)], env=self.env(FAKE_SSH_FAIL="1"), capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(run.returncode, 1)
        self.assertIn("ssh to boxai failed", run.stderr)
        self.assertFalse(any("open" in e for e in self.events()))

    def test_should_print_usage_when_given_arguments(self):
        run = subprocess.run(["bash", str(FINANCE), "--help"], env=self.env(), capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(self.events(), [])


if __name__ == "__main__":
    unittest.main()
