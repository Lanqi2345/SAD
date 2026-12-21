import asyncio, json
from . import store

STAGES = [("rag",.1),("llm",.5),("validation",.05),("repair",.25),("save",.1)]

async def execute(row):
    if not row:
        return
    task_id, token = row["id"], row["token"]
    # Heartbeat renews the lease without overwriting the visible stage.
    def renew_once():
        with store.connection() as c:
            store.q(c,"UPDATE tasks SET lease=? WHERE mode=? AND id=? AND token=? AND status='running'",
                    (__import__("time").time()+store.LEASE,store.MODE,task_id,token))
    async def renew():
        while True:
            await asyncio.sleep(store.LEASE/3)
            await asyncio.to_thread(renew_once)
    # Only D requires leases. Use short DB transactions, never hold a lock during sleep.
    hb = asyncio.create_task(renew()) if store.MODE == "d" else None
    try:
        for stage, part in STAGES:
            if not await asyncio.to_thread(store.update,task_id,token,stage):
                return
            await asyncio.sleep(row["duration"] * part)
        result = json.dumps({"destination":"Shanghai","days":3,"task_id":task_id})
        await asyncio.to_thread(store.finish,task_id,token,"succeeded",result)
    except Exception as exc:
        await asyncio.to_thread(store.finish,task_id,token,"failed",None,str(exc))
        raise
    finally:
        if hb:
            hb.cancel()
            await asyncio.gather(hb,return_exceptions=True)
