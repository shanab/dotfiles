"""Voice messages on boxdesk: a clip in, its words out (homelab docs/discord-voice-spec.md, section 4).

ffmpeg converts the clip to 16 kHz mono WAV, cut at `max_seconds`, and whisper.cpp's
`whisper-cli` turns the WAV into text, printed on stdout so the transcript never touches
disk. Both get argument lists (no shell), timeouts, and an environment with only PATH, HOME,
TMPDIR, TZ and the locale, so neither sees the Discord bot token. whisper uses `threads` of
boxdesk's 4 cores, so one clip runs at a time: a flock on ~/.local/state/boxdesk-discord/voice.lock.

Used by hook/boxdesk-discord-voice. Standard library only, Python 3.11 or later (tomllib).
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import re
import shutil
import subprocess
import time
import tomllib
import wave
from dataclasses import dataclass
from pathlib import Path

CONFIG = "~/.config/boxdesk-discord/config.toml"
LOCK = "~/.local/state/boxdesk-discord/voice.lock"
DEFAULT_MODEL = "~/.local/share/whisper.cpp/ggml-small.bin"
DEFAULT_BUDGET = 170.0  # seconds; the hook's own limit, below Claude Code's 180 s timeout
LOCK_RESERVE = 10.0     # waiting for the lock gives up when less than this is left
CHILD_ENV = ("PATH", "HOME", "TMPDIR", "TZ", "LANG")

# whisper.cpp's markers for stretches without speech, also when mixed with words
BLANK = re.compile(r"\[(?:BLANK_AUDIO|MUSIC|SILENCE|NO SPEECH|INAUDIBLE)\]|\((?:silence|music|no speech)\)",
                   re.IGNORECASE)
# a whole segment that is only a caption, such as "(wind blowing)", "[Music]" or "*sigh*"
CAPTION = re.compile(r"^(?:\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫\s]+)$")
LANGUAGE = re.compile(r"^(?:auto|[a-z]{2,3})$")


class VoiceError(RuntimeError):
    """A clip couldn't be turned into text. The message is a reason to show Ahmed."""


@dataclass(frozen=True)
class Settings:
    """The `[voice]` table of ~/.config/boxdesk-discord/config.toml (companion spec, section 11)."""

    model: Path
    language: str = "en"
    threads: int = 4
    max_seconds: int = 300
    show_transcript: bool = True


def load_settings(path: str | os.PathLike | None = None) -> tuple[Settings, list[str]]:
    """The voice settings, and what was wrong with the file. A bad value falls back to its default."""
    file = Path(os.path.expanduser(str(path or CONFIG)))
    problems: list[str] = []
    table: dict = {}
    try:
        with open(file, "rb") as f:
            table = tomllib.load(f).get("voice") or {}
    except FileNotFoundError:
        pass
    except (OSError, tomllib.TOMLDecodeError) as e:
        problems.append(f"{file}: {e}")
    if not isinstance(table, dict):
        problems.append(f"{file}: [voice] isn't a table")
        table = {}

    def pick(key, ok, default):
        if key not in table:
            return default
        value = table[key]
        if ok(value):
            return value
        problems.append(f"{file}: voice.{key} = {value!r} isn't valid; using {default!r}")
        return default

    def is_int(lo, hi):
        return lambda v: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi

    model = pick("model", lambda v: isinstance(v, str) and v.strip() != "", DEFAULT_MODEL)
    settings = Settings(
        model=Path(os.path.expanduser(model)),
        language=pick("language", lambda v: isinstance(v, str) and LANGUAGE.match(v) is not None, "en"),
        threads=pick("threads", is_int(1, 64), 4),
        max_seconds=pick("max_seconds", is_int(1, 600), 300),
        show_transcript=pick("show_transcript", lambda v: isinstance(v, bool), True),
    )
    return settings, problems


def find_tool(name: str) -> str | None:
    """`name` on PATH, or in the Home Manager profile when the session's PATH lacks it."""
    path = os.environ.get("PATH", os.defpath) + os.pathsep + str(Path.home() / ".nix-profile" / "bin")
    return shutil.which(name, path=path)


def missing(settings: Settings) -> list[str]:
    """What voice needs and boxdesk lacks: ffmpeg, whisper-cli, the model file."""
    gaps = [name for name in ("ffmpeg", "whisper-cli") if not find_tool(name)]
    if not settings.model.is_file():
        gaps.append(f"the model {settings.model}")
    return gaps


def transcribe(path: str | os.PathLike, settings: Settings | None = None,
               deadline: float | None = None) -> tuple[str, float]:
    """The words spoken in the clip at `path`, and its length in seconds (after the cut).

    Writes a WAV next to `path`: the caller owns that folder and removes it. `deadline` is a
    time.monotonic() value; every step's timeout is bounded by it. Raises VoiceError.
    """
    settings = settings or load_settings()[0]
    deadline = time.monotonic() + DEFAULT_BUDGET if deadline is None else deadline
    gaps = missing(settings)
    if gaps:
        raise VoiceError(f"voice isn't set up on boxdesk ({', '.join(gaps)} missing)")
    ffmpeg, whisper = find_tool("ffmpeg"), find_tool("whisper-cli")
    clip = Path(path)
    wav = clip.with_name(clip.stem + ".16k.wav")
    with one_at_a_time(deadline):
        _run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(clip),
              "-t", str(settings.max_seconds), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
             _left(deadline, 60), "ffmpeg")
        seconds = wav_seconds(wav)
        out = _run([whisper, "-m", str(settings.model), "-f", str(wav), "-l", settings.language,
                    "-t", str(settings.threads), "-nt", "-np"],
                   _left(deadline), "whisper")
    text = clean(out)
    if not text:
        raise VoiceError("no speech found in the clip")
    return text, seconds


def clean(output: str) -> str:
    """whisper's segments as one line, without blank-audio markers and caption-only segments."""
    words = []
    for line in output.splitlines():
        line = " ".join(BLANK.sub("", line).split())
        if line and not CAPTION.match(line):
            words.append(line)
    return " ".join(words)


def wav_seconds(wav: Path) -> float:
    try:
        with wave.open(str(wav), "rb") as w:
            seconds = w.getnframes() / float(w.getframerate())
    except (OSError, EOFError, wave.Error, ZeroDivisionError):
        raise VoiceError("ffmpeg produced no audio") from None
    if seconds <= 0:
        raise VoiceError("the clip has no audio")
    return seconds


def child_env() -> dict[str, str]:
    """The environment for ffmpeg and whisper: nothing a secret could hide in."""
    return {k: v for k, v in os.environ.items() if k in CHILD_ENV or k.startswith("LC_")}


@contextlib.contextmanager
def one_at_a_time(deadline: float):
    """Hold boxdesk's voice lock; give up when it can't be had in time."""
    lock = Path(os.path.expanduser(LOCK))
    try:
        lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as e:
        raise VoiceError(f"couldn't open the voice lock ({e.strerror or e})") from None
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if deadline - time.monotonic() < LOCK_RESERVE:
                    raise VoiceError("another voice message is still being transcribed") from None
                time.sleep(0.2)
        yield
    finally:
        os.close(fd)  # releases the lock


def _left(deadline: float, cap: float | None = None) -> float:
    left = deadline - time.monotonic()
    if left < 1:
        raise VoiceError("transcribing took too long")
    return left if cap is None else min(left, cap)


def _run(args: list[str], timeout: float, name: str) -> str:
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=child_env())
    except FileNotFoundError:
        raise VoiceError(f"{name} isn't installed on boxdesk") from None
    except subprocess.TimeoutExpired:
        raise VoiceError(f"{name} took longer than {timeout:.0f} s") from None
    except OSError as e:
        raise VoiceError(f"couldn't start {name} ({e.strerror or e})") from None
    if proc.returncode != 0:
        # stderr only: whisper's stdout is speech, which the reason (and the log) must not carry
        last = proc.stderr.strip().splitlines()
        raise VoiceError(f"{name} failed: {(last[-1] if last else f'exit {proc.returncode}')[:200]}")
    return proc.stdout
