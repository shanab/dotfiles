"""Watchdog decisions (spec section 7.4). Pure: check() takes what was observed and returns what to do.

Safety: it acts only on a terminal that carries the launcher label (started by discord-session),
or that is missing after such a terminal was seen. It never acts after `discord-session stop`.
"""
from dataclasses import dataclass, field

from .herdr import has_label, is_live_claude


@dataclass
class Observation:
    now: float
    term: dict  # hc get, {} when missing
    plugin: bool  # the plugin's bun process runs under claude
    stopped: bool  # discord-session stop left its marker


@dataclass
class Decision:
    action: str  # none, restart, give_up, not_back
    reason: str = ""


@dataclass
class WatchState:
    managed: bool = False  # a terminal with the launcher label has been seen
    bad_since: float | None = None
    bad_reason: str = ""
    restarts: list = field(default_factory=list)  # times of the watchdog's own restarts
    gave_up: bool = False
    pending_back: float | None = None  # time of a restart still waiting for SessionStart

    def to_json(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_json(cls, d: dict | None) -> "WatchState":
        s = cls()
        for k, v in (d or {}).items():
            if hasattr(s, k):
                setattr(s, k, v)
        return s


def check(obs: Observation, st: WatchState, label: str, timing) -> Decision:
    term = obs.term
    if term and has_label(term, label):
        st.managed = True
    if obs.stopped or not st.managed or (term and not has_label(term, label)):
        st.bad_since = None
        return Decision("none")

    if st.pending_back is not None:
        if obs.now - st.pending_back > timing.back_within_s:
            st.pending_back = None
            return Decision("not_back")
        return Decision("none")  # a restart is under way

    if not term or not is_live_claude(term):
        reason, after = "the session stopped", timing.restart_after_s
    elif not obs.plugin:
        reason, after = "the Discord plugin stopped", timing.plugin_missing_after_s
    else:
        st.bad_since, st.bad_reason = None, ""
        return Decision("none")

    if st.bad_since is None or st.bad_reason != reason:
        st.bad_since, st.bad_reason = obs.now, reason
    if obs.now - st.bad_since < after:
        return Decision("none")
    if st.gave_up:
        return Decision("none")

    window = timing.restart_window_min * 60
    st.restarts = [t for t in st.restarts if obs.now - t < window]
    if len(st.restarts) >= timing.max_restarts:
        st.gave_up = True
        return Decision("give_up", reason)
    st.restarts.append(obs.now)
    st.bad_since = None
    st.pending_back = obs.now
    return Decision("restart", reason)


def session_started(st: WatchState) -> bool:
    """A SessionStart arrived. True when it confirms a restart."""
    was = st.pending_back is not None
    st.pending_back = None
    st.gave_up = False
    return was


def manual_restart(st: WatchState, now: float) -> None:
    """/restart from Ahmed: wait for it to come back; clears a give-up."""
    st.gave_up = False
    st.bad_since = None
    st.pending_back = now
