import pytest

from boxdesk_discord.redact import MARK, cut, redact

SECRETS = [
    "MTIz" + "x" * 22 + ".Gabc" + "DE." + "a" * 38,  # Discord-shaped, built here so secret scanners skip it
    "ghp_" + "a1B2" * 9,
    "github_pat_" + "A1b2_" * 6,
    "sk-ant-api03-" + "x" * 30,
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "xoxb-1234567890-abcdefghij",
    "0123456789abcdef" * 3,  # 48 hex
    "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5bC7dE9fG",  # opaque, mixed
]


@pytest.mark.parametrize("secret", SECRETS)
def test_should_hide_secret_when_it_appears_in_text(secret):
    out = redact(f"before {secret} after")
    assert secret not in out and MARK in out
    assert out.startswith("before ") and out.endswith(" after")


@pytest.mark.parametrize("text", [
    "DISCORD_BOT_TOKEN=abc123", "export GH_TOKEN='abc def'", 'password: "hunter2"', "MY_API_KEY = zzz",
])
def test_should_hide_value_when_name_looks_secret(text):
    out = redact(text)
    assert MARK in out
    assert not any(v in out for v in ("abc123", "abc def", "hunter2", "zzz"))


def test_should_hide_whole_pem_block_when_private_key():
    pem = "-----BEGIN OPENSSH " "PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAA\n-----END OPENSSH PRIVATE KEY-----"
    assert redact("k:\n" + pem) == "k:\n" + MARK


def test_should_hide_authorization_header_value():
    assert redact("Authorization: Bot abc.def.ghi") == f"Authorization: {MARK}"


@pytest.mark.parametrize("text", [
    "/home/shanab/.local/share/boxdesk-discord/claude-settings.json",
    "commit 8c2481a0f3b1c2d4e5f60718293a4b5c6d7e8f90",  # a git SHA (40 hex) stays
    "/nix/store/2kq0r3jz6vm8pls6f6xvr8b6hg5xh1yq-python3-3.13.18",
    "git status && ls -la ~/src",
])
def test_should_keep_text_when_not_secret(text):
    assert redact(text) == text


def test_should_return_empty_when_none():
    assert redact(None) == ""


def test_cut_should_end_with_ellipsis_when_too_long():
    assert cut("abcdef", 4) == "abc…"
    assert cut("abc", 4) == "abc"
    assert cut(None, 4) == ""
