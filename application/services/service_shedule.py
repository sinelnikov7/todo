from sqlalchemy import select, and_, case, func
from sqlalchemy.orm import selectinload

from application.models.model_shedule import Shedule
from application.models.model_task import Task


class ServiceShedule:

    def _daily_statuses(self, user_id):
        """Один статус на день. Ожидание (0) важнее отмены (2) и выполнения (1)."""
        status = case((func.min(Task.status) == 0, 0), else_=func.max(Task.status))
        return (
            select(Shedule.date, status.label('status'))
            .join(Shedule.task)
            .where(Shedule.user_id == user_id, Shedule.date.is_not(None))
            .group_by(Shedule.date)
        )

    async def calendar_statuses(self, start, end, user_id, session):
        query = self._daily_statuses(user_id).where(Shedule.date.between(start, end))
        return {day.isoformat(): value for day, value in await session.execute(query)}

    async def task_days(self, user_id, session):
        query = (
            self._daily_statuses(user_id)
            .add_columns(func.count(Task.id).label('task_count'))
            .order_by(Shedule.date.desc())
        )
        return (await session.execute(query)).mappings().all()

    async def create(self, date, user_id, session):
        """Создание расписания"""
        new_shedule = Shedule(date=date, user_id=user_id)
        session.add(new_shedule)
        await session.commit()
        await session.refresh(new_shedule)
        return new_shedule

    async def get(self, get_date, user_id, session):
        """Получение расписания по дате"""
        query = select(Shedule).options(selectinload(Shedule.task)).where(
            and_(Shedule.date == get_date, Shedule.user_id == user_id))
        shedule = await session.execute(query)
        shedule = shedule.fetchone()[0]
        return shedule

    async def get_shedule_with_task(self, date, user_id, session):
        """Получение расписания по задаче"""
        query = select(Shedule).where(and_(Shedule.date == date, Shedule.user_id == user_id))
        exist_shedule = await session.execute(query)
        exist_shedule = exist_shedule.fetchone()
        return exist_shedule
