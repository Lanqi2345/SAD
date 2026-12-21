import asyncio, os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from . import store, workload

MODE = store.MODE
LIMIT = int(os.getenv("CONCURRENCY","5"))
queue = asyncio.Queue()
semaphore = asyncio.Semaphore(LIMIT)

async def run_one(task_id):
    await workload.execute(await asyncio.to_thread(store.start,task_id))

async def consume():
    while True:
        task_id = await queue.get()
        try:
            await run_one(task_id)
        except Exception as exc:
            print("Task error",repr(exc),flush=True)
        finally:
            queue.task_done()

@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(store.init)
    workers = []
    if MODE in ("a","b"):
        pending = await asyncio.to_thread(store.recover_local)
        if MODE == "b":
            for task_id in pending:
                queue.put_nowait(task_id)
            workers = [asyncio.create_task(consume()) for _ in range(LIMIT)]
    yield
    for w in workers:
        w.cancel()
    await asyncio.gather(*workers,return_exceptions=True)

app = FastAPI(lifespan=lifespan)

class Task(BaseModel):
    task_id: str = Field(min_length=1,max_length=100,pattern=r"^[a-zA-Z0-9_-]+$")
    duration: float = Field(default=20,gt=0,le=25)
    inject_after_create: bool = False

@app.get("/health")
def health():
    return {"mode":MODE,"storage":"sqlite-smoke" if store.SQLITE else "postgres"}

@app.get("/trips/1")
def trip():
    return store.business()

@app.get("/tasks/{task_id}")
def status(task_id:str):
    row = store.get(task_id)
    if not row:
        raise HTTPException(404,"not found")
    row.pop("token",None)
    return row

@app.post("/tasks")
async def submit(task:Task):
    # D uses the task record itself as the queue entry: simulated failure
    # before commit leaves no row. C deliberately has no outbox in baseline.
    if MODE=="d" and task.inject_after_create:
        try:
            await asyncio.to_thread(store.create,task.task_id,task.duration,True)
        except RuntimeError:
            raise HTTPException(503,"simulated rollback before atomic enqueue")
    new = await asyncio.to_thread(store.create,task.task_id,task.duration)
    if not new:
        return JSONResponse(await asyncio.to_thread(store.get,task.task_id),status_code=200)
    if task.inject_after_create:
        raise HTTPException(503,"simulated failure after record commit, before dispatch")
    if MODE=="a":
        async with semaphore:
            await run_one(task.task_id)
        return await asyncio.to_thread(store.get,task.task_id)
    if MODE=="b":
        queue.put_nowait(task.task_id)
    elif MODE=="c":
        from .celery_app import generate
        await asyncio.to_thread(generate.apply_async,args=[task.task_id],task_id=task.task_id)
    return JSONResponse({"id":task.task_id,"status":"pending"},status_code=202)
