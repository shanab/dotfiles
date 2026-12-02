"""Tests for boxdesk's disk unlock: run with `python3 hosts/boxdesk/unlock/test_unlock.py`.

Fakes stand in for cryptsetup, systemctl, sudo, snapper, Omarchy's commands, findmnt, lsblk,
ip, tcpsvd, tinyssh and plymouth. Nothing touches a disk, a boot image or the network: the
scripts' BOXDESK_UNLOCK_* variables point them at a scratch directory. The initramfs scripts
run under busybox sh, as on boxdesk. Homelab docs/boxdesk-unlock-spec.md, section 7.
"""
import json
import os
import pathlib
import pty
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
BUSYBOX = shutil.which("busybox")
# The runtime hook calls ip and tcpsvd, which busybox sh runs as its own applets whatever PATH
# says; dash, another ash, runs the fakes instead.
DASH = shutil.which("dash")
PY = sys.executable

RECORD = f"""#!{PY}
import json, os, sys
def rec(event):
    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write(json.dumps(event) + "\\n")
args = sys.argv[1:]
"""

FAKES = {
    "omarchy-setup-security-passwordless-login": RECORD + """
state = os.environ["FAKE_STATE"]
if args == ["--active"]:
    sys.exit(0 if os.path.exists(state) else 1)
if args[:1] == ["__enable"]:
    rec({"passwordless": args, "stdin": sys.stdin.read()})
    if os.environ.get("FAKE_ENABLE_FAIL"):
        sys.exit(1)
    os.makedirs(os.path.dirname(state), exist_ok=True)
    with open(state, "w") as f:
        f.write(f"MODE=count\\nREMAINING={args[1]}\\n")
    sys.exit(0)
if args == ["__disable"]:
    rec({"passwordless": args})
    if os.environ.get("FAKE_DISABLE_FAIL"):
        sys.exit(1)
    if os.path.exists(state):
        os.remove(state)
    sys.exit(0)
sys.exit(2)
""",
    "systemctl": RECORD + """
rec({"systemctl": args})
if args[:1] == ["show"]:
    print(os.environ.get("FAKE_TIMER", "inactive"))
elif args[:1] == ["list-timers"]:
    print("Wed 2026-12-02 22:30:00 CET 29min - - boxdesk-unlock-disarm.timer boxdesk-unlock-disarm.service")
elif args[:1] == [os.environ.get("FAKE_SYSTEMCTL_FAIL")]:
    sys.exit(1)
""",
    "journalctl": RECORD + """
rec({"journalctl": args})
print("journal line")
""",
    "cryptsetup": RECORD + """
rec({"cryptsetup": args})
added = os.environ["FAKE_ADDED"]
keys = open(added).read().split("\\0")[:-1] if os.path.exists(added) else []
if "luksAddKey" in args:
    if os.environ.get("FAKE_ADDKEY_FAIL"):
        sys.exit(2)
    with open(added, "a") as f:
        f.write(open(args[-1]).read() + "\\0")
    sys.exit(0)
if "--test-passphrase" in args:
    content = open(args[args.index("--key-file") + 1]).read()
    if content in keys:
        print(f"Key slot {keys.index(content) + 1} unlocked.")
        sys.exit(0)
    print("No key available with this passphrase.", file=sys.stderr)
    sys.exit(2)
if args[:1] == ["open"]:
    rec({"passphrase": sys.stdin.readline().rstrip("\\n")})
    sys.exit(2 if os.environ.get("FAKE_OPEN_FAIL") else 0)
sys.exit(1)
""",
    "findmnt": RECORD + 'print("/dev/mapper/root[/@]")\n',
    "lsblk": RECORD + 'print("/dev/mapper/root crypt btrfs\\n/dev/sda2 part crypto_LUKS\\n/dev/sda disk")\n',
    "omarchy-version": "#!/bin/sh\necho 4.5.0-3\n",
    # Runs the command, as sudo does inside a sudo window, or refuses like sudo -n without one.
    "sudo": RECORD + """
rec({"sudo": args})
if args[:1] == ["-n"]:
    args = args[1:]
if os.environ.get("FAKE_NO_SUDO"):
    sys.exit(1)
os.execvp(args[0], args)
""",
    "snapper": RECORD + """
n = int(open(os.environ["FAKE_SNAPSHOTS"]).read())
print(json.dumps({"root": [{"number": i} for i in range(n + 1)]}))
""",
    "omarchy-snapshot": RECORD + """
rec({"omarchy-snapshot": args})
path = os.environ["FAKE_SNAPSHOTS"]
n = int(open(path).read()) + 1
open(path, "w").write(str(n))
if not os.environ.get("FAKE_SNAPSHOT_UNLISTED"):
    with open(os.environ["BOXDESK_UNLOCK_LIMINE_CONF"], "a") as f:
        f.write(f"     ///{n} \\u2502 2026-12-02 22:00:00\\n")
""",
    "tinysshd-makekey": RECORD + """
rec({"makekey": args})
os.makedirs(args[0])
open(os.path.join(args[0], "ed25519.pk"), "w").write("pk")
open(os.path.join(args[0], ".ed25519.sk"), "w").write("sk")
""",
    "tinysshd-printkey": "#!/bin/sh\necho 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBootHostKeyForTestsOnly000000000000000000'\n",
    "limine-mkinitcpio": RECORD + """
rec({"rebuild": args})
print("==> boxdesk-unlock-ssh: built")
if os.environ.get("FAKE_REBUILD_FAIL"):
    print("mkinitcpio failed for kernel linux-omarchy")
""",
    "tinysshd": "#!/bin/sh\nexit 0\n",
    # The runtime hook's tools: record, and tcpsvd waits like a server.
    "ip": RECORD + """
rec({"ip": args})
if args[:3] == ["-4", "route", "show"]:
    print("default via 192.0.2.1 dev ens18 proto static metric 100")
elif args[:2] == ["-4", "-o"]:
    flag = " dynamic" if os.environ.get("FAKE_DHCP") else ""
    print(f"2: ens18    inet 192.0.2.14/24 brd 192.0.2.255 scope global{flag} noprefixroute ens18")
""",
    "tcpsvd": "#!/bin/sh\necho \"tcpsvd $*\" >>\"$FAKE_TEXT_LOG\"\nwhile :; do sleep 1; done\n",
    "mount": "#!/bin/sh\necho \"mount $*\" >>\"$FAKE_TEXT_LOG\"\n",
    # Answers --ping as told; otherwise waits like the client the encrypt hook waits on.
    "plymouth": "#!/bin/sh\n[ \"$1\" = --ping ] && exit \"${FAKE_PING:-0}\"\nwhile :; do sleep 1; done\n",
}


class Sandbox:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.log = self.dir / "log.jsonl"
        self.text_log = self.dir / "log.txt"
        self.root = self.dir / "root"
        (self.root / "etc/cryptsetup-keys.d").mkdir(parents=True)
        self.etc = self.dir / "etc-boxdesk-unlock"
        self.etc.mkdir()
        self.state = self.dir / "var/lib/omarchy/passwordless-login"
        for name, body in FAKES.items():
            self.fake(name, body)
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.dir),
            "FAKE_LOG": str(self.log),
            "FAKE_TEXT_LOG": str(self.text_log),
            "FAKE_STATE": str(self.state),
            "FAKE_ADDED": str(self.dir / "added"),
            "FAKE_SNAPSHOTS": str(self.dir / "snapshots"),
            "BOXDESK_UNLOCK_TEST_ROOT": str(self.root),
            "BOXDESK_UNLOCK_ETC": str(self.etc),
            "BOXDESK_UNLOCK_STATE": str(self.state),
            "BOXDESK_UNLOCK_LIMINE_CONF": str(self.dir / "limine.conf"),
            "BOXDESK_REPO": str(REPO),
        }
        (self.dir / "snapshots").write_text("5")
        (self.dir / "limine.conf").write_text("timeout: 1\n")

    def fake(self, name, body):
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)

    def remove(self, name):
        (self.bin / name).unlink()

    def events(self, kind=None):
        if not self.log.exists():
            return []
        events = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [e for e in events if kind is None or kind in e]

    def run(self, argv, env=None, stdin=None, tty=False):
        full = {**self.env, **(env or {})}
        if not tty:
            return subprocess.run(argv, env=full, input=stdin, capture_output=True, text=True, timeout=60)
        main, child = pty.openpty()
        proc = subprocess.Popen(argv, env=full, stdin=child, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        os.close(child)
        out, _ = proc.communicate(timeout=60)
        os.close(main)
        return subprocess.CompletedProcess(argv, proc.returncode, out, "")

    def enrol_key(self, content="k" * 64, mode=0o400):
        key = self.root / "etc/cryptsetup-keys.d/boxdesk-enrol.key"
        key.write_text(content)
        key.chmod(mode)
        return key

    def close(self):
        self.tmp.cleanup()


class UnitTest(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()
        self.addCleanup(self.sb.close)


class Arm(UnitTest):
    def test_should_start_timer_first_then_arm_with_enrolment_key_on_stdin(self):
        self.sb.enrol_key("A" * 64)
        r = self.sb.run([str(HERE / "arm")])
        self.assertEqual(r.returncode, 0, r.stderr)
        events = [e for e in self.sb.events() if "systemctl" in e or "passwordless" in e]
        self.assertEqual(events[0], {"systemctl": ["restart", "boxdesk-unlock-disarm.timer"]})
        self.assertEqual(events[1], {"passwordless": ["__enable", "1"], "stdin": "A" * 64})
        self.assertIn("armed for the next boot", r.stdout)

    def test_should_refuse_when_enrolment_key_is_missing(self):
        r = self.sb.run([str(HERE / "arm")])
        self.assertEqual(r.returncode, 1)
        self.assertIn("boxdesk unlock-enrol", r.stderr)
        self.assertEqual(self.sb.events("passwordless"), [])

    def test_should_refuse_when_enrolment_key_mode_is_not_0400(self):
        self.sb.enrol_key(mode=0o644)
        r = self.sb.run([str(HERE / "arm")])
        self.assertEqual(r.returncode, 1)
        self.assertIn("mode 644", r.stderr)
        self.assertEqual(self.sb.events("systemctl"), [])

    def test_should_refuse_on_omarchy_before_4_6(self):
        self.sb.enrol_key()
        self.sb.remove("omarchy-setup-security-passwordless-login")
        r = self.sb.run([str(HERE / "arm")])
        self.assertEqual(r.returncode, 1)
        self.assertIn("needs Omarchy 4.6", r.stderr)
        self.assertIn("4.5.0-3", r.stderr)
        self.assertEqual(self.sb.events("systemctl"), [])

    def test_should_not_arm_when_timer_does_not_start(self):
        self.sb.enrol_key()
        r = self.sb.run([str(HERE / "arm")], env={"FAKE_SYSTEMCTL_FAIL": "restart"})
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.sb.events("passwordless"), [])

    def test_should_fail_and_keep_timer_when_omarchy_fails(self):
        self.sb.enrol_key()
        r = self.sb.run([str(HERE / "arm")], env={"FAKE_ENABLE_FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("still runs", r.stderr)
        self.assertNotIn(["stop", "boxdesk-unlock-disarm.timer"], [e["systemctl"] for e in self.sb.events("systemctl")])


class Disarm(UnitTest):
    def test_should_disable_and_stop_timer(self):
        self.sb.state.parent.mkdir(parents=True)
        self.sb.state.write_text("MODE=count\nREMAINING=1\n")
        r = self.sb.run([str(HERE / "disarm")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.sb.events("passwordless"), [{"passwordless": ["__disable"]}])
        self.assertIn({"systemctl": ["stop", "boxdesk-unlock-disarm.timer"]}, self.sb.events("systemctl"))
        self.assertFalse(self.sb.state.exists())

    def test_should_do_nothing_on_omarchy_before_4_6(self):
        self.sb.remove("omarchy-setup-security-passwordless-login")
        r = self.sb.run([str(HERE / "disarm")])
        self.assertEqual(r.returncode, 0)
        self.assertIn("nothing to disarm", r.stdout)

    def test_should_fail_when_omarchy_cannot_disable(self):
        r = self.sb.run([str(HERE / "disarm")], env={"FAKE_DISABLE_FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("didn't disarm", r.stderr)


class Enrol(UnitTest):
    key = property(lambda self: self.sb.root / "etc/cryptsetup-keys.d/boxdesk-enrol.key")
    enrolled = property(lambda self: self.sb.root / "etc/boxdesk-unlock/enrolled")

    def test_should_add_a_keyslot_with_a_random_base64_key(self):
        r = self.sb.run([str(HERE / "enrol")], tty=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        content = self.key.read_text()
        self.assertRegex(content, r"^[A-Za-z0-9+/]{64}$")
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o400)
        add = [e["cryptsetup"] for e in self.sb.events("cryptsetup") if "luksAddKey" in e["cryptsetup"]]
        self.assertEqual(add[0][:4], ["luksAddKey", "--iter-time", "100", "/dev/sda2"])
        self.assertIn("KEY_SLOT=1\n", self.enrolled.read_text())
        self.assertIn("DEVICE=/dev/sda2\n", self.enrolled.read_text())
        self.assertEqual(self.enrolled.stat().st_mode & 0o777, 0o644)

    def test_should_refuse_without_a_terminal(self):
        r = self.sb.run([str(HERE / "enrol")])
        self.assertEqual(r.returncode, 1)
        self.assertIn("terminal at boxdesk", r.stderr)
        self.assertEqual(self.sb.events("cryptsetup"), [])

    def test_should_leave_nothing_when_luks_add_key_fails(self):
        r = self.sb.run([str(HERE / "enrol")], env={"FAKE_ADDKEY_FAIL": "1"}, tty=True)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(self.key.exists())
        self.assertFalse(self.enrolled.exists())
        self.assertEqual(list(self.key.parent.iterdir()), [])

    def test_should_report_already_enrolled_when_key_opens_a_slot(self):
        self.sb.run([str(HERE / "enrol")], tty=True)
        r = self.sb.run([str(HERE / "enrol")], tty=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("already enrolled (slot 1", r.stdout)
        adds = [e for e in self.sb.events("cryptsetup") if "luksAddKey" in e["cryptsetup"]]
        self.assertEqual(len(adds), 1)

    def test_should_refuse_when_key_file_opens_no_slot(self):
        self.sb.enrol_key("stale")
        r = self.sb.run([str(HERE / "enrol")], tty=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("opens no keyslot", r.stdout)


@unittest.skipUnless(BUSYBOX, "busybox is needed for the initramfs scripts")
class BootUnlock(UnitTest):
    CMDLINE = "cryptdevice=PARTUUID=b897:loop0:allow-discards,no-read-workqueue root=/dev/mapper/root quiet"

    def unlock(self, cmdline=CMDLINE, mapper=None, env=None, stdin="secret\n"):
        cmd = self.sb.dir / "cmdline"
        cmd.write_text(cmdline + "\n")
        mapper = mapper or (self.sb.dir / "mapper")
        pathlib.Path(mapper).mkdir(exist_ok=True)
        full = {"BOXDESK_UNLOCK_CMDLINE": str(cmd), "BOXDESK_UNLOCK_MAPPER": str(mapper),
                "BOXDESK_UNLOCK_DISKS": "/dev/disk", "BOXDESK_UNLOCK_PATH": f"{self.sb.bin}:/usr/bin:/bin",
                **(env or {})}
        return self.sb.run([BUSYBOX, "sh", str(HERE / "boot-unlock")], env=full, stdin=stdin)

    def test_should_open_disk_with_cmdline_options_and_end_the_waiting_prompt(self):
        client = subprocess.Popen([str(self.sb.bin / "plymouth"), "ask-for-password"], env=self.sb.env)
        self.addCleanup(lambda: client.poll() is None and client.kill())
        # A cryptsetup still asking on the console (comm "cryptsetup", unlike the fake above).
        console = self.sb.dir / "console" / "cryptsetup"
        console.parent.mkdir()
        console.write_text("#!/bin/sh\nwhile :; do sleep 1; done\n")
        console.chmod(0o755)
        asking = subprocess.Popen([str(console)])
        self.addCleanup(lambda: asking.poll() is None and asking.kill())
        time.sleep(0.2)
        r = self.unlock()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        opens = [e["cryptsetup"] for e in self.sb.events("cryptsetup")]
        self.assertEqual(opens, [["open", "--type", "luks", "--allow-discards", "--perf-no_read_workqueue",
                                  "/dev/disk/by-partuuid/b897", "loop0"]])
        self.assertEqual(self.sb.events("passphrase"), [{"passphrase": "secret"}])
        self.assertEqual(client.wait(timeout=5), -signal.SIGTERM)
        self.assertEqual(asking.wait(timeout=5), -signal.SIGTERM)
        self.assertIn("unlocked", r.stdout)

    def test_should_say_already_open_when_the_mapping_exists(self):
        r = self.unlock(mapper="/dev")
        self.assertEqual(r.returncode, 0)
        self.assertIn("already open", r.stdout)
        self.assertEqual(self.sb.events("cryptsetup"), [])

    def test_should_refuse_when_the_prompt_is_on_the_console(self):
        r = self.unlock(env={"FAKE_PING": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("at the desk", r.stdout)
        self.assertEqual(self.sb.events("cryptsetup"), [])

    def test_should_refuse_without_cryptdevice(self):
        r = self.unlock(cmdline="root=/dev/sda2 quiet")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no cryptdevice=", r.stdout)

    def test_should_refuse_a_mapping_name_with_a_path(self):
        r = self.unlock(cmdline="cryptdevice=/dev/sda2:../x")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.sb.events("cryptsetup"), [])

    def test_should_report_a_wrong_passphrase(self):
        r = self.unlock(env={"FAKE_OPEN_FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("not unlocked", r.stdout)


class InstallHook(UnitTest):
    """initcpio-install's build(), with mkinitcpio's functions recorded."""

    KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyOnly000000000000000000000000000 boxai"

    def setUp(self):
        super().setUp()
        lib = self.sb.dir / "lib"
        lib.mkdir()
        shutil.copy(HERE / "boot-unlock", lib / "boot-unlock")
        net = self.sb.dir / "sys/class/net/ens18"
        (net / "device/driver").mkdir(parents=True)
        (net / "address").write_text("bc:24:11:aa:bb:cc\n")
        (self.sb.dir / "sys/module/virtio_net").mkdir(parents=True)
        (net / "device/driver/module").symlink_to(self.sb.dir / "sys/module/virtio_net")
        (self.sb.etc / "tinyssh").mkdir()
        (self.sb.etc / "tinyssh/ed25519.pk").write_text("pk")
        (self.sb.etc / "tinyssh/.ed25519.sk").write_text("sk")
        (self.sb.etc / "authorized_keys").write_text(f"# comment\n{self.KEY}\nssh-rsa AAAAB3 old\n")
        self.sb.env.update({"BOXDESK_UNLOCK_LIB": str(lib), "BOXDESK_UNLOCK_SYSFS": str(self.sb.dir / "sys"),
                            "BUILDROOT": str(self.sb.dir / "buildroot")})
        (self.sb.dir / "buildroot/etc").mkdir(parents=True)

    def build(self, env=None):
        script = f"""
        calls="$FAKE_TEXT_LOG"
        for f in add_module add_checked_modules add_binary add_full_dir add_dir add_runscript; do
          eval "$f() {{ echo \\"$f \\$*\\" >>\\"$calls\\"; }}"
        done
        add_file() {{ if [ "$1" = - ]; then echo "add_file - $2 $3: $(cat)" >>"$calls"; else echo "add_file $*" >>"$calls"; fi; }}
        warning() {{ echo "warning $*" >>"$calls"; }}
        . {HERE / "initcpio-install"}
        build
        """
        r = self.sb.run(["bash", "-c", script], env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.sb.text_log.read_text() if self.sb.text_log.exists() else ""

    def test_should_add_server_keys_address_and_runscript(self):
        calls = self.build()
        self.assertIn("add_binary tinysshd /usr/bin/tinysshd", calls)
        self.assertIn(f"add_file - /root/.ssh/authorized_keys 600: {self.KEY}\n", calls)
        self.assertNotIn("ssh-rsa", calls)
        self.assertIn("add_file - /etc/boxdesk-unlock/net 644: IFACE_MAC=bc:24:11:aa:bb:cc\nADDRESS=192.0.2.14/24\nGATEWAY=192.0.2.1", calls)
        self.assertIn("add_file - /etc/passwd 644: root:x:0:0:root:/root:/usr/lib/boxdesk-unlock/boot-unlock", calls)
        self.assertIn("add_module virtio_net", calls)
        self.assertIn(f"add_file {self.sb.etc}/tinyssh/.ed25519.sk /etc/boxdesk-unlock/tinyssh/.ed25519.sk 600", calls)
        self.assertIn(f"add_file {self.sb.etc}/tinyssh/ed25519.pk /etc/boxdesk-unlock/tinyssh/ed25519.pk 644", calls)
        self.assertTrue(calls.rstrip().endswith("add_runscript"))
        self.assertNotIn("warning", calls)

    def test_should_skip_without_keys(self):
        (self.sb.etc / "authorized_keys").write_text("# none yet\n")
        calls = self.build()
        self.assertIn("warning boxdesk-unlock-ssh: no ed25519 key", calls)
        self.assertNotIn("add_runscript", calls)

    def test_should_skip_without_host_key(self):
        shutil.rmtree(self.sb.etc / "tinyssh")
        calls = self.build()
        self.assertIn("no host key", calls)
        self.assertNotIn("add_", calls)

    def test_should_skip_a_dhcp_address(self):
        calls = self.build(env={"FAKE_DHCP": "1"})
        self.assertIn("comes from DHCP", calls)
        self.assertNotIn("add_runscript", calls)

    def test_should_skip_without_tinysshd(self):
        self.sb.remove("tinysshd")
        calls = self.build()
        self.assertIn("tinysshd or", calls)
        self.assertNotIn("add_runscript", calls)

    def test_should_not_add_a_module_for_a_built_in_driver(self):
        (self.sb.dir / "sys/class/net/ens18/device/driver/module").unlink()
        calls = self.build()
        self.assertNotIn("add_module", calls)
        self.assertNotIn("add_checked_modules", calls)
        self.assertIn("add_runscript", calls)

    def test_should_skip_without_a_default_route(self):
        self.sb.fake("ip", "#!/bin/sh\nexit 0\n")
        calls = self.build()
        self.assertIn("no default route", calls)
        self.assertNotIn("add_runscript", calls)

    def test_should_keep_an_existing_passwd(self):
        (self.sb.dir / "buildroot/etc/passwd").write_text("root:x:0:0::/root:/bin/sh\n")
        calls = self.build()
        self.assertNotIn("/etc/passwd", calls)
        self.assertIn("add_runscript", calls)


@unittest.skipUnless(DASH, "dash is needed to run the runtime hook with fakes")
class RuntimeHook(UnitTest):
    def setUp(self):
        super().setUp()
        net = self.sb.dir / "sys/class/net"
        for name, mac in (("lo", "00:00:00:00:00:00"), ("eth0", "bc:24:11:aa:bb:cc")):
            (net / name).mkdir(parents=True)
            (net / name / "address").write_text(mac + "\n")
        (self.sb.etc / "net").write_text("IFACE_MAC=bc:24:11:aa:bb:cc\nADDRESS=192.0.2.14/24\nGATEWAY=192.0.2.1\n")
        self.run_dir = self.sb.dir / "run"
        self.run_dir.mkdir()
        self.sb.env.update({"BOXDESK_UNLOCK_SYSFS": str(self.sb.dir / "sys"), "BOXDESK_UNLOCK_RUN": str(self.run_dir)})

    def hook(self, function):
        return self.sb.run([DASH, "-c", f". {HERE / 'initcpio-hook'}; {function}"])

    def test_should_configure_the_card_by_mac_and_start_the_server_on_its_address(self):
        r = self.hook("run_hook")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ips = [e["ip"] for e in self.sb.events("ip")]
        self.assertEqual(ips, [["link", "set", "eth0", "up"], ["addr", "add", "192.0.2.14/24", "dev", "eth0"],
                               ["route", "add", "default", "via", "192.0.2.1", "dev", "eth0"]])
        pid = int((self.run_dir / "boxdesk-unlock-ssh.pid").read_text())
        self.addCleanup(lambda: os.kill(pid, signal.SIGKILL) if os.path.exists(f"/proc/{pid}") else None)
        for _ in range(50):
            if self.sb.text_log.exists():
                break
            time.sleep(0.1)
        self.assertIn(f"tcpsvd -c 2 192.0.2.14 22 tinysshd -e /usr/lib/boxdesk-unlock/boot-unlock -v {self.sb.etc}/tinyssh",
                      self.sb.text_log.read_text())

        r = self.hook("run_cleanuphook")
        self.assertEqual(r.returncode, 0)
        for _ in range(50):
            if not os.path.exists(f"/proc/{pid}") or open(f"/proc/{pid}/stat").read().split()[2] == "Z":
                break
            time.sleep(0.1)
        self.assertFalse(os.path.exists(f"/proc/{pid}") and open(f"/proc/{pid}/stat").read().split()[2] != "Z")
        ips = [e["ip"] for e in self.sb.events("ip")]
        self.assertEqual(ips[-2:], [["addr", "flush", "dev", "eth0"], ["link", "set", "eth0", "down"]])
        self.assertEqual(sorted(p.name for p in self.run_dir.iterdir()), ["boxdesk-unlock-ssh.log"])

    def test_should_do_nothing_without_a_card_with_the_mac(self):
        shutil.rmtree(self.sb.dir / "sys/class/net/eth0")
        r = self.hook("run_hook")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no network card", r.stdout)
        self.assertEqual(self.sb.events("ip"), [])
        self.assertFalse((self.run_dir / "boxdesk-unlock-ssh.pid").exists())

    def test_should_do_nothing_without_net_file(self):
        (self.sb.etc / "net").unlink()
        r = self.hook("run_hook")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.sb.events("ip"), [])


class DropIn(UnitTest):
    def hooks(self, line):
        script = f"HOOKS=({line}); . {HERE / 'zz-boxdesk-unlock.conf'}; . {HERE / 'zz-boxdesk-unlock.conf'}; echo \"${{HOOKS[*]}}\""
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.strip()

    def test_should_put_the_hook_right_before_encrypt_once(self):
        self.assertEqual(self.hooks("base udev plymouth block encrypt filesystems fsck"),
                         "base udev plymouth block boxdesk-unlock-ssh encrypt filesystems fsck")

    def test_should_leave_a_systemd_line_alone(self):
        line = "base systemd autodetect block sd-encrypt filesystems fsck"
        self.assertEqual(self.hooks(line), line)


class Status(UnitTest):
    def setUp(self):
        super().setUp()
        d = self.sb.dir / "mkinitcpio.conf.d"
        d.mkdir()
        (self.sb.dir / "mkinitcpio.conf").write_text("HOOKS=(base systemd)\n")
        (d / "00-omarchy-hooks.conf").write_text("HOOKS=(base udev plymouth block encrypt filesystems fsck)\n")
        self.sb.env.update({"BOXDESK_UNLOCK_MKINITCPIO_CONF": str(self.sb.dir / "mkinitcpio.conf"),
                            "BOXDESK_UNLOCK_MKINITCPIO_D": str(d)})
        self.dropin = d

    def status(self, env=None):
        r = self.sb.run([str(HERE / "boxdesk-unlock"), "status", "--json"], env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def arm_state(self, mode="count", remaining=1):
        self.sb.state.parent.mkdir(parents=True, exist_ok=True)
        self.sb.state.write_text(f"MODE={mode}\nREMAINING={remaining}\n")

    def test_should_report_disarmed_and_no_errors(self):
        s = self.status()
        self.assertEqual((s["passwordless_login"], s["armed"], s["mode"], s["errors"]), (True, False, None, []))

    def test_should_report_armed_inside_window(self):
        self.arm_state()
        s = self.status(env={"FAKE_TIMER": "active"})
        self.assertEqual((s["armed"], s["mode"], s["disarm_timer"]), (True, "next boot", True))
        self.assertEqual(s["disarm_at"], "Wed 2026-12-02 22:30:00 CET")
        self.assertEqual(s["errors"], [])

    def test_should_flag_armed_outside_window(self):
        self.arm_state()
        s = self.status()
        self.assertIn("outside a 30-minute window", s["errors"][0])

    def test_should_flag_always(self):
        self.arm_state("always", 0)
        s = self.status(env={"FAKE_TIMER": "active"})
        self.assertIn("Always", s["errors"][0])

    def test_should_flag_installed_keys_without_hook(self):
        (self.sb.etc / "authorized_keys").write_text("ssh-ed25519 AAAA x\n")
        s = self.status()
        self.assertEqual(s["boot_ssh"]["keys"], 1)
        self.assertFalse(s["boot_ssh"]["in_hooks"])
        self.assertIn("isn't right before encrypt", s["errors"][0])
        shutil.copy(HERE / "zz-boxdesk-unlock.conf", self.dropin)
        s = self.status()
        self.assertTrue(s["boot_ssh"]["in_hooks"])
        self.assertEqual(s["errors"], [])

    def test_should_flag_a_line_without_busybox_encrypt(self):
        (self.dropin / "00-omarchy-hooks.conf").write_text("HOOKS=(base systemd sd-encrypt)\n")
        s = self.status()
        self.assertIn("no longer uses busybox encrypt", s["errors"][0])

    def test_should_read_enrolment_record(self):
        (self.sb.etc / "enrolled").write_text("ENROLLED=2026-12-05T10:00:00+01:00\nKEY_SLOT=1\nDEVICE=/dev/sda2\n")
        self.assertEqual(self.status()["enrolled"], {"at": "2026-12-05T10:00:00+01:00", "slot": 1})

    def test_should_report_no_passwordless_login_before_4_6(self):
        self.sb.remove("omarchy-setup-security-passwordless-login")
        self.assertFalse(self.status()["passwordless_login"])


class OnceAndCancel(UnitTest):
    def test_should_start_the_arm_unit(self):
        r = self.sb.run([str(HERE / "boxdesk-unlock"), "once"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.sb.events("systemctl")[0], {"systemctl": ["start", "boxdesk-unlock-once.service"]})

    def test_should_show_the_journal_when_arming_fails(self):
        r = self.sb.run([str(HERE / "boxdesk-unlock"), "once"], env={"FAKE_SYSTEMCTL_FAIL": "start"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("journal line", r.stderr)
        self.assertIn("not armed", r.stderr)

    def test_should_start_the_disarm_unit(self):
        r = self.sb.run([str(HERE / "boxdesk-unlock"), "cancel"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.sb.events("systemctl")[0], {"systemctl": ["start", "boxdesk-unlock-disarm.service"]})

    def test_should_refuse_enrol_without_a_terminal(self):
        r = self.sb.run([str(HERE / "boxdesk-unlock"), "enrol"])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.sb.events("sudo"), [])


class Apply(UnitTest):
    def setUp(self):
        super().setUp()
        keydir = self.sb.dir / "keys"
        keydir.mkdir()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "boxai", "-f", str(keydir / "k")], check=True)
        self.key = (keydir / "k.pub").read_text().strip()
        private = self.sb.dir / "private.env"
        private.write_text("BOXAI_IP=192.0.2.13\n")
        # A copy of the repo's parts apply reads, with a key in the template.
        repo = self.sb.dir / "repo"
        (repo / "linux/bin").mkdir(parents=True)
        shutil.copy(REPO / "linux/bin/render-private", repo / "linux/bin/render-private")
        (repo / "hosts/boxdesk/unlock").mkdir(parents=True)
        self.template = repo / "hosts/boxdesk/unlock/authorized_keys.tmpl"
        self.template.write_text(f"# test\n{self.key} boxai\n")
        lib = self.sb.dir / "lib"
        lib.mkdir()
        shutil.copy(HERE / "boot-unlock", lib / "boot-unlock")
        initcpio = self.sb.dir / "initcpio"
        initcpio.mkdir()
        (initcpio / "boxdesk-unlock-ssh").write_text("")
        d = self.sb.dir / "mkinitcpio.conf.d"
        d.mkdir()
        (self.sb.dir / "mkinitcpio.conf").write_text("HOOKS=(base udev block boxdesk-unlock-ssh encrypt)\n")
        self.sb.env.update({"BOXDESK_PRIVATE": str(private), "BOXDESK_UNLOCK_LIB": str(lib), "BOXDESK_REPO": str(repo),
                            "BOXDESK_UNLOCK_INITCPIO": str(initcpio),
                            "BOXDESK_UNLOCK_MKINITCPIO_CONF": str(self.sb.dir / "mkinitcpio.conf"),
                            "BOXDESK_UNLOCK_MKINITCPIO_D": str(d)})

    def apply(self, env=None):
        return self.sb.run([str(HERE / "boxdesk-unlock"), "apply"], env=env)

    def test_should_snapshot_install_keys_and_host_key_then_rebuild(self):
        r = self.apply()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("snapshot 6 is in the Limine menu", r.stdout)
        self.assertEqual((self.sb.etc / "authorized_keys").read_text().splitlines(), ["# test", f"{self.key} boxai"])
        self.assertEqual((self.sb.etc / "authorized_keys").stat().st_mode & 0o777, 0o644)
        self.assertTrue((self.sb.etc / "tinyssh/ed25519.pk").exists())
        self.assertTrue((self.sb.etc / "host_key.pub").read_text().startswith("ssh-ed25519 "))
        kinds = [next(iter(e)) for e in self.sb.events() if next(iter(e)) in ("omarchy-snapshot", "makekey", "rebuild")]
        self.assertEqual(kinds, ["omarchy-snapshot", "makekey", "rebuild"])
        self.assertIn("1 keys", r.stdout)

    def test_should_change_nothing_when_snapshot_is_not_in_limine_menu(self):
        r = self.apply(env={"FAKE_SNAPSHOT_UNLISTED": "1", "BOXDESK_UNLOCK_MENU_WAIT": "2"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("isn't in the Limine menu", r.stderr)
        self.assertFalse((self.sb.etc / "authorized_keys").exists())
        self.assertEqual(self.sb.events("rebuild"), [])

    def test_should_refuse_without_sudo_window(self):
        r = self.apply(env={"FAKE_NO_SUDO": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("no sudo window", r.stderr)
        self.assertEqual(self.sb.events("omarchy-snapshot"), [])

    def test_should_refuse_a_key_that_is_not_ed25519(self):
        subprocess.run(["ssh-keygen", "-q", "-t", "ecdsa", "-N", "", "-f", str(self.sb.dir / "keys/e")], check=True)
        ecdsa = (self.sb.dir / "keys/e.pub").read_text().strip()
        self.template.write_text(f"{self.key} boxai\n{ecdsa} phone\n")
        r = self.apply()
        self.assertEqual(r.returncode, 1)
        self.assertIn("only ed25519", r.stderr)
        self.assertEqual(self.sb.events("omarchy-snapshot"), [])

    def test_should_fail_when_the_rebuild_reports_a_failed_kernel(self):
        r = self.apply(env={"FAKE_REBUILD_FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("rebuild failed", r.stderr)


if __name__ == "__main__":
    unittest.main()
