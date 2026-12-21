"""Local smoke only (SQLite, no Docker). Tests real HTTP and process termination."""
import asyncio, json, os, subprocess, sys, time, uuid, tempfile
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from benchmark import PORTS, url, wait_task, save_csv

async def main():
    out=ROOT/"results"/"local_smoke";out.mkdir(parents=True,exist_ok=True)
    procs={}; records=[]
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        def start(m):
            env=dict(os.environ,MODE=m,DATABASE_URL="",SQLITE_PATH=str(Path(temp)/f"{m}.db"))
            procs[m]=subprocess.Popen([sys.executable,"-m","uvicorn","poc.api:app","--host","127.0.0.1",
                "--port",str(PORTS[m])],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        async def ready(c,m):
            for _ in range(80):
                try:
                    response=await c.get(url(m)+"/health")
                    if response.status_code==200 and response.json().get('storage')=='sqlite-smoke' and procs[m].poll() is None:return
                except httpx.HTTPError:pass
                await asyncio.sleep(.1)
            raise RuntimeError("API failed to start")
        try:
            # Refuse occupied ports: never submit fault-test jobs to another service.
            import socket
            for m in 'ab':
                with socket.socket() as probe:
                    probe.bind(('127.0.0.1',PORTS[m]))
            for m in "ab":start(m)
            async with httpx.AsyncClient(trust_env=False, ) as c:
                for m in "ab":await ready(c,m)
                await asyncio.to_thread(subprocess.run,[sys.executable,"benchmark.py","--modes","a","b","--levels","1","5","10","--rounds","1","--duration","0.4","--allow-smoke","--output",str(out)],cwd=ROOT,check=True)
                for m in "ab":
                    ids=[uuid.uuid4().hex for _ in range(8)]
                    async def submit(i):
                        try:return (await c.post(url(m)+"/tasks",json={"task_id":i,"duration":2},timeout=10)).status_code
                        except httpx.HTTPError:return 0
                    jobs=[asyncio.create_task(submit(i)) for i in ids]
                    for _ in range(30):
                        before=[]
                        for i in ids:
                            response=await c.get(url(m)+"/tasks/"+i)
                            before.append(response.json().get("status","missing"))
                        if "running" in before and "pending" in before and "missing" not in before:break
                        await asyncio.sleep(.05)
                    assert "running" in before and "pending" in before
                    procs[m].kill();procs[m].wait()
                    codes=await asyncio.gather(*jobs)
                    start(m);await ready(c,m)
                    after=await asyncio.gather(*(wait_task(c,url(m),i,time.monotonic()+12) for i in ids))
                    for i,b,a,code in zip(ids,before,after,codes):
                        records.append(dict(mode=m,task_id=i,before=b,after=a["status"],http_code=code,attempts=a.get("attempts")))
                    assert all(a["status"]=="interrupted" for b,a in zip(before,after) if b=="running")
                    assert all(a["status"]==("succeeded" if m=="b" else "interrupted") for b,a in zip(before,after) if b=="pending")
                save_csv(out/"process_recovery.csv",records)
                # Validate atomic rollback and fenced writes in the local store implementation only.
                os.environ["SQLITE_PATH"]=str(Path(temp)/"store.db")
                os.environ["MODE"]="b";os.environ["DATABASE_URL"]=""
                from poc import store
                store.init()
                try: store.create("rollback",1,True)
                except RuntimeError: pass
                assert store.get("rollback") is None
                assert store.create("unique",1)
                assert not store.create("unique",1)
                old=store.start("unique");new=store.start("unique")
                assert not store.finish("unique",old["token"],"succeeded","stale")
                assert store.finish("unique",new["token"],"succeeded","valid")
                assert not store.finish("unique",new["token"],"succeeded","duplicate")
                assert store.get("unique")["result"]=="valid"
                (out/"checks.json").write_text(json.dumps({"process_recovery":"PASS","rollback":"PASS","duplicate_record":"PASS","fencing":"PASS","storage":"SQLite smoke only; C/D not executed"},indent=2))
        finally:
            for p in procs.values():
                if p.poll() is None:p.kill();p.wait()
if __name__=="__main__":asyncio.run(main())
