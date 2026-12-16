"""hook/boxdesk-discord-voice against a fake Discord and fake tools (voice spec, sections 3, 5 to 7)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from voice_support import (CLIP_PATH, DM_CHAT, GUILD_CHAT, HOOK, OWNER, STRANGER, TOKEN, VOICE_ID, channel_tag,
                           context, run_hook, voice_message)

LISTENING = "🎧"
FAILED = "⚠️"
WORDS = "What's on my calendar tomorrow?"


def assert_untouched(discord, result):
    """The hook stayed out of it: no output, no reaction, no post, no download."""
    assert result is None
    assert discord.reactions() == []
    assert discord.posts() == []
    assert discord.cdn_calls() == []


def steps(discord) -> list[tuple[str, str]]:
    """Reactions and posts, in order."""
    out = []
    for r in discord.api_calls():
        if "/reactions/" in r["path"]:
            out.append((r["method"], r["path"].split("/reactions/")[1].split("/")[0]))
        elif r["method"] == "POST" and r["path"].endswith("/messages"):
            out.append(("POST", "Heard"))
    return out


class TestVoiceMessage:
    def test_should_post_heard_and_hand_claude_the_words_when_a_voice_message_arrives(self, hook, discord, fakes):
        code, result = run_hook(hook, channel_tag())
        assert code == 0
        assert context(result) == (
            "Ahmed sent a voice message (14 s). Transcribed on boxdesk by whisper.cpp (English); a word may be off. "
            f"His words, already shown to him in the DM: «{WORDS}». "
            "Answer it as if he had typed it; don't repeat the transcript.")
        assert discord.posts() == [{
            "content": f"🎧 Heard: {WORDS}",
            "allowed_mentions": {"parse": [], "replied_user": False},
            "message_reference": {"message_id": VOICE_ID, "fail_if_not_exists": False},
        }]
        assert discord.reactions() == [("PUT", LISTENING), ("DELETE", LISTENING)]
        assert discord.api_calls("POST", f"/channels/{DM_CHAT}/typing"), "typing… while it works"

    def test_should_post_heard_before_removing_the_listening_reaction(self, hook, discord, fakes):
        run_hook(hook, channel_tag())
        assert steps(discord) == [("PUT", LISTENING), ("POST", "Heard"), ("DELETE", LISTENING)]

    def test_should_send_the_token_to_the_api_only(self, hook, discord, fakes):
        run_hook(hook, channel_tag())
        assert all(r["headers"].get("Authorization") == f"Bot {TOKEN}" for r in discord.api_calls())
        (download,) = discord.cdn_calls()
        assert download["path"] == CLIP_PATH
        assert "Authorization" not in download["headers"]

    def test_should_download_into_a_private_folder_and_remove_it(self, hook, discord, fakes):
        run_hook(hook, channel_tag())
        assert fakes.state()["input_modes"] == [0o700]
        assert fakes.state()["inputs"] == ["OggS fake opus clip"]
        assert fakes.leftovers() == []

    def test_should_answer_a_voice_message_that_comes_with_text(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, content="also this")
        _, result = run_hook(hook, channel_tag(content="also this"))
        assert WORDS in context(result)

    def test_should_answer_in_an_allowlisted_guild_channel(self, hook, discord, fakes):
        discord.messages[(GUILD_CHAT, VOICE_ID)] = voice_message(discord, chat=GUILD_CHAT)
        _, result = run_hook(hook, channel_tag(chat=GUILD_CHAT))
        assert "already shown to him in the channel" in context(result)

    def test_should_use_the_plugin_state_dir_of_its_session(self, hook, discord, fakes, monkeypatch):
        # The test session (discord-test) runs its plugin with DISCORD_STATE_DIR; the hook follows it
        other = fakes.home / "spike-state"
        other.mkdir()
        (other / ".env").write_text(f"DISCORD_BOT_TOKEN={TOKEN}\n")
        (other / "access.json").write_text(json.dumps({"allowFrom": [], "groups": {}}))
        monkeypatch.setenv("DISCORD_STATE_DIR", str(other))
        _, result = run_hook(hook, channel_tag())
        assert_untouched(discord, result)

    def test_should_cut_a_long_heard_post_but_give_claude_every_word(self, hook, discord, fakes):
        words = " ".join(f"word{i}" for i in range(600))
        fakes.set(transcript=" " + words)
        _, result = run_hook(hook, channel_tag())
        (post,) = discord.posts()
        assert len(post["content"]) <= 1900
        assert post["content"].endswith("… (cut here; Claude has all of it)")
        assert post["content"].startswith("🎧 Heard: word0 word1")
        assert f"«{words}»" in context(result)

    def test_should_never_mention_anyone_whatever_was_said(self, hook, discord, fakes):
        fakes.set(transcript=" @everyone <@111111111111111111> hello")
        run_hook(hook, channel_tag())
        (post,) = discord.posts()
        assert post["allowed_mentions"] == {"parse": [], "replied_user": False}

    def test_should_ask_claude_to_quote_the_words_when_the_heard_post_fails(self, hook, discord, fakes):
        discord.fail["POST /messages"] = 500
        _, result = run_hook(hook, channel_tag())
        text = context(result)
        assert f"His words: «{WORDS}». Showing them to him failed" in text
        assert "start your reply with one line quoting what you heard" in text
        assert discord.reactions() == [("PUT", LISTENING), ("DELETE", LISTENING)]

    def test_should_not_post_when_the_transcript_is_turned_off(self, hook, discord, fakes):
        fakes.config.parent.mkdir(parents=True)
        fakes.config.write_text("[voice]\nshow_transcript = false\n")
        _, result = run_hook(hook, channel_tag())
        assert discord.posts() == []
        assert context(result).endswith(f"His words: «{WORDS}». Answer it as if he had typed it.")

    def test_should_retry_once_when_discord_rate_limits(self, hook, discord, fakes):
        discord.rate_limit_once.add("GET /message")
        _, result = run_hook(hook, channel_tag())
        assert WORDS in context(result)

    def test_should_say_which_language_when_it_isnt_english(self, hook, discord, fakes):
        fakes.config.parent.mkdir(parents=True)
        fakes.config.write_text('[voice]\nlanguage = "auto"\n')
        _, result = run_hook(hook, channel_tag())
        assert "(language detected per message)" in context(result)


class TestLeftAlone:
    @pytest.mark.parametrize("prompt", [
        "what's on my calendar tomorrow?",
        channel_tag(attachments=""),                                          # a text message
        channel_tag(attachments="photo.png (image/png, 120KB)"),               # another attachment
        "look at this: " + channel_tag(),                                     # typed, not a channel event
        channel_tag(source="plugin:slack:slack"),
        channel_tag(message="not-a-snowflake"),
    ])
    def test_should_do_nothing_and_call_nothing_for_other_prompts(self, hook, discord, fakes, prompt):
        assert run_hook(hook, prompt) == (0, None)
        assert discord.requests == []

    def test_should_leave_an_attached_audio_file_to_claude(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, flags=0, content_type="audio/mpeg")
        _, result = run_hook(hook, channel_tag(attachments="song.mp3 (audio/mpeg, 4000KB)"))
        assert_untouched(discord, result)

    def test_should_ignore_a_look_alike_typed_in_the_terminal(self, hook, discord, fakes):
        # A made-up message id: Discord has no such message
        _, result = run_hook(hook, channel_tag(message="123456789012345678"))
        assert_untouched(discord, result)

    def test_should_ignore_a_voice_message_from_someone_not_allowlisted(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, author=STRANGER)
        _, result = run_hook(hook, channel_tag(user=STRANGER))
        assert_untouched(discord, result)

    def test_should_ignore_a_tag_whose_user_isnt_the_author(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, author=STRANGER)
        _, result = run_hook(hook, channel_tag(user=OWNER))
        assert_untouched(discord, result)

    def test_should_ignore_a_guild_channel_the_plugin_doesnt_listen_in(self, hook, discord, fakes):
        other = "888888888888888888"
        discord.channels[other] = {"id": other, "type": 0, "guild_id": "666666666666666666"}
        discord.messages[(other, VOICE_ID)] = voice_message(discord, chat=other)
        _, result = run_hook(hook, channel_tag(chat=other))
        assert_untouched(discord, result)

    def test_should_ignore_a_dm_that_isnt_with_the_author(self, hook, discord, fakes):
        discord.channels[DM_CHAT]["recipients"] = [{"id": STRANGER}]
        _, result = run_hook(hook, channel_tag())
        assert_untouched(discord, result)

    def test_should_stay_silent_when_there_is_no_token(self, hook, discord, fakes):
        (fakes.plugin / ".env").unlink()
        _, result = run_hook(hook, channel_tag())
        assert result is None
        assert discord.requests == []

    def test_should_stay_silent_when_discord_is_down(self, hook, discord, fakes, monkeypatch):
        monkeypatch.setattr(hook, "API", "http://127.0.0.1:9/api/v10")
        assert run_hook(hook, channel_tag()) == (0, None)

    def test_should_not_follow_an_api_redirect(self, hook, discord, fakes):
        # urllib would carry the Authorization header to the new address
        discord.redirects[f"/api/v10/channels/{DM_CHAT}/messages/{VOICE_ID}"] = discord.base + "/elsewhere"
        _, result = run_hook(hook, channel_tag())
        assert_untouched(discord, result)
        assert not [r for r in discord.requests if r["path"] == "/elsewhere"]


class TestFailures:
    def failed(self, hook, discord, fakes) -> str:
        code, result = run_hook(hook, channel_tag())
        assert code == 0
        assert discord.reactions()[-1] == ("PUT", FAILED)
        assert discord.posts() == [], "no Heard post on failure"
        assert fakes.leftovers() == [], "nothing stays in ~/.cache/boxdesk-discord/voice"
        text = context(result)
        assert text.startswith("Ahmed sent a voice message, but it couldn't be transcribed: ")
        assert text.endswith(". Tell him in one line and ask him to type it or try again.")
        return text

    def test_should_refuse_a_clip_over_the_limit_before_downloading(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, duration=372.0)
        assert "the clip is 6 min long; the limit is 5 min" in self.failed(hook, discord, fakes)
        assert discord.cdn_calls() == []
        assert discord.reactions() == [("PUT", FAILED)], "no 🎧 for a refusal"

    def test_should_refuse_a_clip_over_25_mb_before_downloading(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, size=26 * 1024 * 1024)
        assert "larger than 25 MB" in self.failed(hook, discord, fakes)
        assert discord.cdn_calls() == []

    def test_should_refuse_a_clip_that_isnt_on_discords_cdn(self, hook, discord, fakes):
        discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord, url="https://example.com/clip.ogg")
        assert "isn't on Discord's CDN" in self.failed(hook, discord, fakes)

    def test_should_refuse_a_cdn_redirect_elsewhere(self, hook, discord, fakes):
        discord.redirects[CLIP_PATH] = "http://example.com/clip.ogg"
        assert "sent the clip somewhere else" in self.failed(hook, discord, fakes)

    def test_should_stop_a_download_that_is_larger_than_it_said(self, hook, discord, fakes):
        discord.files[CLIP_PATH] = b"x" * (25 * 1024 * 1024 + 1)
        assert "larger than 25 MB" in self.failed(hook, discord, fakes)
        assert "calls" not in fakes.state()

    def test_should_say_so_when_the_cdn_fails(self, hook, discord, fakes):
        del discord.files[CLIP_PATH]
        assert "Discord's CDN answered 404" in self.failed(hook, discord, fakes)

    def test_should_report_silence(self, hook, discord, fakes):
        fakes.set(transcript=" [BLANK_AUDIO]")
        assert "no speech found in the clip" in self.failed(hook, discord, fakes)
        assert discord.reactions() == [("PUT", LISTENING), ("DELETE", LISTENING), ("PUT", FAILED)]

    @pytest.mark.parametrize("switch, reason", [
        ("ffmpeg_fails", "ffmpeg failed: Invalid data"),
        ("whisper_fails", "whisper failed: error: failed to initialize whisper context"),
    ])
    def test_should_report_a_tool_that_fails(self, hook, discord, fakes, switch, reason):
        fakes.set(**{switch: True})
        assert reason in self.failed(hook, discord, fakes)

    def test_should_say_voice_isnt_set_up_when_a_piece_is_missing(self, hook, discord, fakes):
        (fakes.bin / "whisper-cli").unlink()
        fakes.model.unlink()
        assert (f"voice isn't set up on boxdesk (whisper-cli, the model {fakes.model} missing)"
                in self.failed(hook, discord, fakes))
        assert discord.cdn_calls() == []

    def test_should_turn_an_unexpected_error_into_a_reason(self, hook, discord, fakes, monkeypatch):
        def broken(*a, **k):
            raise KeyError("boom")
        monkeypatch.setattr(hook.voice, "transcribe", broken)
        assert "the voice hook hit an error (KeyError)" in self.failed(hook, discord, fakes)

    def test_should_not_log_the_words(self, hook, discord, fakes, capsys):
        fakes.set(transcript=" a very private sentence")
        run_hook(hook, channel_tag())
        fakes.set(whisper_fails=True)
        run_hook(hook, channel_tag())
        err = capsys.readouterr().err
        assert "private sentence" not in err and "these words" not in err
        assert TOKEN not in err


class TestEntryPoint:
    def test_should_exit_0_without_output_for_a_plain_prompt(self, fakes):
        event = {"hook_event_name": "UserPromptSubmit", "prompt": "hello"}
        proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event), capture_output=True,
                              text=True, timeout=30)
        assert (proc.returncode, proc.stdout) == (0, "")

    def test_should_exit_0_when_stdin_isnt_json(self, fakes):
        proc = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True,
                              timeout=30)
        assert (proc.returncode, proc.stdout) == (0, "")
        assert "failed: JSONDecodeError" in proc.stderr

    def test_should_be_executable_by_the_system_python(self):
        assert os.access(HOOK, os.X_OK)
        assert HOOK.read_text().startswith("#!/usr/bin/python3\n")

    def test_should_report_what_is_missing_with_check(self, fakes):
        (fakes.bin / "ffmpeg").unlink()
        proc = subprocess.run([sys.executable, str(HOOK), "--check"], capture_output=True, text=True, timeout=30,
                              env={**os.environ})
        report = json.loads(proc.stdout)
        assert (proc.returncode, report["ok"], report["missing"]) == (0, False, ["ffmpeg"])
        assert report["whisper_cli"] == str(fakes.bin / "whisper-cli")

    def test_should_report_ok_with_check_when_everything_is_there(self, fakes):
        proc = subprocess.run([sys.executable, str(HOOK), "--check"], capture_output=True, text=True, timeout=30)
        report = json.loads(proc.stdout)
        assert (report["ok"], report["missing"], report["model"], report["language"]) == (
            True, [], str(fakes.model), "en")
