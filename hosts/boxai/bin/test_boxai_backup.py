"""Tests for boxai-backup: run with `python3 hosts/boxai/bin/test_boxai_backup.py`.

Fake restic and sqlite3 on PATH record what boxai-backup asks of them, in a fake $HOME.
One test uses the real restic and sqlite3, when installed, against a local repository in a
temporary folder, to check the real include and exclude lists. Nothing here leaves the machine.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
BACKUP = HERE / "boxai-backup"
LISTS = HERE.parent / "backup"
PW = "pw-never-printed-7f3a9c"

FAKE_RESTIC = r'''#!PYTHON
import json, os, sys
args = sys.argv[1:]
entry = {"args": args, "repo": os.environ.get("RESTIC_REPOSITORY"),
         "has_password": bool(os.environ.get("RESTIC_PASSWORD"))}
if "--files-from-verbatim" in args:
    entry["files"] = open(args[args.index("--files-from-verbatim") + 1]).read().splitlines()
    stage = entry["files"][-1]
    entry["staged"] = sorted(os.listdir(stage))
    entry["stage_mode"] = oct(os.stat(stage).st_mode & 0o777)
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(entry) + "\n")
if args[0] == "backup":
    print(json.dumps({"message_type": "verbose_status", "action": "new", "item": "/x"}))
    print(json.dumps({"message_type": "summary", "files_new": 3, "files_changed": 1,
                      "data_added": 4096, "total_bytes_processed": 9000,
                      "snapshot_id": "0123456789abcdef0123"}))
sys.exit(int(os.environ.get("FAKE_RESTIC_RC_" + args[0].upper(), "0")))
'''

FAKE_SQLITE3 = r'''#!PYTHON
import os, shutil, sys
args = [a for a in sys.argv[1:]]
if args[:1] == ["-cmd"]:
    args = args[2:]
db, sql = args
if sql.startswith(".backup "):
    shutil.copyfile(db, sql.split(" ", 1)[1].strip("'"))
elif sql.startswith("PRAGMA integrity_check"):
    print(os.environ.get("FAKE_INTEGRITY", "ok"))
else:
    sys.exit(64)
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.home = self.dir / "home"
        for path in ("git/homelab.git/objects", "src/homelab/docs", "src/finance-tracker/data/backups",
                     "src/finance-tracker/.venv/lib", "src/finance-tracker/apps/web/node_modules/x",
                     "src/finance-tracker/apps/web/.next", "src/money/data", ".config/finance-tracker"):
            (self.home / path).mkdir(parents=True)
        self.write("src/finance-tracker/.env", "LLM_CATEGORIZER_DISABLED=1\n")
        self.write("src/finance-tracker/secrets.local.txt", "x\n")
        self.write("src/finance-tracker/.venv/lib/big.so", "binary")
        self.write("src/finance-tracker/apps/web/node_modules/x/index.js", "js")
        self.write("src/finance-tracker/apps/web/.next/build", "built")
        self.write("src/finance-tracker/data/backups/finance.db.boxai-2026-11-29", "old")
        self.write("src/money/.env", "LLM_CATEGORIZER_DISABLED=1\n")
        self.write("src/money/data/finance.db", "live")
        self.write("src/homelab/docs/boxai.md", "# boxai\n")
        self.write("git/homelab.git/HEAD", "ref: refs/heads/main\n")
        self.write(".config/finance-tracker/enable-banking.pem", "key")
        self.db = self.home / "src/finance-tracker/data/finance.db"
        self.secrets = self.dir / "restic.env"
        self.secrets.write_text(f"RESTIC_PASSWORD={PW}\n")
        self.secrets.chmod(0o600)
        self.state = self.dir / "state"
        self.stage = self.dir / "run/boxai-backup"
        self.log = self.dir / "calls.log"
        self.bin = self.dir / "bin"
        self.bin.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.home / rel
        path.write_text(text)
        return path

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("RESTIC_")}
        env.update(HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
                   BOXAI_BACKUP_LISTS=str(LISTS), BOXAI_BACKUP_ENV=str(self.secrets),
                   BOXAI_BACKUP_STATE=str(self.state), BOXAI_BACKUP_STAGE=str(self.stage),
                   BOXAI_BACKUP_TODAY="2026-12-02", FAKE_LOG=str(self.log))
        env.update(extra)
        return env

    def backup(self, *args, **extra):
        return subprocess.run(["bash", str(BACKUP), *args], capture_output=True, text=True,
                              env=self.env(**extra), timeout=120)

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def assertNoPassword(self, run):
        self.assertNotIn(PW, run.stdout + run.stderr)
        for path in self.state.rglob("*") if self.state.exists() else []:
            if path.is_file():
                self.assertNotIn(PW, path.read_text(errors="replace"), path)


class WithFakes(Base):
    def setUp(self):
        super().setUp()
        self.db.write_text("sqlite bytes")
        for name, text in (("restic", FAKE_RESTIC), ("sqlite3", FAKE_SQLITE3)):
            script = self.bin / name
            script.write_text(text.replace("#!PYTHON", f"#!{sys.executable}", 1))
            script.chmod(0o755)

    # The backup itself

    def test_should_back_up_the_listed_paths_and_a_staged_database_when_it_is_a_weekday(self):
        run = self.backup()
        self.assertEqual(run.returncode, 0, run.stderr)
        (call,) = self.calls()
        self.assertEqual(call["args"][0], "backup")
        self.assertIn("--files-from-verbatim", call["args"])
        self.assertEqual(call["args"][call["args"].index("--exclude-file") + 1], str(LISTS / "excludes.txt"))
        self.assertEqual(call["files"], [str(self.home / p) for p in
                                         ("git", "src/homelab", "src/finance-tracker", "src/money", ".config/finance-tracker")]
                         + [str(self.stage)])
        self.assertEqual(call["staged"], ["finance.db"])
        self.assertEqual(call["stage_mode"], "0o700")
        self.assertIn("boxai-backup: ok: snapshot 01234567, 3 new, 1 changed, 4096 bytes added", run.stdout)
        self.assertFalse(self.stage.exists(), "the staging copy must be removed")

    def test_should_use_the_storage_box_and_the_password_when_restic_env_sets_only_the_password(self):
        run = self.backup()
        self.assertEqual(run.returncode, 0, run.stderr)
        (call,) = self.calls()
        self.assertEqual(call["repo"], "sftp:storagebox:restic-boxai")
        self.assertTrue(call["has_password"])
        self.assertNoPassword(run)

    def test_should_ignore_the_callers_restic_variables_when_they_point_elsewhere(self):
        run = self.backup(RESTIC_REPOSITORY="sftp:evil:else", RESTIC_PASSWORD="other")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.calls()[0]["repo"], "sftp:storagebox:restic-boxai")

    def test_should_record_the_last_success_when_the_backup_works(self):
        self.assertEqual(self.backup().returncode, 0)
        last = json.loads((self.state / "last-success.json").read_text())
        self.assertEqual(last["snapshot"], "01234567")
        self.assertEqual(last["data_added"], 4096)

    def test_should_not_store_anything_when_dry_run(self):
        run = self.backup("--dry-run")
        self.assertEqual(run.returncode, 0, run.stderr)
        (call,) = self.calls()
        self.assertIn("--dry-run", call["args"])
        self.assertFalse((self.state / "last-success.json").exists())
        self.assertIn("dry run:", run.stdout)

    # Stops before restic

    def test_should_stop_before_restic_when_the_copy_fails_the_integrity_check(self):
        run = self.backup(FAKE_INTEGRITY="*** in database main ***\nPage 3 is never used")
        self.assertEqual(run.returncode, 1)
        self.assertIn("integrity_check", run.stderr)
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.stage.exists())
        self.assertFalse((self.state / "last-success.json").exists())

    def test_should_stop_before_restic_when_an_included_path_is_missing(self):
        shutil.rmtree(self.home / "git")
        run = self.backup()
        self.assertEqual(run.returncode, 1)
        self.assertIn("missing: ~/git", run.stderr)
        self.assertEqual(self.calls(), [])

    def test_should_stop_before_restic_when_the_database_is_missing(self):
        self.db.unlink()
        run = self.backup()
        self.assertEqual(run.returncode, 1)
        self.assertIn("no database", run.stderr)
        self.assertEqual(self.calls(), [])

    def test_should_refuse_when_restic_env_is_readable_by_others(self):
        self.secrets.chmod(0o644)
        run = self.backup()
        self.assertEqual(run.returncode, 1)
        self.assertIn("mode 600", run.stderr)
        self.assertEqual(self.calls(), [])

    def test_should_refuse_when_restic_env_has_no_password(self):
        self.secrets.write_text("RESTIC_REPOSITORY=sftp:storagebox:restic-boxai\n")
        run = self.backup()
        self.assertEqual(run.returncode, 1)
        self.assertIn("no RESTIC_PASSWORD", run.stderr)

    def test_should_fail_when_restic_could_not_read_some_files(self):
        run = self.backup(FAKE_RESTIC_RC_BACKUP="3")
        self.assertEqual(run.returncode, 1)
        self.assertIn("exit 3", run.stderr)
        self.assertFalse((self.state / "last-success.json").exists())
        self.assertNoPassword(run)

    def test_should_refuse_a_second_run_when_one_is_running(self):
        self.state.mkdir(parents=True)
        with open(self.state / "lock", "w") as lock:
            holder = subprocess.Popen(["flock", "-x", str(self.state / "lock"), "sleep", "5"])
            try:
                import time
                time.sleep(0.5)
                run = self.backup()
            finally:
                holder.kill()
                holder.wait()
        self.assertEqual(run.returncode, 1)
        self.assertIn("another backup is running", run.stderr)

    # Sundays

    def sunday_calls(self, day):
        run = self.backup(BOXAI_BACKUP_TODAY=day)
        self.assertEqual(run.returncode, 0, run.stderr)
        return [c["args"] for c in self.calls()]

    def test_should_only_back_up_when_it_is_not_sunday(self):
        self.assertEqual([a[0] for a in self.sunday_calls("2026-12-05")], ["backup"])  # a Saturday

    def test_should_forget_prune_and_read_10_percent_when_it_is_the_first_sunday(self):
        backup, forget, check = self.sunday_calls("2026-12-06")
        self.assertEqual(forget, ["forget", "--quiet", "--host", "boxai", "--tag", "boxai",
                                  "--keep-daily", "7", "--keep-weekly", "5", "--keep-monthly", "12",
                                  "--keep-yearly", "3", "--prune"])
        self.assertEqual(check, ["check", "--quiet", "--read-data-subset=10%"])

    def test_should_forget_prune_and_check_when_it_is_a_later_sunday(self):
        backup, forget, check = self.sunday_calls("2026-12-13")
        self.assertEqual(forget[0], "forget")
        self.assertEqual(check, ["check", "--quiet"])

    def test_should_fail_when_the_sunday_check_fails(self):
        run = self.backup(BOXAI_BACKUP_TODAY="2026-12-13", FAKE_RESTIC_RC_CHECK="1")
        self.assertEqual(run.returncode, 1)
        self.assertIn("restic check failed", run.stderr)
        self.assertTrue((self.state / "last-success.json").exists(), "the backup itself worked")


@unittest.skipUnless(shutil.which("restic") and shutil.which("sqlite3"), "needs restic and sqlite3")
class WithRealRestic(Base):
    """The real lists, through the real restic, into a local repository."""

    def test_should_store_what_the_lists_say_when_backing_up_for_real(self):
        subprocess.run(["sqlite3", str(self.db), "CREATE TABLE t(x); INSERT INTO t VALUES (42);"], check=True)
        (self.db.parent / "finance.db-wal").write_text("live wal")
        repo = self.dir / "repo"
        self.secrets.write_text(f"RESTIC_REPOSITORY={repo}\nRESTIC_PASSWORD={PW}\n")
        env = dict(self.env(), RESTIC_REPOSITORY=str(repo), RESTIC_PASSWORD=PW,
                   PATH=os.environ["PATH"])
        subprocess.run(["restic", "init", "--quiet"], env=env, check=True, capture_output=True)

        run = self.backup(PATH=os.environ["PATH"])
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNoPassword(run)

        listing = subprocess.run(["restic", "ls", "latest", "--json"], env=env, check=True,
                                 capture_output=True, text=True).stdout
        paths = {json.loads(l).get("path") for l in listing.splitlines() if '"path"' in l}
        h = str(self.home)
        for kept in ("/src/finance-tracker/.env", "/src/finance-tracker/secrets.local.txt",
                     "/src/finance-tracker/data/backups/finance.db.boxai-2026-11-29", "/git/homelab.git/HEAD",
                     "/src/homelab/docs/boxai.md", "/.config/finance-tracker/enable-banking.pem", "/src/money/.env"):
            self.assertIn(h + kept, paths)
        self.assertIn(str(self.stage / "finance.db"), paths)
        for dropped in ("/src/finance-tracker/.venv/lib/big.so", "/src/finance-tracker/apps/web/node_modules/x/index.js",
                        "/src/finance-tracker/apps/web/.next/build", "/src/finance-tracker/data/finance.db",
                        "/src/finance-tracker/data/finance.db-wal", "/src/money/data/finance.db"):
            self.assertNotIn(h + dropped, paths)

        target = self.dir / "restore"
        subprocess.run(["restic", "restore", "latest", "--target", str(target), "--include", str(self.stage)],
                       env=env, check=True, capture_output=True)
        restored = target / str(self.stage / "finance.db").lstrip("/")
        out = subprocess.run(["sqlite3", str(restored), "PRAGMA integrity_check; SELECT x FROM t;"],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["ok", "42"])


if __name__ == "__main__":
    unittest.main()
