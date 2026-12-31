from datetime import date

from typing import Union, Annotated
from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from application.shemas.shema_shedule import SheduleSchemaPost, SheduleResponse, SheduleResponseWithTasks, TaskDay
from application.usecases.usecase_shedule import calendar_statuses, create_chedule, shedule_get, task_days
from infrastructure.database.database import get_session

shedule_router = APIRouter(
    prefix="/todo",
    tags=["ToDo"],
)


@shedule_router.get('/calendar')
async def get_calendar(start: date, end: date, access_token: Annotated[str | None, Header()] = None,
                       session: AsyncSession = Depends(get_session)) -> dict[str, int]:
    """Статус задач по датам включительно. Дни без задач пропускаются."""
    return await calendar_statuses(start, end, session, access_token=access_token)


@shedule_router.get('/calendar/days')
async def get_task_days(access_token: Annotated[str | None, Header()] = None,
                        session: AsyncSession = Depends(get_session)) -> list[TaskDay]:
    """Все даты с задачами текущего пользователя, начиная с самой поздней."""
    return await task_days(session, access_token=access_token)


@shedule_router.post('/shedule', status_code=201)
async def add_shedule(shedule: SheduleSchemaPost, access_token: Annotated[str | None, Header()] = None,
                      session:AsyncSession = Depends(get_session)) -> Union[SheduleResponse, dict]:
    """Создание расписания"""
    return await create_chedule(shedule, session, access_token=access_token)


@shedule_router.get('/shedule/', status_code=200)
async def get_shedule(get_date: date, access_token: Annotated[str | None, Header()] = None,
                      session: AsyncSession = Depends(get_session)) -> Union[SheduleResponseWithTasks, dict]:
    """Получение расписания"""
    return await shedule_get(get_date, session, access_token=access_token)






