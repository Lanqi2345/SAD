import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import httpx
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api import auth, online_place, places, trips
from app.integrations.providers import Amap, Bailian, ProviderError
from app.models import Job
from app.repositories.db import SessionLocal

log = logging.getLogger("tripwise")


@asynccontextmanager
async def lifespan(app):
    with SessionLocal.begin() as db:
        db.execute(update(Job).where(Job.status.in_(("queued", "planning", "guide"))).values(status="interrupted"))
    async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
        app.state.client, app.state.amap, app.state.ai = client, Amap(client), Bailian(client)
        app.state.tasks, app.state.workers = set(), asyncio.Semaphore(2)
        try:
            yield
        finally:
            for task in list(app.state.tasks):
                task.cancel()
            await asyncio.gather(*app.state.tasks, return_exceptions=True)


app = FastAPI(title="TripWise", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def input_error(request, exc):
    return JSONResponse(status_code=422, content={"detail": [{"field": list(item["loc"]), "message": item["msg"]}
                                                            for item in exc.errors()]})


@app.exception_handler(ProviderError)
async def provider_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(IntegrityError)
async def duplicate_error(request, exc):
    return JSONResponse(status_code=409, content={"detail": "数据冲突，请刷新后重试"})


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    log.error("数据库操作失败 type=%s", type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "数据库暂不可用"})


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse(status_code=403, content={"detail": "跨站写入已拒绝"})
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            size = -1
        if not 0 <= size <= 262144:
            return JSONResponse(status_code=413, content={"detail": "请求过大"})
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("SELECT 1 FROM users LIMIT 1"))
    return {"status": "ok"}


for router in (auth.router, places.router, online_place.router, trips.router):
    app.include_router(router, prefix="/api")


