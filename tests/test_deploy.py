import json
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock

import pytest

from ops import deploy as cd, preview_db


NOW = datetime.now(timezone.utc)
SHA = "a" * 40


def event(branch="release-001", **fields):
    return {"id": 10, "sha": SHA, "environment": branch, "task": "todo-deploy",
            "creator": {"login": "github-actions[bot]"}, "created_at": NOW.isoformat(), **fields}


def test_deploy_accepts_only_live_actions_requests():
    heads = {"release-001": SHA, "main": SHA}
    items = [event(), event("main", id=11), event(id=12, task="todo-stop"),
             event(id=13, creator={"login": "other"}), event(id=14, sha="b" * 40),
             event(id=15, created_at=(NOW - timedelta(hours=1)).isoformat()),
             event("main", id=16, task="todo-stop"), event(id=17, task="other")]
    assert cd.requests(items, heads, 5, NOW) == {"main": items[1], "release-001": items[2]}
    assert not cd.requests(items, heads, 12, NOW)
    assert not cd.requests([event()], {"main": SHA}, 0, NOW)


@pytest.mark.parametrize("name", ["main", "release-1;id", "release-../main", "release-1-2", "release-"])
def test_untrusted_names_never_reach_preview(name):
    with pytest.raises(ValueError):
        cd.prepare_preview(name)
    with pytest.raises(ValueError):
        cd.stop(name, {})
    if name != "main":
        assert not cd.requests([event(name)], {name: SHA}, 0, NOW)


def test_preview_isolation():
    assert cd.domain("release-0.0.1") == "release-0-0-1.molo-todo.ru"
    assert cd.domain("main") == "molo-todo.ru"


def test_deployment_must_be_in_progress(monkeypatch):
    status = {"creator": {"login": "github-actions[bot]"}, "state": "in_progress",
              "log_url": "https://github.com/sinelnikov7/todo/actions/runs/42"}
    monkeypatch.setattr(cd, "github", lambda path: [status])
    assert cd.still_requested(event())
    status["state"] = "failure"
    assert not cd.still_requested(event())
    status.update(state="in_progress", log_url="https://example.org/actions/runs/42")
    assert not cd.still_requested(event())


def test_shared_database_created_once(monkeypatch, tmp_path):
    monkeypatch.setattr(preview_db, "CONFIG", tmp_path)
    calls = []

    def sql(statement, database="postgres"):
        calls.append((statement, database))
        return ""

    monkeypatch.setattr(preview_db, "sql", sql)
    preview_db.init()
    preview_db.init()
    name = "todo_preview_shared"
    assert calls.count((f"CREATE DATABASE {name};", "postgres")) == 1
    assert calls[-1][1] == name
    assert "CREATE SCHEMA" in calls[-1][0]


def test_preview_survives_stop_and_reuses_original_database(monkeypatch, tmp_path):
    for module in (preview_db, cd):
        monkeypatch.setattr(module, "CONFIG", tmp_path)
    monkeypatch.setattr(cd, "STATE", tmp_path)
    monkeypatch.setattr(cd, "switch", Mock())
    monkeypatch.setattr(cd, "remove_instance", Mock())
    query = Mock(return_value="1")
    monkeypatch.setattr(preview_db, "sql", query)
    legacy = {"secret": "first-session", "password": "test-db-password"}
    (tmp_path / "release-001.credentials").write_text(json.dumps(legacy))
    preview_db.init()

    def env(branch):
        return dict(line.split("=", 1) for line in cd.prepare_preview(branch).splitlines())

    first = env("release-001")
    second = env("release-0.0.2")
    assert first["SECRET"] == "first-session" and second["SECRET"] != first["SECRET"]
    assert "EMAIL_PASSWORD" not in second
    assert first["DB_NAME"] == first["DB_USER"] == "todo_preview_001"
    active = {"release-001": {"instance": "web123"}}
    cd.stop("release-001", active)
    assert not active and not (tmp_path / "release-001.key").exists()
    next_branch = env("release-003")
    for field in ("DB_NAME", "DB_USER", "DB_PASS"):
        assert first[field] == second[field] == next_branch[field]
    query.assert_called_once()
    assert query.call_args.args[0].startswith("SELECT")


def test_preview_rejects_production_database(monkeypatch, tmp_path):
    monkeypatch.setattr(cd, "CONFIG", tmp_path)
    (tmp_path / "preview.credentials").write_text(json.dumps({"database": "todo"}))
    with pytest.raises(ValueError):
        cd.prepare_preview("release-001")


def test_failed_external_check_restores_nginx(monkeypatch, tmp_path):
    reload = Mock()
    monkeypatch.setattr(cd, "reload_nginx", reload)
    route = tmp_path / "main"
    route.write_text("old")
    new = tmp_path / "new"
    with pytest.raises(RuntimeError):
        cd.switch({route: "bad", new: "bad"}, Mock(side_effect=RuntimeError))
    assert route.read_text() == "old"
    assert not new.exists()
    assert reload.call_count == 2
