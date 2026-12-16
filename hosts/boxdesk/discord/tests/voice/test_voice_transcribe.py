"""voice/transcribe.py: ffmpeg and whisper-cli behind fakes (voice spec, sections 4 to 7)."""

from __future__ import annotations

import fcntl
import os
import threading
import time

import pytest
import transcribe as voice


@pytest.fixture
def clip(fakes):
    folder = fakes.home / "work"
    folder.mkdir(mode=0o700)
    path = folder / "clip.ogg"
    path.write_bytes(b"OggS fake")
    return path


def settings(fakes, **changes) -> voice.Settings:
    return voice.Settings(model=fakes.model, **changes)


def arg(call: list[str], flag: str) -> str:
    return call[call.index(flag) + 1]


class TestTranscribe:
    def test_should_return_the_words_and_the_length_when_the_clip_converts(self, fakes, clip):
        fakes.set(seconds=14)
        assert voice.transcribe(clip, settings(fakes)) == ("What's on my calendar tomorrow?", 14.0)

    def test_should_call_ffmpeg_and_whisper_as_the_spec_says(self, fakes, clip):
        voice.transcribe(clip, settings(fakes))
        (ffmpeg,), (whisper,) = fakes.calls("ffmpeg"), fakes.calls("whisper-cli")
        assert arg(ffmpeg, "-i") == str(clip)
        assert (arg(ffmpeg, "-t"), arg(ffmpeg, "-ar"), arg(ffmpeg, "-ac")) == ("300", "16000", "1")
        assert ffmpeg[-1] == str(clip.with_name("clip.16k.wav"))
        assert arg(whisper, "-m") == str(fakes.model)
        assert arg(whisper, "-f") == ffmpeg[-1]
        assert (arg(whisper, "-l"), arg(whisper, "-t")) == ("en", "4")
        assert "-nt" in whisper and "-np" in whisper
        assert not any(a.startswith("-o") for a in whisper), "no transcript file on disk"

    def test_should_use_the_configured_language_threads_and_limit(self, fakes, clip):
        fakes.set(seconds=500)
        _, seconds = voice.transcribe(clip, settings(fakes, language="auto", threads=2, max_seconds=120))
        (ffmpeg,), (whisper,) = fakes.calls("ffmpeg"), fakes.calls("whisper-cli")
        assert arg(ffmpeg, "-t") == "120"
        assert seconds == 120.0, "the length after the cut"
        assert (arg(whisper, "-l"), arg(whisper, "-t")) == ("auto", "2")

    def test_should_fail_with_no_speech_when_whisper_hears_only_silence(self, fakes, clip):
        fakes.set(transcript=" [BLANK_AUDIO]\n (silence)")
        with pytest.raises(voice.VoiceError, match="no speech found"):
            voice.transcribe(clip, settings(fakes))

    def test_should_give_children_only_path_home_and_locale(self, fakes, clip, monkeypatch):
        monkeypatch.setenv("DISCORD_BOT_TOKEN", "must-not-leak")
        monkeypatch.setenv("DISCORD_STATE_DIR", "/somewhere")
        monkeypatch.setenv("GH_TOKEN", "must-not-leak-either")
        monkeypatch.setenv("LC_ALL", "C.UTF-8")
        voice.transcribe(clip, settings(fakes))
        for names in fakes.state()["env"]:
            extra = {n for n in names if n not in voice.CHILD_ENV and not n.startswith("LC_")}
            # FAKE_VOICE_STATE comes from the fake's wrapper script, the rest from /bin/sh
            assert extra <= {"FAKE_VOICE_STATE", "PWD", "SHLVL", "_"}, extra
            assert not any(n.startswith("DISCORD_") or "TOKEN" in n for n in names)

    def test_should_name_each_missing_piece_and_start_nothing(self, fakes, clip):
        for tool in ("ffmpeg", "whisper-cli"):
            (fakes.bin / tool).unlink()
        fakes.model.unlink()
        with pytest.raises(voice.VoiceError) as e:
            voice.transcribe(clip, settings(fakes))
        assert str(e.value) == (f"voice isn't set up on boxdesk (ffmpeg, whisper-cli, the model {fakes.model} missing)")
        assert "calls" not in fakes.state()

    def test_should_find_the_tools_in_the_home_manager_profile_when_path_lacks_them(self, fakes, clip, monkeypatch):
        profile = fakes.home / ".nix-profile"
        profile.mkdir()
        fakes.bin.rename(profile / "bin")
        monkeypatch.setenv("PATH", "/usr/bin:/bin")
        assert voice.transcribe(clip, settings(fakes))[0] == "What's on my calendar tomorrow?"

    @pytest.mark.parametrize("switch, reason", [
        ("ffmpeg_fails", "ffmpeg failed: Invalid data found when processing input"),
        ("whisper_fails", "whisper failed: error: failed to initialize whisper context"),
    ])
    def test_should_say_what_failed_without_the_words(self, fakes, clip, switch, reason):
        fakes.set(**{switch: True})
        with pytest.raises(voice.VoiceError) as e:
            voice.transcribe(clip, settings(fakes))
        assert str(e.value) == reason
        assert "these words" not in str(e.value)

    def test_should_stop_whisper_at_the_deadline(self, fakes, clip):
        fakes.set(whisper_sleep=30)
        started = time.monotonic()
        with pytest.raises(voice.VoiceError, match="whisper took longer than"):
            voice.transcribe(clip, settings(fakes), deadline=time.monotonic() + 2)
        assert time.monotonic() - started < 10

    def test_should_refuse_to_start_when_the_deadline_has_passed(self, fakes, clip):
        with pytest.raises(voice.VoiceError, match="took too long"):
            voice.transcribe(clip, settings(fakes), deadline=time.monotonic() + 0.5)


class TestOneAtATime:
    def hold(self, fakes):
        lock = fakes.home / ".local/state/boxdesk-discord/voice.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        return fd

    def test_should_give_up_when_another_clip_holds_the_lock_too_long(self, fakes, clip):
        fd = self.hold(fakes)
        try:
            with pytest.raises(voice.VoiceError, match="another voice message is still being transcribed"):
                voice.transcribe(clip, settings(fakes), deadline=time.monotonic() + voice.LOCK_RESERVE + 0.5)
        finally:
            os.close(fd)
        assert "calls" not in fakes.state()

    def test_should_wait_for_the_other_clip_and_then_run(self, fakes, clip):
        fd = self.hold(fakes)
        threading.Timer(0.5, os.close, [fd]).start()
        assert voice.transcribe(clip, settings(fakes))[0] == "What's on my calendar tomorrow?"

    def test_should_keep_the_lock_folder_private(self, fakes, clip):
        voice.transcribe(clip, settings(fakes))
        folder = fakes.home / ".local/state/boxdesk-discord"
        assert folder.stat().st_mode & 0o777 == 0o700


class TestClean:
    @pytest.mark.parametrize("output, text", [
        (" Hello there.\n How are you?", "Hello there. How are you?"),
        (" [BLANK_AUDIO]\n Hello.\n [BLANK_AUDIO]", "Hello."),
        (" Hello [BLANK_AUDIO]  there", "Hello there"),
        (" (wind blowing)\n [Music]\n *sigh*\n ♪ ♪\n Okay.", "Okay."),
        (" [SILENCE]\n (silence)\n [NO SPEECH]", ""),
        ("", ""),
    ])
    def test_should_keep_only_speech(self, output, text):
        assert voice.clean(output) == text


class TestSettings:
    def test_should_use_the_defaults_when_there_is_no_config(self, fakes):
        s, problems = voice.load_settings()
        assert s == voice.Settings(model=fakes.model, language="en", threads=4, max_seconds=300,
                                   show_transcript=True)
        assert problems == []

    def test_should_read_the_voice_table(self, fakes):
        fakes.config.parent.mkdir(parents=True)
        fakes.config.write_text('terminal = "discord"\n[voice]\nmodel = "~/models/x.bin"\nlanguage = "auto"\n'
                                'threads = 2\nmax_seconds = 120\nshow_transcript = false\n')
        s, problems = voice.load_settings()
        assert s == voice.Settings(model=fakes.home / "models/x.bin", language="auto", threads=2,
                                   max_seconds=120, show_transcript=False)
        assert problems == []

    def test_should_fall_back_per_key_and_say_why_when_a_value_is_bad(self, fakes):
        fakes.config.parent.mkdir(parents=True)
        fakes.config.write_text('[voice]\nlanguage = "English"\nthreads = true\nmax_seconds = 9000\n'
                                'show_transcript = "yes"\nmodel = ""\n')
        s, problems = voice.load_settings()
        assert s == voice.Settings(model=fakes.model)
        assert len(problems) == 5
        assert any("voice.language = 'English' isn't valid; using 'en'" in p for p in problems)

    def test_should_report_a_broken_file_and_keep_the_defaults(self, fakes):
        fakes.config.parent.mkdir(parents=True)
        fakes.config.write_text("[voice\n")
        s, problems = voice.load_settings()
        assert s == voice.Settings(model=fakes.model)
        assert len(problems) == 1 and str(fakes.config) in problems[0]
