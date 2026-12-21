import asyncio, os
from celery import Celery
from . import store, workload
app = Celery("tripwise", broker=os.getenv("REDIS_URL","redis://redis:6379/0"))
app.conf.update(task_acks_late=True, task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1, broker_transport_options={"visibility_timeout":30},
    task_ignore_result=True, broker_connection_retry_on_startup=True)

@app.task(name="poc.generate")
def generate(task_id):
    asyncio.run(workload.execute(store.start(task_id)))
