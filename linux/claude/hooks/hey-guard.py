#!/usr/bin/env python3
"""Claude Code PreToolUse hook (Bash) for boxdesk: HEY CLI reads and drafts run without asking,
and every send asks Ahmed.

  allow  every command in the Bash call is a HEY read or draft (plus plain text filters)
  ask    any HEY command in the call sends mail, shares a thread, signs in, or can't be parsed
  none   anything else; the permission rules and auto mode decide as usual

Sending: compose and reply without --draft (reply --dry-run doesn't send), forward, draft send,
bulk-reply send, share, mcp. Hidden sends (a script or a program that calls hey itself) aren't
visible here; auto mode's soft_deny rule for hey sends is the backstop.

The hook never blocks: on any error it answers ask when the command mentions hey, otherwise nothing.
Decisions are logged without arguments (no addresses or message text).
"""
import json
import os
import re
import shlex
import sys
import time

READ = {
    "account list", "account senders", "attachment list", "attachment save", "auth status",
    "box list", "box view", "bubble list", "bulk-reply preview", "bundle view", "calendar list",
    "clip list", "collection list", "collection view", "commands", "config show",
    "config trusted-locals", "contact list", "contact note show", "contact show", "contact threads",
    "doctor", "draft list", "draft show", "event day", "event list", "event week", "habit list",
    "journal list", "journal read", "label list", "label view", "profile list", "profile show",
    "screener history", "screener list", "search", "search filters", "set-aside group list",
    "set-aside group view", "set-aside view", "snippet list", "thread read", "timetrack categories",
    "timetrack current", "timetrack export", "timetrack list", "todo list", "version", "watch",
    "workflow list", "workflow view", "workflow stage",
}
DRAFT = {"draft edit", "draft delete"}
SEND = {"forward", "draft send", "bulk-reply send", "share", "mcp"}
SIGN_IN = {"auth login", "login", ""}  # bare `hey` opens the sign-in and setup wizard
DRAFTABLE = {"compose", "reply"}
KNOWN = READ | DRAFT | SEND | SIGN_IN | DRAFTABLE | {
    "auth logout", "auth refresh", "auth token", "logout", "bubble pop", "bubble up", "bulk-reply undo",
    "clip create", "clip delete", "collection add", "collection create", "collection remove",
    "collection update", "config set", "config trust-local", "config untrust-local", "contact add",
    "contact bundle", "contact deliver", "contact hide", "contact note delete", "contact note set",
    "contact photo remove", "contact photo set", "contact show-again", "contact unbundle",
    "contact update", "event add", "event delete", "event edit", "habit complete", "habit create",
    "habit delete", "habit edit", "habit uncomplete", "ignore", "journal write", "label add",
    "label create", "label remove", "move", "profile create", "profile delete", "profile set-default",
    "restore", "screener approve", "screener clear", "screener deny", "seen", "set-aside group add",
    "set-aside group create", "set-aside group delete", "set-aside group remove", "setup agents",
    "setup claude", "setup codex", "setup grok", "setup omarchy", "shell-completion generate",
    "shell-completion install", "skill install", "snippet create", "snippet delete", "snippet update",
    "spam", "stop-ignoring", "thread comment", "thread update", "timetrack category create",
    "timetrack category delete", "timetrack category rename", "timetrack delete", "timetrack edit",
    "timetrack start", "timetrack stop", "todo add", "todo complete", "todo delete", "todo uncomplete",
    "trash", "tui", "unseen", "unshare", "upgrade", "workflow add", "workflow create",
    "workflow delete", "workflow move", "workflow remove", "workflow update",
}
VALUE_FLAGS = {"--account", "--base-url", "--jq", "--profile", "-P"}
WRAPPERS = {"timeout", "time", "nice", "nohup", "stdbuf", "command", "builtin", "env", "xargs",
            "sudo", "mise", "exec", "noglob", "doas"}
SHELLS = {"bash", "sh", "zsh", "dash"}
# Plain filters that may follow a HEY read in a pipeline without changing the decision.
FILTERS = {"head", "tail", "wc", "sort", "uniq", "grep", "cut", "tr", "jq", "cat", "column", "fold",
           "fmt", "less", "more", "true", "echo", "printf", "nl", "rev", "tac"}
SEPARATORS = set("|&;()")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
LOG = os.path.expanduser("~/.local/state/hey-guard/decisions.log")


def tokens(command):
    # Newlines and backticks separate commands too (a backtick in quoted text only makes this stricter).
    lex = shlex.shlex(command.replace("\n", " ; ").replace("`", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def segments(command):
    out, seg = [], []
    for t in tokens(command):
        if t and set(t) <= SEPARATORS:
            out.append(seg)
            seg = []
        elif t:
            seg.append(t)
    out.append(seg)
    return [s for s in out if s]


def flag_on(args, name):
    """True when the bool flag --name is set: `--name`, or `--name=<anything but false>`."""
    on = False
    for a in args:
        if a == name:
            on = True
        elif a.startswith(name + "="):
            on = a.split("=", 1)[1].lower() not in ("false", "0", "f")
    return on


def classify_hey(args):
    """Kind of one hey invocation, from the arguments after `hey`: read, draft, send, ask or other."""
    if "--help" in args or "-h" in args:
        return "read", "help"
    if args[:1] in (["--version"], ["-V"], ["version"]):
        return "read", "version"
    words, i = [], 0
    while i < len(args) and len(words) < 3:
        a = args[i]
        if a in VALUE_FLAGS:
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        words.append(a)
        i += 1
    path = ""
    for n in (3, 2, 1):
        candidate = " ".join(words[:n])
        if len(words) >= n and candidate in KNOWN:
            path = candidate
            break
    if not path and words:
        return "other", " ".join(words[:2])
    if path in DRAFTABLE:
        if flag_on(args, "--draft") or (path == "reply" and flag_on(args, "--dry-run")):
            return "draft", path
        return "send", path
    if path in SEND:
        return "send", path
    if path in SIGN_IN:
        return "ask", path or "hey (setup wizard)"
    if path in READ:
        return "read", path
    if path in DRAFT:
        return "draft", path
    return "other", path


def is_hey(token):
    return os.path.basename(token) == "hey"


def classify_segment(seg):
    """Return a list of (kind, path) for the hey invocations in one simple command.
    An empty list means the segment isn't a hey command."""
    i = 0
    while i < len(seg) and ASSIGNMENT.match(seg[i]):
        i += 1
    if i >= len(seg):
        return []
    prog = os.path.basename(seg[i])
    rest = seg[i + 1:]
    if prog == "hey":
        return [classify_hey(rest)]
    if prog in WRAPPERS:
        for j, t in enumerate(rest):
            if is_hey(t):
                return [classify_hey(rest[j + 1:])]
        return []
    if prog in SHELLS and "-c" in rest:
        k = rest.index("-c")
        return classify_command(rest[k + 1]) if k + 1 < len(rest) else []
    if prog == "eval":
        return classify_command(" ".join(rest))
    if prog == "ssh" and any("hey" in t for t in rest):
        found = []
        for j, t in enumerate(rest):
            if is_hey(t):
                found.append(classify_hey(rest[j + 1:]))
                break
            if "hey" in t and " " in t:  # the remote command quoted as one word
                found.extend(classify_command(t))
        # A remote hey is never allowed by this hook; only its sends are flagged.
        return [(k, p) if k in ("send", "ask") else ("other", "ssh " + p) for k, p in found] or [("other", "ssh")]
    return []


def classify_command(command):
    found = []
    for seg in segments(command):
        found.extend(classify_segment(seg))
    return found


def decide(command):
    """(decision, reason) where decision is allow, ask or None."""
    if not re.search(r"\bhey\b", command):
        return None, ""
    try:
        segs = segments(command)
        found, plain = [], True
        for seg in segs:
            kinds = classify_segment(seg)
            if kinds:
                found.extend(kinds)
                continue
            prog_i = 0
            while prog_i < len(seg) and ASSIGNMENT.match(seg[prog_i]):
                prog_i += 1
            prog = os.path.basename(seg[prog_i]) if prog_i < len(seg) else ""
            if prog not in FILTERS:
                plain = False
        if not found:
            return None, ""
        sends = sorted({p for k, p in found if k == "send"})
        if sends:
            return "ask", "HEY send (" + ", ".join(sends) + "): Ahmed approves every email that goes out"
        others = sorted({p for k, p in found if k == "ask"})
        if others:
            return "ask", "HEY " + ", ".join(others) + ": needs Ahmed"
        redirect = any(t in (">", ">>", ">|", "&>", "<>") or t.startswith(">") for s in segs for t in s)
        if plain and not redirect and all(k in ("read", "draft") for k, _ in found):
            return "allow", "HEY read or draft (boxdesk policy)"
        return None, ""
    except Exception:
        return "ask", "HEY command the guard couldn't read; Ahmed approves"


def log(session, decision, reason):
    try:
        os.makedirs(os.path.dirname(LOG), mode=0o700, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(json.dumps({"ts": int(time.time()), "session": session, "decision": decision,
                                "reason": reason}) + "\n")
    except Exception:
        pass


def main():
    try:
        event = json.load(sys.stdin)
        command = (event.get("tool_input") or {}).get("command") or ""
        session = event.get("session_id")
    except Exception:
        return
    decision, reason = decide(command)
    if not decision:
        return
    log(session, decision, reason)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                              "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
    sys.exit(0)
