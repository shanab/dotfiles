"""Fixtures for the companion's tests. Helpers live in discord_support.py."""
import os

import pytest

from boxai_discord.config import Config


@pytest.fixture
def cfg(tmp_path):
    c = Config()
    c.state_dir = str(tmp_path / "state")
    c.access_file = str(tmp_path / "access.json")
    (tmp_path / "access.json").write_text('{"allowFrom": ["42"], "groups": {}}')
    os.environ.pop("BOXAI_DISCORD_STATE", None)
    return c
