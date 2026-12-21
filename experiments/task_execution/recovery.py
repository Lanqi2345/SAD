"""Controlled failure injection, ONLY against the isolated Compose project."""
import argparse, asyncio, subprocess, time, uuid, json
from pathlib import Path
import httpx
from benchmark import PORT_BASE, url, wait_task, save_csv

ROOT=Path(__file__).resolve().parent
def compose(*args):
    subprocess.run(["docker","compose",*args],cwd=ROOT,check=True)

async def ready(client,mode):
    deadline=time.monotonic()+60
    while time.monotonic()<deadline:
        try:
            if (await client.get(url(mode)+"/health",timeout=2)).status_code==200:return
        except httpx.HTTPError:pass
        await asyncio.sleep(.5)
    raise RuntimeError(f"API {mode} unavailable")

async def get(client,mode,i):
    try:
        r=await client.get(url(mode)+"/tasks/"+i,timeout=3)
        return r.json() if r.status_code==200 else {"status":"missing"}
    except httpx.HTTPError:return {"status":"unreachable"}

async def scenario(client,mode,kind,n,duration):
    ids=[uuid.uuid4().hex for _ in range(n)]
    async def submit(i):
        try:
            r=await client.post(url(mode)+"/tasks",json={"task_id":i,"duration":duration},timeout=duration*n+30)
            return r.status_code
        except httpx.HTTPError:return 0
    jobs=[asyncio.create_task(submit(i)) for i in ids]
    # Wait for persisted records with at least one running and one pending.
    deadline=time.monotonic()+min(10,duration/2)
    before=[]
    while time.monotonic()<deadline:
        before=await asyncio.gather(*(get(client,mode,i) for i in ids))
        if all(x["status"] not in ("missing","unreachable") for x in before) and any(x["status"]=="running" for x in before) and any(x["status"]=="pending" for x in before):break
        await asyncio.sleep(.1)
    if not (len(before)==n and any(x["status"]=="running" for x in before) and any(x["status"]=="pending" for x in before)):
        await asyncio.gather(*jobs);raise RuntimeError("did not reach required fault state; increase duration or task count")
    target=["api-"+mode] if kind=="api" else ["worker-"+mode] if kind=="worker" else ["api-"+mode]+(["worker-"+mode] if mode in "cd" else [])+["postgres"]+(["redis"] if mode=="c" else [])
    killed=time.monotonic()
    try:
        await asyncio.to_thread(compose,"kill","-s","SIGKILL",*target)
        await asyncio.sleep(2)
    finally:
        await asyncio.to_thread(compose,"up","-d",*target)
    await ready(client,mode)
    codes=await asyncio.gather(*jobs)
    after=await asyncio.gather(*(wait_task(client,url(mode),i,time.monotonic()+args_timeout) for i in ids))
    elapsed=round(time.monotonic()-killed,3)
    rows=[]
    for i,code,b,a in zip(ids,codes,before,after):
        rows.append(dict(mode=mode,fault=kind,task_id=i,submission_http_code=code,
            acknowledged=code in (200,202),before_status=b["status"],after_status=a["status"],
            attempts=a.get("attempts"),case_observation_seconds=elapsed,error=a.get("error") or ""))
    return rows

async def consistency(client,mode):
    i=uuid.uuid4().hex
    r=await client.post(url(mode)+"/tasks",json={"task_id":i,"duration":1,"inject_after_create":True})
    await asyncio.sleep(1.5)
    state=await get(client,mode,i)
    j=uuid.uuid4().hex
    first=await client.post(url(mode)+"/tasks",json={"task_id":j,"duration":1})
    second=await client.post(url(mode)+"/tasks",json={"task_id":j,"duration":1})
    final=await wait_task(client,url(mode),j,time.monotonic()+20)
    return dict(mode=mode,fault_http=r.status_code,after_injected_failure=state["status"],
        duplicate_first_http=first.status_code,duplicate_second_http=second.status_code,
        duplicate_final_status=final["status"],duplicate_attempts=final.get("attempts"),
        note="D rolls back same queue row; C has no outbox; B startup replay can recover pending")

async def main(args):
    if PORT_BASE != 8200:
        raise RuntimeError('Recovery only allowed on isolated 8201-8204 services')
    global args_timeout;args_timeout=args.timeout
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    rows=[]; checks=[];errors=[]
    async with httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_connections=100)) as client:
        for mode in args.modes:
            await ready(client,mode)
            for kind in args.faults:
                if kind=="worker" and mode not in "cd":continue
                try:
                    result=await scenario(client,mode,kind,args.tasks,args.duration)
                    rows.extend(result);save_csv(out/"recovery_raw.csv",rows)
                    print(mode,kind,[(x["before_status"],x["after_status"]) for x in result],flush=True)
                except Exception as exc:
                    errors.append(dict(mode=mode,fault=kind,error=repr(exc)));print(errors[-1],flush=True)
            checks.append(await consistency(client,mode));save_csv(out/"consistency.csv",checks)
    groups=[]
    for m,k in sorted(set((x["mode"],x["fault"]) for x in rows)):
        group=[x for x in rows if x["mode"]==m and x["fault"]==k]
        ack=[x for x in group if x["acknowledged"]]
        groups.append(dict(mode=m,fault=k,total=len(group),acknowledged=len(ack),
            succeeded=sum(x["after_status"]=="succeeded" for x in group),
            ack_succeeded=sum(x["after_status"]=="succeeded" for x in ack),
            ack_unresolved=sum(x["after_status"]=="unresolved" for x in ack),
            explicit_failure=sum(x["after_status"] in ("failed","interrupted") for x in group),
            attempts_above_one=sum((x["attempts"] or 0)>1 for x in group),
            observation_seconds=group[0]["case_observation_seconds"]))
    save_csv(out/"recovery_summary.csv",groups)
    (out/"errors.json").write_text(json.dumps(errors,indent=2))
    if errors: raise SystemExit(1)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--modes",nargs="+",choices=list("abcd"),default=list("abcd"))
    p.add_argument("--faults",nargs="+",choices=["api","worker","stack"],default=["api","worker","stack"])
    p.add_argument("--tasks",type=int,default=8);p.add_argument("--duration",type=float,default=20)
    p.add_argument("--timeout",type=float,default=180);p.add_argument("--output",default="results/recovery")
    asyncio.run(main(p.parse_args()))
