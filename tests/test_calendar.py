from datetime import date, time

import jwt
import pytest

from application.models.model_shedule import Shedule
from application.models.model_task import Task
from application.models.model_user import User
from config import SECRET
from conftest import async_session_maker_test
from infrastructure.database.database import get_session
from main import app


def headers(user_id):
    token = jwt.encode({"user_id": user_id, "status": True}, SECRET, algorithm="HS256")
    return {"access-token": token}


@pytest.fixture
async def calendar_users(monkeypatch):
    # Keep fixtures in one uncommitted transaction, independent of the other API tests.
    async with async_session_maker_test() as session:
        monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
        owner, other = [
            User(id=-i, name="Test", surname="Calendar", email=f"calendar{i}@example.org",
                 password="unused", activate=True)
            for i in (1, 2)
        ]
        session.add_all([owner, other])
        days = [
            (owner, "2024-12-31", [1]),
            (owner, "2028-01-30", [0]),  # outside the range
            (owner, "2028-01-31", [1, 2, 0]),
            (owner, "2028-02-01", [1, 2]),
            (owner, "2028-02-02", [1, 1]),
            (owner, "2028-02-03", [2, 2]),
            (owner, "2028-02-04", []),
            (owner, "2028-02-29", [0, 1]),
            (owner, "2028-03-12", [0, 2]),
            (owner, "2028-03-13", [2]),  # outside the range
            (other, "2028-02-02", [0]),
            (other, "2028-02-05", [2]),
        ]
        for i, (user, day, statuses) in enumerate(days, 1):
            schedule = Shedule(id=-i, user=user, date=date.fromisoformat(day))
            schedule.task = [
                Task(id=-(10 * i + j), status=status, title="Test", priority="", time=time(j))
                for j, status in enumerate(statuses)
            ]
            session.add(schedule)
        await session.flush()
        yield owner.id, other.id


async def test_calendar_priorities_and_visibility(ac, calendar_users):
    owner, other = calendar_users
    url = "/todo/calendar?start=2028-01-31&end=2028-03-12"
    response = await ac.get(url, headers=headers(owner))
    assert response.status_code == 200
    assert response.json() == {
        "2028-01-31": 0, "2028-02-01": 2, "2028-02-02": 1,
        "2028-02-03": 2, "2028-02-29": 0, "2028-03-12": 0,
    }
    response = await ac.get(url, headers=headers(other))
    assert response.json() == {"2028-02-02": 0, "2028-02-05": 2}
    response = await ac.get("/todo/calendar?start=2028-02-04&end=2028-02-04",
                            headers=headers(owner))
    assert response.json() == {}


async def test_all_task_days(ac, calendar_users):
    owner, other = calendar_users
    response = await ac.get("/todo/calendar/days", headers=headers(owner))
    assert response.status_code == 200
    assert response.json() == [
        {"date": "2028-03-13", "status": 2, "task_count": 1},
        {"date": "2028-03-12", "status": 0, "task_count": 2},
        {"date": "2028-02-29", "status": 0, "task_count": 2},
        {"date": "2028-02-03", "status": 2, "task_count": 2},
        {"date": "2028-02-02", "status": 1, "task_count": 2},
        {"date": "2028-02-01", "status": 2, "task_count": 2},
        {"date": "2028-01-31", "status": 0, "task_count": 3},
        {"date": "2028-01-30", "status": 0, "task_count": 1},
        {"date": "2024-12-31", "status": 1, "task_count": 1},
    ]
    response = await ac.get("/todo/calendar/days", headers=headers(other))
    assert response.json() == [
        {"date": "2028-02-05", "status": 2, "task_count": 1},
        {"date": "2028-02-02", "status": 0, "task_count": 1},
    ]
    assert (await ac.get("/todo/calendar/days", headers=headers(-3))).json() == []


@pytest.mark.parametrize("end", ["2028-01-30", "2028-03-13"])
async def test_calendar_invalid_range(ac, end):
    response = await ac.get(f"/todo/calendar?start=2028-01-31&end={end}", headers=headers(1))
    assert response.status_code == 422


async def test_calendar_requires_login(ac):
    response = await ac.get("/todo/calendar?start=2028-01-31&end=2028-02-01")
    assert response.status_code == 401
    assert (await ac.get("/todo/calendar/days")).status_code == 401
