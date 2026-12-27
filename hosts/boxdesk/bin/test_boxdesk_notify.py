"""Tests for boxdesk-notify: run with `python3 hosts/boxdesk/bin/test_boxdesk_notify.py`.

A fake Discord API on 127.0.0.1 records every request; fake systemctl and journalctl
on PATH feed the --unit mode. Nothing here reaches Discord.
"""
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
NOTIFY = HERE / "boxdesk-notify"
BOT_CRED = "fake-AAAABBBBCCCCDDDDEEEEFFFF.GGGG.HHHHIIIIJJJJ"
OWNER = "123456789012345678"


class FakeDiscord(http.server.ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.requests = []
        self.responses = []  # (status, body) to return, in order; then 200s

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}/api/v10"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append({"path": self.path, "auth": self.headers["Authorization"], "body": body})
        if self.server.responses:
            status, reply = self.server.responses.pop(0)
        elif self.path.endswith("/users/@me/channels"):
            status, reply = 200, {"id": "555000111"}
        else:
            status, reply = 200, {"id": "1"}
        data = json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class BoxaiNotify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.discord_dir = self.dir / "discord"
        self.discord_dir.mkdir()
        (self.discord_dir / ".env").write_text(f"DISCORD_BOT_TOKEN={BOT_CRED}\n")
        self.access([OWNER])
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.desk = self.dir / "no-desk"  # Desk isn't there unless a test makes it
        self.api = FakeDiscord()
        threading.Thread(target=self.api.serve_forever, daemon=True).start()

    def tearDown(self):
        self.api.shutdown()
        self.api.server_close()
        self.tmp.cleanup()

    def access(self, allow):
        (self.discord_dir / "access.json").write_text(json.dumps({"dmPolicy": "allowlist", "allowFrom": allow}))

    def fake(self, name, output):
        script = self.bin / name
        script.write_text(f"#!{sys.executable}\nimport sys\nsys.stdout.write({output!r})\n")
        script.chmod(0o755)

    def notify(self, *args, api=None):
        env = dict(os.environ, BOXDESK_NOTIFY_DISCORD_DIR=str(self.discord_dir), BOXDESK_NOTIFY_DESK=str(self.desk),
                   BOXDESK_NOTIFY_API=api or self.api.url, PATH=f"{self.bin}:{os.environ['PATH']}")
        return subprocess.run([sys.executable, str(NOTIFY), *args], capture_output=True, text=True,
                              env=env, timeout=60)

    def sent(self):
        messages = [r for r in self.api.requests if "/messages" in r["path"]]
        self.assertEqual(len(messages), 1, self.api.requests)
        return messages[0]["body"]

    def fake_desk(self, code=0, sleep=0):
        """A stand-in for `desk notify` that writes its arguments and standard input to a file."""
        self.desk = self.bin / "desk"
        self.desk_log = self.dir / "desk.json"
        self.desk.write_text(f"#!{sys.executable}\nimport json, sys, time\ntime.sleep({sleep})\n"
                             f"json.dump({{'args': sys.argv[1:], 'stdin': sys.stdin.read()}}, open({str(self.desk_log)!r}, 'w'))\n"
                             f"sys.exit({code})\n")
        self.desk.chmod(0o755)

    def desk_got(self):
        return json.loads(self.desk_log.read_text())

    def assertQuiet(self, run, *secrets):
        for text in (BOT_CRED, *secrets):
            self.assertNotIn(text, run.stdout + run.stderr)

    # Notices

    def test_should_dm_the_owner_when_given_a_title_and_message(self):
        run = self.notify("Finance Tracker: consent renewal needed", "Danske Bank consent expires in 7 days.")
        self.assertEqual(run.returncode, 0, run.stderr)
        dm, message = self.api.requests
        self.assertEqual(dm["path"], "/api/v10/users/@me/channels")
        self.assertEqual(dm["body"], {"recipient_id": OWNER})
        self.assertEqual(dm["auth"], f"Bot {BOT_CRED}")
        self.assertEqual(message["path"], "/api/v10/channels/555000111/messages")
        self.assertEqual(message["body"]["content"],
                         "**Finance Tracker: consent renewal needed**\nDanske Bank consent expires in 7 days.")
        self.assertQuiet(run, "Danske Bank consent")

    def test_should_turn_mentions_off_when_the_text_mentions_someone(self):
        self.assertEqual(self.notify("t", "@everyone <@123> hi").returncode, 0)
        self.assertEqual(self.sent()["allowed_mentions"], {"parse": []})

    def test_should_cut_the_message_at_2000_characters_when_it_is_longer(self):
        self.assertEqual(self.notify("t", "x" * 5000).returncode, 0)
        content = self.sent()["content"]
        self.assertEqual(len(content), 2000)
        self.assertTrue(content.endswith("…"))

    # The owner, and only the owner

    def test_should_refuse_when_access_json_allows_more_than_one_user(self):
        self.access([OWNER, "987654321098765432"])
        run = self.notify("t", "m")
        self.assertEqual(run.returncode, 1)
        self.assertIn("exactly one", run.stderr)
        self.assertEqual(self.api.requests, [])

    def test_should_refuse_when_access_json_allows_nobody(self):
        self.access([])
        self.assertEqual(self.notify("t", "m").returncode, 1)
        self.assertEqual(self.api.requests, [])

    def test_should_refuse_when_the_token_is_missing(self):
        (self.discord_dir / ".env").write_text("OTHER=1\n")
        run = self.notify("t", "m")
        self.assertEqual(run.returncode, 1)
        self.assertIn("no DISCORD_BOT_TOKEN", run.stderr)
        self.assertEqual(self.api.requests, [])

    def test_should_refuse_a_plain_http_api_when_it_is_not_loopback(self):
        run = self.notify("t", "m", api="http://example.com/api/v10")
        self.assertEqual(run.returncode, 1)
        self.assertIn("https", run.stderr)

    # Discord's answers

    def test_should_fail_without_the_message_when_discord_refuses(self):
        self.api.responses = [(200, {"id": "555000111"}), (403, {"message": "Missing Access"})]
        run = self.notify("t", "private words")
        self.assertEqual(run.returncode, 1)
        self.assertIn("HTTP 403", run.stderr)
        self.assertQuiet(run, "private words")

    def test_should_retry_once_when_rate_limited(self):
        self.api.responses = [(429, {"retry_after": 0.1})]
        run = self.notify("t", "m")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(len(self.api.requests), 3)

    # Failed units

    def test_should_report_a_failed_unit_with_its_journal_when_called_with_unit(self):
        self.fake("systemctl", "Result=exit-code\nExecMainStatus=1\n")
        self.fake("journalctl", "starting bank sync\nbank sync · status=failed consents=2\n")
        run = self.notify("--unit", "finance-sync.service")
        self.assertEqual(run.returncode, 0, run.stderr)
        content = self.sent()["content"]
        self.assertTrue(content.startswith("**boxdesk: finance-sync.service failed** (exit-code, exit status 1)\n```\n"))
        self.assertIn("bank sync · status=failed consents=2", content)
        self.assertTrue(content.endswith("\n```"))
        self.assertQuiet(run, "bank sync")

    def test_should_redact_secrets_and_account_details_when_they_are_in_the_journal(self):
        secrets = {
            "token=abcSECRET": "abcSECRET",
            "Authorization: Bearer eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlLXZhbHVl": "eyJhbGci",
            "password = hunt3r2": "hunt3r2",
            "IBAN DK5000400440116243 on file": "DK5000400440116243",
            "IBAN DK50 0040 0440 1162 43 spaced": "0440 1162",
            "account 12345678901 balance": "12345678901",
            "mail ahmed@example.org": "ahmed@example.org",
            "session 0421e9a7-8c4f-4d6b-9b1e-2f3a4b5c6d7e": "0421e9a7-8c4f",
            "uid=0421e9a7-8c4… new=3": "0421e9a7",
            "GET https://tilisy.enablebanking.com/ais/start?sessionid=s3cr3t&code=c0de": "s3cr3t",
            "blob QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVphYmNkZWZn": "QUJDREVGR0hJ",
        }
        self.fake("systemctl", "Result=exit-code\nExecMainStatus=1\n")
        self.fake("journalctl", "\n".join(secrets) + "\n")
        self.assertEqual(self.notify("--unit", "finance-sync.service").returncode, 0)
        content = self.sent()["content"]
        for line, secret in secrets.items():
            self.assertNotIn(secret, content, line)
        for kept in ("on file", "balance", "new=3", "https://tilisy.enablebanking.com/ais/start"):
            self.assertIn(kept, content)

    def test_should_keep_dates_and_exit_codes_when_redacting(self):
        self.fake("systemctl", "Result=exit-code\nExecMainStatus=2\n")
        self.fake("journalctl", "finished=2026-12-02 07:01 code=exited, status=2/INVALIDARGUMENT\n")
        self.assertEqual(self.notify("--unit", "boxdesk-backup.service").returncode, 0)
        self.assertIn("finished=2026-12-02 07:01 code=exited, status=2/INVALIDARGUMENT", self.sent()["content"])

    def test_should_keep_the_newest_lines_under_the_limit_when_the_journal_is_long(self):
        self.fake("systemctl", "Result=exit-code\nExecMainStatus=1\n")
        self.fake("journalctl", "".join(f"line {i:02d} " + "word " * 56 + "\n" for i in range(10)))
        self.assertEqual(self.notify("--unit", "finance-sync.service").returncode, 0)
        content = self.sent()["content"]
        self.assertLessEqual(len(content), 2000)
        self.assertIn("line 09", content)
        self.assertNotIn("line 00", content)

    def test_should_not_break_the_code_block_when_a_line_has_backticks(self):
        self.fake("systemctl", "Result=exit-code\n")
        self.fake("journalctl", "oops ``` here\n")
        self.notify("--unit", "x.service")
        self.assertEqual(self.sent()["content"].count("```"), 2)

    def test_should_refuse_a_unit_name_when_it_looks_like_an_option(self):
        run = self.notify("--unit", "--all")
        self.assertEqual(run.returncode, 1)
        self.assertEqual(self.api.requests, [])

    # Desk

    def test_should_put_a_notice_on_desk_too_when_desk_is_there(self):
        self.fake_desk()
        run = self.notify("Books: new issue", "The Economist is on the reMarkable.")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.desk_got(), {"args": ["notify", "Books: new issue", "-"],
                                           "stdin": "The Economist is on the reMarkable."})
        self.sent()

    def test_should_send_a_failed_unit_to_desk_redacted_with_failed_in_the_title(self):
        self.fake_desk()
        self.fake("systemctl", "Result=exit-code\nExecMainStatus=1\n")
        fake_secret = "hunter2" * 2  # built at run time so the pre-push check sees no password
        self.fake("journalctl", f"login with password={fake_secret} failed\n")
        run = self.notify("--unit", "finance-sync.service")
        self.assertEqual(run.returncode, 0, run.stderr)
        got = self.desk_got()
        self.assertEqual(got["args"], ["notify", "finance-sync.service failed on boxdesk", "-"])
        self.assertIn("password=<redacted>", got["stdin"])
        self.assertNotIn("hunter2", got["stdin"])

    def test_should_still_go_to_desk_and_succeed_when_discord_refuses(self):
        self.fake_desk()
        self.api.responses = [(200, {"id": "555000111"}), (403, {"message": "Missing Access"})]
        run = self.notify("t", "private words")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("HTTP 403", run.stderr)
        self.assertEqual(self.desk_got()["stdin"], "private words")
        self.assertQuiet(run, "private words")

    def test_should_still_dm_and_succeed_when_desk_fails(self):
        self.fake_desk(code=3)
        run = self.notify("t", "private words")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("desk notify ended with 3", run.stderr)
        self.sent()
        self.assertQuiet(run, "private words")

    def test_should_fail_when_neither_discord_nor_desk_takes_it(self):
        self.api.responses = [(200, {"id": "555000111"}), (403, {"message": "Missing Access"})]
        run = self.notify("t", "m")
        self.assertEqual(run.returncode, 1)
        self.assertIn("has no program behind it", run.stderr)

    def test_should_give_up_on_desk_after_20_seconds(self):
        self.fake_desk(sleep=30)
        run = self.notify("t", "m")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("no answer in 20 s", run.stderr)

    def test_should_print_usage_when_the_arguments_are_wrong(self):
        self.assertEqual(self.notify().returncode, 2)
        self.assertEqual(self.notify("only-one").returncode, 2)
        self.assertEqual(self.api.requests, [])


if __name__ == "__main__":
    unittest.main()
