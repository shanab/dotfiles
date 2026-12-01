"""Redaction for everything the companion shows: step summaries, screens, last messages.

Stdlib only: the hook imports it too. Best effort, not a guarantee; the output goes only
to Ahmed's DM, which already sees the same session in the Claude app.
"""
import re

MARK = "[redacted]"

_PATTERNS = [
    # PEM private keys, whole block (or up to the end when it's cut off)
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S),
    # Authorization headers
    re.compile(r"(?i)(?<=authorization: )(?:bot|bearer|basic) \S+"),
    # Discord bot tokens: three base64url parts separated by dots
    re.compile(r"\b[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}\b"),
    # GitHub
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b"),
    # Anthropic and other sk- keys
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    # AWS access key ids
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    # Slack
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
]

# NAME=value or NAME: value where NAME looks secret
_KV = re.compile(
    r"(?i)\b([A-Z0-9_.-]*(?:TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|API_?KEY|PRIVATE_?KEY|ACCESS_?KEY|CREDENTIALS?|AUTH)[A-Z0-9_.-]*)"
    r"(\s*[=:]\s*)(\"[^\"\n]*\"|'[^'\n]*'|[^\s\"',;]+)"
)

# Long opaque runs: base64url-ish with upper, lower and digits (not paths, not Nix hashes),
# and hex longer than a git SHA
_OPAQUE = re.compile(r"[A-Za-z0-9_+=-]{40,}")
_HEX = re.compile(r"\b[0-9a-fA-F]{41,}\b")


def _opaque(m: re.Match) -> str:
    s = m.group(0)
    if re.search(r"[A-Z]", s) and re.search(r"[a-z]", s) and re.search(r"[0-9]", s):
        return MARK
    return s


def redact(text: str | None) -> str:
    if not text:
        return ""
    for p in _PATTERNS:
        text = p.sub(MARK, text)
    text = _KV.sub(lambda m: m.group(1) + m.group(2) + MARK, text)
    text = _HEX.sub(MARK, text)
    text = _OPAQUE.sub(_opaque, text)
    return text


def cut(text: str | None, limit: int) -> str:
    """At most `limit` characters, ending with an ellipsis when cut."""
    text = text or ""
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"
