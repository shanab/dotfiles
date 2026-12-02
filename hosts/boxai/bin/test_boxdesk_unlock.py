"""Tests for boxdesk-unlock: run with `python3 hosts/boxai/bin/test_boxdesk_unlock.py`.

A fake ssh answers `ssh -G` and the host key read from boxdesk, and records the connection
to the boot prompt; a fake ssh-keyscan says which host key answers. Nothing connects to boxdesk.
"""
import json
import os
import pathlib
import pty
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
UNLOCK = HERE / "boxdesk-unlock"

FAKE_SSH = f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({{"ssh": args}}) + "\\n")
if args[:1] == ["-G"]:
    print("hostname 192.0.2.14")
    print("user root")
elif args[-2:] == ["cat", "/etc/boxdesk-unlock/host_key.pub"]:
    if os.environ.get("FAKE_SSH_FAIL"):
        sys.exit(255)
    print(os.environ["FAKE_HOST_KEY_LINE"])
"""

FAKE_KEYSCAN = """#!/bin/sh
[ -n "$FAKE_SEEN" ] && echo "192.0.2.14 $FAKE_SEEN"
exit 0
"""


def make_key(path, kind="ed25519"):
    subprocess.run(["ssh-keygen", "-q", "-t", kind, "-N", "", "-f", str(path)], check=True)
    return " ".join(pathlib.Path(f"{path}.pub").read_text().split()[:2])


class BoxdeskUnlock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        for name, body in (("ssh", FAKE_SSH), ("ssh-keyscan", FAKE_KEYSCAN)):
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
        self.boot_key = make_key(self.dir / "boot_host")
        self.normal_key = make_key(self.dir / "normal_host")
        self.other_key = make_key(self.dir / "other_host")
        self.known = self.dir / "ssh/known_hosts.boxdesk-boot"
        self.normal_known = self.dir / "known_hosts"
        self.normal_known.write_text(f"192.0.2.14 {self.normal_key}\n")
        self.key = self.dir / "ssh/boxdesk-boot-unlock"
        self.log = self.dir / "log.jsonl"
        self.env = {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(self.dir),
            "FAKE_LOG": str(self.log),
            "FAKE_HOST_KEY_LINE": self.boot_key,
            "BOXDESK_UNLOCK_KEY": str(self.key),
            "BOXDESK_UNLOCK_KNOWN": str(self.known),
            "BOXDESK_UNLOCK_NORMAL_KNOWN": str(self.normal_known),
        }

    def run_unlock(self, *args, env=None, tty=False):
        full = {**self.env, **(env or {})}
        argv = [str(UNLOCK), *args]
        if not tty:
            return subprocess.run(argv, env=full, capture_output=True, text=True, timeout=30)
        main, child = pty.openpty()
        proc = subprocess.Popen(argv, env=full, stdin=child, stdout=child, stderr=child)
        os.close(child)
        out = b""
        while True:
            try:
                chunk = os.read(main, 4096)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
        proc.wait(timeout=30)
        os.close(main)
        return subprocess.CompletedProcess(argv, proc.returncode, out.decode(), "")

    def ssh_calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line)["ssh"] for line in self.log.read_text().splitlines()]

    def ready(self):
        self.run_unlock("key")
        self.run_unlock("trust")
        self.log.unlink()

    def test_key_should_make_an_ed25519_key_once_and_print_it(self):
        first = self.run_unlock("key")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(first.stdout.startswith("ssh-ed25519 "))
        self.assertIn("boxdesk-boot-unlock@boxai", first.stdout)
        self.assertEqual(self.run_unlock("key").stdout, first.stdout)
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)

    def test_trust_should_pin_the_boot_host_key_under_its_alias(self):
        r = self.run_unlock("trust")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.known.read_text(), f"boxdesk-boot {self.boot_key}\n")
        self.assertEqual(self.known.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.ssh_calls(), [["-o", "BatchMode=yes", "boxdesk", "cat", "/etc/boxdesk-unlock/host_key.pub"]])

    def test_trust_should_refuse_a_key_that_is_not_ed25519(self):
        rsa = make_key(self.dir / "rsa", "rsa")
        r = self.run_unlock("trust", env={"FAKE_HOST_KEY_LINE": rsa})
        self.assertEqual(r.returncode, 1)
        self.assertFalse(self.known.exists())

    def test_trust_should_fail_when_boxdesk_is_unreachable(self):
        r = self.run_unlock("trust", env={"FAKE_SSH_FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("host_key.pub", r.stderr)

    def test_unlock_should_connect_when_the_boot_prompt_answers(self):
        self.ready()
        r = self.run_unlock(env={"FAKE_SEEN": self.boot_key}, tty=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.ssh_calls()[-1], ["-t", "boxdesk-boot"])

    def test_unlock_should_say_already_up_for_the_normal_host_key(self):
        self.ready()
        r = self.run_unlock(env={"FAKE_SEEN": self.normal_key}, tty=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("already unlocked and up", r.stdout)
        self.assertNotIn(["-t", "boxdesk-boot"], self.ssh_calls())

    def test_unlock_should_warn_for_an_unknown_host_key(self):
        self.ready()
        r = self.run_unlock(env={"FAKE_SEEN": self.other_key}, tty=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("don't type the passphrase", r.stdout)
        self.assertNotIn(["-t", "boxdesk-boot"], self.ssh_calls())

    def test_unlock_should_say_when_nothing_answers(self):
        self.ready()
        r = self.run_unlock(env={"FAKE_SEEN": ""}, tty=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("nothing answers", r.stdout)

    def test_unlock_should_refuse_before_trust(self):
        self.run_unlock("key")
        r = self.run_unlock(env={"FAKE_SEEN": self.boot_key}, tty=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("boxdesk-unlock trust", r.stdout)

    def test_unlock_should_refuse_without_a_terminal(self):
        self.ready()
        r = self.run_unlock(env={"FAKE_SEEN": self.boot_key})
        self.assertEqual(r.returncode, 1)
        self.assertIn("terminal", r.stderr)
        self.assertEqual(self.ssh_calls(), [])


if __name__ == "__main__":
    unittest.main()
