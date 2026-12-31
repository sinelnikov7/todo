import os

import jwt
from fastapi.staticfiles import StaticFiles
from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from infrastructure.database.database import engine, get_session, metadata
from application.models.model_user import User
from application.models.model_shedule import Shedule
from application.models.model_task import Task
from presentation.router_user import auth_router
from presentation.router_shedule import shedule_router
from presentation.router_task import task_router
from config import DB_NAME, DB_USER, HOST, PREVIEW, SECRET, templates


class RevalidatedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Keep cached files, but check their ETag before reusing them.
        response.headers["Cache-Control"] = "no-cache"
        return response


app = FastAPI(title="Main")
app.include_router(auth_router)
app.mount("/static", RevalidatedStaticFiles(directory="static"), name="static")
app.include_router(shedule_router)
app.include_router(task_router)


@app.on_event("startup")
async def init_preview():
    if PREVIEW:
        if not DB_NAME or not DB_NAME.startswith("todo_preview_") or DB_USER != DB_NAME:
            raise RuntimeError("Preview requires a dedicated database and role")
        async with engine.begin() as conn:
            await conn.run_sync(metadata.create_all)


@app.get("/healthz", include_in_schema=False)
async def health(session: AsyncSession = Depends(get_session)):
    # Verify the schema and connection without reading any user data.
    await session.execute(select(User, Shedule, Task).select_from(User)
                          .join(Shedule).join(Task).limit(0))
    return {"status": "ok", "revision": os.getenv("TODO_REVISION", "local")}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    try:
        token = request.cookies['access-token']
        status = jwt.decode(token, SECRET, algorithms=['HS256'])
        if status.get('status') == False:
            return templates.TemplateResponse('get_password.html', context={'request': request})
        else:
            return templates.TemplateResponse('index.html', context={'request': request, 'HOST': HOST})
    except:
        return templates.TemplateResponse('login.html', context={'request': request})

@app.get("/test", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse('test.html', context={'request': request})


# def is_authorizated(fn):
#     @wraps(fn)
#     async def wrapper(*args, **kwargs):
#         try:
#             token = kwargs["request"].cookies.get('bearer', None)
#             user = jwt.decode(token, SECRET, algorithms=['HS256'])
#             response = await fn(*args, **kwargs)
#             return response
#         except Exception:
#             return templates.TemplateResponse('login_form.html', context={'request': kwargs["request"]})
#     return wrapper


