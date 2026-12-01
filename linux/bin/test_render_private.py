"""Tests for render-private: run with `python3 linux/bin/test_render_private.py`."""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
RENDER = HERE / "render-private"
REPO = HERE.parent.parent
# Documentation addresses (RFC 5737), never real ones: this repo is public.
TEST_IP = "203.0.113.13"


class RenderPrivate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.private = self.write("private.env", f"# a comment\nBOXAI_IP = {TEST_IP}\nEMPTY=\nURL=a=b\n")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text)
        return path

    def render(self, template, *options, private=None):
        env = dict(os.environ, HOME="/home/test")
        return subprocess.run([sys.executable, str(RENDER), *options, str(private or self.private), str(template)],
                              capture_output=True, text=True, env=env)

    def key(self, name):
        """A fresh ed25519 public key line and its SHA256 fingerprint."""
        path = self.dir / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(path)], check=True)
        line = path.with_suffix(".pub").read_text().strip()
        fp = subprocess.run(["ssh-keygen", "-lf", f"{path}.pub"], capture_output=True, text=True,
                            check=True).stdout.split()[1]
        return line, fp

    def assertRefused(self, run, message):
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertIn(message, run.stderr)

    # Placeholders

    def test_should_fill_keys_and_home_when_every_value_exists(self):
        t = self.write("config.tmpl", "ip={{BOXAI_IP}} home={{HOME}} url={{URL}}\n")
        run = self.render(t)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, f"ip={TEST_IP} home=/home/test url=a=b\n")

    def test_should_leave_other_text_unchanged_when_it_is_not_a_placeholder(self):
        text = 'command="git-shell -c \\"$SSH_ORIGINAL_COMMAND\\"" {{lower}} { {X} } {{A-B}}\nno newline'
        run = self.render(self.write("plain.tmpl", text))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, text)

    def test_should_refuse_when_a_key_is_missing_or_empty(self):
        run = self.render(self.write("config.tmpl", "{{NOPE}} {{EMPTY}} {{BOXAI_IP}}\n"))
        self.assertRefused(run, "no value for EMPTY, NOPE")

    def test_should_refuse_when_private_values_are_missing(self):
        run = self.render(self.write("config.tmpl", "x\n"), private=self.dir / "absent.env")
        self.assertRefused(run, "absent.env")

    def test_should_refuse_when_the_template_is_missing(self):
        self.assertRefused(self.render(self.dir / "absent.tmpl"), "absent.tmpl")

    # JSON templates

    def test_should_render_json_when_it_parses(self):
        run = self.render(self.write("policy.json.tmpl", '{"ip": "{{BOXAI_IP}}"}\n'))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, f'{{"ip": "{TEST_IP}"}}\n')

    def test_should_refuse_json_when_rendering_breaks_it(self):
        run = self.render(self.write("policy.json.tmpl", '{"ip": {{BOXAI_IP}}}\n'))
        self.assertRefused(run, "not valid JSON")

    # authorized_keys templates: the lockout guard

    def test_should_render_authorized_keys_when_every_line_parses_and_required_key_is_there(self):
        owner, owner_fp = self.key("owner")
        other, _ = self.key("other")
        text = (f"# managed\n\n{owner}\n"
                f'restrict,command="git-shell -c \\"$SSH_ORIGINAL_COMMAND\\"" {other}\n'
                f'restrict,pty,from="{{{{BOXAI_IP}}}}" {other}\n')
        run = self.render(self.write("authorized_keys.tmpl", text), "--require-key", owner_fp)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, text.replace("{{BOXAI_IP}}", TEST_IP))

    def test_should_refuse_authorized_keys_when_a_line_does_not_parse(self):
        owner, owner_fp = self.key("owner")
        t = self.write("authorized_keys.tmpl", f"{owner}\n\nnot a key\n")
        self.assertRefused(self.render(t, "--require-key", owner_fp), "line 3 is not a key")

    def test_should_refuse_authorized_keys_when_a_key_is_truncated(self):
        owner, owner_fp = self.key("owner")
        kind, blob, comment = owner.split()
        t = self.write("authorized_keys.tmpl", f"{owner}\n{kind} {blob[:-6]} {comment}\n")
        self.assertRefused(self.render(t, "--require-key", owner_fp), "line 2 is not a key")

    def test_should_refuse_authorized_keys_when_a_line_breaks_after_rendering(self):
        owner, owner_fp = self.key("owner")
        private = self.write("bad.env", 'BOXAI_IP=1.2.3.4" junk\n')
        t = self.write("authorized_keys.tmpl", f'from="{{{{BOXAI_IP}}}}" {owner}\n')
        self.assertRefused(self.render(t, "--require-key", owner_fp, private=private), "line 1 is not a key")

    def test_should_refuse_authorized_keys_when_the_required_key_is_missing(self):
        _, owner_fp = self.key("owner")
        other, _ = self.key("other")
        t = self.write("authorized_keys.tmpl", f"{other}\n")
        self.assertRefused(self.render(t, "--require-key", owner_fp), f"required key missing: {owner_fp}")

    def test_should_refuse_authorized_keys_when_the_template_is_empty(self):
        _, owner_fp = self.key("owner")
        t = self.write("authorized_keys.tmpl", "# nothing\n")
        self.assertRefused(self.render(t, "--require-key", owner_fp), "required key missing")

    def test_should_ignore_require_key_when_the_template_is_not_authorized_keys(self):
        run = self.render(self.write("config.tmpl", "not a key\n"), "--require-key", "SHA256:x")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, "not a key\n")

    # The repo's own templates

    def test_should_render_every_template_in_the_repo_when_every_example_key_has_a_value(self):
        keys = set()
        for example in REPO.glob("hosts/*/private.env.example"):
            keys |= set(re.findall(r"^([A-Z0-9_]+)=", example.read_text(), re.M))
        private = self.write("all.env", "".join(f"{k}={TEST_IP if k.endswith('_IP') else 'x-' + k}\n" for k in keys))
        templates = sorted(REPO.glob("hosts/*/**/*.tmpl"))
        self.assertTrue(templates)
        for t in templates:
            with self.subTest(template=str(t.relative_to(REPO))):
                run = self.render(t, private=private)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertIsNone(re.search(r"\{\{[A-Z0-9_]+\}\}", run.stdout), "a placeholder is left")

    def test_should_keep_the_owner_key_when_boxai_renders_its_authorized_keys(self):
        tool = (REPO / "hosts/boxai/bin/boxai").read_text()
        owner_fp = re.search(r"^OWNER_KEY='(SHA256:[^']+)'", tool, re.M).group(1)
        private = self.write("boxai.env", f"BOXDESK_IP={TEST_IP}\n")
        run = self.render(REPO / "hosts/boxai/ssh/authorized_keys.tmpl", "--require-key", owner_fp, private=private)
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
