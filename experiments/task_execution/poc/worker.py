import asyncio, os
from . import store, workload

async def consumer():
    while True:
        try:
            row = await asyncio.to_thread(store.claim_pg)
        except Exception as exc:
            print("Queue unavailable:",repr(exc),flush=True)
            await asyncio.sleep(1)
            continue
        if row:
            try:
                await workload.execute(row)
            except Exception as exc:
                print("Task error:",repr(exc),flush=True)
        else:
            await asyncio.sleep(.2)

async def main():
    store.init()
    await asyncio.gather(*(consumer() for _ in range(int(os.getenv("CONCURRENCY","5")))))

if __name__ == "__main__":
    asyncio.run(main())
