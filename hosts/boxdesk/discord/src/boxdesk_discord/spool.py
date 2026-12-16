"""Reading the hook's spool from a saved position, across rotation (spool.jsonl -> spool.jsonl.1)."""
import json
import os
from dataclasses import dataclass


@dataclass
class Position:
    inode: int = 0
    offset: int = 0

    def to_json(self) -> dict:
        return {"inode": self.inode, "offset": self.offset}

    @classmethod
    def from_json(cls, d: dict | None) -> "Position":
        d = d or {}
        return cls(int(d.get("inode", 0)), int(d.get("offset", 0)))


def _read_from(path: str, offset: int) -> tuple[list[dict], int]:
    """Complete lines from offset on, and the offset after the last complete line."""
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    end = data.rfind(b"\n")
    if end < 0:
        return [], offset
    out = []
    for line in data[: end + 1].splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out, offset + end + 1


TAIL_BYTES = 256 * 1024


def _last_session_start(path: str, size: int) -> dict | None:
    """The newest SessionStart record in the last TAIL_BYTES of the spool, or None."""
    start = max(0, size - TAIL_BYTES)
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read(size - start)
    lines = data.split(b"\n")
    if start > 0:
        lines = lines[1:]  # the first line may be cut
    for line in reversed(lines):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("ev") == "SessionStart":
            return rec
    return None


class SpoolReader:
    def __init__(self, path: str, pos: Position | None = None):
        self.path = path
        self.pos = pos or Position()

    def read(self) -> list[dict]:
        """New records since the last call. A first start (no position) begins at the end, so a
        new companion doesn't replay old turns, but it returns the newest SessionStart before that
        point: a companion started before the session (dormant until discord-session runs it) would
        otherwise never learn the session id, and a crash restart would start fresh, not resume."""
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            return []
        out: list[dict] = []
        if self.pos.inode == 0:
            self.pos = Position(st.st_ino, st.st_size)
            last = _last_session_start(self.path, st.st_size)
            return [last] if last else []
        if st.st_ino != self.pos.inode:
            old = self.path + ".1"
            try:
                if os.stat(old).st_ino == self.pos.inode:
                    recs, _ = _read_from(old, self.pos.offset)
                    out.extend(recs)
            except FileNotFoundError:
                pass
            self.pos = Position(st.st_ino, 0)
        elif st.st_size < self.pos.offset:
            self.pos.offset = 0  # truncated
        recs, self.pos.offset = _read_from(self.path, self.pos.offset)
        out.extend(recs)
        return out
