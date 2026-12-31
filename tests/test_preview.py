import re
from unittest.mock import patch


async def test_health(ac, monkeypatch):
    monkeypatch.setenv("TODO_REVISION", "123abc")
    response = await ac.get("/healthz")
    assert response.json() == {"status": "ok", "revision": "123abc"}


async def test_preview_registration(ac, monkeypatch):
    monkeypatch.setattr("application.usecases.usecase_user.PREVIEW", "release-001")
    with patch("application.usecases.usecase_user.send_code") as send:
        response = await ac.post("/auth/registration", data={
            "name": "Preview", "surname": "Test", "email": "preview@example.org",
            "password": "for-tests-only",
        })
    send.assert_not_called()
    code = re.search(r"<strong>([0-9]{4})</strong>", response.text)
    assert code
    activation = await ac.post("/auth/get_password", data={"key": code[1]})
    assert activation.status_code == 301
