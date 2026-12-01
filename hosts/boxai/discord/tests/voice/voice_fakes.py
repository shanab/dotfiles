"""Fake ffmpeg and whisper-cli for the voice tests, after Gandalf's tests/fakevoice.py.

Run as `voice_fakes.py <tool> [args...]`. State is a JSON file named by FAKE_VOICE_STATE:
what each tool saw, and switches that make it misbehave.

- ffmpeg writes a 16 kHz mono WAV of silence to its last argument, `seconds` long (default
  14), cut at its -t value as the real one does. It records the mode of its input's folder.
- whisper-cli prints `transcript` (a string, one segment per line) on stdout.

Switches: ffmpeg_fails, whisper_fails, whisper_sleep (seconds). Each call records its
arguments and the names of the environment variables it got.
"""

import json
import os
import sys
import time
import wave

STATE = os.environ["FAKE_VOICE_STATE"]
tool, args = sys.argv[1], sys.argv[2:]
with open(STATE) as f:
    state = json.load(f)
state.setdefault("calls", []).append([tool, *args])
state.setdefault("env", []).append(sorted(os.environ))


def save():
    with open(STATE, "w") as f:
        json.dump(state, f)


if tool == "ffmpeg":
    source = args[args.index("-i") + 1]
    state.setdefault("input_modes", []).append(os.stat(os.path.dirname(source)).st_mode & 0o777)
    state.setdefault("inputs", []).append(open(source, "rb").read().decode("latin-1"))
    save()
    if state.get("ffmpeg_fails"):
        print("Invalid data found when processing input", file=sys.stderr)
        sys.exit(1)
    seconds = min(float(state.get("seconds", 14)), float(args[args.index("-t") + 1]))
    with wave.open(args[-1], "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * int(seconds * 16000))
    sys.exit(0)

if tool == "whisper-cli":
    save()
    time.sleep(float(state.get("whisper_sleep", 0)))
    if state.get("whisper_fails"):
        print(" these words must not reach the reason")
        print("error: failed to initialize whisper context", file=sys.stderr)
        sys.exit(2)
    for line in str(state.get("transcript", " What's on my calendar tomorrow?")).split("\n"):
        print(line)
    sys.exit(0)

sys.exit(f"voice_fakes: unknown tool {tool}")
