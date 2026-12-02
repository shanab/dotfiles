"""herdr-core through the `hc` CLI, and the plugin process check (/proc)."""
import asyncio
import json
import os


class HerdrError(RuntimeError):
    pass


class Herdr:
    """The real thing. Tests use a fake with the same methods."""

    def __init__(self, hc: str = "hc", timeout: float = 20.0):
        self.hc = hc
        self.timeout = timeout

    async def _run(self, *args: str, timeout: float | None = None) -> tuple[str, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.hc, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except OSError as e:
            raise HerdrError(f"hc not runnable: {e}") from e
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout or self.timeout)
        except asyncio.TimeoutError:
            proc.kill()
            raise HerdrError(f"hc {args[0]} timed out")
        return out.decode(errors="replace"), err.decode(errors="replace")

    async def _json(self, *args: str, timeout: float | None = None) -> dict:
        out, err = await self._run(*args, "--json", timeout=timeout)
        # hc prints its answer on stdout, and an error object on stderr (exit 3 for not_found)
        try:
            data = json.loads(out if out.strip() else err)
        except ValueError as e:
            raise HerdrError(f"hc {args[0]}: no JSON answer") from e
        if isinstance(data, dict) and "error" in data and isinstance(data["error"], dict):
            if data["error"].get("kind") == "not_found":
                return {}
            raise HerdrError(f"hc {args[0]}: {data['error'].get('message')}")
        return data

    async def get(self, terminal: str) -> dict:
        """The terminal's facts, or {} when there's no such terminal."""
        return await self._json("get", terminal)

    async def read(self, terminal: str) -> str:
        data = await self._json("read", terminal)
        return str(data.get("text") or "")

    async def interrupt(self, terminal: str) -> dict:
        return await self._json("interrupt", terminal, timeout=20)


def is_live_claude(term: dict) -> bool:
    return term.get("state") == "live" and (term.get("foreground") or {}).get("name") == "claude"


def has_label(term: dict, label: str) -> bool:
    k, _, v = label.partition("=")
    return (term.get("labels") or {}).get(k) == v


def agent_state(term: dict) -> str | None:
    return (term.get("status") or {}).get("state")


def screen_tail(text: str, lines: int) -> str:
    rows = [r.rstrip() for r in (text or "").splitlines()]
    while rows and not rows[-1]:
        rows.pop()
    return "\n".join(rows[-lines:]) if lines > 0 else ""


def _children() -> dict[int, list[int]]:
    kids: dict[int, list[int]] = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            with open(f"/proc/{p}/stat") as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        kids.setdefault(ppid, []).append(int(p))
    return kids


def plugin_running(claude_pid: int | None) -> bool | None:
    """True when a `bun … server.ts` of the Discord plugin runs under the claude process, False when none does,
    None when /proc doesn't say: a sandbox (systemd's PrivateTmp, for one) can hide other processes' cwd.
    "Can't tell" mustn't count as "no plugin", or the watchdog would restart a healthy session."""
    if not claude_pid:
        return False
    kids = _children()
    todo = list(kids.get(claude_pid, []))
    unsure = False
    while todo:
        pid = todo.pop()
        todo.extend(kids.get(pid, []))
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")
        except OSError:
            continue  # gone
        if not any(a.endswith(b"server.ts") for a in argv):
            continue
        try:
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except PermissionError:
            unsure = True
            continue
        except OSError:
            continue  # gone
        if "/discord" in cwd:
            return True
    return None if unsure else False
