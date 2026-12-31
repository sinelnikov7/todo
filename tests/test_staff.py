from email import message_from_string
from unittest.mock import patch

import jwt
import pytest
from httpx import AsyncClient

from application.models.model_user import User
from config import SECRET
from conftest import async_session_maker_test


async def test_staff_login_uses_submitted_password(ac: AsyncClient):
    async with async_session_maker_test() as session:
        admin = User(name="Test", surname="Admin", email="admin@example.org",
                     password="unused", activate=True, is_admin=True)
        session.add(admin)
        await session.commit()
        token = jwt.encode({"user_id": admin.id, "status": True}, SECRET, algorithm="HS256")

    staff = {"name": "Anna", "surname": "Test", "email": "anna@example.org",
             "password": "  Staff-specific-42!  "}
    with patch("infrastructure.celery.worker.smtplib.SMTP") as smtp:
        response = await ac.post("/auth/staff", json=staff, headers={"access-token": token})

    assert response.status_code == 200
    assert response.json()["email"] == staff["email"]
    assert "password" not in response.json()

    smtp.return_value.sendmail.assert_called_once()
    _, recipient, raw_message = smtp.return_value.sendmail.call_args.args
    assert recipient == staff["email"]
    message = message_from_string(raw_message)
    body = message.get_payload(0).get_payload(decode=True).decode("utf-8")
    assert staff["email"] in body
    assert staff["password"].strip() not in body

    login = {"email": staff["email"], "password": staff["password"]}
    success = await ac.post("/auth/login", data=login)
    assert success.status_code == 301
    assert "access-token" in success.cookies

    rejected = await ac.post("/auth/login", data={**login, "password": staff["email"]})
    assert "access-token" not in rejected.cookies
    assert "Неверный email или пароль" in rejected.text


@pytest.mark.parametrize("password", ["", "   "])
async def test_staff_rejects_blank_password(ac: AsyncClient, password):
    staff = {"name": "Anna", "surname": "Test", "email": "blank@example.org", "password": password}
    response = await ac.post("/auth/staff", json=staff)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
