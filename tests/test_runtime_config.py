import json
import os

import pytest

from ops import runtime_config as config


def payload(**updates):
    values = dict.fromkeys(config.FIELDS, "example")
    values.update(DB_HOST="localhost", DB_PORT="54321", DB_NAME="todo")
    values.update(updates)
    return json.dumps({"sha": "a" * 40, "settings": values}).encode()


@pytest.mark.parametrize("data", [
    b"{}", b"x" * (config.LIMIT + 1), payload(DB_NAME="todo_preview_001"),
    payload(SECRET=""), payload(DB_HOST="remote"), payload(DB_PASS="value\nOTHER=1"),
    payload(PGADMIN_DEFAULT_PASSWORD="unused"), payload(EXTRA="not allowed"),
])
def test_config_rejects_unexpected_input(data):
    with pytest.raises(ValueError):
        config.validate(data)


def test_config_bound_to_revision(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "INBOX", tmp_path)
    config.receive(payload(DB_PASS='has space " and \\'))
    with pytest.raises(ValueError):
        config.receive(b"{}")
    assert json.loads((tmp_path / "pending.json").read_bytes())["sha"] == "a" * 40
    if not hasattr(os, "O_NOFOLLOW"):
        # The receiver runs on Linux. Use regular files for the Windows test.
        monkeypatch.setattr(os, "O_NOFOLLOW", 0, raising=False)
        monkeypatch.setattr(os, "O_NONBLOCK", 0, raising=False)
    with pytest.raises(ValueError):
        config.render("b" * 40)
    assert 'DB_PASS="has space \\" and \\\\"' in config.render("a" * 40)
