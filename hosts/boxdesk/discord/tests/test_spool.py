import json
import os

from boxdesk_discord.spool import Position, SpoolReader


def write(path, *recs, newline=True):
    with open(path, "a") as f:
        for r in recs:
            f.write(json.dumps(r) + ("\n" if newline else ""))


def test_should_start_at_end_when_no_position(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"i": 0})
    r = SpoolReader(p)
    assert r.read() == []
    write(p, {"i": 1})
    assert r.read() == [{"i": 1}]


def test_should_return_last_session_start_when_no_position(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"ev": "SessionStart", "sid": "old"}, {"ev": "Stop", "sid": "old"},
          {"ev": "SessionStart", "sid": "new"}, {"ev": "PreToolUse", "sid": "new"})
    r = SpoolReader(p)
    assert r.read() == [{"ev": "SessionStart", "sid": "new"}]
    write(p, {"ev": "Stop", "sid": "new"})
    assert r.read() == [{"ev": "Stop", "sid": "new"}]


def test_should_find_session_start_only_in_the_tail(tmp_path, monkeypatch):
    import boxdesk_discord.spool as spool
    monkeypatch.setattr(spool, "TAIL_BYTES", 200)
    p = str(tmp_path / "spool.jsonl")
    write(p, {"ev": "SessionStart", "sid": "far"}, *({"ev": "Stop", "pad": "x" * 50} for _ in range(5)))
    assert SpoolReader(p).read() == []


def test_should_not_replay_session_start_from_saved_position(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"ev": "SessionStart", "sid": "s"})
    r = SpoolReader(p)
    r.read()
    r2 = SpoolReader(p, r.pos)
    assert r2.read() == []


def test_should_return_nothing_when_spool_missing(tmp_path):
    assert SpoolReader(str(tmp_path / "none.jsonl")).read() == []


def test_should_wait_for_newline_when_last_line_partial(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"i": 0})
    r = SpoolReader(p)
    r.read()
    write(p, {"i": 1}, newline=False)
    assert r.read() == []
    with open(p, "a") as f:
        f.write("\n")
    assert r.read() == [{"i": 1}]


def test_should_skip_bad_lines(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    open(p, "w").close()
    r = SpoolReader(p)
    r.read()
    with open(p, "a") as f:
        f.write("garbage\n[1]\n" + json.dumps({"ok": 1}) + "\n")
    assert r.read() == [{"ok": 1}]


def test_should_finish_old_file_then_read_new_when_rotated(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"i": 0})
    r = SpoolReader(p)
    r.read()
    write(p, {"i": 1})
    os.replace(p, p + ".1")
    write(p, {"i": 2})
    assert r.read() == [{"i": 1}, {"i": 2}]


def test_should_resume_from_saved_position(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"i": 0})
    r = SpoolReader(p)
    r.read()
    saved = r.pos.to_json()
    write(p, {"i": 1})
    assert SpoolReader(p, Position.from_json(saved)).read() == [{"i": 1}]


def test_should_restart_at_zero_when_truncated(tmp_path):
    p = str(tmp_path / "spool.jsonl")
    write(p, {"i": 0}, {"i": 1})
    r = SpoolReader(p)
    r.read()
    open(p, "w").close()
    write(p, {"i": 2})
    assert r.read() == [{"i": 2}]
